"""Stage-specific immutable manifests and verified, resumable F v2 schedules."""
import argparse,fcntl,sys,traceback
from common_f import *
import harvest,experiment,expanded_batch as engine
from batch import provenance
from inputs_f import guard_a1
from verify_f import verify
from policy_f import POLICIES
BASEFIELDS=INFO+['dag_sha256','input_sha256','layout_sha256','operations','policy','source','original_policy',
 'run_id','manifest_id','attempt','status','makespan','defers','drop_steps','p3','eligible','corrections',
 'worker_seconds','peak_rss_bytes','compiler_seconds','raw_file','raw_sha256','guard_file','error']
WATCH=['build_f.py','common_f.py','run_f.py','policy_f.py','inputs_f.py','verify_f.py','test_policy_f.py','test_verify_f.py','harvest-F.patch','env.sh','preserve_f.py']
def sources():
    paths=[CODE/n for n in WATCH]+sorted((CODE/'runtime').rglob('*.py'))+[
     Path('experiment_d/verify_d.py'),Path('experiment_d/policy_d.py'),Path('experiment_e/verify_e.py'),
     PLAN,F/'reference_links.csv',F/'preserved_sha256.json',F/'prior_grid.json',F/'unit_checks.json',F/'observer_checks.json',
     BASE/'A/preprocessing.csv',BASE/'D/runs.csv',BASE/'E/runs.csv',BASE/'D/manifest.json',BASE/'E/manifest.json']
    paths+=sorted(Path('study').glob('*.py'))
    return {str(p):sha(p) for p in paths}
def jobs(m):
    for a,c in enumerate(m['cases']):
        ps=NEWPOL if m['stage']=='prior' else policies(c)
        k=a%len(ps)
        for p in ps[k:]+ps[:k]:
            key=dict(pair_id=c['pair_id'],policy=p,instrumentation='diagnostic',repetition=0)
            yield c,dict(key,run_id=digest([m['manifest_id'],m['stage'],c['pair_id'],p,0])[:24])
def checkenv():
    check(Path(harvest.__file__).resolve()==(CODE/'runtime/harvest/__init__.py').resolve(),'Source experiment_f/env.sh')
    check(os.environ['PYTHONHASHSEED']=='0' and tuple(POLICIES)==FULL,'runtime')
    check(sha(PLAN)==PLAN_HASH and read(F/'unit_checks.json')['passed'],'prerequisites')
def guard(stage,role):
    p=F/stage/'a1';p.mkdir(exist_ok=True,parents=True)
    data=guard_a1();check(data['passed'],'QNN-12')
    path=p/(role+'-'+str(os.getpid())+'-'+str(__import__('time').time_ns())+'.json')
    save(path,dict(data,role=role,utc=now(),stage=stage))
    return str(path)
def freeze(stage,workers):
    checkenv()
    path=F/stage/'manifest.json';check(not path.exists(),'Frozen '+stage)
    a1=guard(stage,'parent')
    core=sources()
    extra={}
    old=read(F/'prior_grid.json')
    check(old['grid_id']==digest({k:v for k,v in old.items()if k!='grid_id'}) and old['reference_sha256']==sha(F/'reference_links.csv'),'prior grid')
    g=old
    if stage!='pilot':
        check(core==read(F/'pilot/manifest.json')['core'],'runtime changed after pilot')
        check(read(F/'pilot/validation.json')['passed'],'pilot incomplete')
        extra[str(F/'pilot/validation.json')]=sha(F/'pilot/validation.json')
    if stage=='new':
        check(read(F/'prior/validation.json')['passed'],'prior validation')
        g=read(F/'new_grid.json')
        check(g['grid_id']==digest({k:v for k,v in g.items() if k!='grid_id'}),'new grid')
        for p in [F/'prior/validation.json',F/'new_grid.json',F/'input_checks.csv',CODE/'generate_f.py',CODE/'analysis_f.py',CODE/'validate_f.py']:
            extra[str(p)]=sha(p)
        allcases=old['cases']+g['cases']
        check(len(allcases)==len(set(c['pair_id']for c in allcases))==2008 and sum(len(policies(c))for c in allcases)==9312,'global ID count')
        check(Counter(c['supply']for c in g['cases'])=={'F1':160,'F2':160} and len(set(c['condition_id']for c in g['cases']))==320,'new IDs')
    cases=[c for c in g['cases'] if stage!='pilot' or pilot_case(c)]
    check(len(cases)=={'pilot':20,'prior':1688,'new':320}[stage],'cases')
    check(all(sha(c['input'])==c['identity']['input_sha256'] for c in cases),'input hash')
    m=dict(frozen=now(),stage=stage,grid_id=g['grid_id'],core=core,extra=extra,environment=provenance(),
        expansion=engine.extra_provenance(),packer=experiment.PACKER,workers=1 if stage=='pilot' else workers,
        timeout_seconds=480,batch_budget_seconds=21600,a1=a1,cases=cases,policies=FULL,
        policy_order='cyclic shift by case index; prior only new policies; E only first four',
        expected_jobs={'pilot':112,'prior':3376,'new':1920}[stage])
    m['manifest_id']=digest(m)
    ids={s['run_id']for c,s in jobs(m)}
    existing={r['run_id']for r in rows(F/'reference_links.csv')}
    for phase in ('pilot','prior'):
        if stage==phase:break
        existing.update(r['run_id']for r in rows(F/phase/'runs.csv'))
    check(len(ids)==m['expected_jobs'] and not ids&existing,'job identities')
    save(path,m)
    print(stage,len(cases),len(ids),m['manifest_id'],flush=True)
def load(stage):
    checkenv(); m=read(F/stage/'manifest.json')
    check(m['stage']==stage and m['manifest_id']==digest({k:v for k,v in m.items()if k!='manifest_id'}),'manifest')
    check(sources()==m['core'] and all(sha(k)==v for k,v in m['extra'].items()),'source mismatch')
    check(provenance()==m['environment'] and engine.extra_provenance()==m['expansion'],'environment')
    check(all(sha(c['input'])==c['identity']['input_sha256'] for c in m['cases']),'input hashes')
    return m
WORKER_GUARD=None
def do_run(c,s,attempt):
    global WORKER_GUARD
    try:
        if WORKER_GUARD is None:WORKER_GUARD=guard(attempt.parents[2].name,'worker')
        z=experiment.run(c,s['policy'],'diagnostic')
        check(z['status']=='complete',z.get('error','incomplete'))
        z.update(s)
        dumped=json.dumps(z,separators=(',',':'),allow_nan=False).encode()
        obj=json.loads(dumped)
        check(c['identity']==obj['identity'],'identity')
        stats=verify(obj,s['policy'],c)
        raw=attempt/'raw.json.gz';tmp=attempt/'raw.tmp'
        tmp.write_bytes(gzip.compress(dumped,compresslevel=1,mtime=0));tmp.replace(raw)
        return dict(status='complete',guard_file=WORKER_GUARD,raw_file=str(raw),raw_sha256=sha(raw),
          **{k:z[k] for k in ('makespan','defers','drop_steps','compiler_seconds','peak_rss_bytes')},
          **{k:stats.get(k,0)for k in ('eligible','corrections','p3')})
    except Exception as e:
        (attempt/'invalid.log').write_text(traceback.format_exc())
        return dict(status='invalid',makespan=None,error=str(e))
def collect(stage):
    m=load(stage);d=F/stage;rs=[]
    for c,s in jobs(m):
        sub=d/'runs'/s['run_id']
        rec=engine.previous_result(sub,s,m['manifest_id']) if sub.exists() else None
        rec=rec or dict(s,status='missing')
        rs.append(dict(info(c),source=stage,original_policy=s['policy'],**rec))
    bad=[x for x in rs if x['status']!='complete']
    table(d/'runs.csv',rs,BASEFIELDS);table(d/'failures.csv',bad,BASEFIELDS)
    print(stage,len(rs),'records',len(bad),'failed',flush=True)
    check(not bad,'incomplete')
def run(stage,retry):
    m=load(stage);folder=F/stage
    if retry:guard(stage,'resume_parent')
    with (folder/'batch.lock').open('a')as k:
        fcntl.flock(k,fcntl.LOCK_EX|fcntl.LOCK_NB)
        engine.execute_locked(folder,m,retry)
    collect(stage)
engine.jobs=jobs
engine.do_run=do_run
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('action',choices=['start','resume','collect'])
    p.add_argument('stage',choices=['pilot','prior','new'])
    p.add_argument('--workers',type=int,default=6);a=p.parse_args()
    if a.action=='start':freeze(a.stage,a.workers)
    if a.action=='collect':collect(a.stage)
    else:run(a.stage,a.action=='resume')
