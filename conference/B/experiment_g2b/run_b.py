"""G2b pre-registration, isolated extraction, run gates and label releases."""
import sys,os,time,fcntl,gzip,json,argparse,traceback,shutil
import hashlib
from pathlib import Path
from collections import Counter,defaultdict
import harvest
from common_f import BASE,save,sha,table,rows,read,rawrow,digest,check,now
import expanded_batch as engine
from batch import provenance
import experiment,policy_g,preview_b
from verify_g import verify
from inputs_f import guard_a1,A,QNN

B=BASE/'G2b'; OLD=BASE/'G2'; G=BASE/'G'
CODE=Path('experiment_g2b')
PLAN=Path('plans/G2b_one_step_lookahead_v2.md')
DRAFT=Path('plans/G2b_one_step_lookahead.md')
TEST={(103200,'compact'),(103214,'spaced'),(104000,'spaced'),(104003,'compact'),(104002,'spaced')}
SIZES={'pilot':(5,15,98,392),'main':(160,320,3735,7470)}
PHASES=list(SIZES)
def signed(path,name):
    obj=read(path);check(obj[name]==digest({k:v for k,v in obj.items()if k!=name}),str(path));return obj

def checksums(files):
    return {str(p):sha(p)for p in sorted(set(Path(q)for q in files))}
def verify_files(files):
    for name,h in files.items():check(sha(name)==h,'Changed: '+name)

def environment():
    check(Path(harvest.__file__).resolve()==(CODE/'runtime/harvest/__init__.py').resolve(),'G2b runtime')
    return dict(environment=provenance(),expansion=engine.extra_provenance(),packer=experiment.PACKER)
def freeze():
    check(not (B/'protocol.json').exists(),'frozen')
    check(sha(DRAFT)=='d12637dbb223f0dbfa17e4fcfee2d9df5442fb25a52b1eed748cc082fa2bad1a','draft')
    check(sha(OLD/'manifest.json')=='739e4d93e7295716362c1b8320c477006be65bbbeda6386037f1443fa89f46cb'
        and sha(G/'manifest.json')=='c01d3c4c400ad6bb9b063bbb9debe60b0ba85ecb8f4e6ca94022fcc26a833356','G and G2')
    prev=read(B/'prior_sha256.json')
    for source in (OLD,G):
        check(read(source/'audit.json')['passed'],'previous audit')
        verify_files(read(source/'manifest.json')['sha256'])
    code=[p for p in CODE.rglob('*') if p.is_file() and p.suffix in ('.py','.patch','.sh')]
    for n in ['run_b','preview_b','test_b','parity_b','models_b','audit_b','preserve_b','build_b']:
        check(CODE/(n+'.py') in code,n)
    for f in code:
        if f.suffix=='.py':compile(f.read_text(),str(f),'exec')
    ref=signed(OLD/'protocol.json','protocol_id')
    verify_files(ref['files'])
    env=environment()
    check(all(v==ref[k]for k,v in env.items()),'G2 environment')
    by=defaultdict(list)
    for c in ref['cases']:
        check(c['ports']==3 and c['family']=='qaoa'and c['supply']=='F1' and c['cooldown']==1 and
              sha(c['input'])==c['identity']['input_sha256'],'input')
        key=(c['block'],c['width'],c['layout'])
        by[key].append(c)
    inp=[]
    for key,batch in sorted(by.items()):
        check(len(batch)==20,'stratum')
        for ix,c in enumerate(sorted(batch,key=lambda c:c['seed'])):
            row={k:c[k] for k in ('pair_id','source_run_id','input','shape','layout','ports','side','cooldown',
                 'identity','seed','width','instance','block','family','supply','structural_sha256')}
            row.update(order=['OFF','AB'] if ix%2==0 else ['AB','OFF'])
            inp.append(row)
    check(len(inp)==160 and len(set(c['structural_sha256']for c in inp))==80 and
        len(set(c['input']for c in inp))==80 and len(set(c['pair_id']for c in inp))==160,'inputs')
    save(B/'inputs.json',inp)
    tests=read(B/'unit_checks.json')
    check(tests['passed'],'tests')
    verify_files(tests['files'])
    paths=code+[PLAN,DRAFT,B/'inputs.json',B/'prior_sha256.json',B/'unit_checks.json',
            OLD/'manifest.json',G/'manifest.json',OLD/'protocol.json',OLD/'events.csv',OLD/'main/runs.csv',
            OLD/'cases/windows.csv',BASE/'C/layout_map.json',A/'preprocessing.csv',QNN]
    files={**ref['files'],**checksums(paths)}
    for k,v in files.items():
        if k in prev:check(v==prev[k],'changed before lock '+k)
    body=dict(frozen=now(),files=files,plan_sha256=sha(PLAN),pilot=sorted(TEST),sizes=SIZES,
       weights='1/(80*n) per block',seed=161216,draws=10000,features=preview_b.HEADER,**env)
    save(B/'protocol.json',dict(body,protocol_id=digest(body)))
    print('locked',digest(body),len(files),flush=True)
def protocol():
    obj=signed(B/'protocol.json','protocol_id')
    verify_files(obj['files'])
    check(all(obj[k]==v for k,v in environment().items()),'environment')
    return obj

def guard(stage,role):
    dest=B/stage/'a1';dest.mkdir(exist_ok=True,parents=True)
    rec=guard_a1();check(rec['passed'],'A1')
    path=dest/f'{role}-{os.getpid()}-{time.time_ns()}.json'
    save(path,dict(rec,stage=stage,role=role,utc=now()))
    return str(path)

ALLOW=None
READS=set()
ROOT=(Path('results').resolve())
def watch(event,args):
    if event!='open' or ALLOW is None:return
    name,mode,flags=args
    if not isinstance(name,(str,bytes,os.PathLike)):return
    # Skip non-study paths. No new worker reads from prior run folders.
    p=Path(os.fsdecode(name)).resolve()
    if not p.is_relative_to(ROOT):return
    if (flags & os.O_ACCMODE)==os.O_WRONLY or (mode and 'w' in mode and '+' not in mode):return
    READS.add(str(p))
    if p not in ALLOW:raise PermissionError('not an extraction input: '+str(p))

def jobs(m):
    for c in m['cases']:
        rid=digest([m['manifest_id'],m['stage'],c['pair_id'],c['order']])[:24]
        yield c,dict(run_id=rid,pair_id=c['pair_id'],stage=m['stage'],order=c['order'])
def one(c,s,attempt,mode,idx,guardpath):
    start=time.perf_counter()
    with policy_g.capture(None) as log,preview_b.probe(mode,c['pair_id'],c['source_run_id']) as state:
        z=experiment.run(c,'KCL-P3','diagnostic')
    check(z['status']=='complete'and state['count']>1 and log['interventions']==0,'baseline')
    rid=digest([s['run_id'],mode,idx])[:24]
    on=mode!='OFF'
    q=state['previews']
    check(len(q)==(state['count']-1 if on else 0) and state['calls']==len(q)*2,'preview coverage')
    check(state['count']==sum(d['qualifies']for d in log['first']),'target detection')
    for j,r in enumerate(q,2):
        check(r['ordinal']==j and r['state']==z['decisions'][r['idx']]['common_state_id'],'prehistory')
    z.update(pair_id=c['pair_id'],run_id=rid,stage=s['stage'],mode=mode,policy='KCL-P3',
             instrumentation='diagnostic',g=log,previews=q,timers=state['times'])
    after=time.perf_counter()
    buf=json.dumps(z,separators=(',',':'),allow_nan=False).encode()
    stats=verify(json.loads(buf),c,None)
    valid=time.perf_counter()
    path=attempt/(mode+'.json.gz')
    tmp=path.with_suffix('.tmp')
    payload=gzip.compress(buf,compresslevel=1,mtime=0)
    rawhash=hashlib.sha256(payload).hexdigest()
    tmp.write_bytes(payload);tmp.replace(path)
    end=time.perf_counter()
    return dict(run_id=rid,group_id=s['run_id'],stage=s['stage'],pair_id=c['pair_id'],
       mode=mode,order_index=idx,attempt=int(attempt.name.split('-')[1]),pid=os.getpid(),
       block=c['block'],instance=c['instance'],width=c['width'],seed=c['seed'],layout=c['layout'],
       status='complete',guard_file=guardpath,raw_file=str(path),raw_sha256=rawhash,
       makespan=z['makespan'],compiler_seconds=z['compiler_seconds'],process_peak_rss=z['peak_rss_bytes'],
       run_seconds=after-start,serialize_and_verify_seconds=valid-after,save_seconds=end-valid,
       virtual_steps=state['calls'],baseline_reroutes=z['reroutes'],
       virtual_reroutes=sum(a['packing']['stats']['reroutes'] for t in q for a in t['arms'].values()),
       **stats,**{'time_'+k:v for k,v in state['times'].items()})

WORKER=None
def work(c,s,attempt):
    global ALLOW,WORKER
    READS.clear()
    if WORKER is None:sys.addaudithook(watch)
    ALLOW={p.resolve()for p in [QNN,A/'preprocessing.csv',Path(c['input'])]}
    try:
        if WORKER is None:WORKER=guard(s['stage'],'worker')
        result=[one(c,s,attempt,mode,j,WORKER)for j,mode in enumerate(s['order'])]
        check(READS<={str(p)for p in ALLOW}and str(Path(c['input']).resolve())in READS,'read guard')
        return dict(status='complete',runs=result,reads=sorted(READS))
    except Exception as exc:
        (attempt/'invalid.log').write_text(traceback.format_exc())
        return dict(status='invalid',error=str(exc))
    finally:ALLOW=None

engine.jobs=jobs
engine.do_run=work

def gate(stage):
    d=B/stage;v=read(d/'validation.json');m=signed(d/'manifest.json','manifest_id')
    check(v['passed'] and v['stage']==stage and v['validator_sha256']==sha(CODE/'parity_b.py'),'parity')
    check((v['conditions'],v['jobs'],v['events'],v['virtual_steps'])==SIZES[stage],'stage counts')
    lock=signed(d/'feature_lock.json','lock_id')
    check(lock['manifest_id']==m['manifest_id'] and m['protocol_id']==read(B/'protocol.json')['protocol_id'],'manifest')
    verify_files(lock['files'])
    for key,file in [('features','features'),('parity','parity'),('index','runs')]:
        check(sha(d/(file+'.csv'))==v[key+'_sha256'],'stage hash')
    return checksums([d/f for f in ('validation.json','parity.csv','feature_lock.json','manifest.json')])

def prepare(stage,workers,timeout,budget):
    pr=protocol();folder=B/stage
    check(not (folder/'manifest.json').exists(),'existing manifest')
    extra=gate('pilot')if stage=='main'else {}
    cases=read(B/'inputs.json')
    if stage=='pilot':
        cases=[dict(c,order=['OFF','AB','BA']) for c in cases if (c['seed'],c['layout']) in TEST]
    check(len(cases)==SIZES[stage][0] and 0<workers<=6 and 0<timeout<=budget,'phase')
    free=shutil.disk_usage('.').free
    check(free>2*2**30,'disk')
    m=dict(stage=stage,protocol_id=pr['protocol_id'],plan_sha256=sha(PLAN),cases=cases,workers=workers,
       parent_guard=guard(stage,'parent'),extra=extra,timeout_seconds=timeout,batch_budget_seconds=budget,free_bytes=free,frozen=now())
    m['manifest_id']=digest(m)
    save(folder/'manifest.json',m)
    print('Frozen',stage,m['manifest_id'],len(cases),'pairs/groups',flush=True)

def collect(stage,m):
    d=B/stage;records=[];failures=[];evidence=[];fx=[];cost=[];openlog=[]
    for c,s in jobs(m):
        folder=d/'runs'/s['run_id']
        for path in folder.glob('attempt-*/record.json'):
            tr=read(path)
            if tr['status']!='complete':failures.append(tr)
        x=engine.previous_result(folder,s,m['manifest_id'])if folder.exists()else None
        check(x and x['status']=='complete','incomplete group')
        inputs={Path(p).resolve() for p in x['reads']}
        check(inputs<={QNN.resolve(),(A/'preprocessing.csv').resolve(),Path(c['input']).resolve()}
            and Path(c['input']).resolve()in inputs,'access')
        openlog.append(dict(pair_id=c['pair_id'],attempt=x['attempt'],job_id=s['run_id'],paths=x['reads']))
        check([r['mode'] for r in x['runs']]==c['order'],'order of runs')
        inv=read(folder/f"attempt-{x['attempt']:03d}"/'invocation.json')
        arms={}
        for ix,r in enumerate(x['runs']):
            proof=read(r['guard_file'])
            check(r['run_id']==digest([s['run_id'],r['mode'],ix])[:24] and r['attempt']==x['attempt']and
               r['pid']==proof['pid']==inv['pid']and proof['role']=='worker'and proof['passed'] and
               proof['stage']==stage and r['pair_id']==c['pair_id'],'job id or guard')
            r['manifest_id']=m['manifest_id']
            arms[r['mode']]=r;records.append(r)
            z=rawrow(r)
            if r['mode']=='AB':
                for e in z['previews']:
                    fx.append(dict(**{k:c[k] for k in ('pair_id','block','seed','width','instance','layout')},
                      **{k:e[k] for k in ('event_id','ordinal','step')},**e['features']))
            for e in z['previews']:
                for a,v in e['arms'].items():
                    evidence.append(dict(run_id=r['run_id'],attempt=x['attempt'],event_id=e['event_id'],arm=a,sha256=digest(v)))
        off,on=arms['OFF'],arms['AB']
        n=on['targets']-1
        delta=on['compiler_seconds']-off['compiler_seconds']
        cost.append(dict(pair_id=c['pair_id'],seed=c['seed'],block=c['block'],width=c['width'],layout=c['layout'],
            pid=on['pid'],attempt=x['attempt'],first=c['order'][0],n=n,OFF=off['compiler_seconds'],ON=on['compiler_seconds'],
            delta=delta,ratio=on['compiler_seconds']/off['compiler_seconds'],ms_per_event=1000*delta/n,
            extra_calls=on['virtual_steps'],reroutes=on['virtual_reroutes'],**{k:v for k,v in on.items()if k.startswith('time_')}))
    check((len(cost),len(records),len(fx),len(evidence))==SIZES[stage],'collection')
    check(len(set(x['event_id']for x in fx))==len(fx) and len(set(r['run_id'] for r in records))==len(records),'IDs')
    paths=[]
    for name,tab,fields in [('features',fx,preview_b.HEADER),('runs',records,None),('branch_index',evidence,None),
                 ('cost',cost,None),('access',openlog,None),('failures',failures,['run_id','pair_id','stage','status','error','attempt'])]:
        path=d/(name+'.csv');paths.append(path)
        table(path,tab,fields)
    paths.extend([r['raw_file']for r in records]);paths.extend(r['guard_file']for r in records)
    obj=dict(files=checksums(paths),frozen=now(),manifest_id=m['manifest_id'],protocol_id=m['protocol_id'])
    save(d/'feature_lock.json',dict(obj,lock_id=digest(obj)))
    print('frozen features',stage,len(fx),'virtual steps',len(evidence),'earlier failed attempts',len(failures),flush=True)

def run(stage,resume):
    pr=protocol()
    d=B/stage;m=signed(d/'manifest.json','manifest_id')
    check(m['protocol_id']==pr['protocol_id']and not (d/'feature_lock.json').exists(),'drift or done')
    if stage=='main':check(m['extra']==gate('pilot'),'prior data drift')
    if resume:guard(stage,'resume_parent')
    with (d/'batch.lock').open('a')as f:
        fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        engine.execute_locked(d,m,resume)
        collect(stage,m)

def release(block):
    pr=protocol();gate('pilot');gate('main')
    dest=B/'learning';dest.mkdir(exist_ok=True)
    label=dest/(block+'_labels.csv')
    check(not label.exists(),'already released')
    if block=='NEW':
        seal=signed(B/'prediction_lock.json','lock_id')
        check(seal['predictions_sha256']==sha(B/'predictions.csv')and
              seal['train_lock_sha256']==sha(B/'models/train_lock.json')and
              seal['feature_sha256']==sha(dest/'NEW.csv') and seal['model_sha256']==sha(B/'models/fit.json')
              and len(rows(B/'predictions.csv'))==1916*15,'NEW still locked')
    else:
        check(not (B/'prediction_lock.json').exists()and not (dest/'NEW_labels.csv').exists(),'selection order')
        allf=rows(B/'main/features.csv')
        for kind,n in [('D',1819),('NEW',1916)]:
            data=[r for r in allf if r['block']==kind]
            check(len(data)==n,'feature split')
            table(dest/(kind+'.csv'),data,preview_b.HEADER)
    keys={(r['pair_id'],r['event_id'])for r in rows(dest/(block+'.csv'))}
    labs=[r for r in rows(OLD/'events.csv') if r['block']==block]
    check(len(labs)==len(keys)and keys=={(r['pair_id'],r['event_id'])for r in labs},'labels')
    table(label,labs,['pair_id','event_id','Y','T_A','T_BC','repeat'])
    save(dest/(block+'_release.json'),dict(time=now(),block=block,phase=sha(B/'main/feature_lock.json'),
       labels=sha(label),features=sha(dest/(block+'.csv')),pred_lock=sha(B/'prediction_lock.json')if block=='NEW'else None))
    print('labels released',block,len(labs),flush=True)

if __name__=='__main__':
    a=argparse.ArgumentParser()
    a.add_argument('action',choices=['freeze','start','resume','release','check'])
    a.add_argument('stage',nargs='?',choices=['pilot','main','D','NEW'])
    a.add_argument('--workers',type=int,default=6);a.add_argument('--timeout',type=int,default=480);a.add_argument('--budget',type=int,default=7200)
    opt=a.parse_args()
    if opt.action=='freeze':freeze()
    elif opt.action=='release':
        check(opt.stage in ('D','NEW'),'block');release(opt.stage)
    elif opt.action=='check':
        protocol();print(gate(opt.stage))
    else:
        check(opt.stage in SIZES,'stage')
        if opt.action=='start':prepare(opt.stage,opt.workers,opt.timeout,opt.budget)
        run(opt.stage,opt.action=='resume')
