"""Summarize complete paired trials. No assumptions of independence across seeds."""
import argparse
from collections import Counter, defaultdict
from itertools import combinations
import json
import math
from pathlib import Path

from harness.runner import ARMS

CONTRASTS=(
    ("soft_continue","guarded_continue"),("soft_reanchor","guarded_reanchor"),
    ("soft_continue","soft_reanchor"),("guarded_continue","guarded_reanchor"),
)

def ratio(a,b):
    return a/b if b else None

def wilson(x,n,z=1.959963984540054):
    if not n:
        return None
    if not 0<=x<=n:
        raise ValueError("invalid binomial count")
    p=x/n
    center=(p+z*z/(2*n))/(1+z*z/n)
    width=z*math.sqrt(p*(1-p)/n+z*z/(4*n*n))/(1+z*z/n)
    return [max(0,center-width),min(1,center+width)]

def mcnemar(a_only,b_only):
    n=a_only+b_only
    if not n:
        return 1.
    return min(1.,2*sum(math.comb(n,k) for k in range(min(a_only,b_only)+1))/2**n)

def paired(a,b):
    keys=a.keys() & b.keys()
    cells=Counter((a[k],b[k]) for k in keys)
    a_only,b_only=cells[True,False],cells[False,True]
    return dict(n=len(keys),both=cells[True,True],a_only=a_only,b_only=b_only,neither=cells[False,False],
                only_in_a=len(a.keys()-keys),only_in_b=len(b.keys()-keys),
                delta_b_minus_a=ratio(b_only-a_only,len(keys)),
                mcnemar_exact=mcnemar(a_only,b_only) if keys else None)

def collision(p,q):
    """G(p,q)=sum_x p(x)q(x); empirical draws including repeated valid proposals."""
    n,m=sum(p.values()),sum(q.values())
    return ratio(sum(count*q[x] for x,count in p.items()),n*m)

def summarize(rows):
    runs=defaultdict(list)
    for row in rows:
        runs[row["suite"],row["arm"],row["seed"],row["task_id"]].append(row)
    by=defaultdict(dict)
    excluded=[]
    for (s,a,g,t),r in sorted(runs.items()):
        r.sort(key=lambda x:x["step"])
        if len(r)>8 or [x["step"] for x in r]!=list(range(1,len(r)+1)):
            raise ValueError("bad, duplicated or out-of-budget steps")
        if any(x["trial_complete"] for x in r[:-1]):
            raise ValueError("steps continued after trial completion")
        if not r[-1]["trial_complete"]:
            excluded.append(dict(suite=s,arm=a,seed=g,task_id=t))
            continue
        by[s,a,g][t]=r

    arms=[]; comparisons=[]; noise=[]; collisions=[]
    def scores(runs_):
        return {t:bool(r[-1]["verifier_passed"]) for t,r in runs_.items()}
    def signature_counts(r):
        return Counter(x["proposal_hash"] for x in r if x["proposal_hash"] is not None)
    def cross(a,b):
        vals=[]
        for key in a.keys() & b.keys():
            v=collision(signature_counts(a[key]),signature_counts(b[key]))
            if v is not None:
                vals.append(v)
        return len(vals),ratio(sum(vals),len(vals))

    for (s,a,g),trial in sorted(by.items()):
        rs=[r for run in trial.values() for r in run]
        solve=sum(scores(trial).values())
        repeats=sum(r["is_repeat"] for r in rs)
        blocked=sum(r["guard_blocked"] for r in rs)
        proposals=sum(r["proposal_hash"] is not None for r in rs)
        nt=[r["prompt_tokens"]+r["completion_tokens"] for r in rs if
            r["prompt_tokens"] is not None and r["completion_tokens"] is not None]
        arms.append(dict(suite=s,arm=a,seed=g,solves=solve,n=len(trial),wilson95=wilson(solve,len(trial)),
             model_calls=len(rs),valid_proposals=proposals,repeats=repeats,repeat_rate=ratio(repeats,proposals),
             guard_blocks=blocked,guard_interception_rate=ratio(blocked,repeats),
             verifier_calls=sum(r["verifier_called"] for r in rs),verifier_calls_saved=blocked,
             total_tokens=sum(nt) if len(nt)==len(rs) else None,usage_rows=len(nt),
             wall_ms=sum(r[-1]["trial_elapsed_ms"] for r in trial.values())))
    for s,g in sorted({(s,g) for s,_,g in by}):
        for a,b in CONTRASTS:
            if (s,a,g) not in by or (s,b,g) not in by:
                continue
            x,y=by[s,a,g],by[s,b,g]
            comparisons.append(dict(suite=s,seed=g,a=a,b=b,**paired(scores(x),scores(y))))
            n,v=cross(x,y)
            collisions.append(dict(suite=s,a=a,b=b,seed_a=g,seed_b=g,matched_tasks=n,g=v))
    for s,a in sorted({(s,a) for s,a,_ in by}):
        for ga,gb in combinations(sorted(g for ss,aa,g in by if (ss,aa)==(s,a)),2):
            x,y=by[s,a,ga],by[s,a,gb]
            p=paired(scores(x),scores(y))
            noise.append(dict(suite=s,arm=a,seed_a=ga,seed_b=gb,n=p["n"],
                             discordant=p["a_only"]+p["b_only"],rate=ratio(p["a_only"]+p["b_only"],p["n"])))
            n,v=cross(x,y)
            collisions.append(dict(suite=s,a=a,b=a,seed_a=ga,seed_b=gb,matched_tasks=n,g=v))
    return dict(arms=arms,comparisons=comparisons,seed_discordance=noise,
                cross_collision=collisions,unscored=excluded)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("steps",type=Path)
    p.add_argument("--json",type=Path,required=True)
    p.add_argument("--markdown",type=Path,required=True)
    p.add_argument("--allow-dry-run",action="store_true",help="label and summarize mechanical fixture results")
    a=p.parse_args()
    rs=[json.loads(line) for line in a.steps.read_text().splitlines() if line.strip()]
    if not rs:
        raise SystemExit("no recorded steps")
    modes={x["dry_run"] for x in rs}
    if len(modes)!=1 or True in modes and not a.allow_dry_run:
        raise SystemExit("refusing mixed or unlabeled scripted data")
    if any(r["arm"] not in ARMS for r in rs):
        raise SystemExit("unknown protocol arm")
    out=summarize(rs)
    out["dry_run"]=True in modes
    from analysis.generate_tables import render
    a.json.write_text(json.dumps(out,sort_keys=True,indent=2)+"\n")
    a.markdown.write_text(render(out))

if __name__=="__main__":
    main()
