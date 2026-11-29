"""Run the frozen row-budget comparison, or replay and summarize its saved evidence."""
import argparse
from dataclasses import asdict
import json
from math import comb
from pathlib import Path
from statistics import median
import subprocess
import sys
from time import perf_counter

from table_circuit import TableCircuit, generate_table

HERE = Path(__file__).resolve().parent
SCOPE = {0, 12, 24, 36, 48, 60}
ARMS = [("all", None)] + [(method, k) for k in (1, 8, 16) for method in ("trace", "joint")]


def original():
    return [json.loads(line) for line in (HERE / "one-row-guards.jsonl").read_text().splitlines()]


def worker():
    from justification import justify_scope
    from multirow import sampled_guard
    job = json.load(sys.stdin)
    c = TableCircuit(**job["circuit"])
    scope = set(job["scope"])
    method = job["method"]
    if method == "all":
        result = justify_scope(c, scope)
        result["extractor_elapsed_s"] = result.pop("elapsed_s")
    else:
        result = sampled_guard(c, scope, method, job["k"])
    print(json.dumps(result))


def run(out, arms):
    with out.open("x", buffering=1) as f:
        for prior in original():
            seed = prior["seed"]
            c, _ = generate_table(4, 6, seed, 5)
            assert c.digest() == prior["digest"] and SCOPE == set(prior["scope"])
            for method, k in arms:
                job = dict(circuit=asdict(c), scope=sorted(SCOPE), method=method, k=k)
                payload = json.dumps(job)
                start = perf_counter()
                proc = subprocess.Popen([sys.executable, __file__, "--worker"], stdin=subprocess.PIPE,
                                        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                try:
                    stdout, stderr = proc.communicate(payload, timeout=max(0, 1 - (perf_counter() - start)))
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.communicate()
                    result = {"status": "timeout"}
                else:
                    if proc.returncode:
                        raise RuntimeError(stderr)
                    result = json.loads(stdout)
                elapsed = perf_counter() - start
                record = dict(seed=seed, digest=c.digest(), scope=sorted(SCOPE), method=method, k=k,
                              elapsed_s=elapsed, **result)
                f.write(json.dumps(record) + "\n")
            print(f"Finished development seed {seed}", flush=True)


def audit(path, arms):
    from instance import check
    from justification import failing_indices, trace_mask
    from multirow import row_order
    from verify import replay_guard
    data = [json.loads(line) for line in path.read_text().splitlines()]
    rows = {(x["seed"], x["method"], x["k"]): x for x in data}
    if len(rows) != len(data) or len(rows) != len(original()) * len(arms):
        raise AssertionError("missing or duplicate trials")
    for prior in original():
        seed = prior["seed"]
        c, _ = generate_table(4, 6, seed, 5)
        order = row_order(c)
        fails = list(failing_indices(c))
        supported = sum(trace_mask(c, SCOPE, idx) is not None for idx in fails)
        print(f"seed {seed}: {supported}/{len(fails)} wrong rows have a trace")
        if ("all", None) in arms:
            baseline = rows[seed, "all", None]
            assert baseline["status"] == prior["status"] and baseline.get("guard") == prior.get("guard")
        for method, k in arms:
            r = rows[seed, method, k]
            assert r["digest"] == c.digest() and set(r["scope"]) == SCOPE
            if r["status"] == "timeout":
                continue
            if k:
                assert r["indices"] == order[:k] and r["failing_rows"] == len(fails)
            if r["status"] == "infeasible":
                assert check(c, r)
                if method in ("joint", "combined"):
                    r["genuinely_joint"] = not any(replay_guard(c, r["guard"], [row]) for row in r["certificate_rows"])
            elif r["status"] == "sample_feasible":
                from justification import decode_row
                patch = {int(i): op for i, op in r["patch"].items()}
                assert len(patch) <= c.budget and set(patch) <= SCOPE
                assert all(c.evaluate(decode_row(c, idx), patch) == c.expected(decode_row(c, idx)) for idx in order[:k])
            else:
                assert r["status"] == "no_witness"
    for method, k in arms:
        arm = [r for r in data if (r["method"], r["k"]) == (method, k)]
        hits = [r for r in arm if r["status"] == "infeasible"]
        sizes = [len(r["guard"]) for r in hits]
        fractions = [comb(71 - n, 6) / comb(71, 6) for n in sizes]
        print(method, k, "hits", len(hits), "timeouts", sum(r["status"] == "timeout" for r in arm),
              "joint-only", sum(r.get("genuinely_joint", False) for r in hits), "sizes", sizes,
              "mean prune (all, hits)", sum(fractions)/len(arm), sum(fractions)/len(hits) if hits else None,
              "median seconds", median(r["elapsed_s"] for r in arm))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    group.add_argument("--out", type=Path)
    group.add_argument("--audit", type=Path)
    p.add_argument("--combined", action="store_true", help="use the follow-up combined extractor")
    args = p.parse_args()
    arms = [("combined", 16)] if args.combined else ARMS
    if args.worker:
        worker()
    elif args.out:
        run(args.out, arms)
    else:
        audit(args.audit, arms)
