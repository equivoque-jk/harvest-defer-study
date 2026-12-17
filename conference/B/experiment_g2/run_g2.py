"""Isolated G2 driver. Frozen G is only an input. Cwd is conference/B."""
import argparse, os, fcntl, shutil, time
from pathlib import Path
from collections import Counter,defaultdict
from common_f import BASE, check, sha, digest, read, rows, table, info, now, rawrow, save
import run_g as g
from validate_g import detect
from inputs_f import guard_a1

G=BASE/'G'
OUT=BASE/'G2'
CODE=Path('experiment_g2')
PLAN=Path('plans/G2_qaoa_f1_followup_v2.md')
DRAFT=Path('plans/G2_qaoa_f1_followup.md')
G_HASH='c01d3c4c400ad6bb9b063bbb9debe60b0ba85ecb8f4e6ca94022fcc26a833356'
DRAFT_HASH='03e1dcf9a403f4b9851b36c1a785662d116873733f9fea28a27327725de8fc68'
ANCHORS={(103200,'compact'):(315,316,11,21,72,308),
 (103214,'spaced'):(305,302,34,169,188,296),
 (104000,'spaced'):(479,478,13,23,282,466),
 (103220,'compact'):(305,306,33,37,197,298),
 (104021,'compact'):(493,492,6,7,274,488)}
SIZES={'pilot':(5,25),'main':(160,3735)}
NAMES=['run_g2.py','validate_g2.py','windows_g2.py','audit_g2.py','analysis_g2.py','env.sh','test_g2.py','preserve_g2.py']
FIELDS=list(dict.fromkeys(g.HEADER+['ordinal','pilot_baseline_run_id','instrumentation','repetition']))
jobs=g.jobs
engine=g.engine

def signed(p,key):
    d=read(p)
    check(d[key]==digest({k:v for k,v in d.items()if k!=key}),str(p))
    return d

def verify_files(mapping):
    for name,h in mapping.items():check(sha(name)==h,'hash mismatch '+name)

def guard(stage,role):
    folder=OUT/stage/'a1'
    folder.mkdir(exist_ok=True,parents=True)
    rec=guard_a1()
    check(rec['passed'],'QNN-12 A1 preprocessing')
    path=folder/f'{role}-{os.getpid()}-{time.time_ns()}.json'
    save(path,dict(rec,stage=stage,role=role,utc=now()))
    return str(path)

def work(c,s,attempt):
    # Never let the original worker create an A1 guard inside G.
    if g.WORKER is None:g.WORKER=guard(attempt.parents[2].name,'worker')
    return g.do_run(c,s,attempt)

engine.do_run=work
engine.jobs=jobs

def allow(stage,target,seq,anchor):
    if stage=='pilot' and target is None:return
    check(target is not None and type(target.get('ordinal')) is int,'missing ordinal')
    j=target['ordinal']
    check(1<=j<=len(seq) and seq[j-1]==target,'signed event mismatch')
    if stage=='main':check(j>=2,'main forbids first')
    else:check(stage=='pilot' and anchor in ANCHORS and j in (1,2,len(seq)//2+1,len(seq)),'unplanned pilot target')

def select(cases,grid,stage):
    out=[]
    for c in cases:
        key=(c['seed'],c['layout'])
        seq=grid['events'][c['pair_id']]
        if stage=='pilot':
            if key not in ANCHORS:continue
            branches=[None,seq[0],seq[1],seq[len(seq)//2],seq[-1]]
            check(tuple(e['step'] for e in branches[1:])==ANCHORS[key][2:],'pilot timings')
        else:branches=seq[1:]
        for t in branches:allow(stage,t,seq,key)
        out.append(dict(c,branches=branches))
    keys={(c['pair_id'],e['event_id'] if e else 'baseline') for c in out for e in c['branches']}
    check((len(out),len(keys))==SIZES[stage] and len(keys)==sum(len(c['branches'])for c in out),'phase coverage')
    return out

def assert_env(ref):
    g.envcheck()
    check(g.provenance()==ref['environment'] and engine.extra_provenance()==ref['expansion']
          and ref['packer']==g.experiment.PACKER,'G0 environment/packer mismatch')

def source_cases():
    grid=g.grid()
    origin=signed(G/'G0/manifest.json','manifest_id')
    assert_env(origin)
    verify_files(origin['core'])
    check(sha(G/'manifest.json')==G_HASH and sha(DRAFT)==DRAFT_HASH,'archive or draft')
    files={**origin['core'],**grid['sources']}
    watch=[G/k for k in ['grid.json','pairs.csv','source_events.csv','G0/detected.csv','manifest.json','audit.json']]
    for phase in ('G0','G1','pilot'):
        d=G/phase
        watch.extend(d/f for f in ('manifest.json','validation.json','runs.csv'))
        m=signed(d/'manifest.json','manifest_id')
        v=read(d/'validation.json')
        check(v['passed'] and v['manifest_id']==m['manifest_id'] and v['index_sha256']==sha(d/'runs.csv'),'stage '+phase)
    archive=read(G/'manifest.json')['sha256']
    for p in watch:
        if p.name=='manifest.json' and p.parent==G:continue
        check(sha(p)==archive[str(p)],'archive file '+str(p))
    check(read(G/'audit.json')['passed'] and read(G/'unit_checks.json')['passed'],'prior checks')
    watch += [CODE/n for n in NAMES]+[PLAN,DRAFT,OUT/'prior_sha256.json',OUT/'unit_checks.json']
    watch += sorted(Path('experiment_g').glob('*.py'))
    files.update({str(p):sha(p) for p in watch})
    prior=read(OUT/'prior_sha256.json')
    for p,h in archive.items():check(prior[p]==h,p)
    src={r['pair_id']:r for r in rows(G/'pairs.csv') if r['family']=='qaoa' and r['supply']=='F1'}
    base={r['pair_id']:r for r in rows(G/'G0/runs.csv') if r['pair_id'] in src}
    first={r['pair_id']:r for r in rows(G/'G1/runs.csv') if r['pair_id'] in src}
    det={r['event_id']:r for r in rows(G/'G0/detected.csv')}
    check(len(det)==6150 and len(src)==len(base)==len(first)==160,'previous indexes')
    for r in [*base.values(),*first.values(),*rows(G/'pilot/runs.csv')]:
        check(sha(r['raw_file'])==r['raw_sha256']==archive[r['raw_file']],'prior raw')
        files[r['raw_file']]=r['raw_sha256']
    cases=[]; targets=[]; circuits=defaultdict(set); keys=set()
    for c in grid['cases']:
        k=c['pair_id']
        if k not in src:continue
        p,a,b=src[k],base[k],first[k]
        check(c['family']=='qaoa' and c['supply']=='F1' and c['cooldown']==1
              and c['side']=='top' and c['ports']==3 and c['block'] in ('D','NEW'),'condition')
        check(sha(c['input'])==c['identity']['input_sha256']==a['input_sha256']==b['input_sha256'],'QPY')
        files[c['input']]=c['identity']['input_sha256']
        check(a['run_id']==p['baseline_run_id']==b['baseline_run_id'] and b['run_id']==p['alternative_run_id']
             and a['source_run_id']==p['source_run_id']==b['source_run_id'],'G linkage')
        c=dict(c,baseline_run_id=a['run_id'],source_run_id=a['source_run_id'])
        seq=grid['events'][k]; z=rawrow(a)
        found,_=detect(c,z,seq)
        check(len(seq)==int(p['n_events']) and seq[0]['event_id']==p['event_id']==b['event_id'],'G1')
        name=(c['seed'],c['layout'])
        if name in ANCHORS:check((int(a['makespan']),int(b['makespan']))==ANCHORS[name][:2],'pilot expected')
        circuits[c['instance']].add(c['layout'])
        cases.append(c)
        for j,(e,di) in enumerate(zip(seq,found,strict=True),1):
            check(e['ordinal']==j and all(str(v)==det[e['event_id']][f] for f,v in di.items()),'G0 prestate')
            check(e['event_id'] not in keys,'event duplicate')
            keys.add(e['event_id'])
            if j==1:continue
            sc={i:(h,n,l) for i,h,n,l in e['scores']}
            level,conflict,size=sc[e['center']]
            check(level-max(sc[i][0] for i in e['leaves'])==e['gap']>=0 and conflict==sum(sc[i][1] for i in e['leaves']),'gap or congestion')
            prev=seq[j-2]
            targets.append(dict(pair_id=k,block=c['block'],instance=c['instance'],seed=c['seed'],layout=c['layout'],
              width=c['width'],baseline_run_id=a['run_id'],pre_edges_digest=di['pre_edges_digest'],**e,c_A=conflict,
              repeated=int(e['step']==prev['step']+1 and set(e['leaves'])==set(prev['leaves'])),
              band=3*(j-2)//(len(seq)-1),n=len(seq)-1))
    check(len(keys)==3895 and len(circuits)==80 and all(v=={'compact','spaced'}for v in circuits.values()),'circuits')
    check(Counter((t['block'],t['width']) for t in targets)=={('D',32):628,('D',40):1191,('NEW',32):667,('NEW',40):1249},'blocks')
    check(sum(t['repeated']for t in targets)==723 and Counter(t['band']for t in targets)=={0:1299,1:1248,2:1188},'diagnostics')
    return grid,origin,files,cases,targets

def freeze():
    check(not (OUT/'protocol.json').exists() and not (OUT/'pilot/manifest.json').exists(),'already locked')
    check(read(OUT/'unit_checks.json')['passed'],'tests')
    grid,ref,files,cases,targets=source_cases()
    table(OUT/'targets.csv',targets)
    files[str(OUT/'targets.csv')]=sha(OUT/'targets.csv')
    body=dict(frozen=now(),plan_sha256=sha(PLAN),files=files,environment=ref['environment'],packer=ref['packer'],
              expansion=ref['expansion'],grid_id=grid['grid_id'],cases=cases,
              phases={s:digest(select(cases,grid,s)) for s in SIZES},
              anchors=[dict(seed=k[0],layout=k[1],values=v) for k,v in ANCHORS.items()],
              rng=151216,draws=10000,weight='mean of condition means, both layouts per circuit')
    save(OUT/'protocol.json',dict(body,protocol_id=digest(body)))
    print('PROTOCOL',digest(body),len(files),len(targets),flush=True)

def protocol():
    x=signed(OUT/'protocol.json','protocol_id');assert_env(x);verify_files(x['files'])
    check(x['plan_sha256']==sha(PLAN),'plan')
    return x

def check_pilot(x):
    d=OUT/'pilot'
    m=signed(d/'manifest.json','manifest_id')
    v=read(d/'validation.json')
    check(v['passed'] and v['manifest_id']==m['manifest_id'] and m['protocol_id']==x['protocol_id']
          and v['index_sha256']==sha(d/'runs.csv') and v['totals']['jobs']==25
          and v['totals']['interventions']==20 and v['pilot_matches']==11
          and v['validator_sha256']==sha(CODE/'validate_g2.py') and not rows(d/'failures.csv'),'pilot gate')
    verify_files(v['checksums'])
    return {str(d/n):sha(d/n)for n in ['runs.csv','manifest.json','validation.json','divergence.csv','matches.csv']}

def prepare(stage,workers,timeout,budget):
    d=OUT/stage
    check(not (d/'manifest.json').exists(),'stage exists')
    x=protocol()
    gate=check_pilot(x)if stage=='main'else {}
    check(1<=workers<=6 and 1<=timeout<=budget,'config')
    available=shutil.disk_usage('.').free
    check(available>3*2**30,'space')
    cases=select(x['cases'],g.grid(),stage)
    check(x['phases'][stage]==digest(cases),'target lock')
    body=dict(stage=stage,cases=cases,core=x['files'],protocol_id=x['protocol_id'],plan_sha256=x['plan_sha256'],
           parent_guard=guard(stage,'parent'),extra=gate,workers=workers,expected_jobs=SIZES[stage][1],
           grid_id=x['grid_id'],environment=x['environment'],expansion=x['expansion'],packer=x['packer'],
           timeout_seconds=timeout,batch_budget_seconds=budget,free_bytes=available,frozen=now())
    m=dict(body,manifest_id=digest(body))
    ids={s['run_id']for _,s in jobs(m)}
    old={r['run_id']for p in [G/'runs.csv',G/'pilot/runs.csv',*([OUT/'pilot/runs.csv']if gate else [])]for r in rows(p)}
    check(len(ids)==m['expected_jobs'] and ids.isdisjoint(old),'job uniqueness')
    save(d/'manifest.json',m)
    print(stage,m['manifest_id'],len(ids),'jobs',flush=True)

def load(stage):
    m=signed(OUT/stage/'manifest.json','manifest_id')
    x=protocol()
    check(m['stage']==stage and m['plan_sha256']==sha(PLAN) and m['protocol_id']==x['protocol_id']
          and digest(m['cases'])==x['phases'][stage] and m['core']==x['files'],'protocol')
    if stage=='main':check(m['extra']==check_pilot(x),'prior gate changed')
    return m

def prior(folder,s,mid):
    return engine.previous_result(folder,s,mid) if folder.exists()else None

def collect(stage):
    m=load(stage);d=OUT/stage;data=[];anchors={};failures=[]
    for c,s in jobs(m):
        folder=d/'runs'/s['run_id'];t=c['target']or {}
        x=prior(folder,s,m['manifest_id']) or dict(s,status='missing')
        if s['arm']=='A':anchors[c['pair_id']]=s['run_id']
        data.append({**info(c),'stage':stage,'source_run_id':c['source_run_id'],'baseline_run_id':c['baseline_run_id'],
           'pilot_baseline_run_id':anchors.get(c['pair_id']),'center_gap':t.get('gap'),
           **{k:t.get(k)for k in ('ordinal','step','idx','center','leaves')},**x})
        for f in sorted(folder.glob('attempt-*/record.json')):
            tr=read(f)
            if tr['status']!='complete':failures.append(tr)
    bad=[r for r in data if r['status']!='complete']
    table(d/'runs.csv',data,FIELDS)
    table(d/'failures.csv',bad,FIELDS)
    table(d/'prior_attempts.csv',failures,FIELDS)
    print(stage,len(data),'records',len(bad),'failed',len(failures),'retired attempts',flush=True)
    check(not bad,'incomplete')

def run(stage,retry,more):
    m=load(stage);d=OUT/stage
    if retry:guard(stage,'resume_parent')
    with (d/'batch.lock').open('a')as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        p=d/'additional_budget.json'
        ledger=read(p)if p.exists()else []
        if more:
            check(retry and more>0 and read(d/'progress.json')['state']=='budget_exhausted','budget')
            ledger.append(dict(manifest_id=m['manifest_id'],added=more,utc=now(),progress=read(d/'progress.json')))
            save(p,ledger)
        check(all(r['manifest_id']==m['manifest_id'] for r in ledger),'extension')
        cfg=dict(m,batch_budget_seconds=m['batch_budget_seconds']+sum(r['added']for r in ledger))
        engine.execute_locked(d,cfg,retry)
        collect(stage)

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('action',choices=['freeze','start','resume','collect'])
    p.add_argument('stage',nargs='?',choices=SIZES)
    p.add_argument('--workers',type=int,default=6)
    p.add_argument('--timeout',type=int,default=480)
    p.add_argument('--budget',type=int,default=14400)
    p.add_argument('--additional-budget',type=int,default=0)
    args=p.parse_args()
    if args.action=='freeze':freeze()
    else:
        check(args.stage in SIZES,'specify stage')
        if args.action=='start':prepare(args.stage,args.workers,args.timeout,args.budget)
        if args.action=='collect':collect(args.stage)
        else:run(args.stage,args.action=='resume',args.additional_budget)
