"""Bounded, paired Paper 2 v2 experiment. Run as python -m harness.runner."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import stat
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit

from harness.guards import FailureRegistry, digest, parse_json, stable_json
from harness.verifiers import discrete_repair, polyglot

ROOT=Path(__file__).resolve().parents[1]
ARMS=("soft_continue","guarded_continue","soft_reanchor","guarded_reanchor")

def rank_tasks(tasks, seed):
    groups={}
    for task in tasks:
        key=getattr(task,"lang",getattr(task,"budget",0))
        groups.setdefault(key,[]).append(task)
    for group in groups.values():
        group.sort(key=lambda task:digest([seed,task.task_id]))
    return [groups[key][i] for i in range(max(map(len,groups.values())))
            for key in sorted(groups) if i<len(groups[key])]

def load_prompts():
    return {k:(ROOT/f"harness/prompts/{k}.v1.txt").read_text()
            for k in ("system","continue","reanchor")}

def messages_for(task, history, arm, config, prompts):
    reset=config["reanchor_after_calls"]
    anchor=arm.endswith("_reanchor") and len(history)>=reset
    if anchor:
        ledger=[{"hash":r["hash"],"disposition":r["disposition"],
                 "feedback":r["feedback"][:420]} for r in history[:reset]]
        h={"pre_reset":ledger,"since_reset":history[reset:]}
    else:
        h=history
    text=prompts["reanchor" if anchor else "continue"].format(task=task.prompt(), history=stable_json(h))
    return [{"role":"system","content":prompts["system"]},{"role":"user","content":text}]

class RefuseRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

class API:
    def __init__(self,url,cfg):
        parsed=urlsplit(url)
        if (parsed.scheme not in ("http","https") or not parsed.hostname or parsed.username
                or parsed.password or parsed.query or parsed.fragment or parsed.path.rstrip("/")!="/v1"):
            raise ValueError("provide http(s) --endpoint including /v1; no inline credentials")
        self.opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),RefuseRedirect())
        self.url=url.rstrip("/")+"/chat/completions"
        self.cfg=cfg

    def __call__(self, messages, seed, step, *, task_id):
        m=self.cfg["model"]
        body={"model":m["name"],"messages":messages,"max_tokens":self.cfg["max_tokens"],
              "temperature":m["temperature"],"seed":int(digest([task_id,seed,step])[:8],16)&0x7fffffff,
              "chat_template_kwargs":{"enable_thinking":True},"stream":False}
        headers={"Content-Type":"application/json"}
        token=os.getenv("PAPER2_V2_API_KEY")
        if token:
            headers["Authorization"]="Bearer "+token
        req=urllib.request.Request(self.url,data=json.dumps(body).encode(),headers=headers,method="POST")
        try:
            with self.opener.open(req, timeout=m["timeout_s"]) as resp:
                out=json.load(resp)
        except urllib.error.HTTPError as exc:
            raise RuntimeError(f"model HTTP {exc.code}; no retries") from exc
        choice=out["choices"][0]
        msg=choice["message"]
        usage=out["usage"]
        if not all(type(usage.get(key)) is int and usage[key]>=0 for key in ("prompt_tokens","completion_tokens")):
            raise RuntimeError("missing numeric token usage")
        reply=msg.get("content") or ""
        reasoning=msg.get("reasoning_content") or msg.get("reasoning")
        if not isinstance(reply,str) or (reasoning is not None and not isinstance(reasoning,str)):
            raise RuntimeError("unsupported model response")
        raw=reply if not reasoning else "<think>"+reasoning+"</think>\n"+reply
        return reply,raw,usage["prompt_tokens"],usage["completion_tokens"],choice.get("finish_reason")

def run_trial(task, arm, seed, config, prompts, generate, log, *, dry=False):
    if arm not in ARMS or config["max_model_calls"]!=8:
        raise ValueError("unexpected arm or model-call budget")
    history=[]
    registry=FailureRegistry()
    start=time.perf_counter()
    for step in range(1,9):
        t0=time.perf_counter()
        row=dict(task_id=task.task_id,suite=task.suite,arm=arm,seed=seed,step=step,
                 prompt_tokens=None,completion_tokens=None,proposal_hash=None,is_repeat=False,
                 guard_blocked=False,verifier_called=False,verifier_passed=None,raw_output=None,
                 certified_failure=False,trial_complete=False,dry_run=dry)
        try:
            msg=messages_for(task,history,arm,config,prompts)
            reply,raw,nt_in,nt_out,stop=generate(msg,seed,step)
            row.update(raw_output=raw,prompt_tokens=nt_in,completion_tokens=nt_out,finish_reason=stop)
            try:
                if stop=="length":
                    raise ValueError("completion token cap")
                candidate=task.parse(parse_json(reply))
            except (ValueError,TypeError,RecursionError):
                candidate=None
            if candidate is None:
                row["disposition"]="malformed"
                feedback="Output must match the task’s JSON schema. Do not include prose."
            else:
                sig=task.signature(candidate)
                row.update(proposal_hash=sig,is_repeat=registry.repeat(sig))
                if row["is_repeat"] and arm.startswith("guarded_"):
                    row.update(guard_blocked=True,disposition="blocked")
                    feedback=f"Known failed candidate {sig}; no verifier ran. Propose a different candidate."
                else:
                    row["verifier_called"]=True
                    outcome=task.verify(candidate)
                    good,feedback=outcome[:2]
                    certified=len(outcome)==2 or outcome[2]
                    row.update(verifier_passed=good,
                               certified_failure=not good and certified,
                               disposition="passed" if good else "failed" if certified else "not_certified")
                    if row["certified_failure"]:
                        registry.reject(sig)
            row["trial_complete"]=bool(row["verifier_passed"]) or step==8
        except Exception as exc:
            row["disposition"]="infrastructure_error"
            row["error_type"]=type(exc).__name__
            raise
        finally:
            row["wall_ms"]=(time.perf_counter()-t0)*1000
            row["trial_elapsed_ms"]=(time.perf_counter()-start)*1000
            log(row)
        if row["trial_complete"]:
            return bool(row["verifier_passed"])
        history.append({"candidate":candidate,"hash":row["proposal_hash"],
                        "disposition":row["disposition"],"feedback":feedback})

def scripted(task):
    def generate(_messages,_seed,step):
        obj=({"files":task.starter if step<3 else task.gold} if task.suite=="polyglot"
             else {"edits":{} if step<3 else task.reference()})
        raw=stable_json(obj)
        return raw,raw,None,None,"stop"
    return generate

class OfflineFixture:
    """Simulate grading when Docker is intentionally absent. No model or solve-rate evidence."""
    def __init__(self,task):
        self.task=task
    def __getattr__(self,k):
        return getattr(self.task,k)
    def verify(self, files):
        good=(files==self.task.gold)
        return good,"Scripted verification, not a benchmark observation."

def parse_args():
    p=argparse.ArgumentParser(description=__doc__)
    mode=p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--calibrate",action="store_true")
    mode.add_argument("--run",action="store_true",help="explicitly run the later 2x2 study")
    p.add_argument("--dry-run",action="store_true",help="scripted responses; makes zero inference calls")
    p.add_argument("--config",type=Path,default=ROOT/"config/preregistered_v2.yaml")
    p.add_argument("--snapshot",type=Path,required=True,help="clean checkout of the pinned Polyglot revision")
    p.add_argument("--endpoint",default=os.getenv("PAPER2_V2_ENDPOINT"))
    p.add_argument("--image",default=os.getenv("PAPER2_V2_IMAGE"),help="immutable Docker image ID")
    p.add_argument("--arm",choices=ARMS,help="optional single arm with --run")
    p.add_argument("--output",type=Path,required=True)
    return p.parse_args()

def main():
    a=parse_args()
    # The on-disk config is JSON-compatible YAML so no parser dependency is required.
    c=json.loads(a.config.read_text())
    if c["max_model_calls"]!=8 or not 1<=c["max_tokens"]<=4096 or c["model"]["thinking"] is not True:
        raise SystemExit("protocol requires eight model calls, thinking enabled, max_tokens ≤4096")
    if len(set(c["seeds"]))!=3 or not 1<=c["reanchor_after_calls"]<8:
        raise SystemExit("protocol requires three unique seeds and a valid reanchor call index")
    if (a.calibrate and a.arm) or (a.run and a.dry_run):
        raise SystemExit("--arm requires --run; scripted smoke uses --calibrate")
    a.endpoint=a.endpoint or c["model"].get("endpoint")
    if not a.dry_run and (not a.endpoint or not a.image):
        raise SystemExit("live runs require --endpoint and --image; no provider or host execution fallback")
    groups={
       "polyglot":rank_tasks(polyglot.fixtures(a.snapshot,c["polyglot_revision"],c["polyglot_tracks"],a.image),c["selection_seed"]),
       "discrete_repair":rank_tasks(discrete_repair.fixtures(),c["selection_seed"]),
    }
    for suite,g in groups.items():
        if len(g)<c["studies"][suite]:
            raise SystemExit(f"insufficient eligible fixtures for {suite}")
    selected={s:g[:c["calibration" if a.calibrate else "studies"][s]] for s,g in groups.items()}
    prompts=load_prompts()
    arms=("soft_continue",) if a.calibrate else (a.arm,) if a.arm else ARMS
    seeds=c["seeds"][:1] if a.calibrate else c["seeds"]
    a.output.mkdir(mode=0o700,parents=True,exist_ok=False)
    if stat.S_IMODE(a.output.stat().st_mode)&0o077:
        raise RuntimeError("output is not private")
    def save(name,data):
        p=a.output/name
        p.write_text(json.dumps(data,indent=2,sort_keys=True)+"\n")
        p.chmod(0o600)
    public_config={**c,"model":{k:v for k,v in c["model"].items() if k!="endpoint"}}
    manifest={"protocol":public_config,"prompts_sha256":digest(prompts),"mode":"calibration" if a.calibrate else "study",
              "dry_run":a.dry_run,"scripted_polyglot_verifier":a.dry_run and not a.image,
              "image":a.image,"arms":arms,"seeds":seeds,
              "selected":{s:[{"id":t.task_id,"sha256":t.fingerprint} for t in g] for s,g in selected.items()},
              "planned_study_ids":{s:[t.task_id for t in g[:c["studies"][s]]] for s,g in groups.items()}}
    save("manifest.json",manifest)
    if a.image:
        with ThreadPoolExecutor(max_workers=3) as workers:
            list(workers.map(lambda t:t.certify(),selected["polyglot"]))
    for task in selected["discrete_repair"]:
        assert task.verify(task.reference())[0]
    api=None if a.dry_run else API(a.endpoint,c)
    results={}
    with (a.output/"steps.jsonl").open("x") as logfile:
        os.fchmod(logfile.fileno(),0o600)
        def log(row):
            logfile.write(stable_json(row)+"\n")
            logfile.flush()
        for suite,tasks in selected.items():
            scores=[]
            for task in tasks:
                if suite=="polyglot" and a.dry_run and not a.image:
                    task=OfflineFixture(task)
                for seed in seeds:
                    for arm in arms:
                        scores.append(run_trial(task,arm,seed,c,prompts,scripted(task) if a.dry_run else (lambda m,s,i:api(m,s,i,task_id=task.task_id)),log,dry=a.dry_run))
            n=len(scores)
            solved=sum(scores)
            band=None if a.dry_run else c["calibration"]["solve_min"]<=solved/n<=c["calibration"]["solve_max"]
            results[suite]={"trials":n,"solves":None if a.dry_run else solved,"in_target_band":band}
            if a.dry_run:
                results[suite]["scripted_successes"]=solved
            if a.dry_run:
                print(f"{suite}: {n} scripted trials completed; no model baseline measured.",flush=True)
            elif a.calibrate:
                print(f"{suite}: soft_continue {solved}/{n} ({solved/n:.1%}); target band: {'in' if band else 'out'}",flush=True)
    save("summary.json",{"dry_run":a.dry_run,"results":results})

if __name__=="__main__":
    main()
