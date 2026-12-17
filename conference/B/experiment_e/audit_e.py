"""Cross-check raw schedules, paired analyses and E3t controls without running the scheduler."""
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean, median
import gzip, json
from common_e import ROOT, SRC, PLAN, read, check, file_sha, table, loadcsv, save
from run_e import grid, load, jobs

def csv(name):
    return loadcsv(ROOT / (name+'.csv'))

def audit():
    g=grid()
    m=load('main')
    pilot=load('pilot')
    v=read(ROOT/'validation.json')
    check(m['cases']==g['cases'] and g['grid_id']==m['grid_id'] and
          g['screen_rules']==file_sha(ROOT/'e0/screen_rules.md') and
          file_sha(PLAN)==read(ROOT/'e0/search.json')['plan_sha256'],'freeze')
    cases={r['pair_id']:r for r in m['cases']}
    main=csv('runs')
    check(v['passed'] and file_sha(ROOT/'runs.csv')==v['run_index_sha256']
          and v['manifest_id']==m['manifest_id'] and not csv('failures'),'run index')
    ids={r['run_id'] for r in main}
    check(len(main)==len(ids)==8736 and ids.isdisjoint(r['run_id'] for r in csv('pilot/runs')),'ID reuse')
    check(len(cases)==len({(x['identity']['dag_sha256'],x['layout'],x['supply'],x['ports']) for x in cases.values()})==2148,'duplicate input')
    check(len(csv('pilot/control_matches'))==56 and len(csv('control_matches'))==60
          and len(pilot['cases'])==14,'pilot coverage')
    trials=csv('e0/trials')
    eligibility=csv('e0/eligibility')
    check({v['id'] for v in trials if v['selected']=='1'}=={c['template'] for c in cases.values()}
        and len(trials)==8072 and {v['pair_id'] for v in eligibility if v['selected']=='1'}==set(cases),'E0')
    times=defaultdict(dict)
    states={}
    totals=Counter()
    F2=Counter()
    for r,(c,s) in zip(main,jobs(m),strict=True):
        i,p=r['pair_id'],r['policy']
        fp=Path(r['raw_file'])
        check(s['run_id']==r['run_id'] and r['manifest_id']==m['manifest_id'] and s['policy']==p
              and i==c['pair_id'] and p not in times[i] and r['attempt']=='1' and r['status']=='complete'
              and r['initial_signature']==c['expected_signature'] and file_sha(fp)==r['raw_sha256'],r['run_id'])
        with gzip.open(fp) as f:
            z=json.load(f)
        t=int(r['makespan'])
        ops=z['schedule']
        dec=z['decisions']
        check(all(z[k]==r[k] for k in ('run_id','pair_id','policy','status')) and z['identity']==c['identity']
            and t==z['makespan']==1+max(x['step'] for x in ops)
            and t>0 and len(ops)==len(set(x['operation'] for x in ops))==sum(c['lengths'])
            and len(dec)==int(r['defers']) and len(set(x['step'] for x in dec))==int(r['drop_steps']),'time or counts')
        check([x['operation'] for x in ops if x['step']==0]==json.loads(r['first_commit']) and
              dec[0]['chosen']==int(r['first_drop']),'first commit')
        start=(z['admission'][0],dec[0]['active_routes'],dec[0]['candidates'])
        check(states.setdefault(i,start)==start,'common decision')
        if c['cooldown']==2:
            F2['runs']+=1
            F2['after_first']+=len(dec)-1
            for d in dec[1:]:
                q=d['candidates']
                check(len(q)==2 and q[0]['conflict_count']==q[1]['conflict_count'],'F2 C distinguishes')
        totals.update(operations=len(ops),steps=t,drops=len(dec))
        times[i][p]=t
    check(all(v['totals'][k]==n for k,n in totals.items()) and len(states)==len(cases),'validation totals')
    table(ROOT/'makespans.csv',[{**{k:c.get(k) for k in ('pair_id','template','block','layout','supply','ports','topology','mode','gap','repeat','lengths','slack','tier','proposal')},
        **{p:times[i].get(p) for p in ('O','K','C','L','KL','CL','N','KC','CK','KCL','CKL')}} for i,c in cases.items()])
    groups=defaultdict(list)
    seen=set()
    for src in ('e1/contrasts','e2/contrasts','e3/contrasts','e3_tail/comparisons'):
        for x in csv(src):
            i=x['pair_id']
            c=cases[i]
            b=c['block']
            if b in ('E3','E3t'):
                label=x.get('metric',x.get('contrast'))
                a,z=('CK','KC') if label=='P0' else ('CKL','KCL')
                f,gain=([x['C_T'],x['K_T']] if b=='E3' else [x['T_C'],x['T_K']]),x['P']
            else:
                label=x['contrast']
                a,z=x['baseline'],x['variant']
                f,gain=[x['T_base'],x['T_variant']],x['gain']
            m1,m2=times[i][a],times[i][z]
            check(list(map(int,f))==[m1,m2] and int(gain)==m1-m2 and (i,a,z) not in seen,'contrast '+i)
            seen.add((i,a,z))
            stratum=(c['topology'] if b.startswith('E2') else c['tier']+'_'+c['mode'] if b=='E3t' else 'all')
            groups[b,c['supply'],stratum,label,a,z].append((i,m1-m2))
    check(len(seen)==5016 and len(groups)==48,'pair coverage')
    check(Counter(i for i,a,z in seen)=={i:7 if c['block'].startswith('E2') else 2 for i,c in cases.items()},'per-input coverage')
    summary=[]
    for (b,sup,st,k,a,z),rows in sorted(groups.items()):
        d=[u[1] for u in rows]
        summary.append(dict(block=b,supply=sup,stratum=st,contrast=k,baseline=a,variant=z,
            conditions=len(d),templates=len({cases[i]['template'] for i,_ in rows}),
            variant_wins=sum(n>0 for n in d),ties=d.count(0),baseline_wins=sum(n<0 for n in d),
            mean_Tbase_minus_Tvariant=mean(d),median=median(d),minimum=min(d),maximum=max(d)))
    table(ROOT/'summary.csv',summary)
    # Resolve the two arm IDs and reconstruct the predicted times from chain lengths.
    matched=csv('e3_tail/matched')
    cohort=set()
    controls=[]
    for x in matched:
        i,j=x['parallel_id'],x['serial_id']
        q,r=cases[i],cases[j]
        check(all(q[k]==r[k] for k in ('template','layout','supply','ports','lengths','heads','expected_signature','center','a','m')) and
              (q['mode'],r['mode'])==('parallel','serial') and q['tails']!=r['tails'] and x['both_strict']=='1','matched templates')
        check((i,j,x['metric']) not in cohort,'duplicate pair')
        cohort.add((i,j,x['metric']))
        a,l=q['a'],q['m']
        k,c=('KC','CK') if x['metric']=='P0' else ('KCL','CKL')
        for pid,h in ((i,l),(j,2*l-1)):
            check((times[pid][k],times[pid][c])==(max(a,h+1),max(a+1,h)),'tail prediction')
        if x['metric']=='P1':
            controls.append(dict(template=q['template'],layout=q['layout'],center=q['center'],a=a,m=l,
              same_center_support=int(q['tails'][q['center']]==r['tails'][r['center']]),heads=q['heads'],
              parallel_tails=q['tails'],serial_tails=r['tails'],parallel_id=i,serial_id=j,
              P_parallel=times[i][c]-times[i][k],P_serial=times[j][c]-times[j][k]))
    check(len(cohort)==30 and len(controls)==15 and len(set(t['template'] for t in controls))==5,'matched size')
    table(ROOT/'matched_supports.csv',controls)
    from timeline_e import main as draw_timeline
    draw_timeline()
    check(read(ROOT/'e1/validation.json')['passed'] and read(ROOT/'e2/checks.json')['passed']
          and read(ROOT/'d_review/review.json')['passed'] and read(ROOT/'e3_tail/summary.json')['matched_both_strict']==30,'analysis')
    files=[*SRC.glob('*.py'),*(ROOT/p for p in ['runs.csv','summary.csv','makespans.csv','matched_supports.csv','validation.json'])]
    for d in ('e1','e2','e3','e3_tail','d_review'):
        files.extend(p for p in (ROOT/d).iterdir() if p.is_file() and not p.name.startswith('.'))
    record=dict(passed=True,grid_id=m['grid_id'],manifest_id=m['manifest_id'],sources_verified=len(m['sources']),
        templates=len(set(c['expected_signature'] for c in cases.values())),conditions=len(cases),
        unique_dags=len({c['identity']['dag_sha256'] for c in cases.values()}),runs=len(main),totals=totals,
        first_states=len(states),contrasts=len(seen),summary_rows=len(summary),F2=F2,
        matched_P0_P1=len(cohort),matched_template_count=5,
        matched_unchanged_center_tails=sorted({x['template'] for x in controls if x['same_center_support']}))
    print(record,flush=True)
    save(ROOT/'audit.json',dict(record,sha256={str(f):file_sha(f) for f in sorted(files)}))
if __name__=='__main__':
    audit()
