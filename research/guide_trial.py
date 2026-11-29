"""Original synthetic graph fixtures and deterministic reference routines."""
from itertools import combinations
import random
from time import perf_counter
from repair_scopes import Conflict, Problem, Tables, Term

SEEDS = (101, 202, 303)
MAX_ATTEMPTS = 4
SECONDS = 45

def make_case(family, k, seed):
    n = 2*k + 1
    labels = list("ABCDEFGHIJK"[:n])
    rng = random.Random(seed)
    rng.shuffle(labels)
    if family == "cycle":
        edges = [(labels[i], labels[(i+1) % n]) for i in range(n)]
        budget = k + 1
    elif family == "hub":
        edges = [(labels[i], other) for i in range(k) for other in (labels[k+i], labels[-1])]
        budget = k
    else:
        raise ValueError(family)
    edges = [tuple(sorted(edge)) for edge in edges]
    rng.shuffle(edges)
    ids = sorted(labels)
    sides = [1 + i % 2 for i in range(n)]
    rng.shuffle(sides)
    deps = {label: (side, i+3) for i, (label, side) in enumerate(zip(ids, sides))}
    pools = {out: sum(1 << (v-1) for o, v in deps.values() if o == out) for out in (1, 2)}
    rows = [(Term(o, 0, False),) for o in pools]
    for edge in edges:
        rows.append(tuple(Term(deps[c][0], 1 << (deps[c][1]-1), True) for c in edge))
    return Problem(rows, pools), deps, edges, budget


def readable_proof(problem, cert, names):
    def literal(index):
        o, ctx = problem.cells[abs(index)]
        letter = names[(o, ctx.bit_length())] if ctx else "0"
        return ("+" if index > 0 else "-") + f"y{o}({letter})"
    def path(steps):
        return [[literal(e.src), literal(e.dst), "".join(sorted(names[d] for d in e.guard))]
                for e in steps]
    return dict(guard="".join(sorted(names[d] for d in cert.labels())),
                outward=path(cert.outward), back=path(cert.back))


def check(problem, deps, selected):
    selected = set(selected)
    selected_deps = {deps[c] for c in selected}
    out = problem.solve(selected_deps)
    if isinstance(out, Conflict):
        assert problem.check_conflict(out) and selected_deps.isdisjoint(out.labels())
        return False, readable_proof(problem, out, {d: c for c, d in deps.items()})
    assert isinstance(out, Tables) and problem.check_tables(out)
    assert out.masks == {o: sum(1 << (v-1) for p, v in selected_deps if p == o)
                         for o in problem.pools}
    return True, None


def deletion(case):
    problem, deps, _, budget = case
    tic = perf_counter()
    current = set(deps)
    ok, _ = check(problem, deps, current)
    assert ok
    calls = 1
    for label in sorted(deps):
        if len(current) <= budget or perf_counter()-tic >= SECONDS:
            break
        trial_set = current - {label}
        ok, _ = check(problem, deps, trial_set)
        calls += 1
        if ok:
            current = trial_set
    elapsed = perf_counter()-tic
    solved = len(current) <= budget and elapsed < SECONDS
    reason = "solved" if solved else ("timeout" if elapsed >= SECONDS else "irreducible")
    return dict(guide="deletion", feedback="reference", solved=solved, stop=reason,
                wall_s=elapsed, calls=calls, selected=sorted(current))


def certify_optima():
    for family in ("cycle", "hub"):
        for k in (3, 4, 5):
            for seed in SEEDS:
                problem, deps, edges, budget = make_case(family, k, seed)
                best, tested = None, 0
                for size in range(len(deps)+1):
                    for candidate in combinations(deps, size):
                        cover = all(not set(candidate).isdisjoint(e) for e in edges)
                        feasible, _ = check(problem, deps, candidate)
                        assert cover == feasible
                        if feasible and best is None:
                            best = size
                        tested += 1
                assert best == budget and tested == 2**len(deps)
