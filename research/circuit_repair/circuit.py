"""Public fixed-wiring benchmark and a private construction witness for fixture audits."""
from dataclasses import asdict, dataclass
import hashlib
import json
import operator
import random

OPS = {"and": operator.and_, "or": operator.or_, "xor": operator.xor}


@dataclass(frozen=True)
class Circuit:
    width: int
    budget: int
    gates: tuple  # (operation, first wire, second wire), in topological order
    output: int

    @property
    def first_gate(self):
        return 3 * self.width + 2  # constants 0, 1, then the three LSB-first words

    def digest(self):
        return hashlib.sha256(json.dumps(asdict(self), sort_keys=True).encode()).hexdigest()

    def expected(self, words):
        a, b, c = words
        return int(((a + b) % (1 << self.width)) < c)

    def evaluate(self, words, patch):
        wires = [0, 1] + [(x >> i) & 1 for x in words for i in range(self.width)]
        for i, (op, left, right) in enumerate(self.gates):
            wires.append(OPS[patch.get(i, op)](wires[left], wires[right]))
        return wires[self.output]


def generate(width, budget, seed):
    """Randomize carry and compare implementations, then mutate distinct live gates."""
    if width < 1 or budget < 0:
        raise ValueError("expected a positive width and a nonnegative edit budget")
    rng = random.Random(seed)
    first = 3 * width + 2
    gates = []

    def gate(op, left, right):
        if rng.getrandbits(1):
            left, right = right, left
        gates.append((op, left, right))
        return first + len(gates) - 1

    carry, less = 0, 0
    for i in range(width):
        a, b, c = [2 + word * width + i for word in range(3)]
        parity = gate("xor", a, b)
        value = gate("xor", parity, carry) if i else parity
        if i + 1 < width:
            gen = gate("and", a, b)
            if i:
                prop = parity if rng.getrandbits(1) else gate("or", a, b)
                carry = gate("or", gen, gate("and", prop, carry))
            else:
                carry = gen
        lt = gate("and", gate("xor", value, 1), c)
        if i:
            # If the high bits match, propagate the lower-bit decision. Equivalently,
            # retain it whenever the high bits are not greater.
            if rng.getrandbits(1):
                keep = gate("xor", gate("xor", value, c), 1)
            else:
                keep = gate("or", gate("xor", value, 1), c)
            less = gate("or", lt, gate("and", keep, less))
        else:
            less = lt

    patch = {}
    for i in rng.sample(range(len(gates)), budget):
        op, left, right = gates[i]
        patch[i] = op
        gates[i] = (rng.choice([k for k in OPS if k != op]), left, right)
    return Circuit(width, budget, tuple(gates), less), patch


def patterns(width, count):
    """Public starting rows exercise the comparison boundary as well as random inputs."""
    rng = random.Random(47119)
    limit = 1 << width
    rows = set()
    target = min(count, limit**3)
    turns = 0
    while len(rows) < target:
        a, b, c = [rng.randrange(limit) for _ in range(3)]
        if turns % 4 != 3:
            c = (a + b + (0, 1, -1)[turns % 4]) % limit
        rows.add((a, b, c))
        turns += 1
    return sorted(rows)
