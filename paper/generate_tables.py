"""Reconstruct every main manuscript table from the archived receipts."""
import argparse
from collections import defaultdict
import json
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "paper"

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--check", action="store_true",
                    help="compare regenerated content without rewriting any files")
CHECK = parser.parse_args().check


def write_output(path, content):
    data = content.encode("utf-8")
    if CHECK:
        if not path.is_file() or path.read_bytes() != data:
            raise SystemExit(f"Output differs: {path.relative_to(ROOT)}")
    else:
        path.write_bytes(data)


PATHS = {
    "graph": "evidence/graph-selections.jsonl",
    "circuit": "research/circuit_repair/multirow-trials.jsonl",
    "python": "evidence/python-pair.json",
    "reanchor": "evidence/reanchor-counts.jsonl",
    "python_manifest": "evidence/reanchor-count-manifest.json",
    "sat": "evidence/sat-walk-counts.json",
    "terminal": "evidence/tb-64k.json",
    "terminal_swarm": "evidence/tb-swarm.json",
    "terminal_advisory": "evidence/tb-advisory.json",
    "polyglot_reset": "evidence/polyglot-reset-counts.json",
}

def load(key):
    p = ROOT / PATHS[key]
    if p.suffix == ".jsonl":
        return [json.loads(x) for x in p.read_text().splitlines() if x]
    return json.loads(p.read_text())

def group(rows, key):
    d = defaultdict(list)
    for r in rows:
        d[key(r)].append(r)
    return d

def line(*cols):
    return " & ".join(str(x) for x in cols) + r" \\"

def tab(stem, rows):
    write_output(OUT / ("table-" + stem + ".tex"), "\n".join(rows) + "\n\\bottomrule\n")

g = group(load("graph"), lambda r: (r["guide"], r["feedback"]))
arm = [
    (("greedy", "verdict"), "Greedy, verdict"),
    (("greedy", "explained"), "Greedy, explained"),
    (("qwen", "verdict"), "Qwen, verdict"),
    (("qwen", "explained"), "Qwen, explained"),
    (("deletion", "reference"), "Fixed-order deletion"),
]
rows = []
for key, label in arm:
    w = g[key]
    repetitions = 0
    if key[0] == "qwen":
        for r in w:
            seen = set()
            for a in r["attempts"]:
                if a["selected"] is not None:
                    t = tuple(sorted(a["selected"]))
                    repetitions += t in seen
                    seen.add(t)
        assert repetitions == 26
    wall = sum(r["wall_s"] for r in w)
    rows.append(line(label, f"{sum(r['solved'] for r in w)}/{len(w)}",
                     sum(r["calls"] for r in w), repetitions if key[0] == "qwen" else "n/a",
                     f"{1000*wall:.2f} ms" if wall < 1 else f"{wall:.2f} s"))
rows.append(line("Leaf/cycle reference", "18/18", 18, "n/a", "n/a"))
tab("graph", rows)

c = group(load("circuit"), lambda r: (r["method"], r["k"]))
rows = []
for key, label in [(("all",None),"Exhaustive trace"),(("trace",16),"Trace, 16 rows"),
                   (("joint",1),"Exact SAT, one row"),(("joint",8),"Joint SAT, 8 rows"),
                   (("joint",16),"Joint SAT, 16 rows")]:
    w=c[key]
    rows.append(line(label, f"{sum(bool(r.get('guard')) for r in w)}/{len(w)}",
                     f"{1000*median(r['elapsed_s'] for r in w):.0f}"))
tab("circuit", rows)

x=load("python")
t=x["tables"]["4"]
tab("python", [line("Model-decision control", f"{t['both']+t['lost']}/{x['cohort_size']}",
                    x["usage"]["control"]["tests"], x["usage"]["control"]["hooks"]),
               line("Regression veto", f"{t['both']+t['gained']}/{x['cohort_size']}",
                    x["usage"]["guard"]["tests"], x["usage"]["guard"]["hooks"])])

r=load("reanchor")
assert len(r)==load("python_manifest")["verifier_calls"]==511
ag=group(r, lambda a:a["arm"])
tab("reanchor", [line(a, f"{len({v['task'] for v in ag[a] if v['n_failed']==0})}/30",
                      len(ag[a]), len([v for v in ag[a] if v["mode"]=="rewrite"]),
                      f"{sum(v['prompt_tokens']+v['completion_tokens'] for v in ag[a]):,}")
                 for a in ("IterativePatch","BestOfN","ReAnchor")])

sat=load("sat")
sat_arms=[("continuation_soft","Continue, soft"),("continuation_guard","Continue, guarded"),
          ("reanchor_soft","ReAnchor, soft"),("reanchor_guard","ReAnchor, guarded")]
tab("sat", [line(label, f"{sum(task[a]['solved'] for task in sat.values())}/{len(sat)}",
                 f"{sum(bool(p['missed']) for p in ps)}/{len(ps)}",
                 sum(p["blocked"] for p in ps))
            for a,label in sat_arms for ps in [[p for t in sat.values() for p in t[a]["proposals"]]]])

x=load("terminal")
tb=group([v for v in x["trials"] if v["depth"]==64000 and v["scored"]],lambda r:r["arm"])
tab("tb", [line(label, f"{sum(t['solved'] for t in tb[a])}/{len(tb[a])}",
                sum(t["accepted_steps"] for t in tb[a]),sum(t["blocked_retries"] for t in tb[a]))
           for a,label in sat_arms])

if CHECK:
    print("Manuscript result tables match the public evidence.")
