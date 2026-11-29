"""Incremental bounded synthesis in CaDiCaL with Z3 equivalence and core checks."""
from itertools import combinations, product
from time import perf_counter

from pysat.card import CardEnc, EncType
from pysat.formula import IDPool
from pysat.solvers import Solver

from circuit import OPS, patterns
from verify import counterexample, replay_guard
from table_circuit import TableCircuit, violating_rows


class Master:
    def __init__(self, circuit, solver):
        self.c = circuit
        self.solver = solver
        self.pool = IDPool()
        self.choices = []
        self.lock = []
        for orig, _, _ in circuit.gates:
            sel = {op: self.pool.id() for op in OPS}
            self.choices.append(sel)
            self.lock.append(sel[orig])
            solver.add_clause(list(sel.values()))
            for x, y in combinations(sel.values(), 2):
                solver.add_clause([-x, -y])
        cnf = CardEnc.atmost(lits=[-x for x in self.lock], bound=circuit.budget,
                             vpool=self.pool, encoding=EncType.seqcounter)
        solver.append_formula(cnf.clauses)

    def add_row(self, row, *, activation=None):
        c = self.c
        wires = [False, True] + [bool((x >> i) & 1) for x in row for i in range(c.width)]
        for i, (_, l, r) in enumerate(c.gates):
            out = self.pool.id()
            for a, b in product((False, True), repeat=2):
                inputs = ((wires[l], a), (wires[r], b))
                if any(type(v) is bool and v != bit for v, bit in inputs):
                    continue
                prefix = [(-v if bit else v) for v, bit in inputs if type(v) is int]
                for op, select in self.choices[i].items():
                    self.solver.add_clause(prefix + [-select, out if OPS[op](a, b) else -out])
            wires.append(out)
        goal = wires[c.output] if c.expected(row) else -wires[c.output]
        self.solver.add_clause([goal] if activation is None else [-activation, goal])

    def candidate(self):
        positive = set(x for x in self.solver.get_model() if x > 0)
        patch = {}
        for i, sel in enumerate(self.choices):
            if self.lock[i] not in positive:
                patch[i] = next(op for op, v in sel.items() if v in positive)
        return patch


def repair(circuit, scope=None, initial=24, engine="cadical195", emit=lambda event: None, batch=0, minimize_guard=False):
    if scope is not None and any(not 0 <= i < len(circuit.gates) for i in scope):
        raise ValueError("invalid editable gate")
    if batch < 0 or (batch and not isinstance(circuit, TableCircuit)):
        raise ValueError("batched counterexamples require a public truth table")
    rows = patterns(circuit.width, initial)
    first = counterexample(circuit, {})
    if first is None:
        return {"status": "equivalent", "patch": {}, "rounds": 0, "rows": 0}
    if first not in rows:
        rows.append(first)
    with Solver(name=engine) as solver:
        master = Master(circuit, solver)
        for row in rows:
            master.add_row(row)
        locks = [] if scope is None else [v for i, v in enumerate(master.lock) if i not in scope]
        rounds = 0
        while True:
            rounds += 1
            event = {"round": rounds, "rows": len(rows)}
            emit(dict(event, phase="master"))
            start = perf_counter()
            sat = solver.solve(assumptions=locks)
            event.update(sat_seconds=perf_counter() - start, conflicts=solver.accum_stats()["conflicts"])
            emit(dict(event, phase="miter" if sat else "guard_replay"))
            if not sat:
                core = set(solver.get_core() or ())
                raw_size = len(core)
                shrink_calls = 0
                shrink_start = perf_counter()
                if minimize_guard:
                    for v in sorted(core):
                        if v not in core:
                            continue
                        shrink_calls += 1
                        if not solver.solve(assumptions=sorted(core - {v})):
                            core = set(solver.get_core() or ())
                shrink_s = perf_counter() - shrink_start
                guard = [i for i, v in enumerate(master.lock) if v in core]
                if not replay_guard(circuit, guard, rows):
                    raise AssertionError("Z3 rejected the CaDiCaL assumption core")
                return {"status": "infeasible", "guard": guard, "raw_core_size": raw_size,
                        "shrink_calls": shrink_calls, "shrink_seconds": shrink_s, "certificate_rows": rows,
                        "rounds": rounds, "rows": len(rows)}
            patch = master.candidate()
            if scope is not None and not set(patch) <= scope:
                raise AssertionError("master violated scope")
            if batch:
                new_rows = violating_rows(circuit, patch, batch, rounds)
                if new_rows:
                    if not set(new_rows).isdisjoint(rows):
                        raise AssertionError("master patch failed an encoded row")
                    for row in new_rows:
                        master.add_row(row)
                    rows.extend(new_rows)
                    continue
            cx = counterexample(circuit, patch)
            if cx is None:
                return {"status": "equivalent", "patch": patch, "rounds": rounds, "rows": len(rows)}
            if cx in rows:
                raise AssertionError("master patch failed a row already in the master")
            rows.append(cx)
            master.add_row(cx)
