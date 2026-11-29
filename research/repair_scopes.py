"""Synthesize local Boolean repair functions and explain infeasible input scopes."""
from collections import deque
from dataclasses import dataclass


@dataclass(frozen=True)
class Term:
    output: int
    context: int
    positive: bool


@dataclass(frozen=True)
class Edge:
    src: int
    dst: int
    guard: frozenset


@dataclass
class Conflict:
    anchor: int
    outward: list
    back: list

    def labels(self):
        return frozenset(label for e in self.outward + self.back for label in e.guard)


@dataclass
class Tables:
    masks: dict
    entries: dict

    def value(self, output, context):
        return self.entries.get((output, context & self.masks[output]), False)


def set_bits(mask):
    while mask:
        bit = mask & -mask
        yield bit.bit_length()
        mask ^= bit


def local_contexts(mask):
    context = 0
    while True:
        yield context
        if context == mask:
            break
        context = (context - mask) & mask


def expand(clauses, pools):
    """Expand each clause over just its visible literals and its outputs' pools.

    Variable numbers are positive, 1-based. All visible inputs are unrestricted.
    Pool bit j-1 represents visible variable j. Every generated row is exhaustive
    on its clause, independently of the other clauses.
    """
    if any(o <= 0 or mask < 0 or set(set_bits(mask)).intersection(pools)
           for o, mask in pools.items()):
        raise ValueError("Output scopes must contain only visible variables")
    rows = []
    for clause in clauses:
        if 0 in clause:
            raise ValueError("Literal zero is invalid")
        clause = tuple(dict.fromkeys(clause))
        if any(-lit in clause for lit in clause):
            continue
        outputs = [lit for lit in clause if abs(lit) in pools]
        if len(outputs) > 2:
            raise ValueError("At most two repair literals per clause are supported")
        inputs = [lit for lit in clause if abs(lit) not in pools]
        mask = 0
        for lit in inputs:
            mask |= 1 << (abs(lit)-1)
        for lit in outputs:
            mask |= pools[abs(lit)]
        for context in local_contexts(mask):
            if any(bool(context & (1 << (abs(lit)-1))) == (lit > 0) for lit in inputs):
                continue
            rows.append(tuple(Term(abs(lit), context & pools[abs(lit)], lit > 0)
                              for lit in outputs))
    return list(dict.fromkeys(rows))


def components(adj, reverse):
    """Kosaraju SCC numbering in topological order, without stack recursion."""
    visited, order = set(), []
    for root in adj:
        if root in visited:
            continue
        visited.add(root)
        stack = [(root, iter(adj[root]))]
        while stack:
            v, it = stack[-1]
            edge = next(it, None)
            if edge is None:
                order.append(v)
                stack.pop()
            elif edge.dst not in visited:
                visited.add(edge.dst)
                stack.append((edge.dst, iter(adj[edge.dst])))
    groups = {}
    for i, root in enumerate(reversed(order)):
        if root in groups:
            continue
        stack = [root]
        groups[root] = i
        while stack:
            for v in reverse[stack.pop()]:
                if v not in groups:
                    groups[v] = i
                    stack.append(v)
    return groups


def find_path(adj, start, end):
    parent, todo = {start: None}, deque([start])
    while end not in parent:
        for edge in adj[todo.popleft()]:
            if edge.dst not in parent:
                parent[edge.dst] = edge
                todo.append(edge.dst)
    path = []
    while end != start:
        edge = parent[end]
        path.append(edge)
        end = edge.src
    return list(reversed(path))


class Problem:
    def __init__(self, rows, pools):
        self.pools = dict(pools)
        if any(o <= 0 or m < 0 for o, m in self.pools.items()):
            raise ValueError("Invalid output identifier or mask")
        self.rows = tuple(tuple(row) for row in rows)
        if any(len(row) > 2 for row in self.rows):
            raise ValueError("A row must have width at most two")
        self.ids = {}
        self.fixed = set()
        for row in self.rows:
            literals = []
            for t in row:
                if t.context & ~pools[t.output]:
                    raise ValueError("Context extends beyond its output's pool")
                cell = self.ids.setdefault((t.output, t.context), len(self.ids)+1)
                literals.append(cell if t.positive else -cell)
            if literals:
                a, b = literals[0], literals[-1]
                self.fixed.update(((-a, b), (-b, a)))
        self.cells = {v: k for k, v in self.ids.items()}

    def solve(self, selected):
        if () in self.rows:
            return Conflict(0, [], [])
        masks = dict.fromkeys(self.pools, 0)
        for output, var in selected:
            bit = 1 << (var-1)
            if not self.pools[output] & bit:
                raise ValueError("Selected dependency outside pool")
            masks[output] |= bit
        adj = {s*i: [] for i in self.cells for s in (-1, 1)}
        reverse = {v: [] for v in adj}

        def add(src, dst, guard):
            adj[src].append(Edge(src, dst, guard))
            reverse[dst].append(src)
        for a, b in sorted(self.fixed):
            add(a, b, frozenset())
        reps = {}
        for (out, ctx), i in self.ids.items():
            key = out, ctx & masks[out]
            rep = reps.setdefault(key, i)
            if i == rep:
                continue
            diff = ctx ^ self.cells[rep][1]
            guard = frozenset((out, var) for var in set_bits(diff))
            for sign in (1, -1):
                add(sign*i, sign*rep, guard)
                add(sign*rep, sign*i, guard)
        groups = components(adj, reverse)
        for i in self.cells:
            if groups[i] == groups[-i]:
                return Conflict(i, find_path(adj, i, -i), find_path(adj, -i, i))
        result = Tables(masks, {key: groups[i] > groups[-i] for key, i in reps.items()})
        assert self.check_tables(result)
        return result

    def check_tables(self, table):
        if table.masks.keys() != self.pools.keys():
            return False
        if any(mask & ~self.pools[o] for o, mask in table.masks.items()):
            return False
        return all(any(table.value(t.output, t.context) == t.positive for t in row)
                   for row in self.rows)

    def check_conflict(self, cert):
        """Independently replay the two implication paths against the raw problem."""
        if cert.anchor == 0:
            return () in self.rows and not (cert.outward or cert.back)
        if cert.anchor not in self.cells:
            return False
        for path, start, end in ((cert.outward, cert.anchor, -cert.anchor),
                                 (cert.back, -cert.anchor, cert.anchor)):
            pos = start
            for e in path:
                if e.src != pos or abs(e.dst) not in self.cells:
                    return False
                if e.guard:
                    o, x = self.cells[abs(e.src)]
                    p, y = self.cells[abs(e.dst)]
                    labels = frozenset((o, v) for v in set_bits(x ^ y))
                    if o != p or (e.src > 0) != (e.dst > 0) or e.guard != labels:
                        return False
                elif (e.src, e.dst) not in self.fixed:
                    return False
                pos = e.dst
            if pos != end:
                return False
        return True


def grow(problem, choose=None):
    """Default: buy a whole guard. A guide may choose any one member instead."""
    selected, conflicts = set(), []
    while True:
        outcome = problem.solve(selected)
        if isinstance(outcome, Tables):
            return outcome, selected, conflicts
        assert problem.check_conflict(outcome)
        guard = outcome.labels()
        assert selected.isdisjoint(guard)
        conflicts.append(outcome)
        if not guard:
            return None, selected, conflicts
        if choose is None:
            selected.update(guard)
        else:
            label = choose(guard)
            if label not in guard:
                raise ValueError("A proposal must pick from the verified guard")
            selected.add(label)


def minimize(problem):
    """Delete redundant scope bits; every retained bit has a replayable reason.

    Yields an inclusion-minimal feasible scope. Singleton guards are additionally
    global lower bounds, and certify cardinality optimality when they cover it.
    """
    selected = {(o, v) for o, pool in problem.pools.items() for v in set_bits(pool)}
    outcome = problem.solve(selected)
    if isinstance(outcome, Conflict):
        assert not outcome.labels() and problem.check_conflict(outcome)
        return None, set(), [outcome]
    certs = []
    for label in sorted(selected):
        attempt = selected - {label}
        answer = problem.solve(attempt)
        if isinstance(answer, Tables):
            selected = attempt
            outcome = answer
        else:
            assert problem.check_conflict(answer) and answer.labels() & selected == {label}
            certs.append(answer)
    return outcome, selected, certs


def stages(clauses, inputs, plan):
    """Check coverage and synthesize all outputs of an acyclic repair plan.

    A stage supplies its output pools and the original clause indices to enforce.
    Every valuation of its available inputs is checked (stronger than reachability).
    """
    available, covered, result = set(inputs), set(), []
    for pools, indices in plan:
        if available.intersection(pools):
            raise ValueError("A stage must produce fresh outputs")
        if any(mask < 0 or not set(set_bits(mask)) <= available for mask in pools.values()):
            raise ValueError("A stage may read only earlier wires or visible inputs")
        batch = []
        for i in indices:
            if not 0 <= i < len(clauses) or i in covered:
                raise ValueError("Invalid or duplicate clause index")
            if any(abs(v) not in available and abs(v) not in pools for v in clauses[i]):
                raise ValueError("A stage clause refers to an unavailable wire")
            batch.append(clauses[i])
            covered.add(i)
        problem = Problem(expand(batch, pools), pools)
        full = {(o, v) for o, pool in pools.items() for v in set_bits(pool)}
        table = problem.solve(full)
        if not isinstance(table, Tables):
            raise ValueError("No total repair exists for the proposed stage scopes")
        result.append(table)
        available.update(pools)
    if len(covered) != len(clauses):
        raise ValueError("The proposed plan omits an original clause")
    return result


def evaluate_stages(tables, visible):
    values = visible
    for table in tables:
        for output in table.masks:
            bit = 1 << (output-1)
            values = (values & ~bit) | (bit if table.value(output, values) else 0)
    return values
