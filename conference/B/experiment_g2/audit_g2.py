"""G2 independent read-back. Uses only the frozen records, Python stdlib and NumPy.

Invoke from conference/B after the G2 analysis. Only writes G2/audit.json.
"""
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from functools import cache
from pathlib import Path
import argparse
import csv
import gzip
import hashlib
import json
import math
import numpy as np

G = Path('results/followup/G')
R = G.parent/'G2'
PLAN = Path('plans/G2_qaoa_f1_followup_v2.md')
SOURCE_HASH = 'c01d3c4c400ad6bb9b063bbb9debe60b0ba85ecb8f4e6ca94022fcc26a833356'
PILOTS = {(103200, 'compact'): (11,21,72,308), (103214, 'spaced'): (34,169,188,296),
          (104000, 'spaced'): (13,23,282,466), (103220, 'compact'): (33,37,197,298),
          (104021, 'compact'): (6,7,274,488)}
STRATA = [('D',32), ('D',40), ('NEW',32), ('NEW',40)]


def check(ok, label):
    if not ok:
        raise ValueError(label)


def read(p):
    return json.loads(Path(p).read_bytes())


def rows(p):
    with Path(p).open(newline='') as f:
        return list(csv.DictReader(f))


def keyed(records, *keys):
    result = {}
    for r in records:
        k = tuple(r[field] for field in keys) if len(keys)>1 else r[keys[0]]
        check(k not in result, f'duplicate {k}')
        result[k] = r
    return result


def digest(value):
    blob = json.dumps(value, sort_keys=True, separators=(',',':'), allow_nan=False).encode()
    return hashlib.sha256(blob).hexdigest()


@cache
def sha(p):
    with Path(p).open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def signed(p, key='manifest_id'):
    obj = read(p)
    check(obj[key] == digest({k:v for k,v in obj.items() if k!=key}), f'signature {p}')
    return obj


def close(a, b, label):
    check(math.isclose(float(a), float(b), abs_tol=1e-10, rel_tol=1e-11), f'{label}: {a} != {b}')


def source():
    check(sha(G/'manifest.json') == SOURCE_HASH, 'prior manifest')
    saved = read(G/'manifest.json')['sha256']
    for rel in ['audit.json','grid.json','source_events.csv','G0/detected.csv','pairs.csv',
                *(s+'/'+f for s in ('G0','G1','pilot') for f in ('runs.csv','manifest.json','validation.json'))]:
        check(sha(G/rel)==saved[str(G/rel)], rel)
    check(read(G/'audit.json')['passed'], 'prior audit')
    grid = signed(G/'grid.json','grid_id')
    for p,h in {**grid['sources'],**signed(G/'G0/manifest.json')['core']}.items():
        check(sha(p)==h, f'original dependency {p}')
    cs = keyed((c for c in grid['cases'] if c['family']=='qaoa' and c['supply']=='F1'), 'pair_id')
    ev = {i:grid['events'][i] for i in cs}
    for k in ('input','dag'):
        check(len({c['identity'][k+'_sha256'] for c in cs.values()})==80, 'unique circuits')
    by_seed = defaultdict(list)
    for i,c in cs.items():
        check(sha(c['input'])==c['identity']['input_sha256'] and c['cooldown']==1 and c['ports']==3, i)
        by_seed[c['block'],c['width'],c['seed']].append(c['layout'])
    expect = {(b,w, (103200 if w==32 else 104000) + (0 if b=='D' else 20) + j)
              for b,w in STRATA for j in range(20)}
    check(set(by_seed)==expect and all(sorted(z)==['compact','spaced'] for z in by_seed.values()), 'input panel')
    source_runs = {s: rows(G/s/'runs.csv') for s in ['G0','G1','pilot']}
    for s,records in source_runs.items():
        proof = read(G/s/'validation.json')
        check(proof['passed'] and proof['index_sha256']==sha(G/s/'runs.csv'), f'prior proof {s}')
        for r in records:
            if r['pair_id'] in cs:
                check(saved[r['raw_file']]==r['raw_sha256'], 'prior raw index')
    rng = {r['run_id'] for rr in source_runs.values() for r in rr}
    base,first = (keyed((r for r in source_runs[s] if r['pair_id'] in cs),'pair_id') for s in ('G0','G1'))
    old = [r for r in source_runs['pilot'] if r['pair_id'] in cs and r['step']=='21']
    check(len(old)==1 and old[0]['seed']=='103200' and old[0]['layout']=='compact', 'known pilot')
    detected = keyed(rows(G/'G0/detected.csv'), 'event_id')
    links = keyed(rows(G/'pairs.csv'), 'pair_id')
    targets, pilot = {}, {}
    for i,c in cs.items():
        seq = ev[i]
        check(len(seq)>=7 and first[i]['event_id']==seq[0]['event_id'] and
              first[i]['baseline_run_id']==base[i]['run_id']==links[i]['baseline_run_id'] and
              first[i]['run_id']==links[i]['alternative_run_id'] and
              int(links[i]['Y'])==int(base[i]['makespan'])-int(first[i]['makespan']), i)
        for j,e in enumerate(seq,1):
            eid=e['event_id']
            check(eid==digest([i,base[i]['source_run_id'],e['step'],e['idx'],e['state']]) and
                  e['source_run_id']==base[i]['source_run_id'] and e['ordinal']==j and
                  detected[eid]['pair_id']==i and all(str(e[k])==detected[eid][k]
                    for k in ('state','step','idx','ordinal','corrections_before')), f'address {eid}')
            if j>1:
                targets[i,eid]=e
        key = c['seed'],c['layout']
        if key in PILOTS:
            sel = [seq[0],seq[1],seq[len(seq)//2],seq[-1]]
            check(tuple(x['step'] for x in sel)==PILOTS[key], 'pilot targets')
            pilot[i,'baseline']=None
            pilot.update({(i,x['event_id']):x for x in sel})
    check(len(pilot)==25 and len(targets)==len({eid for i,eid in targets})==3735 and
          len(pilot.keys() & targets.keys())==15 and
          Counter((cs[i]['block'],cs[i]['width']) for i,eid in targets)==dict(zip(STRATA,[628,1191,667,1249])),
          'G2 target coverage')
    return cs,ev,base,first,old[0],detected,rng,pilot,targets


@cache
def guard(p, stage, role):
    g = read(p)
    check(g['passed'] and g['stage']==stage and g['role']==role and g['instance']=='qnn-12' and
          (g['a0_operations'],g['removed'],g['a1_operations'])==(96,24,72) and
          sha('results/expanded/main/inputs/qnn-12.qpy')==g['input_sha256'] and
          g['a1_dag_sha256']=='e297e4bdb9b0f6bd44a4a226a8769e1f26d446ae987eed262e8643166ad14445' and
          g['a1_structural_sha256']=='668673932a1afd1a07f378acf315eb5a2f371eb7a2b0aff6e9f752b9f0ec4c8e', p)
    return g['pid']


def attempt(r, stage, mid, used):
    i,arm,eid=r['pair_id'],r['arm'],r['event_id']
    rid=digest([mid,stage,i,arm,eid,0])[:24]
    check(rid==r['run_id'] and rid not in used and r['stage']==stage and r['status']=='complete'
          and r['policy']=='KCL-P3' and r['manifest_id']==mid, f'run {rid}')
    used.add(rid)
    path=Path(r['raw_file'])
    record,inv=read(path.with_name('record.json')),read(path.with_name('invocation.json'))
    check(all(r[k]==record[k]==inv[k] for k in ('manifest_id','pair_id','arm','run_id','event_id','policy'))
          and all(r[k]==str(record[k]) for k in ('attempt','status','raw_sha256','makespan','guard_file'))
          and guard(r['guard_file'],stage,'worker')==inv['pid'], f'attempt {rid}')


def stage_index(stage, exp, cs, base, used, protocol):
    folder=R/stage
    m=signed(folder/'manifest.json')
    proof=read(folder/'validation.json')
    mid=m['manifest_id']
    check(m['stage']==stage and m['protocol_id']==protocol['protocol_id'] and
          m['plan_sha256']==sha(PLAN) and m['expected_jobs']==len(exp) and
          proof['passed'] and proof['index_sha256']==sha(folder/'runs.csv') and proof['manifest_id']==mid,
          f'phase {stage}')
    check(m['core']==protocol['files'] and digest(m['cases'])==protocol['phases'][stage]
          and all(m[k]==protocol[k] for k in ('grid_id','environment','expansion','packer')), 'stage freeze')
    if stage=='main':
        check(m['extra'][str(R/'pilot/validation.json')]==sha(R/'pilot/validation.json') and
              all(sha(p)==h for p,h in m['extra'].items()),'pilot gate provenance')
    guard(m['parent_guard'],stage,'parent')
    have=set()
    for c in m['cases']:
        i=c['pair_id']
        check(all(c[k]==v for k,v in cs[i].items()), f'input {i}')
        for x in c['branches']:
            k=i,x['event_id'] if x else 'baseline'
            check(k in exp and k not in have and x==exp[k], f'branch {k}')
            have.add(k)
    records=keyed(rows(folder/'runs.csv'),'pair_id','event_id')
    check(records.keys()==have==exp.keys(), f'split {stage}')
    for (i,eid),r in records.items():
        target=exp[i,eid]
        attempt(r,stage,mid,used)
        check(r['source_run_id']==base[i]['source_run_id'] and r['baseline_run_id']==base[i]['run_id']
              and r['arm']==('BC' if target else 'A'), f'link {i}')
        if target:
            check(all(int(r[f])==target[f] for f in ('ordinal','step','idx','center')) and
                  json.loads(r['leaves'])==target['leaves'], f'row target {eid}')
        if stage=='pilot':
            check(r['pilot_baseline_run_id']==records[i,'baseline']['run_id'], 'pilot baseline')
    return records,dict(manifest_id=mid, jobs=len(records),workers=len({r['guard_file'] for r in records.values()}),
                        attempts=dict(Counter(r['attempt'] for r in records.values())))

def raw(r):
    blob=Path(r['raw_file']).read_bytes()
    check(hashlib.sha256(blob).hexdigest()==r['raw_sha256'], 'archive '+r['run_id'])
    z=json.loads(gzip.decompress(blob))
    n=len(z['operations'])
    poses={v['operation']:v['step'] for v in z['schedule']}
    check(all(z[k]==r[k] for k in ('run_id','pair_id','arm','event_id','policy','status')) and
          z['completed'] and z['status']=='complete' and len(poses)==len(z['schedule'])==n==
          z['num_nodes_total']==z['factory']['total_consumed'] and
          all(poses[p]<poses[op['id']] for op in z['operations'] for p in op['predecessors']) and
          max(poses.values())+1==z['makespan']==int(r['makespan'])==len(z['admission'])==z['total_elapsed_steps']
          and z['g']['interventions']==int(r['interventions'])==int(r['arm']=='BC'), r['run_id'])
    return z


def identical(a,b):
    for k in ('identity','operations','criticalities','admission','packing','schedule',
              'factory','decisions','makespan','g'):
        check(a[k]==b[k], f'replay mismatch {a["run_id"]} {k}')


def centers(z):
    commits=defaultdict(list)
    for row in z['schedule']:
        commits[row['step']].append(row['operation'])
    found=[]
    for j,d in enumerate(z['decisions']):
        if d['drop_index'] or len(d['active_routes'])!=3:
            continue
        nodes={r['operation']:set(map(tuple,r['route_cells'])) for r in d['active_routes']}
        deg={k:sum(not v.isdisjoint(w) for t,w in nodes.items() if k!=t) for k,v in nodes.items()}
        if sorted(deg.values())!=[1,1,2]:
            continue
        a=max(deg,key=deg.get)
        if commits[d['step']]!=[a]:
            continue
        b,c=[k for k in nodes if k!=a]
        levels=z['criticalities']
        gap=levels[str(a)]-max(levels[str(b)],levels[str(c)])
        overlap=len(nodes[a] & (nodes[b]|nodes[c]))
        found.append((j,d['step'],a,[b,c],d['common_state_id'],gap,overlap))
    return found


def branch(a,b,e):
    check(b['g']['target']==e and all(a[k]==b[k] for k in ('pair_id','identity','operations','criticalities')),
          'branch target')
    t,j=e['step'],e['idx']
    check(a['admission'][:t+1]==b['admission'][:t+1] and a['decisions'][:j]==b['decisions'][:j],
          'pre-drop history')
    for field in ('packing','schedule'):
        check([v for v in a[field] if v['step']<t]==[v for v in b[field] if v['step']<t],field+' prefix')
    left,right=a['decisions'][j],b['decisions'][j]
    check(left['step']==t and left['drop_index']==0 and left['common_state_id']==e['state'] and
          dict(left,chosen=e['center'])==right and not right['shadow']['fired'] and not right['shadow']['eligible']
          and right['shadow']['corrections']==e['corrections_before'], 'G decision')
    p=[v for v in a['g']['first'] if v['idx']<=j]
    q=[v for v in b['g']['first'] if v['idx']<=j]
    check(p[:-1]==q[:-1] and dict(p[-1],forced=True)==q[-1] and q[-1]['qualifies'] and
          q[-1]['corrections_before']==e['corrections_before'] and
          [v['idx'] for v in b['g']['first'] if v['forced']]==[j], 'single override')
    for z,drops,committed in ((a,e['baseline_drops'],[e['center']]),(b,[e['center']],e['leaves'])):
        check([u['chosen'] for u in z['decisions'] if u['step']==t]==drops and
              sorted(u['operation'] for u in z['schedule'] if u['step']==t)==sorted(committed),
              'actual drop and commitment')
    return digest(q[-1]['routes'])


def audit_pair(task):
    c,seq,b0,b1,old,pilot,main=task
    i=c['pair_id']
    a=raw(b0)
    check(a['identity']==c['identity'] and not any(d['forced'] for d in a['g']['first']), i)
    obs=centers(a)
    check([e['idx'] for e in seq]==[d['idx'] for d in a['g']['first'] if d['qualifies']], 'target index')
    first=raw(b1)
    branch(a,first,seq[0])
    if pilot:
        identical(a,raw(pilot['baseline']))
        identical(first,raw(pilot[seq[0]['event_id']]))
    first_y=a['makespan']-first['makespan']
    del first
    out=[]
    for e,(idx,t,center,leaves,state,gap,ca) in zip(seq,obs,strict=True):
        check([idx,t,center,leaves,state,gap]==[e[k] for k in ('idx','step','center','leaves','state','gap')]
              and ca==next(s[2] for s in e['scores'] if s[0]==center), 'baseline geometry')
        if e['ordinal']==1:
            continue
        eid=e['event_id']
        b=raw(main[eid])
        pre=branch(a,b,e)
        if eid in pilot:
            identical(b,raw(pilot[eid]))
        if eid==old['event_id']:
            identical(b,raw(old))
            check(a['makespan']==b['makespan']==315 and t==21, 'known control')
        out.append((a['makespan'],b['makespan'],pre,ca))
        del b
    return i,first_y,out


def matches(d,expected,tag):
    for k,v in expected.items():
        if isinstance(v,list):
            check(json.loads(d[k])==v,tag+' '+k)
        elif isinstance(v,str):
            check(d[k]==v,tag+' '+k)
        else:
            close(d[k],v,tag+' '+k)


def readback(tasks,det,old,workers):
    dv=keyed(rows(R/'main/divergence.csv'),'pair_id','event_id')
    tab=keyed(rows(R/'events.csv'),'pair_id','event_id')
    frozen=keyed(rows(R/'targets.csv'),'pair_id','event_id')
    check(len(dv)==3735 and dv.keys()==tab.keys()==frozen.keys(), 'result index')
    panel={}
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for n,(task,(i,first_y,out)) in enumerate(zip(tasks,pool.map(audit_pair,tasks),strict=True),1):
            c,seq,b0,b1,_,pilot,main=task
            check(i==c['pair_id'] and len(out)==len(seq)-1, 'pair length')
            ys=[]
            for j,(a,b,pre,ca) in enumerate(out,2):
                prev,x=seq[j-2],seq[j-1]
                eid=x['event_id']
                check(det[eid]['pre_edges_digest']==pre,'edge digest')
                y=a-b
                same=sorted(x['leaves'])==sorted(prev['leaves'])
                repeat=int(same and x['step']==prev['step']+1)
                known=int(eid==old['event_id'])
                common=dict(T_A=a,T_BC=b,Y=y,step=x['step'],idx=x['idx'],center=x['center'],leaves=x['leaves'],
                            baseline_run_id=b0['run_id'],alternative_run_id=main[eid]['run_id'],common_state_id=x['state'],
                            pre_edges_digest=pre,F_before=x['corrections_before'])
                matches(dv[i,eid],common,'divergence')
                checkcols=dict(common,ordinal=j,gap=x['gap'],c_A=ca,n=len(out),weight=1/(160*len(out)),
                               band=3*(j-2)//len(out),repeat=repeat,first_Y=first_y,known=known,
                               kappa_A=next(u[1] for u in x['scores'] if u[0]==x['center']),
                               remaining_A=a-x['step'],large_gap=int(x['gap']>=3),high_c=int(ca>=3),
                               outcome='BC' if y>0 else 'A' if y<0 else 'tie',
                               source_run_id=b0['source_run_id'], **{k:c[k] for k in ('instance','seed','width','block','layout')})
                matches(tab[i,eid],checkcols,'event')
                matches(frozen[i,eid],dict(ordinal=j,idx=x['idx'],step=x['step'],
                    pre_edges_digest=pre,baseline_run_id=b0['run_id'],n=len(out),
                    state=x['state'],band=checkcols['band'],gap=x['gap'],c_A=ca,repeated=repeat),'locked target')
                ys.append((y,repeat,known,x['gap']))
            panel[i]=c,first_y,ys
            if n%20==0:
                print(f'G2 raw verification {n}/{len(tasks)} conditions',flush=True)
    return panel

def condition(first_y, observed):
    n=len(observed)
    plus=sum(y>0 for y in observed)
    minus=sum(y<0 for y in observed)
    # Compute savings and regrets by normalising each A completion to zero.
    delta=sum(observed)/n
    floor=sum(min(0,-y) for y in observed)/n
    return dict(n=n,mean_Y=delta,first_Y=first_y,delta_first=delta-first_y,
                X=-floor,Z=-delta-floor,U_within=min(0,-delta)-floor,
                p_opposite=2*plus*minus/(n*(n-1)),reversal=int(plus*minus>0),
                second_Y=observed[0],last_Y=observed[-1])


def point(panel, skip=0):
    data={}
    tally=Counter()
    for i,(_,first_y,seq) in panel.items():
        ys=[r[0] for r in seq if not skip or not r[skip]]
        data[i]=condition(first_y,ys)
        tally.update((y>0)-(y<0) for y in ys)
    result={k:math.fsum(v[k] for v in data.values())/len(data) for k in next(iter(data.values())) if k!='n'}
    result['reversal_rate']=result.pop('reversal')
    result.update(events=tally.total(),conditions=len(panel),circuits=len({c['instance'] for c,f,s in panel.values()}),
                  BC_wins=tally[1],A_wins=tally[-1],ties=tally[0])
    result['U']=min(result['X'],result['Z'])
    result['U_between']=result['U']-result['U_within']
    close(result['U'],min(0,-result['mean_Y'])+result['X'],'two oracle formulas')
    close(result['U_between'],min(0,-result['mean_Y'])-
          sum(min(0,-v['mean_Y']) for v in data.values())/len(data),'between oracle')
    return data,result


def bootstrap(panel,data):
    # Combine the two layouts first, then resample with integer multiplicities.
    names=[k for k in next(iter(data.values())) if k!='n']
    groups=defaultdict(lambda:defaultdict(list))
    for i,(c,_,_) in panel.items():
        groups[c['block'],int(c['width'])][int(c['seed'])].append([data[i][k] for k in names])
    matrix=np.array([[groups[key][seed] for seed in sorted(groups[key])] for key in STRATA],dtype=float)
    check(matrix.shape==(4,20,2,len(names)), 'bootstrap input')
    scores=matrix.mean(axis=2).reshape(80,len(names))
    draws=np.random.default_rng(151216).integers(0,20,size=(10000,4,20))
    counts=np.zeros((10000,80),dtype=np.int32)
    np.add.at(counts,(np.arange(10000)[:,None,None],draws+np.arange(4)[None,:,None]*20),1)
    check(np.all(counts.reshape(10000,4,20).sum(axis=2)==20),'resampling multiplicities')
    values=dict(zip(names,(counts@scores/80).T))
    values['reversal_rate']=values.pop('reversal')
    values['U']=np.minimum(values['X'],values['Z'])
    values['U_between']=values['U']-values['U_within']
    intervals={}
    for key,v in values.items():
        lo,hi=np.percentile(v,[2.5,97.5],method='linear')
        intervals[key+'_lo']=float(lo)
        intervals[key+'_hi']=float(hi)
    return intervals,digest(draws.tolist())


def statistics(panel):
    data,total=point(panel)
    close(total['first_Y'],0.78125,'G1 mean')
    limits,seedhash=bootstrap(panel,data)
    total.update(limits)
    primary=read(R/'primary.json')
    check(seedhash==primary['bootstrap']['draws_sha256'], 'paired resampling seed or draw order')
    matches(primary['overall'],total,'primary')
    cond=keyed(rows(R/'conditions.csv'),'pair_id')
    check(cond.keys()==panel.keys(),'conditions')
    for i,row in data.items():
        matches(cond[i],row,i)
    sums=keyed(rows(R/'summary.csv'),'scope')
    matches(sums['ALL'],total,'summary')
    for name,key in [('D','block'),('NEW','block'),('32','width'),('40','width'),
                     ('compact','layout'),('spaced','layout')]:
        sub={i:z for i,z in panel.items() if str(z[0][key])==name}
        matches(sums[name],point(sub)[1],name)
    sens=keyed((r for r in rows(R/'sensitivity.csv') if r['scope'] in ('no_repeat','no_known')),'scope')
    for j,k,n in [(1,'no_repeat',3012),(2,'no_known',3734)]:
        vals=point(panel,j)[1]
        check(vals['events']==n,k)
        matches(sens[k],{f:vals[f] for f in ('events','conditions','mean_Y','X','Z','U','U_within','U_between')},k)
    return total,seedhash

def contrast_audit():
    # Recompute every matched contrast from independently verified events.
    by_pair=defaultdict(list)
    for r in rows(R/'events.csv'):
        by_pair[r['pair_id']].append((int(r['gap']),int(r['c_A']),int(r['band']),int(r['repeat']),int(r['Y'])))
    attrs={r['pair_id']:r for r in rows(G/'pairs.csv')}
    supports={'ALL':by_pair,'no_repeat':{i:[x for x in v if not x[3]] for i,v in by_pair.items()}}
    supports.update({s:{i:v for i,v in by_pair.items() if attrs[i]['block']==s} for s in ('D','NEW')})
    for key,skip in (('four_cells','ALL'),('no_repeat_four_cells','no_repeat')):
        supports[key]={i:v for i,v in supports[skip].items() if len({(g>=3,c>=3) for g,c,*_ in v})==4}
    full=supports['four_cells']
    both=Counter(attrs[i]['instance'] for i in full)
    supports['both_layouts']={i:v for i,v in full.items() if both[attrs[i]['instance']]==2}
    supports['min2']={i:v for i,v in full.items() if min(Counter((g>=3,c>=3) for g,c,*_ in v).values())>=2}
    supports['matched_band']=full
    supports['common_bands']={i:v for i,v in by_pair.items() if len({(g>=3,b) for g,c,b,*_ in v})==6}

    def choice(contrast,g,c,b):
        if contrast=='front_minus_back':
            return {0:0,2:1}.get(b)
        if contrast=='gap':
            return int(g>=3)
        if contrast=='zero_gap':
            return int(g>0)
        if contrast in ('gap_c2','gap_c3plus'):
            return int(g>=3) if (contrast=='gap_c2')==(c==2) else None
        if contrast.startswith('congestion_'):
            return int(c==2) if (contrast=='congestion_small_gap')==(g<=2) else None
        if contrast in ('gap_front','gap_middle','gap_back'):
            return int(g>=3) if contrast==('gap_front','gap_middle','gap_back')[b] else None
        raise ValueError(contrast)

    records=keyed(rows(R/'by_gap.csv')+rows(R/'by_position.csv'),'scope','contrast')
    check(len(records)==34,'planned comparisons')
    for (group,name),row in records.items():
        ns=np.zeros(2,dtype=int)
        circuits=defaultdict(list)
        units=0
        for i,v in supports[group].items():
            cells=defaultdict(lambda:[[],[]])
            for g,c,b,_,y in v:
                col=choice(name,g,c,b)
                if col is not None:
                    cells[b if group=='matched_band' else 0][col].append(y)
            differences=[]
            for x,z in cells.values():
                if x and z:
                    ns+=[len(x),len(z)]
                    differences.append([sum(x)/len(x),sum(z)/len(z)])
                    units+=1
            if differences:
                circuits[attrs[i]['instance']].append(np.mean(differences,axis=0))
        left,right=np.mean([np.mean(v,axis=0) for v in circuits.values()],axis=0)
        matches(row,dict(conditions=sum(len(v) for v in circuits.values()),circuits=len(circuits),
                         left_events=ns[0],right_events=ns[1],matched_units=units,
                         left_Y=left,right_Y=right,diff=left-right),group+'/'+name)
    return len(records)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--workers',type=int,default=4)
    args=p.parse_args()
    cs,ev,base,first,old,det,used,pilot,targets=source()
    protocol=signed(R/'protocol.json','protocol_id')
    check(all(sha(k)==h for k,h in protocol['files'].items()),'protocol files')
    check(protocol['files'][str(PLAN)]==sha(PLAN) and
          protocol['files']['experiment_g2/audit_g2.py']==sha(__file__), 'plan or audit changed')
    pp,ps=stage_index('pilot',pilot,cs,base,used,protocol)
    mm,ms=stage_index('main',targets,cs,base,used,protocol)
    tasks=[(c,ev[i],base[i],first[i],old,{e:r for (k,e),r in pp.items() if k==i},
            {e['event_id']:mm[i,e['event_id']] for e in ev[i][1:]}) for i,c in cs.items()]
    panel=readback(tasks,det,old,args.workers)
    total,seedhash=statistics(panel)
    contrasts=contrast_audit()
    files=[PLAN, Path('experiment_g2/audit_g2.py'), G/'manifest.json',
           *(R/k for k in ('protocol.json','targets.csv','events.csv','conditions.csv','summary.csv','sensitivity.csv',
                           'primary.json','by_gap.csv','by_position.csv','main/divergence.csv')),
           *(R/s/k for s in ('pilot','main') for k in ('manifest.json','runs.csv','validation.json'))]
    result=dict(passed=True,plan_sha256=sha(PLAN),protocol_id=protocol['protocol_id'],stages=dict(pilot=ps,main=ms),
                old_G0=160,old_G1=160,old_pilot=1,pilot_controls=11,pilot_rechecked_main=15,
                verified_contrasts=contrasts,verified_main_runs=3735,verified_pilot_runs=25,conditions=len(panel),overall=total,
                paired_bootstrap_draws=10000,draws_sha256=seedhash,sources={str(k):sha(k) for k in files})
    tmp=R/'audit.json.tmp'
    tmp.write_text(json.dumps(result,indent=2,sort_keys=True,allow_nan=False)+'\n')
    tmp.replace(R/'audit.json')
    print('G2 archive verification complete',total['events'],total['mean_Y'],total['U'],flush=True)


if __name__=='__main__':
    main()

