"""Independently check stored schedules, interventions, archived controls and exact paired predictions."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from common_f import *
from run_f import load, jobs, BASEFIELDS
from verify_f import verify, audit_shadow
from policy_f import normalize
def normalized(d):
    return {k:v for k,v in d.items() if k!='shadow'}
def identical(a,b):
    fields=('identity','operations','criticalities','admission','packing','schedule','factory','makespan','reroutes',
            'drop_steps','supply_admission_blocks','scheduler_idle_admissions','defers','total_elapsed_steps')
    for f in fields:check(a[f]==b[f],f+' mismatch '+a['pair_id'])
    check([normalized(v) for v in a['decisions']]==[normalized(v) for v in b['decisions']],'decisions '+a['pair_id'])
def committed(obj,t):
    return [v['operation'] for v in obj['schedule'] if v['step']==t]
def align(a,b,idx):
    label=a['pair_id']
    if idx is None:
        identical(a,b)
        return dict(first_step=None,first_idx=None,state=None,original=None,actual=None,original_commit=None,actual_commit=None)
    u,v=a['decisions'][idx],b['decisions'][idx];t=u['step']
    for x,y in zip(a['decisions'][:idx],b['decisions'][:idx],strict=True):check(normalized(x)==normalized(y),'pre-choice '+label)
    check(u['chosen']!=v['chosen'] and u['drop_index']==0 and v['shadow']['fired'],'no intervention '+label)
    check(dict(normalized(u),chosen=v['chosen'])==normalized(v),'branch state '+label)
    for k in ('admission','packing','schedule'):
        check([e for e in a[k] if e['step']<t]==[e for e in b[k] if e['step']<t],'common prefix '+k)
    check(a['admission'][t]==b['admission'][t],'different reservations')
    prev,post=committed(a,t),committed(b,t)
    check(len(prev)==1 and len(post)==2 and set(prev)<set(post) and set(post)==set(v['shadow']['leaves']),'nonadditive')
    check(all(r in b['schedule'] for r in a['schedule'] if r['step']==t),'lost shareable path')
    return dict(first_step=t,first_idx=idx,state=u['common_state_id'],original=u['chosen'],actual=v['chosen'],
                original_commit=prev,actual_commit=post)
def validate_group(job):
    stage,c,rs,controls=job
    i=c['pair_id'];Z={};counts=Counter();checks=[];stats={};guardids=set()
    for row in rs:
        q=row['policy'];z=rawrow(row)
        check(normalize(z['policy'])==q and z['pair_id']==i and z['identity']==c['identity'],'mismatch '+i)
        a=verify(z,q,c);stats[q]=a
        if row['source']==stage:
            proof=read(row['guard_file']);inv=read(Path(row['raw_file']).with_name('invocation.json'))
            check(proof['role']=='worker' and proof['passed'] and proof['pid']==inv['pid'] and proof['stage']==stage,'worker guard')
            check(all(int(row[f])==a[f] for f in ('p3','eligible','corrections')),'counts')
            guardids.add(row['guard_file'])
        if q in controls:
            ref=controls[q]
            check(ref['run_id']!=row['run_id'],'reused schedule')
            identical(z,rawrow(ref))
            checks.append(dict(pair_id=i,policy=q,new_id=z['run_id'],against=ref['run_id'],matched=1))
        if c['cooldown']==2:
            check(all(len(d['active_routes'])==len(d['candidates'])==2 and d['candidates'][0]['conflict_count']==d['candidates'][1]['conflict_count'] for d in z['decisions'][1:]),'F2 suffix '+i)
            counts['f2_suffix']+=max(0,len(z['decisions'])-1)
        check(q not in Z,'duplicate');Z[q]=z
        counts.update({k:a[k] for k in ('operations','steps','drops')})
    check(set(Z)==set(policies(c)),i+' policy set')
    A,U,R=Z['KCL'],Z[ONCE],Z[REPEAT]
    # Baseline opportunities are read from actual commits; no scheduler is invoked.
    t_commits=defaultdict(set)
    for d in A['schedule']:t_commits[d['step']].add(d['operation'])
    first=None;ev=[];p3=0;triggers=0;gap=None
    for j,d in enumerate(A['decisions']):
        if d['drop_index'] or len(d['active_routes'])!=3:continue
        cells={u['operation']:set(map(tuple,u['route_cells']))for u in d['active_routes']}
        degree={a:sum(bool(x&y) for b,y in cells.items() if b!=a)for a,x in cells.items()}
        if sorted(degree.values())!=[1,1,2]:continue
        p3+=1;center=max(degree,key=degree.get)
        if center not in t_commits[d['step']] and len(t_commits[d['step']])==1:
            triggers+=1
            if first is None:
                first=j
                levels={u['operation']:u['criticality']for u in d['candidates']}
                gap=levels[center]-max(levels[o]for o in levels if o!=center)
    check(triggers==stats['KCL']['eligible'] and p3==stats['KCL']['p3'],'KCL opportunities')
    check(stats[ONCE]['corrections']==int(first is not None),'single count')
    for q in NEWPOL:
        obj=Z[q]
        for j,d in enumerate(obj['decisions']):
            sh=d['shadow']
            if not sh['p3']:continue
            ev.append(dict(pair_id=i,policy=q,step=d['step'],idx=j,state=d['common_state_id'],
               center=sh['center'],leaves=sh['leaves'],first=sh['first'],second=sh['second'],
               eligible=int(sh['eligible']),applied=int(sh['fired']),reason=sh['reason'],used_before=int(sh['used_before']),
               used_after=int(sh['used_after']),count=sh['corrections'],actual=d['chosen'],commit=committed(obj,d['step'])))
    ueligible=[j for j,d in enumerate(U['decisions']) if d['shadow']['eligible']]
    second=ueligible[1] if len(ueligible)>1 else None
    a1=align(A,U,first);a2=align(A,R,first);a3=align(U,R,second)
    check(a1==a2 and stats[REPEAT]['corrections']>=stats[ONCE]['corrections'],'first branch')
    if stage=='pilot':
        check(a1['first_step']==expected_pilot(c),'pilot predicted step')
        if i=='qaoa-32-s103200-compact-F1-080727c24e91':
            check(set(a1['actual_commit'])=={17,21} and a1['actual']==32 and a3['first_step']==142,'anchor')
        if i=='E3-c3_0010-96973b6948b896':check(set(a1['actual_commit'])=={9,25},'late')
    f2=[]
    if c['cooldown']==2:
        check(first in (None,0) and second is None,'F2 decision index')
        q='CKL' if first is not None else 'KCL'
        identical(U,Z[q]);identical(R,Z[q])
        f2.append(dict(pair_id=i,block=c['block'],trigger=int(first is not None),expected=q,matched=1,
            gain=A['makespan']-R['makespan'],suffix=counts['f2_suffix']))
    div=dict(info(c),KCL_p3=p3,KCL_eligible=triggers,once_eligible=len(ueligible),
        repeat_count=stats[REPEAT]['corrections'],gap_at_first=gap,**a1,**{'next_'+k:v for k,v in a3.items()})
    return div,ev,f2,checks,counts,guardids
def main(stage,workers):
    m=load(stage);folder=F/stage
    index=rows(folder/'runs.csv');controls=defaultdict(dict);groups=defaultdict(list)
    check(len(index)==m['expected_jobs']==len({r['run_id'] for r in index}),'coverage')
    for (c,s),r in zip(jobs(m),index,strict=True):
        check(r['manifest_id']==m['manifest_id'] and r['run_id']==s['run_id'] and r['policy']==s['policy'] and r['pair_id']==c['pair_id'],'ID')
        groups[c['pair_id']].append(r)
    if stage!='new':
        for r in rows(F/'reference_links.csv'):
            k=r['pair_id']
            if stage=='prior':groups[k].append(r)
            elif k in groups:controls[k][r['policy']]=r
        if stage=='prior':
            for r in rows(F/'pilot/runs.csv'):
                if r['policy'] in NEWPOL:controls[r['pair_id']][r['policy']]=r
    tasks=[(stage,c,groups[c['pair_id']],controls[c['pair_id']])for c in m['cases']]
    div=[];ev=[];f2=[];control=[];counts=Counter();guards=set()
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for d,e,g,h,v,t in pool.map(validate_group,tasks,chunksize=2):
            div.append(d);ev.extend(e);f2.extend(g);control.extend(h);counts.update(v);guards.update(t)
    check(len(control)=={'pilot':72,'prior':40,'new':0}[stage],'controls')
    triggered=Counter(r['block']+'-'+r['supply'] for r in div if r['state'] is not None)
    if stage=='pilot':
        check(sum(triggered.values())==7 and len(div)==20,'pilot totals')
    if stage=='prior':
        check(triggered=={'D-F1':121,'E3-F1':459,'E3-F2':252,'E3t-F1':2},'reference predictions')
        check(sum(r['gap_at_first']==0 for r in div if r['block']=='D')==64,'D ties')
        check(Counter(r['gain'] for r in f2 if r['block']=='E3')=={0:461,1:126,2:22,3:7,-1:8},'F2 distribution')
    table(folder/'divergence.csv',div);table(folder/'opportunities.csv',ev);table(folder/'f2_checks.csv',f2)
    if control:table(folder/'control_matches.csv',control)
    result=dict(stage=stage,passed=True,manifest_id=m['manifest_id'],jobs=len(index),references=sum(len(a)for a in groups.values())-len(index),
        conditions=len(div),triggers=triggered,matched_controls=len(control),f2_equivalent=len(f2),verified_totals_including_references=counts,
        attempts=Counter(r['attempt']for r in index),worker_guard_count=len(guards),guards=sorted(guards),
        index_sha256=sha(folder/'runs.csv'),validator_sha256=sha(CODE/'validate_f.py'),
        peak_rss_bytes=max(int(r['peak_rss_bytes']) for r in index),max_worker_seconds=max(float(r['worker_seconds']) for r in index))
    save(folder/'validation.json',result)
    print(stage,dict(result,guards=len(guards)),flush=True)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('stage',choices=['pilot','prior','new']);p.add_argument('--workers',type=int,default=5)
    a=p.parse_args();main(a.stage,a.workers)
