"""Deterministic planted Boolean graph repair, with an exhaustive reference oracle."""
import itertools
import random
from dataclasses import dataclass
from harness.guards import digest, discrete_signature, stable_json

@dataclass
class Task:
    task_id: str
    baseline: tuple
    needs: tuple
    forbidden: tuple
    budget: int

    @property
    def suite(self):
        return "discrete_repair"

    @property
    def fingerprint(self):
        return digest(vars(self))

    def prompt(self):
        return (
            "Repair a binary vertex assignment. Each required edge [a,b] must have "
            "at least one endpoint set to 1; each forbidden pair must not have both endpoints set to 1. "
            "Use no more edits than the budget. Omitted vertices keep their initial value. "
            "Return {\"edits\":{\"vertex\":1,...}} with changed vertices only.\n"
            + stable_json({"initial": self.baseline, "required_edges":self.needs,
                           "forbidden_pairs":self.forbidden, "budget":self.budget})
        )

    def parse(self, obj):
        if not isinstance(obj, dict) or set(obj) != {"edits"} or not isinstance(obj["edits"], dict):
            raise ValueError("expected edits object")
        out = {}
        for k, v in obj["edits"].items():
            if k not in {str(i) for i in range(len(self.baseline))} or type(v) is not int or v not in (0,1):
                raise ValueError("invalid vertex or bit")
            i = int(k)
            if v != self.baseline[i]:
                out[i] = v
        return out

    def signature(self, edits):
        return discrete_signature(edits)

    def verify(self, edits):
        bits = list(self.baseline)
        for index, bit in edits.items():
            bits[index] = bit
        missing = [(a,b) for a,b in self.needs if not (bits[a] or bits[b])]
        clashing = [(a,b) for a,b in self.forbidden if bits[a] and bits[b]]
        passed = len(edits) <= self.budget and not missing and not clashing
        return passed, stable_json({"uncovered":missing, "conflicts":clashing,
                                   "edits":len(edits), "budget":self.budget})

    def reference(self):
        for n in range(self.budget + 1):
            for flips in itertools.combinations(range(len(self.baseline)), n):
                edits = {i:1-self.baseline[i] for i in flips}
                if self.verify(edits)[0]:
                    return edits
        raise AssertionError("invalid planted fixture")

def fixtures():
    tasks = []
    for i in range(60):
        rng = random.Random(16021+i)
        n = 8 + i % 5
        b = 2 + i % 3
        while True:
            target = tuple(rng.randrange(2) for _ in range(n))
            baseline = list(target)
            for j in rng.sample(range(n),b):
                baseline[j] ^= 1
            pairs = list(itertools.combinations(range(n),2))
            req = rng.sample([p for p in pairs if target[p[0]] or target[p[1]]], n)
            forbidden = rng.sample([p for p in pairs if not (target[p[0]] and target[p[1]])], min(n//2, sum(not(target[a] and target[b]) for a,b in pairs)))
            task = Task(f"discrete-{i:02}", tuple(baseline), tuple(sorted(req)), tuple(sorted(forbidden)), b)
            if not task.verify({})[0]:
                tasks.append(task)
                break
    return tasks
