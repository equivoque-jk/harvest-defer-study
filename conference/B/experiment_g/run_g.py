"""G0 baseline and G1 first-intervention scheduler only. Run under experiment_g/env.sh."""
import argparse, fcntl, gzip, os, json, time, traceback
from common_f import F,BASE,INFO,Counter,defaultdict,check,info,read,rows,save,table,sha,digest,now,Path,rawrow
import harvest,experiment,expanded_batch as engine
from inputs_f import guard_a1
from batch import provenance
from policy_g import capture
from verify_g import verify
G=BASE/'G'; CODE=Path('experiment_g');PLAN=Path('plans/G_center_vs_leaves_v2.md')
PLAN_SHA='097434c3f24036dd7169143da80621329a85fc519a6b9dcbef21a80c0938c358'
PHASES=('pilot','G0','G1')
ARTICLES=['env.sh','build_g.py','grid_g.py','policy_g.py','verify_g.py','run_g.py','harvest-G.patch',
           'test_policy_g.py','test_verify_g.py','checks_g.py','preserve_g.py']
COUNTS=['steps','operations','drops','p3','eligible','corrections','targets','interventions','routes_checked','c_varies']
HEADER=INFO+['input_sha256','dag_sha256','layout_sha256','stage','manifest_id','arm','policy','source_run_id','baseline_run_id',
   'event_id','step','idx','center','leaves','center_gap','run_id','attempt','status','makespan',*COUNTS,'guard_file',
   'worker_seconds','compiler_seconds','peak_rss_bytes','raw_file','raw_sha256','error']
def sources():
    paths=[CODE/k for k in ARTICLES]+sorted((CODE/'runtime').rglob('*.py'))+list(Path('study').glob('*.py'))
    paths+=[Path('experiment_f')/n for n in ('inputs_f.py','verify_f.py','common_f.py','policy_f.py')]
    paths+=[Path('experiment_d/verify_d.py'),Path('experiment_d/policy_d.py'),Path('experiment_e/verify_e.py'),
      PLAN,BASE/'A/preprocessing.csv',G/'preserved_sha256.json',G/'reference_links.csv',G/'source_events.csv',
      G/'grid.json',G/'observer_checks.json',G/'unit_checks.json',BASE/'E/e3_tail/matched.csv']
    return {str(p):sha(p)for p in sorted(paths)}
def envcheck():
    check(Path(harvest.__file__).resolve()==(CODE/'runtime/harvest/__init__.py').resolve(),'use experiment_g/env.sh')
    check(os.environ['PYTHONHASHSEED']=='0' and sha(PLAN)==PLAN_SHA and read(G/'unit_checks.json')['passed'],'plan or tests')
def guard(stage,role):
    d=G/stage/'a1';d.mkdir(exist_ok=True,parents=True)
    data=guard_a1();check(data['passed'],'A1 guard')
    p=d/(role+'-'+str(os.getpid())+'-'+str(time.time_ns())+'.json')
    save(p,dict(data,stage=stage,role=role,utc=now()))
    return str(p)
def grid():
    x=read(G/'grid.json')
    check(digest({k:v for k,v in x.items()if k!='grid_id'})==x['grid_id'] and
          all(sha(p)==h for p,h in x['sources'].items()) and x['events_sha256']==sha(G/'source_events.csv') and
          x['reference_sha256']==sha(G/'reference_links.csv'),'grid digest')
    return x
def jobs(m):
    for c in m['cases']:
        i=c['pair_id']
        for target in c['branches']:
            s=dict(pair_id=i,policy='KCL-P3',arm='BC' if target else 'A',
              event_id=target['event_id'] if target else 'baseline',instrumentation='diagnostic',repetition=0)
            s['run_id']=digest([m['manifest_id'],m['stage'],i,s['arm'],s['event_id'],0])[:24]
            yield dict(c,target=target),s
def prepare(stage,workers):
    envcheck()
    path=G/stage/'manifest.json';check(not path.exists(),'already frozen')
    parent=guard(stage,'parent')
    g=grid();src=sources();extra={}
    refs={r['pair_id']:r for r in rows(G/'reference_links.csv')}
    seen={r['run_id']for r in refs.values()};baselines={}
    for earlier in PHASES[:PHASES.index(stage)]:
        p=G/earlier
        old=read(p/'manifest.json');proof=read(p/'validation.json')
        check(proof['passed'] and proof['manifest_id']==old['manifest_id'] and old['core']==src and
              proof['index_sha256']==sha(p/'runs.csv'),'earlier phase changed')
        for n in ('validation.json','runs.csv','manifest.json'):extra[str(p/n)]=sha(p/n)
        for r in rows(p/'runs.csv'):
            seen.add(r['run_id'])
            if earlier=='G0':baselines[r['pair_id']]=r['run_id']
    if stage!='pilot':
        extra[str(CODE/'validate_g.py')]=sha(CODE/'validate_g.py')
        check(read(G/'pilot/validation.json')['validator_sha256']==sha(CODE/'validate_g.py'),'pilot validator')
    if stage=='G1':extra[str(CODE/'analysis_g.py')]=sha(CODE/'analysis_g.py')
    cases=[]
    for c in g['cases']:
        i=c['pair_id'];seq=g['events'][i]
        if stage=='pilot':
            if i not in g['pilot_cases']:continue
            br=[None]+[x for x in seq if x['event_id'] in g['pilot_events']]
        elif stage=='G0':br=[None]
        else:
            if not seq:continue
            br=[seq[0]]
        cases.append(dict(c,branches=br,source_run_id=refs[i]['run_id'],baseline_run_id=baselines.get(i)))
    check(len(cases)==dict(pilot=14,G0=2008,G1=1033)[stage],'case count')
    check(all(sha(c['input'])==c['identity']['input_sha256'] for c in cases),'input changed')
    m=dict(stage=stage,cases=cases,core=src,extra=extra,grid_id=g['grid_id'],parent_guard=parent,workers=1 if stage=='pilot' else workers,
        environment=provenance(),expansion=engine.extra_provenance(),packer=experiment.PACKER,timeout_seconds=480,
        batch_budget_seconds=14400,expected_jobs=dict(pilot=28,G0=2008,G1=1033)[stage],frozen=now())
    m['manifest_id']=digest(m)
    ids={s['run_id']for c,s in jobs(m)}
    check(len(ids)==m['expected_jobs'] and not ids&seen,'jobs')
    save(path,m);print(stage,'frozen',len(cases),len(ids),m['manifest_id'],flush=True)
def load(stage):
    envcheck();m=read(G/stage/'manifest.json')
    check(m['stage']==stage and digest({k:v for k,v in m.items()if k!='manifest_id'})==m['manifest_id'],'manifest id')
    check(m['core']==sources() and all(sha(k)==v for k,v in m['extra'].items()),'source drift')
    check(m['environment']==provenance()and m['expansion']==engine.extra_provenance(),'environment')
    check(all(sha(c['input'])==c['identity']['input_sha256']for c in m['cases']),'input')
    return m
WORKER=None
def do_run(c,s,attempt):
    global WORKER
    try:
        if WORKER is None:WORKER=guard(attempt.parents[2].name,'worker')
        target=c['target']
        with capture(target) as log:
            z=experiment.run(c,'KCL-P3','diagnostic')
        check(z['status']=='complete',z.get('error','incomplete'))
        z.update(s,g=log)
        dumped=json.dumps(z,separators=(',',':'),allow_nan=False).encode()
        obj=json.loads(dumped)
        stats=verify(obj,c,target)
        out=attempt/'raw.json.gz';tmp=attempt/'temp.gz'
        tmp.write_bytes(gzip.compress(dumped,compresslevel=1,mtime=0));tmp.replace(out)
        return dict(status='complete',guard_file=WORKER,raw_sha256=sha(out),raw_file=str(out),
           **{k:z[k]for k in ('makespan','peak_rss_bytes','compiler_seconds')},**{k:stats[k]for k in COUNTS})
    except Exception as exc:
        (attempt/'invalid.log').write_text(traceback.format_exc())
        return dict(status='invalid',error=str(exc),makespan=None)
def collect(stage):
    m=load(stage);d=G/stage;data=[];anchors={}
    for c,s in jobs(m):
        folder=d/'runs'/s['run_id'];t=c['target']or {}
        x=engine.previous_result(folder,s,m['manifest_id']) if folder.exists()else None
        x=x or dict(s,status='missing')
        if s['arm']=='A':anchors[c['pair_id']]=s['run_id']
        data.append({**info(c),'stage':stage,'source_run_id':c['source_run_id'],'baseline_run_id':c['baseline_run_id']or anchors.get(c['pair_id']),
          'center_gap':t.get('gap'),**{k:t.get(k) for k in ('step','idx','center','leaves')},**x})
    bad=[r for r in data if r['status']!='complete']
    table(d/'runs.csv',data,HEADER);table(d/'failures.csv',bad,HEADER)
    print(stage,len(data),'records',len(bad),'failed',flush=True)
    check(not bad,'incomplete')
def run(stage,retry):
    m=load(stage);d=G/stage
    if retry:guard(stage,'resume_parent')
    with (d/'batch.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB);engine.execute_locked(d,m,retry)
    collect(stage)
engine.jobs=jobs
engine.do_run=do_run
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('action',choices=['start','resume','collect']);p.add_argument('stage',choices=PHASES)
    p.add_argument('--workers',type=int,default=6);a=p.parse_args()
    if a.action=='start':prepare(a.stage,a.workers)
    if a.action=='collect':collect(a.stage)
    else:run(a.stage,a.action=='resume')
