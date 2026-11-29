"""Replay frozen trial results and compute paired summaries, with two extra references."""
import argparse
from collections import Counter, defaultdict, deque
from itertools import combinations, product
import json
from pathlib import Path
from statistics import median
from time import perf_counter

from guide_trial import MAX_ATTEMPTS, SECONDS, SEEDS, check, deletion, make_case


def structural_cover(labels, edges):
    """Apply pendant reduction, then solve any remaining disjoint cycles."""
    adj = {c: set() for c in labels}
    for a, b in edges:
        adj[a].add(b)
        adj[b].add(a)
    leaves = deque(a for a in adj if len(adj[a]) == 1)
    chosen = set()
    while leaves:
        leaf = leaves.popleft()
        if len(adj[leaf]) != 1:
            continue
        neighbor, = adj[leaf]
        chosen.add(neighbor)
        for other in adj[neighbor]:
            adj[other].remove(neighbor)
            if len(adj[other]) == 1:
                leaves.append(other)
        adj[neighbor].clear()
    if any(len(nbrs) not in (0, 2) for nbrs in adj.values()):
        raise ValueError("Unsolved residual outside the cycle rule")
    seen = set()
    for start in adj:
        if start in seen or not adj[start]:
            continue
        cycle = [start]
        prev, at = start, min(adj[start])
        while at != start:
            cycle.append(at)
            nxt, = adj[at] - {prev}
            prev, at = at, nxt
        chosen.update(cycle[::2])
        seen.update(cycle)
    return chosen


def audit(rows):
    expected = set(product(("cycle", "hub"), (3, 4, 5), SEEDS))
    arms = set(product(("greedy","qwen"), ("verdict","explained"))) | {("deletion","reference")}
    seen = set()
    for row in rows:
        key = row["family"], row["k"], row["seed"]
        arm = row["guide"], row["feedback"]
        assert key in expected and arm in arms and (key, arm) not in seen
        seen.add((key, arm))
        case = make_case(*key)
        problem, deps, edges, budget = case
        assert row["budget"] == budget
        if row["guide"] == "deletion":
            fresh = deletion(case)
            for name in ("selected", "calls", "solved", "stop"):
                assert row[name] == fresh[name]
            continue
        calls = 0
        prior = []
        found = False
        attempts = row["attempts"]
        assert 1 <= len(attempts) <= MAX_ATTEMPTS
        for index, record in enumerate(attempts):
            sel = record["selected"]
            if "checked_ok" not in record:
                assert sel is None or row["stop"] == "timeout"
                continue
            assert len(sel) <= budget and len(sel) == len(set(sel))
            ok, proof = check(problem, deps, sel)
            assert ok == all(set(e).intersection(sel) for e in edges)
            assert ok == record["checked_ok"]
            assert len(prior) == record["prior_guards"]
            assert sum(bool(set(sel).intersection(g)) for g in prior) == record["prior_guards_hit"]
            if proof:
                prior.append(proof["guard"])
            if ok:
                assert index == len(attempts)-1
                found = True
            calls += 1
        assert calls == row["calls"]
        assert row["solved"] == (found and row["stop"] == "solved")
        if row["stop"] == "attempt_cap":
            assert len(attempts) == MAX_ATTEMPTS and not found
        if row["stop"] == "timeout":
            assert row["wall_s"] >= SECONDS
    assert seen == set(product(expected, arms))


def summarize(rows):
    groups = defaultdict(list)
    for r in rows:
        groups[r["guide"],r["feedback"]].append(r)
    for arm, group in sorted(groups.items()):
        attempts = [a for r in group for a in r.get("attempts", [])]
        repeated = 0
        for row in group:
            sels = [tuple(a["selected"]) for a in row.get("attempts", []) if a["selected"]]
            repeated += len(sels)-len(set(sels))
        print(arm, dict(solved=sum(r["solved"] for r in group),
              by_family={f:sum(r["solved"] for r in group if r["family"] == f) for f in ("cycle","hub")},
              by_k={k:sum(r["solved"] for r in group if r["k"] == k) for k in (3,4,5)},
              calls=sum(r["calls"] for r in group), attempts=len(attempts),
              elapsed=sum(r["wall_s"] for r in group), median_wall=median(r["wall_s"] for r in group),
              inference=sum(a.get("inference_s", 0) for a in attempts),
              stops=dict(Counter(r["stop"] for r in group)),
              invalid=sum(a["selected"] is None for a in attempts), repeats=repeated,
              guard_hits=sum(a.get("prior_guards_hit",0) for a in attempts),
              guards_offered=sum(a.get("prior_guards",0) for a in attempts),
              first=sum(bool(r.get("attempts") and r["attempts"][0].get("checked_ok")) for r in group)))
    for guide in ("greedy", "qwen"):
        def successes(feedback):
            return {(r["family"],r["k"],r["seed"]) for r in groups[guide, feedback] if r["solved"]}
        passed = successes("verdict")
        explained = successes("explained")
        print(guide, "both", len(passed & explained), "verdict only", sorted(passed-explained),
              "explained only", sorted(explained-passed))


def references():
    wall = []
    uniform_first = uniform_four = 0.0
    for f, k, seed in product(("cycle","hub"), (3,4,5), SEEDS):
        problem, deps, edges, budget = make_case(f, k, seed)
        tic = perf_counter()
        proposal = structural_cover(deps, edges)
        assert check(problem, deps, proposal)[0] and len(proposal) == budget
        wall.append(perf_counter()-tic)
        counts = Counter(all(set(c).intersection(e) for e in edges) for c in combinations(deps, budget))
        p = counts[True]/sum(counts.values())
        assert counts[True] == (1 if f == "hub" else len(deps))
        uniform_first += p
        uniform_four += 1-(1-p)**MAX_ATTEMPTS
    print("Leaf/cycle reference", len(wall), "solved in one call each; seconds total", sum(wall))
    print("Uniform exact expected solves out of 18", uniform_first, "first draw;", uniform_four, "four draws")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace", nargs="?", type=Path,
                        default=Path(__file__).resolve().parents[1] / "evidence/graph-selections.jsonl")
    path = parser.parse_args().trace
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    audit(rows)
    print("Replayed 90 registered graph runs from recorded selections.")
    summarize(rows)
    references()
