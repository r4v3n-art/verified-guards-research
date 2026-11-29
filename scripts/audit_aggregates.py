"""Audit quantitative public projections; no original prompt or code is executed."""
from collections import Counter, defaultdict
from fractions import Fraction
import json
from math import comb
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "evidence"


def load(name):
    return json.loads((EVIDENCE / name).read_text())


def main():
    rows = [json.loads(line) for line in (EVIDENCE / "reanchor-counts.jsonl").read_text().splitlines()]
    assert len(rows) == load("reanchor-count-manifest.json")["verifier_calls"] == 511
    runs = defaultdict(list)
    for r in rows:
        assert 1 <= r["task"] <= 30
        assert r["arm"] in {"IterativePatch", "BestOfN", "ReAnchor"}
        assert 0 <= r["n_failed"] <= 8
        calls = runs[r["task"], r["arm"]]
        assert r["call"] == len(calls) + 1 <= 8 and (not calls or calls[-1]["n_failed"] > 0)
        assert r["prompt_tokens"] >= 0 and r["completion_tokens"] >= 0
        calls.append(r)
    assert len(runs) == 90 and all(len(r) == 8 or r[-1]["n_failed"] == 0 for r in runs.values())
    solves = Counter(arm for (_, arm), r in runs.items() if r[-1]["n_failed"] == 0)
    assert solves == {"IterativePatch": 14, "BestOfN": 14, "ReAnchor": 14}

    py = load("python-pair.json")
    assert py["cohort_size"] == 34
    t = py["tables"]["4"]
    assert t == {"both": 10, "gained": 0, "lost": 0, "neither": 24}
    assert py["usage"]["guard"]["hooks"] == 1 and py["usage"]["control"]["hooks"] == 0

    sat = load("sat-walk-counts.json")
    assert len(sat) == 6 and all(len(v) == 4 for v in sat.values())
    arms = ("continuation_soft", "continuation_guard", "reanchor_soft", "reanchor_guard")
    counts = []
    for arm in arms:
        assert sum(t[arm]["solved"] for t in sat.values()) == 1
        ps = [p for t in sat.values() for p in t[arm]["proposals"]]
        counts.append((len(ps), sum(p["missed"] for p in ps), sum(p["blocked"] for p in ps)))
    assert counts == [(21, 14, 0), (63, 51, 51), (23, 17, 0), (64, 48, 48)]

    trials = load("tb-64k.json")["trials"]
    assert len(trials) == 48 and all(r["depth"] == 64000 and r["scored"] for r in trials)
    assert Counter(r["arm"] for r in trials) == dict.fromkeys(arms, 12)
    assert Counter(r["arm"] for r in trials if r["solved"]) == dict(zip(arms, (2, 2, 2, 1)))
    assert sum(r["blocked_retries"] for r in trials) == 0

    swarm = load("tb-swarm.json")["trials"]
    groups = defaultdict(list)
    for r in swarm:
        groups[r["arm"], r["task"]].append(r)
    assert len(groups) == 12 and all({r["worker"] for r in g} == {0, 1, 2, 3} and len(g) == 4
                                      for g in groups.values())
    assert all(r["scored"] and not r["solved"] for r in swarm)

    advisory = load("tb-advisory.json")["trials"]
    by_arm = defaultdict(dict)
    for r in advisory:
        assert r["scored"] and r["depth"] == 850000 and r["task"] not in by_arm[r["arm"]]
        by_arm[r["arm"]][r["task"]] = r["solved"]
        assert not r["historical_baseline"] or r["arm"] == "continuation_soft"
    assert len(advisory) == 36 and sum(r["historical_baseline"] for r in advisory) == 9
    assert {a: sum(v.values()) for a, v in by_arm.items()} == {
        "continuation_soft": 1, "reanchor_soft": 2, "reanchor_semantic_guard": 3}
    l, r = (by_arm[a] for a in ("continuation_soft", "reanchor_semantic_guard"))
    assert set(l) == set(r) and len(l) == 12
    pairs = Counter((l[k], r[k]) for k in l)
    gained, lost = pairs[False, True], pairs[True, False]
    n = gained + lost
    p = min(Fraction(1), Fraction(2*sum(comb(n,i) for i in range(min(gained,lost)+1)), 2**n))
    assert p == Fraction(1, 2)

    reset = load("polyglot-reset-counts.json")
    assert reset["tables"]["10"] == {"both_solved":3, "control_only":2, "neither":20,
                                    "p":1, "reanchor_only":2}
    assert reset["logical_input_tokens"] == {"continuation":2095943, "reanchor":654767}
    print("Quantitative evidence checked: 511 ReAnchor calls; paired Python, SAT-walk, and Terminal-Bench projections.")


if __name__ == "__main__":
    main()
