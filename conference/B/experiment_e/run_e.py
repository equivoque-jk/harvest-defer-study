"""Execute only the frozen E grid. Uses D checkpoint model and isolated E policy scorer."""
import argparse, fcntl, sys, traceback,os
from common_e import *
import harvest
import expanded_batch as engine
from batch import provenance
from verify_e import verify
from policy_e import normalize
from grid_e import PH
from pathlib import Path
from types import SimpleNamespace

FIELDS=['pair_id','template','block','mode','layout','supply','ports','topology','gap','repeat','lengths','center','leaf','tier','proposal','slack','initial_signature','policy','run_id','manifest_id','attempt','status','makespan','defers','drop_steps','num_nodes_completed','raw_file','raw_sha256','dag_sha256','input_sha256','layout_sha256','first_drop','first_commit','first_count','worker_seconds','peak_rss_bytes','error']
def sources():
    files=[SRC/name for name in ('build_e.py','common_e.py','env.sh','run_e.py','screen_e.py','grid_e.py','verify_e.py','policy_e.py','pcb_screen.py','tail_screen.py','harvest-E.patch')]
    files.extend(sorted((SRC/'runtime').rglob('*.py')))
    files.extend([Path('experiment_d')/n for n in ('verify_d.py','policy_d.py','env.sh')])
    files.extend(sorted(Path('experiment_d/runtime').rglob('*.py')))
    files.extend([Path('study')/n for n in ('expanded_batch.py','identity_batch.py','verify_replay.py','batch.py','experiment.py','baseline.py')])
    files.extend([PLAN,ROOT/'grid.json',ROOT/'preserved_sha256.json',ROOT/'e0/screen_rules.md',ROOT/'e0/trials.csv',ROOT/'e0/eligibility.csv',ROOT/'tail_screen/coverage.json'])
    return {str(p):file_sha(p)for p in files}
def grid():
    g=read(ROOT/'grid.json')
    check(g['grid_id']==digest({k:v for k,v in g.items()if k!='grid_id'}),'grid changed')
    check(g['policies']==PH and file_sha(PLAN)==g['plan_sha256'],'plan change')
    for k,v in g['sources'].items():check(file_sha(Path(k))==v,k)
    return g
def where(stage):return ROOT/'pilot' if stage=='pilot' else ROOT
def jobs(m):
    for j,c in enumerate(m['cases']):
        ps=PH[c['block']]; k=j%len(ps)
        for p in ps[k:]+ps[:k]:
            spec=dict(policy=p,pair_id=c['pair_id'],instrumentation='diagnostic',repetition=0)
            spec.update(run_id=digest([m['manifest_id'],spec])[:24])
            yield c,spec
def one(c,spec):
    p=spec['policy']
    data=experiment.run(c,p,'diagnostic')
    data.update(spec,e={key:c[key]for key in ('shape','ports','side','layout','cooldown','block','template','roles')})
    obj=json.loads(json.dumps(data,separators=(',',':'),allow_nan=False))
    check(obj['identity']==c['identity'],'DAG layout')
    stats=verify(obj,p)
    e=obj['decisions'][0];check(e['step']==0,'Initial drop')
    roles={v[0]:j for j,v in enumerate(c['roles'])}
    check(set(roles)==set(obj['admission'][0]['admitted']),'initial heads')
    check(all(obj['criticalities'][str(k)]==c['lengths'][j] for k,j in roles.items()),'chain levels')
    a=e
    if c['block']=='E1s':
        check(all(roles[u['operation']]!=2 for u in e['candidates']),'spectator initial conflict')
        a={**e,'active_routes':[u for u in e['active_routes']if roles[u['operation']]!=2]}
    check(structure(a,roles)['signature']==c['expected_signature'],'Frozen geometry')
    return obj
def path_raw(path,obj):
    t=path.with_suffix('.part')
    t.write_bytes(gzip.compress(json.dumps(obj,separators=(',',':'),allow_nan=False).encode(),compresslevel=1,mtime=0));t.replace(path)
def do_run(c,spec,attempt):
    raw=attempt/'raw.json.gz'
    try:obj=one(c,spec)
    except Exception as err:
        (attempt/'invalid.log').write_text(traceback.format_exc());return dict(status='invalid',makespan=None,error=str(err))
    path_raw(raw,obj)
    return dict(status='complete',raw_file=str(raw),raw_sha256=file_sha(raw),initial_signature=c['expected_signature'],
      first_drop=obj['decisions'][0]['chosen'],first_commit=[s['operation']for s in obj['schedule'] if s['step']==0],
      first_count=sum(s['step']==0 for s in obj['schedule']),
      **{k:obj[k]for k in ('makespan','num_nodes_completed','defers','drop_steps','peak_rss_bytes','compiler_seconds')})
def freeze(stage,workers):
    f=where(stage)/'manifest.json'
    check(not f.exists(),'Already frozen')
    g=grid(); src=sources()
    origin=Path(harvest.__file__).resolve()
    check(origin==(SRC/'runtime/harvest/__init__.py').resolve(),'Source env.sh')
    if stage=='main':
        proof=read(ROOT/'pilot/validation.json')
        check(proof['passed'] and read(ROOT/'pilot/manifest.json')['sources']==src,'Pilot not validated or core edited')
        src[str(ROOT/'pilot/validation.json')]=file_sha(ROOT/'pilot/validation.json')
    cases=[c for c in g['cases']if stage=='main' or c['pair_id']in g['pilot']]
    check(os.environ.get('PYTHONHASHSEED')=='0','hash')
    m=dict(stage=stage,grid_id=g['grid_id'],sources=src,cases=cases,workers=1 if stage=='pilot' else workers,
        timeout_seconds=180,batch_budget_seconds=10800,environment=provenance(),expansion=engine.extra_provenance(),
        frozen=utc_now(),policies=PH,packer=experiment.PACKER)
    m['manifest_id']=digest(m)
    f.parent.mkdir(exist_ok=True,parents=True);save(f,m)
    print(stage,'frozen',m['manifest_id'],len(cases),len(list(jobs(m))),flush=True)
def load(stage):
    m=read(where(stage)/'manifest.json')
    check(m['stage']==stage and m['manifest_id']==digest({k:v for k,v in m.items()if k!='manifest_id'}),'manifest')
    check(all(file_sha(Path(k))==v for k,v in m['sources'].items()),'source')
    check(m['environment']==provenance() and m['expansion']==engine.extra_provenance(),'env')
    check(all(file_sha(Path(c['input']))==c['identity']['input_sha256']for c in m['cases']),'input')
    return m
def collect(stage):
    m=load(stage);folder=where(stage);rows=[]
    for c,s in jobs(m):
        sub=folder/'runs'/s['run_id']
        rec=engine.previous_result(sub,s,m['manifest_id']) if sub.exists() else None
        if rec is None:rec=dict(**s,status='missing')
        row={k:rec.get(k,c.get(k,c['identity'].get(k))) for k in FIELDS}
        rows.append(row)
    bad=[r for r in rows if r['status']!='complete']
    table(folder/'runs.csv',rows,FIELDS);table(folder/'failures.csv',bad,FIELDS)
    print(stage,'records',len(rows),'errors',len(bad),flush=True)
    check(not bad,'Review failures')
def run(stage,retry=False):
    m=load(stage);folder=where(stage)
    with (folder/'batch.lock').open('a')as k:
        fcntl.flock(k,fcntl.LOCK_EX|fcntl.LOCK_NB)
        engine.execute_locked(folder,m,retry)
    collect(stage)
def reference():
    # Launched under D PYTHONPATH. Recompute pilot controls using D code.
    check(Path(harvest.__file__).resolve()==Path('experiment_d/runtime/harvest/__init__.py').resolve(),'D import')
    pilot=ROOT/'pilot'
    d=read(pilot/'manifest.json');a=0
    for c,spec in jobs(d):
        if spec['policy']=='N':continue
        obj=one(c,spec)
        v={k:obj[k]for k in ('schedule','admission','decisions','packing','makespan','criticalities','factory','operations')}
        out=pilot/'d_controls'
        out.mkdir(exist_ok=True)
        path_raw(out/(spec['run_id']+'.json.gz'),v);a+=1
    print('D controls',a)
def validate(stage):
    folder=where(stage)
    m=load(stage)
    rows=loadcsv(folder/'runs.csv'); ref={(r['pair_id'],r['policy']):r for r in loadcsv(ROOT/'pilot/runs.csv')}
    check(len(rows)==len(list(jobs(m)))==len(set(r['run_id']for r in rows)),'Coverage')
    matches=0; totals=Counter();controls=[]
    for (c,s),r in zip(jobs(m),rows,strict=True):
        check(r['run_id']==s['run_id'] and r['policy']==s['policy'] and file_sha(Path(r['raw_file']))==r['raw_sha256'],'source')
        obj=json.load(gzip.open(r['raw_file']))
        check(obj['pair_id']==r['pair_id']==c['pair_id'] and obj['identity']==c['identity'] and obj['makespan']==int(r['makespan']),'raw identity')
        totals.update(verify(obj,r['policy']))
        if stage=='pilot':
            if s['policy']=='N':continue
            target=ROOT/'pilot/d_controls'/(r['run_id']+'.json.gz')
        else:
            hit=ref.get((r['pair_id'],r['policy']))
            if not hit:continue
            check(hit['run_id']!=s['run_id'],'pilot ID reused')
            target=Path(hit['raw_file'])
        old=json.load(gzip.open(target));matches+=1
        check(all(old[k]==obj[k] for k in ('schedule','admission','decisions','packing','makespan','criticalities','factory','operations')),'schedule mismatch')
        controls.append(dict(pair_id=c['pair_id'],policy=r['policy'],run_id=s['run_id'],verified_file=str(target),sha256=file_sha(target)))
    check(matches==(len(rows)-sum(r['policy']=='N'for r in rows) if stage=='pilot' else len(ref)),'controls')
    table(folder/'control_matches.csv',controls)
    result=dict(stage=stage,passed=True,conditions=len(m['cases']),runs=len(rows),manifest_id=m['manifest_id'],source_matches=matches,
                totals=totals,run_index_sha256=file_sha(folder/'runs.csv'),statuses=Counter(r['status']for r in rows),attempts=Counter(r['attempt']for r in rows))
    save(folder/'validation.json',result);print(result,flush=True)
engine.jobs=jobs
engine.do_run=do_run
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('action',choices=['start','resume','reference','validate','collect'])
    p.add_argument('stage',choices=['pilot','main'])
    p.add_argument('--workers',type=int,default=6)
    a=p.parse_args()
    if a.action=='start':freeze(a.stage,a.workers);run(a.stage)
    if a.action=='resume':run(a.stage,True)
    if a.action=='collect':collect(a.stage)
    if a.action=='reference':reference()
    if a.action=='validate':validate(a.stage)
