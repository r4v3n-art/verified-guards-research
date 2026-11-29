"""Independent trace attempts or a shared-configuration proof across sampled wrong rows."""
import random

from pysat.solvers import Solver

from justification import decode_row, failing_indices, trace_core, trace_mask
from repair import Master
from verify import replay_guard


def row_order(c):
    order = list(failing_indices(c))
    random.Random(f"guard-row-budget/v1/{c.digest()}").shuffle(order)
    return order


def independent_traces(c, scope, indices):
    best = None
    traceable = 0
    for idx in indices:
        mask = trace_mask(c, scope, idx)
        if mask is None:
            continue
        traceable += 1
        trace = [i for i in range(len(c.gates)) if mask >> i & 1]
        row = decode_row(c, idx)
        guard = trace_core(c, trace, row)
        if best is None or len(guard) < len(best["guard"]):
            best = dict(status="infeasible", guard=guard, certificate_rows=[row])
    if best is None:
        return dict(status="no_witness", traceable=0)
    if not scope.isdisjoint(best["guard"]) or not replay_guard(c, best["guard"], best["certificate_rows"]):
        raise AssertionError("independent trace replay failed")
    return dict(best, traceable=traceable)


def joint_core(c, scope, indices):
    rows = [decode_row(c, idx) for idx in indices]
    with Solver(name="cadical195") as sat:
        master = Master(c, sat)
        activations = []
        for row in rows:
            literal = master.pool.id()
            activations.append(literal)
            master.add_row(row, activation=literal)
        locks = [v for i, v in enumerate(master.lock) if i not in scope]
        if sat.solve(assumptions=locks + activations):
            patch = master.candidate()
            if not set(patch) <= scope or any(c.evaluate(row, patch) != c.expected(row) for row in rows):
                raise AssertionError("invalid sample-feasible patch")
            return dict(status="sample_feasible", patch=patch)
        core = set(sat.get_core() or ())
        calls = unknown = 0
        for stride in (8, 1):
            candidates = [lock for lock in locks if lock in core]
            for start in range(0, len(candidates), stride):
                drop = core.intersection(candidates[start:start + stride])
                if not drop:
                    continue
                calls += 1
                sat.conf_budget(100)
                ok = sat.solve_limited(assumptions=sorted(core - drop))
                if ok is False:
                    core = set(sat.get_core() or ())
                elif ok is None:
                    unknown += 1
        guard = [i for i, lock in enumerate(master.lock) if lock in core]
        used = [row for act, row in zip(activations, rows) if act in core]
    if not scope.isdisjoint(guard) or not replay_guard(c, guard, used):
        raise AssertionError("independent joint replay failed")
    return dict(status="infeasible", guard=guard, certificate_rows=used,
                deletion_calls=calls, deletion_inconclusive=unknown)


def combined_guard(c, scope, indices):
    from justification import justify_scope
    candidates = []
    single_hits = 0

    def retain(source, result):
        if result["status"] == "infeasible":
            candidates.append((source, result))

    retain("exhaustive_trace", justify_scope(c, scope))
    for idx in indices:
        certificate = joint_core(c, scope, [idx])
        if certificate["status"] == "infeasible":
            single_hits += 1
        retain(f"single:{idx}", certificate)
    for k in (8, 16):
        certificate = joint_core(c, scope, indices[:k])
        retain(f"joint:{k}", certificate)
    if candidates:
        source, chosen = min(candidates, key=lambda pair: len(pair[1]["guard"]))
        return dict(status="infeasible", guard=chosen["guard"], certificate_rows=chosen["certificate_rows"],
                    source=source, single_hits=single_hits)
    return dict(certificate, single_hits=single_hits)


def sampled_guard(c, scope, method, row_budget):
    if row_budget <= 0:
        raise ValueError("row budget must be positive")
    if method == "combined" and row_budget != 16:
        raise ValueError("the combined method uses the fixed budget of 16 rows")
    order = row_order(c)
    indices = order[:row_budget]
    extractor = {"trace": independent_traces, "joint": joint_core, "combined": combined_guard}[method]
    result = extractor(c, scope, indices)
    return dict(result, indices=indices, failing_rows=len(order))
