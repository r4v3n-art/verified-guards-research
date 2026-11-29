"""Find a set of locked gates sufficient to force a wrong bit on one public row."""
from time import perf_counter

from circuit import OPS
from table_circuit import simulate_table


def failing_indices(c):
    wrong = simulate_table(c.width, c.gates, c.output, {}) ^ int(c.spec_hex, 16)
    while wrong:
        bit = wrong & -wrong
        yield bit.bit_length() - 1
        wrong ^= bit


def decode_row(c, idx):
    mask = (1 << c.width) - 1
    return tuple((idx >> (k * c.width)) & mask for k in range(3))


def trace_mask(c, scope, idx):
    values = [False, True] + [bool(idx >> i & 1) for i in range(3 * c.width)]
    # 0 means input fixed by the row; None means this trace supplies no proof.
    proofs = [0] * len(values)
    for i, (op, l, r) in enumerate(c.gates):
        x, y = values[l], values[r]
        value = OPS[op](x, y)
        values.append(value)
        left, right = proofs[l], proofs[r]
        cert = None
        if i not in scope:
            controlling = (op == "and" and not value) or (op == "or" and value)
            if controlling:
                choices = [p for v, p in ((x, left), (y, right)) if v == value and p is not None]
                if choices:
                    cert = min(choices, key=int.bit_count)
            elif left is not None and right is not None:
                cert = left | right
        proofs.append(None if cert is None else cert | (1 << i))
    return proofs[c.output]


def witness(c, scope):
    best = None
    for idx in failing_indices(c):
        proof = trace_mask(c, scope, idx)
        if proof is not None and (best is None or proof.bit_count() < best[0].bit_count()):
            best = (proof, idx)
    if best is None:
        return None
    bits, idx = best
    return [i for i in range(len(c.gates)) if bits >> i & 1], decode_row(c, idx)


def trace_core(c, trace, row):
    from pysat.solvers import Solver
    from repair import Master

    with Solver(name="cadical195") as solver:
        master = Master(c, solver)
        master.add_row(row)
        if solver.solve(assumptions=[master.lock[i] for i in trace]):
            raise AssertionError("one-row justification did not force a contradiction")
        core = set(solver.get_core() or ())
        guard = [i for i in trace if master.lock[i] in core]
    return guard


def justify_scope(c, scope):
    from verify import replay_guard
    start = perf_counter()
    found = witness(c, scope)
    if found is None:
        return {"status": "no_witness", "elapsed_s": perf_counter() - start}
    trace, row = found
    guard = trace_core(c, trace, row)
    if not scope.isdisjoint(guard) or not replay_guard(c, guard, [row]):
        raise AssertionError("one-row guard failed independent replay")
    return dict(status="infeasible", guard=guard, certificate_rows=[row], trace_size=len(trace),
                elapsed_s=perf_counter() - start)
