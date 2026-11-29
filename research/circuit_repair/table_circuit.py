"""Mixed-gate logic with a complete public truth table and a fixed faulty wiring graph."""
from dataclasses import dataclass
from functools import lru_cache
import hashlib
import random

from circuit import Circuit, OPS


@lru_cache(maxsize=8)
def columns(width):
    bits = 3 * width
    count = 1 << bits
    mask = (1 << count) - 1
    # Integer bit j stores the value on external assignment j.
    inputs = []
    for i in range(bits):
        run = 1 << i
        inputs.append((mask // ((1 << (run * 2)) - 1)) * (((1 << run) - 1) << run))
    return (0, mask, *inputs)


def simulate_table(width, gates, output, patch):
    wires = list(columns(width))
    for i, (op, l, r) in enumerate(gates):
        wires.append(OPS[patch.get(i, op)](wires[l], wires[r]))
    return wires[output]


@dataclass(frozen=True)
class TableCircuit(Circuit):
    spec_hex: str

    def expected(self, words):
        a, b, c = words
        idx = a | (b << self.width) | (c << (2 * self.width))
        return (int(self.spec_hex, 16) >> idx) & 1


def generate_table(width, budget, seed, depth):
    if not 1 <= width <= 4 or depth < 1 or budget < 0:
        raise ValueError("table family supports 3 to 12 inputs, positive depth and nonnegative budget")

    def stream(name):
        return random.Random(hashlib.sha256(f"{name}/{seed}".encode()).digest())

    layout, functions, faults = [stream(name) for name in ("layout", "functions", "faults")]
    first = 3 * width + 2
    gates = []

    def gate(left, right):
        gates.append((functions.choice(("xor", "xor", "and", "or")), left, right))
        return first + len(gates) - 1

    lanes = list(range(2, first))
    for _ in range(depth):
        layout.shuffle(lanes)
        shift = layout.randrange(1, len(lanes))
        lanes = [gate(lane, lanes[(i + shift) % len(lanes)]) for i, lane in enumerate(lanes)]
    while len(lanes) > 1:
        layout.shuffle(lanes)
        lanes = [gate(l, r) for l, r in zip(lanes[::2], lanes[1::2])] + (lanes[-1:] if len(lanes) % 2 else [])
    output = lanes[0]
    table = simulate_table(width, gates, output, {})
    patch = {}
    for i in faults.sample(range(len(gates)), budget):
        op, l, r = gates[i]
        patch[i] = op
        gates[i] = (faults.choice([k for k in OPS if k != op]), l, r)
    return TableCircuit(width, budget, tuple(gates), output, format(table, "x")), patch


def greedy(c):
    """Best single-site improvement in whole-table Hamming error, from the faulty netlist."""
    target = int(c.spec_hex, 16)
    patch = {}
    def loss(p):
        return (simulate_table(c.width, c.gates, c.output, p) ^ target).bit_count()
    score = loss(patch)
    evaluations = 1
    while score:
        best, best_score = None, score
        for i, (orig, _, _) in enumerate(c.gates):
            if i not in patch and len(patch) >= c.budget:
                continue
            for op in OPS:
                if op == patch.get(i, orig):
                    continue
                candidate = dict(patch)
                if op != orig:
                    candidate[i] = op
                else:
                    del candidate[i]
                value = loss(candidate)
                evaluations += 1
                if value < best_score:
                    best, best_score = candidate, value
        if best is None:
            break
        patch, score = best, best_score
    return {"patch": patch, "wrong_rows": score, "evaluations": evaluations}


def violating_rows(c, patch, limit, round_number):
    """Select a deterministic batch from the exact public disagreement set."""
    delta = simulate_table(c.width, c.gates, c.output, patch) ^ int(c.spec_hex, 16)
    bad = []
    while delta:
        bit = delta & -delta
        bad.append(bit.bit_length() - 1)
        delta ^= bit
    if len(bad) > limit:
        bad = random.Random(120011 + round_number).sample(bad, limit)
    mask = (1 << c.width) - 1
    return [tuple((idx >> (j * c.width)) & mask for j in range(3)) for idx in bad]


def beam(c, width=16):
    """Keep the lowest whole-table Hamming losses among distinct k-edit patches."""
    from heapq import nsmallest
    target = int(c.spec_hex, 16)
    base_error = (simulate_table(c.width, c.gates, c.output, {}) ^ target).bit_count()
    frontier, best, evaluations = [()], (base_error, ()), 1
    for _ in range(c.budget):
        if best[0] == 0:
            break
        candidates = {}
        for edits in frontier:
            used = dict(edits)
            for i, (base, _, _) in enumerate(c.gates):
                if i in used:
                    continue
                for op in OPS:
                    if op == base:
                        continue
                    candidate = tuple(sorted((*edits, (i, op))))
                    if candidate in candidates:
                        continue
                    loss = (simulate_table(c.width, c.gates, c.output, dict(candidate)) ^ target).bit_count()
                    evaluations += 1
                    if loss == 0:
                        return {"patch": dict(candidate), "wrong_rows": 0, "evaluations": evaluations}
                    candidates[candidate] = loss
        if not candidates:
            break
        frontier = nsmallest(width, candidates, key=lambda p: (candidates[p], p))
        best = min(best, (candidates[frontier[0]], frontier[0]))
    return {"patch": dict(best[1]), "wrong_rows": best[0], "evaluations": evaluations}
