"""Render Markdown from structured statistics (not raw completions)."""
import argparse
import json
from pathlib import Path

def fmt(x,fmt=".3f"):
    return "n/a" if x is None else format(x,fmt)

def table(head,rows):
    return "\n".join("| "+" | ".join(map(str,row))+" |" for row in [head,["---"]*len(head),*rows])

def render(d):
    parts=["# Paper 2 v2 summary",
           "Scripted plumbing check only. No model performance was measured." if d["dry_run"]
           else "Each Wilson interval and exact paired test is computed within one seed. Seeds are not independent replications of task selection."]
    arms=[]
    for a in d["arms"]:
        arms.append([a["suite"],a["seed"],a["arm"],f'{a["solves"]}/{a["n"]}',
                     "–".join(fmt(x,".1%") for x in a["wilson95"]),
                     fmt(a["repeat_rate"],".1%"),fmt(a["guard_interception_rate"],".1%"),
                     a["model_calls"],a["verifier_calls"],a["verifier_calls_saved"],
                     fmt(a["total_tokens"],"d"),fmt(a["wall_ms"]/1000,".2f")])
    parts.append(table(["Suite","Seed","Arm","Solved","Wilson 95%","Repeats / valid","Blocked / repeats",
                       "Model calls","Verifier calls","Calls avoided","Tokens","Total seconds"],arms))
    parts.append("Calls avoided count pre-execution blocks, not net verifier calls relative to another arm.")
    if d["comparisons"]:
        parts.extend(["## Paired comparisons",
                      table(["Suite","Seed","A → B","Pairs","Both","A only","B only","Neither","Unmatched A/B","Δ B–A","Exact p"],
                           [[r["suite"],r["seed"],r["a"]+" → "+r["b"],r["n"],r["both"],r["a_only"],r["b_only"],
                             r["neither"],f'{r["only_in_a"]}/{r["only_in_b"]}',fmt(r["delta_b_minus_a"],"+.1%"),fmt(r["mcnemar_exact"],".6g")]
                            for r in d["comparisons"]])])
    if d["seed_discordance"]:
        parts.extend(["## Same-arm seed discordance",
                      table(["Suite","Arm","Seeds","Different solves / paired","Discordance"],
                            [[r["suite"],r["arm"],f'{r["seed_a"]}/{r["seed_b"]}',f'{r["discordant"]}/{r["n"]}',fmt(r["rate"],".1%")]
                             for r in d["seed_discordance"]])])
    if d["cross_collision"]:
        parts.extend(["## Empirical cross-collision",
                      "Mean of Σ p(x)q(x) over matched tasks with observed valid proposals on both sides. Includes blocked proposals, never pools unrelated task signatures. Descriptive plug-in estimate.",
                      table(["Suite","A → B","Seeds","Matched tasks","G"],
                            [[r["suite"],r["a"]+" → "+r["b"],f'{r["seed_a"]}/{r["seed_b"]}',r["matched_tasks"],fmt(r["g"])]
                             for r in d["cross_collision"]])])
    if d["unscored"]:
        parts.append(f'{len(d["unscored"])} incomplete trial(s) excluded; identifiers in JSON.')
    return "\n\n".join(parts)+"\n"

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("stats",type=Path)
    p.add_argument("--output",type=Path)
    a=p.parse_args()
    result=render(json.loads(a.stats.read_text()))
    if a.output:
        a.output.write_text(result)
    else:
        print(result,end="")
