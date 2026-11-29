"""Regression checks of circuit semantics, patch scope, and soundness of learned guards."""
from dataclasses import replace
from itertools import combinations, product

from circuit import Circuit, OPS, generate
from justification import justify_scope
from repair import repair
from table_circuit import TableCircuit, generate_table, simulate_table, violating_rows
from verify import counterexample, replay_guard


def assignments(c):
    return product(range(1 << c.width), repeat=3)


def valid(c, patch):
    return all(c.expected(row) == c.evaluate(row, patch) for row in assignments(c))


def check_fixture(c, witness):
    assert valid(c, witness)
    assert counterexample(c, witness) is None
    cx = counterexample(c, {})
    assert (cx is None) == valid(c, {})
    if cx is not None:
        assert c.expected(cx) != c.evaluate(cx, {})


def check_scopes():
    # (a xor b) < c on single-bit words. The final faulty OR must become AND.
    c = Circuit(1, 1, (("xor", 2, 3), ("xor", 5, 1), ("or", 6, 4)), 7)
    feasible = []
    for i in range(3):
        for op in OPS:
            if valid(c, {i: op}):
                feasible.append({i})
    assert feasible == [{2}]
    count = 0
    for k in range(4):
        for scope in map(set, combinations(range(3), k)):
            result = repair(c, scope=scope, initial=0)
            possible = any(p <= scope for p in feasible)
            assert (result["status"] == "equivalent") == possible
            if possible:
                assert set(result["patch"]) <= scope and valid(c, result["patch"])
            else:
                guard = set(result["guard"])
                rows = result["certificate_rows"]
                assert guard.isdisjoint(scope) and all(guard & p for p in feasible)
                assert replay_guard(c, guard, rows)
                assert not replay_guard(c, [], rows)  # corrupted certificate
                count += 1
    global_unsat = repair(replace(c, budget=0), initial=8)
    assert global_unsat["status"] == "infeasible" and global_unsat["guard"] == []
    # Two equivalent one-edit repairs, depending on which duplicate AND is edited.
    t = TableCircuit(1, 1, (("and", 2, 3), ("and", 2, 3), ("or", 5, 6)), 7, "ee")
    for scope in ({0}, {1}):
        r = repair(t, scope=scope, initial=0)
        assert r["status"] == "equivalent" and set(r["patch"]) == scope
    return count


def exhaust_scopes():
    c, _ = generate_table(1, 2, 37, 1)
    sites = range(len(c.gates))
    solutions = []
    for k in range(c.budget + 1):
        for loc in combinations(sites, k):
            alternatives = [[op for op in OPS if op != c.gates[i][0]] for i in loc]
            for values in product(*alternatives):
                patch = dict(zip(loc, values))
                assert bool(violating_rows(c, patch, 8, 1)) != valid(c, patch)
                if valid(c, patch):
                    solutions.append(set(patch))
    assert solutions and set() not in solutions
    guards = 0
    single_row = 0
    for k in range(len(sites) + 1):
        for loc in combinations(sites, k):
            scope = set(loc)
            short = justify_scope(c, scope)
            if short["status"] == "infeasible":
                single_row += 1
                assert scope.isdisjoint(short["guard"])
                assert all(p.intersection(short["guard"]) for p in solutions)
            r = repair(c, scope, initial=0, batch=4)
            possible = any(p <= scope for p in solutions)
            assert (r["status"] == "equivalent") == possible
            if possible:
                assert valid(c, r["patch"]) and set(r["patch"]) <= scope
            else:
                guards += 1
                assert scope.isdisjoint(r["guard"])
                assert all(p.intersection(r["guard"]) for p in solutions)
    assert 0 < single_row <= guards
    return len(solutions), guards


def check_joint_rows():
    from multirow import joint_core
    # Editing the first gate can correct either row alone. Editing the second
    # gate to XOR fixes both, as well as every other row of the zero table.
    c = TableCircuit(1, 1, (("or", 2, 3), ("or", 5, 5)), 6, "0")
    for idx in (2, 3):
        assert joint_core(c, {0}, [idx])["status"] == "sample_feasible"
    certificate = joint_core(c, {0}, [2, 3])
    assert certificate["status"] == "infeasible" and certificate["guard"] == [1]
    assert len(certificate["certificate_rows"]) == 2
    assert joint_core(c, {0, 1}, [2, 3])["status"] == "sample_feasible"


if __name__ == "__main__":
    check_joint_rows()
    for seed in (7, 13, 37):
        for width in (1, 2, 3):
            check_fixture(*generate(width, 2, seed))
            c, witness = generate_table(width, 2, seed, 3)
            check_fixture(c, witness)
            assert simulate_table(c.width, c.gates, c.output, witness) == int(c.spec_hex, 16)
    c, witness = generate_table(2, 2, 37, 3)
    minimal = repair(c, set(), minimize_guard=True)
    assert minimal["status"] == "infeasible" and set(minimal["guard"]) & set(witness)
    rows = minimal["certificate_rows"]
    assert all(not replay_guard(c, set(minimal["guard"]) - {g}, rows) for g in minimal["guard"])
    try:
        replay_guard(c, minimal["guard"], [(0, 0, 1 << c.width)])
    except ValueError:
        pass
    else:
        raise AssertionError("certificate checker accepted an out-of-domain input")
    n = check_scopes()
    print(f"18 exhaustive fixture/miter cross-checks, all 8 scopes, {n} core replays and corruptions, global UNSAT and both alternative patches passed")
    solutions, guards = exhaust_scopes()
    print(f"Enumerated all patches up to budget 2 and all 32 scopes on a mixed-gate fixture: {solutions} feasible edit sets, {guards} independently replayed scope failures")
