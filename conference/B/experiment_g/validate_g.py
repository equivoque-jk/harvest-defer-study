"""Check replay, independent G event detection, same-state intervention and noninterference."""
from run_g import *
from concurrent.futures import ProcessPoolExecutor
def plain(d):
    return {k:v for k,v in d.items() if k!='shadow'}
def same(a,b,*,shadow=True,diag=False):
    for name in ('identity','criticalities','operations','admission','packing','schedule','factory','makespan','total_elapsed_steps','drop_steps','reroutes','defers'):
        check(a[name]==b[name],name+' '+a['pair_id'])
    if shadow:check(a['decisions']==b['decisions'],'decisions '+a['pair_id'])
    else:check(list(map(plain,a['decisions']))==list(map(plain,b['decisions'])),'policy controls '+a['pair_id'])
    if diag:check(a['g']==b['g'],'edge parity')
def done(z,t):return [b['operation']for b in z['schedule'] if b['step']==t]
def detect(c,a,expected):
    """Compare each pre-drop flag to actual completion and archived event identities, all P3 steps."""
    found=[];m=defaultdict(list);p3=0
    for op in a['schedule']:m[op['step']].append(op['operation'])
    for rec in a['g']['first']:
        step=rec['step'];idx=rec['idx']
        d=a['decisions'][idx]
        paths={u['operation']:set(map(tuple,u['route_cells'])) for u in d['active_routes']}
        degrees={j:sum(not v.isdisjoint(w) for h,w in paths.items()if h!=j)for j,v in paths.items()}
        isp=sorted(degrees.values())==[1,1,2]
        check(isp==rec['p3'],'independent P3')
        p3+=int(isp)
        actual=isp and m[step]==[max(degrees,key=degrees.get)]
        check(rec['qualifies']==actual,'false positive/negative')
        if not actual:continue
        x=expected[len(found)]
        check(d['common_state_id']==x['state'] and idx==x['idx'] and step==x['step']
          and x['source_run_id']==c['source_run_id'] and x['center']==rec['center'] and rec['leaves']==x['leaves']
          and x['corrections_before']==rec['corrections_before'] and x['baseline_commit']==m[step]
          and x['baseline_drops']==[u['chosen']for u in a['decisions'][idx:idx+2]]
          and x['scores']==[[k['operation'],k['criticality'],k['conflict_count'],k['route_size']]for k in d['candidates']],
          'archived event alignment')
        check(x['event_id']==digest([c['pair_id'],c['source_run_id'],step,idx,d['common_state_id']]),'event key')
        found.append(dict(pair_id=c['pair_id'],event_id=x['event_id'],step=step,idx=idx,ordinal=len(found)+1,
            state=x['state'],pre_edges_digest=digest(rec['routes']),corrections_before=rec['corrections_before']))
    check(len(found)==len(expected),'unseen events')
    return found,p3
def pair(a,b,t):
    step=t['step'];idx=t['idx'];center=t['center'];leaves=set(t['leaves'])
    check(a['pair_id']==b['pair_id'] and a['identity']==b['identity'] and a['operations']==b['operations'] and
          a['criticalities']==b['criticalities'],'inputs')
    check(a['admission'][:step+1]==b['admission'][:step+1] and a['decisions'][:idx]==b['decisions'][:idx],'history')
    for k in ('packing','schedule'):
        check([r for r in a[k]if r['step']<step]==[r for r in b[k]if r['step']<step],'prefix '+k)
    left=a['decisions'][idx];right=b['decisions'][idx]
    check(dict(left,chosen=center)==right and left['common_state_id']==t['state'] and left['drop_index']==0,'virtual state')
    p=[r for r in a['g']['first'] if r['idx']<=idx]
    q=[r for r in b['g']['first'] if r['idx']<=idx]
    check(p[:-1]==q[:-1] and dict(p[-1],forced=True)==q[-1] and p[-1]['idx']==idx and
          p[-1]['corrections_before']==t['corrections_before'],'pre-route parity')
    check([r['chosen']for r in a['decisions']if r['step']==step]==t['baseline_drops']
          and [r['chosen']for r in b['decisions']if r['step']==step]==[center]
          and done(a,step)==[center] and set(done(b,step))==leaves,'physical BC exchange')
    check(not right['shadow']['eligible'] and not right['shadow']['fired'] and
          right['shadow']['corrections']==t['corrections_before'],'F count')
    check(a['g']['interventions']==0 and b['g']['interventions']==1,'single G change')
    pa,pb=[next(r for r in z['packing'] if r['step']==step)for z in (a,b)]
    check([(r['operation'],r['terminals'])for r in pa['routes']]==[(r['operation'],r['terminals'])for r in pb['routes']],'reservations')
    return dict(pair_id=a['pair_id'],event_id=t['event_id'],step=step,idx=idx,common_state_id=t['state'],center=center,
      leaves=t['leaves'],F_before=t['corrections_before'],pre_edges_digest=digest(q[-1]['routes']),
      baseline_run_id=a['run_id'],alternative_run_id=b['run_id'],T_A=a['makespan'],T_BC=b['makespan'],Y=a['makespan']-b['makespan'])
def validate_one(job):
    stage,items,source,events,control,pilot,matched=job
    totals=Counter();guards=set();found=[];links=[];diffs=[];eq=[]
    for c,s,r in items:
        k=c['pair_id'];target=c['target']
        z=rawrow(r)
        check(r['source_run_id']==source['run_id'] and all(z[v]==s[v]for v in s),'execution ID')
        stats=verify(z,c,target);totals.update(stats);totals['jobs']+=1
        check(all(int(r[f])==stats[f] for f in COUNTS),'counts')
        proof=read(r['guard_file']);inv=read(Path(r['raw_file']).with_name('invocation.json'))
        check(proof['passed'] and inv['pid']==proof['pid'] and proof['role']=='worker' and proof['stage']==stage,'worker')
        guards.add(r['guard_file'])
        if not target:
            base=z
            same(base,rawrow(source))
            found,p3=detect(c,base,events)
            check(stats['targets']==len(found) and p3==stats['p3'],'P3 totals')
            totals['matched_F']+=1
            if found:totals['ever']+=1
            if len(found)>1:totals['multiple']+=1
            if c['cooldown']==2 and events:
                same(base,rawrow(control['KCL']),shadow=False)
        else:
            if stage=='G1':
                base=rawrow(control['A'])
                check(target==events[0] and target['ordinal']==1,'not first event')
            check(r['baseline_run_id']==base['run_id'],'baseline reference')
            result=pair(base,z,target);diffs.append(result)
            if c['cooldown']==2 or matched:
                if c['cooldown']==2:check(target['idx']==0,'F2')
                same(z,rawrow(control['CKL']),shadow=False)
                eq.append(dict(result,block=c['block'],test='F2' if c['cooldown']==2 else 'E3t',
                           mode=c.get('mode'),a=c.get('a'),CKL_run_id=control['CKL']['run_id']))
        if (r['arm'],r['event_id']) in pilot:
            ref=pilot[r['arm'],r['event_id']]
            same(z,rawrow(ref),diag=True)
            links.append(dict(pair_id=k,arm=r['arm'],event_id=s['event_id'],run_id=s['run_id'],pilot_run_id=ref['run_id']))
    return totals,guards,found,links,diffs,eq
def validate(stage,workers):
    m=load(stage);d=G/stage;g=grid()
    recorded=rows(d/'runs.csv')
    check(len(recorded)==len({r['run_id']for r in recorded})==m['expected_jobs'] and not rows(d/'failures.csv'),'coverage')
    jobs_by=defaultdict(list);ctrl=defaultdict(dict);pp=defaultdict(dict)
    for (c,s),r in zip(jobs(m),recorded,strict=True):
        check(r['manifest_id']==m['manifest_id'] and all(s[k]==r[k]for k in ('pair_id','run_id','arm','event_id')),'signed job')
        jobs_by[c['pair_id']].append((c,s,r))
    links={a['pair_id']:a for a in rows(G/'reference_links.csv')}
    paired={r[t]for r in rows(BASE/'E/e3_tail/matched.csv') if r['metric']=='P1' and r['both_strict']=='1' for t in ('parallel_id','serial_id')}
    check(len(paired)==30,'E3t')
    for r in rows(F/'runs.csv'):
        if r['policy'] in ('KCL','CKL'):ctrl[r['pair_id']][r['policy']]=r
    if stage=='G1':
        for r in rows(G/'G0/runs.csv'):ctrl[r['pair_id']]['A']=r
    if stage!='pilot':
        for r in rows(G/'pilot/runs.csv'):pp[r['pair_id']][r['arm'],r['event_id']]=r
    tasks=[(stage,ww,links[k],g['events'][k],ctrl[k],pp[k],k in paired)for k,ww in jobs_by.items()]
    totals=Counter();guards=set();found=[];checks=[];diffs=[];eq=[]
    with ProcessPoolExecutor(max_workers=workers)as pool:
        for a,b,h,x,y,v in pool.map(validate_one,tasks,chunksize=3):
            totals.update(a);guards.update(b);found.extend(h);checks.extend(x);diffs.extend(y);eq.extend(v)
    check(len(checks)=={'pilot':0,'G0':14,'G1':13}[stage],'pilot controls')
    f2=Counter(v['Y']for v in eq if v['test']=='F2')
    syn=Counter((v['mode'],v['a'],v['Y']) for v in eq if v['test']=='E3t')
    check(totals['jobs']==len(recorded) and totals['interventions']==len(diffs),'jobs/interventions')
    if stage=='G0':
        check(totals['matched_F']==2008 and totals['ever']==1033 and totals['multiple']==520 and
              len(found)==len({x['event_id'] for x in found})==6150,'G0 targets')
    else:
        if stage=='pilot':
            check(len(diffs)==14 and totals['matched_F']==14 and totals['ever']==13 and f2=={0:1,-1:2,1:1},'pilot controls')
            check(len({x['pair_id'] for x in diffs})==13,'pilot targets')
        else:
            check(len(diffs)==1033 and len({x['pair_id']for x in diffs})==1033 and f2=={0:146,1:126,-1:8},'G1 F2')
            for key,want in [('D',{1:2,0:1}),('NEW',{-1:1}),('E3',{1:124,0:145,-1:7})]:
                check(Counter(v['Y']for v in eq if v['test']=='F2' and v['block']==key)==want,key)
        n=1 if stage=='pilot' else 5
        check(syn=={(mode,a,(-1 if mode=='parallel' else (9-a)//2)):n for mode in ('parallel','serial') for a in (7,9,11)},'E3t signs')
    for name,x in [('detected',found),('pilot_matches',checks),('divergence',diffs),('equivalence',eq)]:
        if x:table(d/(name+'.csv'),x)
    result=dict(stage=stage,passed=True,manifest_id=m['manifest_id'],validator_sha256=sha(CODE/'validate_g.py'),index_sha256=sha(d/'runs.csv'),
      attempts=Counter(r['attempt']for r in recorded),totals=totals,worker_guards=sorted(guards),pilot_matches=len(checks),
      false_positive=0,false_negative=0,equivalences=len(eq),F2=dict(f2),E3t=sum(syn.values()),
      peak_rss_bytes=max(int(r['peak_rss_bytes'])for r in recorded),max_worker_seconds=max(float(r['worker_seconds'])for r in recorded))
    save(d/'validation.json',result);print(dict(result,worker_guards=len(guards)),flush=True)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('stage',choices=PHASES);p.add_argument('--workers',type=int,default=5)
    a=p.parse_args();validate(a.stage,a.workers)
