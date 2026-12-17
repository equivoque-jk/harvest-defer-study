"""Re-evaluate G2 decisions and compare the full common prefix with archived G0."""
import argparse,json
from concurrent.futures import ProcessPoolExecutor
from run_g2 import (OUT,G,SIZES,CODE,load,check,sha,save,read,rows,table,rawrow,now,
                    jobs,Counter,defaultdict,allow,Path,ANCHORS,g)
from validate_g import same,pair,detect
from verify_g import verify

def validate_group(item):
    stage, seq, origin, first, refs, batch=item
    a=rawrow(origin);c0=batch[0][0];key=(c0['seed'],c0['layout'])
    detect(c0,a,seq)
    totals=Counter();links=[];div=[];guards=set()
    local=None
    for c,s,r in batch:
        t=c['target']
        allow(stage,t,seq,key)
        z=rawrow(r)
        check(all(z[k]==v for k,v in s.items()) and r['source_run_id']==origin['source_run_id']
              and r['baseline_run_id']==a['run_id'] and z['identity']==c['identity'],'control mismatch')
        proof=read(r['guard_file']);p=Path(r['raw_file'])
        inv=read(p.with_name('invocation.json'));rec=read(p.with_name('record.json'))
        check(proof['passed'] and proof['pid']==inv['pid'] and proof['stage']==stage and proof['role']=='worker'
              and rec['raw_sha256']==r['raw_sha256'] and inv['manifest_id']==rec['manifest_id']==r['manifest_id']
              and all(inv[k]==rec[k]==v for k,v in s.items()),'attempt/guard linkage')
        guards.add(r['guard_file'])
        stats=verify(z,c,t)
        check(all(int(r[k])==stats[k]for k in g.COUNTS),'raw counters')
        totals.update(stats);totals['jobs']+=1
        if not t:
            check(stage=='pilot' and local is None,'unexpected baseline')
            local=z
            same(a,z,diag=True)
            ref=origin
        else:
            check(int(r['ordinal'])==t['ordinal'] and t['center']==int(r['center']) and json.loads(r['leaves'])==t['leaves']
                  and int(r['step'])==t['step'] and int(r['idx'])==t['idx'],'target metadata')
            delta=pair(a,z,t)
            if stage=='pilot':
                check(local is not None,'local pilot arm')
                pair(local,z,t)
            div.append(dict(delta,ordinal=t['ordinal'],pilot_baseline_run_id=r['pilot_baseline_run_id']))
            ref=first if t['ordinal']==1 else refs.get(t['event_id'])
            if key==(103200,'compact') and t['ordinal']==2:
                check((t['step'],t['idx'],t['center'],t['leaves'],t['corrections_before'])==(21,15,23,[49,53],1)
                      and z['makespan']==315 and ref is not None,'G pilot anchor')
                check([x['operation'] for x in z['schedule']if x['step']==11]==[24]
                      and {x['operation']for x in z['schedule']if x['step']==12}=={17,21}
                      and any(x['step']==12 and x['shadow']['fired']for x in z['decisions']),'early path')
        check(r['pilot_baseline_run_id']==(local['run_id']if stage=='pilot'else ''),'pilot baseline')
        if ref is not None:
            same(z,rawrow(ref),diag=True)
            links.append(dict(pair_id=r['pair_id'],arm=r['arm'],event_id=r['event_id'],
                        run_id=r['run_id'],reference_id=ref['run_id'],reference_stage=ref['stage']))
        if stage=='pilot' and (not t or t['ordinal']==1):
            check(z['makespan']==ANCHORS[key][0 if not t else 1],'pilot timing')
    return totals,links,div,guards

def validate(stage,workers):
    m=load(stage);d=OUT/stage;grid=g.grid()
    recorded=rows(d/'runs.csv')
    check(len(recorded)==m['expected_jobs']==len({x['run_id']for x in recorded})and not rows(d/'failures.csv'),'coverage')
    phase=G/'pilot'if stage=='pilot'else OUT/'pilot'
    refs=defaultdict(dict)
    for r in rows(phase/'runs.csv'):
        if r['arm']=='BC':refs[r['pair_id']][r['event_id']]=r
    base={r['pair_id']:r for r in rows(G/'G0/runs.csv')}
    first={r['pair_id']:r for r in rows(G/'G1/runs.csv')}
    batches=defaultdict(list)
    for (c,s),r in zip(jobs(m),recorded,strict=True):
        check(m['manifest_id']==r['manifest_id'] and all(r[k]==s[k]for k in ('event_id','arm','pair_id','run_id')),'signed job')
        batches[r['pair_id']].append((c,s,r))
    check(len(batches)==SIZES[stage][0],'group count')
    tasks=[(stage,grid['events'][k],base[k],first[k],refs[k],group)for k,group in batches.items()]
    totals=Counter();links=[];div=[];guards=set()
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for counts,joined,diff,guard in pool.map(validate_group,tasks):
            totals.update(counts);links.extend(joined);div.extend(diff);guards.update(guard)
    check(totals['jobs']==len(recorded) and totals['interventions']==len(div)==len({x['event_id'] for x in div}),'single change')
    if stage=='pilot':
        check(len(div)==20 and len(links)==11 and sum(v['ordinal']==1 for v in div)==5,'pilot convergence')
    else:
        check(len(div)==3735 and len(links)==15 and {x['event_id']for x in div}=={x['event_id']for x in rows(OUT/'targets.csv')},'main controls')
    table(d/'divergence.csv',div)
    table(d/'matches.csv',links)
    signed_files=[d/'runs.csv',d/'divergence.csv',d/'matches.csv',d/'manifest.json',*[Path(r['raw_file'])for r in recorded]]
    result=dict(stage=stage,passed=True,checked=now(),manifest_id=m['manifest_id'],totals=totals,
       protocol_id=m['protocol_id'],worker_guards=sorted(guards),pilot_matches=len(links),index_sha256=sha(d/'runs.csv'),
       checksums={str(p):sha(p)for p in signed_files},validator_sha256=sha(CODE/'validate_g2.py'),
       attempts=Counter(r['attempt']for r in recorded),peak_rss_bytes=max(int(r['peak_rss_bytes']) for r in recorded),
       max_worker_seconds=max(float(r['worker_seconds'])for r in recorded))
    save(d/'validation.json',result)
    print({k:v for k,v in result.items()if k not in ('checksums','worker_guards')},flush=True)

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('stage',choices=SIZES);p.add_argument('--workers',type=int,default=4)
    args=p.parse_args();validate(args.stage,args.workers)
