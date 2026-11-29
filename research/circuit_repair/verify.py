"""Independent Z3 checks against word arithmetic and a finite-row guard replay."""
from functools import lru_cache

import z3

from table_circuit import TableCircuit


def logic(op, x, y):
    return {"and": z3.And, "or": z3.Or, "xor": z3.Xor}[op](x, y)


def decide(solver):
    status = solver.check()
    if status == z3.unknown:
        raise RuntimeError("Z3 could not decide: " + solver.reason_unknown())
    return status


def counterexample(circuit, patch):
    """Return a concrete distinguishing input, or None after an UNSAT miter."""
    w = circuit.width
    if len(patch) > circuit.budget or any(
        not 0 <= i < len(circuit.gates) or op not in ("and", "or", "xor")
        for i, op in patch.items()
    ):
        raise ValueError("patch outside the repair grammar")
    a, b, c = words = z3.BitVecs("a b c", w)
    wires = [z3.BoolVal(False), z3.BoolVal(True)]
    wires.extend(z3.Extract(i, i, word) == 1 for word in words for i in range(w))
    for i, (op, l, r) in enumerate(circuit.gates):
        wires.append(logic(patch.get(i, op), wires[l], wires[r]))
    solver = z3.SolverFor("QF_BV")
    if isinstance(circuit, TableCircuit):
        inputs = wires[2:circuit.first_gate]
        @lru_cache(maxsize=None)
        def tree(n, table):
            if table == 0:
                return z3.BoolVal(False)
            mask = (1 << (1 << n)) - 1
            if table == mask:
                return z3.BoolVal(True)
            half = 1 << (n - 1)
            low, high = table & ((1 << half) - 1), table >> half
            if low == high:
                return tree(n - 1, low)
            return z3.If(inputs[n - 1], tree(n - 1, high), tree(n - 1, low))
        specification = tree(len(inputs), int(circuit.spec_hex, 16))
    else:
        specification = z3.ULT(a + b, c)
    solver.add(wires[circuit.output] != specification)
    if decide(solver) == z3.unsat:
        return None
    model = solver.model()
    row = tuple(model.eval(word, model_completion=True).as_long() for word in words)
    if circuit.evaluate(row, patch) == circuit.expected(row):
        raise AssertionError("independent miter returned an invalid counterexample")
    return row


def replay_guard(circuit, guard, rows):
    """Rebuild shared configurations as integers. Lock only the returned core gates."""
    if any(not 0 <= i < len(circuit.gates) for i in guard):
        raise ValueError("unknown gate in guard")
    limit = 1 << circuit.width
    if any(len(row) != 3 or any(type(x) is not int or not 0 <= x < limit for x in row) for row in rows):
        raise ValueError("guard certificate uses a non-domain input")
    ops = ("and", "or", "xor")
    solver = z3.Solver()
    choices = [z3.Int(f"g{i}") for i in range(len(circuit.gates))]
    changed = []
    for i, ((op, _, _), v) in enumerate(zip(circuit.gates, choices)):
        solver.add(v >= 0, v < len(ops))
        changed.append((v != ops.index(op), 1))
        if i in guard:
            solver.add(v == ops.index(op))
    solver.add(z3.PbLe(changed, circuit.budget))
    for row in rows:
        wires = [z3.BoolVal(False), z3.BoolVal(True)]
        wires.extend(z3.BoolVal(bool((x >> i) & 1)) for x in row for i in range(circuit.width))
        for (_, l, r), v in zip(circuit.gates, choices):
            x, y = wires[l], wires[r]
            wires.append(z3.If(v == 0, z3.And(x, y), z3.If(v == 1, z3.Or(x, y), z3.Xor(x, y))))
        solver.add(wires[circuit.output] == bool(circuit.expected(row)))
    return decide(solver) == z3.unsat
