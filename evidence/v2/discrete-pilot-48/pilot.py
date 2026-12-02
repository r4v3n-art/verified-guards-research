import hashlib,json,os,sys
from pathlib import Path
from harness.runner import ROOT,ARMS,API,load_prompts,messages_for,run_trial,scripted
from harness.guards import digest
from harness.journal import Journal,exclusive
from harness.verifiers.discrete_repair import fixtures

home=Path(__file__).resolve().parent
base=home.parent
source=ROOT/'config/stage2_recovered_v2.json'
c=json.loads(source.read_text())
assert c['max_model_calls']==8 and c['seeds'][0]==101 and tuple(c['study_arms'])==ARMS
c['model']['timeout_s']=900
eligible=[tid for tid in c['study_task_ids']['discrete_repair'] if tid not in c['study_discrete_pilot_exposed_ids']]
assert len(eligible)==30
ids=eligible[:12]
index={t.task_id:t for t in fixtures()}
expected={x['id']:x['sha256'] for x in c['study_fixture_fingerprints']['discrete_repair']}
tasks=[index[k] for k in ids]
for t in tasks:
    assert t.fingerprint==expected[t.task_id] and t.verify(t.reference())[0]
# Check that neither earlier Stage 2 attempt has touched any of the selected fixtures.
import sqlite3
for name in ('stage2','stage2-recovered'):
    with sqlite3.connect((base/name/'journal.sqlite').as_uri()+'?mode=ro',uri=True) as db:
        assert not (set(ids)&{json.loads(key)[1] for (key,) in db.execute('select distinct trial from calls')})
prompts=load_prompts()
manifest=dict(purpose='Separate small controlled diagnostic; not Stage 2 evidence',
              selection_rule='Take the first 12 in the frozen Discrete Repair order after excluding all 30 calibration-exposed tasks; audit both interrupted study journals for no prior calls to these tasks.',
              selected={'discrete_repair':[{'id':t.task_id,'sha256':t.fingerprint} for t in tasks]},
              source_config_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
              driver_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
              prompts_sha256=digest(prompts),arms=list(ARMS),seeds=[101],planned_trials=48,
              max_model_calls=8,max_tokens=c['max_tokens'],model=c['model'],
              timeout_change='900s transport timeout, no retries or sampling changes')
freeze=home/'manifest.json'
if sys.argv[1:] == ['--freeze']:
    with freeze.open('x') as out: json.dump(manifest,out,indent=2,sort_keys=True);out.write('\n')
    print('Frozen 48 trials:',', '.join(ids))
    raise SystemExit
assert manifest==json.loads(freeze.read_text())
dry=sys.argv[1:]==['--dry']
assert dry or not sys.argv[1:]
d=home/('scripted' if dry else 'live')
d.mkdir(mode=0o700)
api=None if dry else API('http://127.0.0.1:61992/v1',c)
if api:
    reply,raw,pt,ct,stop=api([{'role':'user','content':'Reply with exactly READY.'}],0,1,task_id='standalone-readiness-not-study')
    if not reply.strip() or not pt or not ct or stop=='length':
        raise RuntimeError('Synthetic warm-up did not complete')
    (home/'warmup.json').write_text(json.dumps(dict(prompt_tokens=pt,completion_tokens=ct,finish_reason=stop))+'\n')
    print('Warm-up complete. Starting 48 pilot trials.',flush=True)
with exclusive(d):
    journal=Journal(d,{**manifest,'dry_run':dry})
    result={a:0 for a in ARMS}
    i=0
    try:
        for task in tasks:
            for arm in ARMS:
                key=(task.suite,task.task_id,arm,101)
                script=scripted(task)
                def generate(messages,seed,step):
                    return journal.request(key,step,messages,lambda: script(messages,seed,step) if dry else api(messages,seed,step,task_id=task.task_id))
                result[arm]+=run_trial(task,arm,101,c,prompts,generate,lambda row:journal.save(key,row),dry=dry)
                i+=1
                print(f'{i}/48 complete',flush=True)
        (d/'summary.json').write_text(json.dumps(dict(dry_run=dry,solves_by_arm=result,trials=i),indent=2)+'\n')
    finally:
        journal.close()
