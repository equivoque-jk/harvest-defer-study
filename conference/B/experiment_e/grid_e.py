"""E0 eligibility, role matching, exact QPY creation and pre-outcome freeze."""
import itertools,sys,collections
from concurrent.futures import ProcessPoolExecutor
from common_e import *
from harvest.routing.criticality import operation_ids,bottom_levels
from batch import provenance
from verify_e import choices
E0=ROOT/'e0'
PH={'E1':['O','K','L','KL'],'E1s':['O','K','L','KL'],'E2A':['O','C','L','CL','N'],'E2B':['O','C','L','CL','N'],'E3':['KC','CK','KCL','CKL'],'E3t':['KC','CK','KCL','CKL']}
def design(t,block,lengths,r,mode,*,heads=None,tails=None,d=1,gap=None,extra=None):
    h=heads or t['heads']; tails=tails or [[a[-1]]for a in h]
    counts=[k if r==-1 else min(k,r) for k in lengths]
    c=dict(template=t['id'],block=block,mode=mode,topology=t['topology'],layout=t['layout'],
        shape=t['shape'],side='top',ports=t['ports'],cooldown=d,supply=f'F{d}',heads=h,tails=tails,
        repeat=r,lengths=lengths,counts=counts,center=t['center'],gap=gap,expected_signature=t['signature'],**(extra or {}))
    c['pair_id']=block+'-'+t['id']+'-'+digest(c)[:14]
    return c
def make_chains(c):
    return [[w]*n+[t]*(m-n) for w,t,n,m in zip(c['heads'],c['tails'],c['counts'],c['lengths'],strict=True)]
def grid():
    templates=read(E0/'selected.json')
    for t in templates:
        h=t['heads'];n=len(h);top=t['topology']
        if top=='pair':
            for gap in (0,2,-2,4,-4,8,-8,16,-16):
                for r in [1,2,4,8,-1]:
                    yield design(t,'E1',[16+gap//2,16-gap//2],r,'repeat' if r<0 else 'tail',gap=gap)
            # Include all candidate spectator locations; keep only the first strict match per template and gap.
            for w in sorted(set(range(16))-set(sum(h,[]))):
                for gap in [4,-4]:
                    yield design(t,'E1s',[16+gap//2,16-gap//2,18],1,'slack',heads=h+[[w]],gap=gap,extra=dict(slack=0,spectator=w))
        else:
            for k,r,mode in [(1,1,'one'),(6,1,'tail'),(6,-1,'repeat')]:
                yield design(t,'E2B' if n==4 else 'E2A',[k]*n,r,mode)
        if top=='p3':
            a=t['center']
            for g in [-8,-4,-2,0,2,4,8]:
                for b in [i for i in range(3) if i!=a]:
                    if g==8 and b!=min(set(range(3))-{a}):continue
                    vals=[8]*3;vals[a]=12+g//2;vals[b]=12-g//2
                    for r,d in itertools.product((1,2,4,8),(1,2)):
                        yield design(t,'E3',vals,r,'cross',gap=g,d=d,extra=dict(leaf=b))
    idx={t['id']:t for t in templates}
    seen=set()
    for name in ['tail_screen/exact.json','e0/pcb.json','tail_screen/ordered.json','tail_screen/near.json']:
        for v in read(ROOT/name):
            key=v['id'],v['proposal']
            if key in seen:continue
            seen.add(key)
            t=idx[v['id']];j=t['center']
            for a,m in [(7,6),(9,5),(11,4)]:
                lengths=[m]*3;lengths[j]=a
                yield design(t,'E3t',lengths,1,v['target'],tails=v['tails'],gap=a-m,extra=dict(proposal=v['proposal'],tier=v['match'],a=a,m=m))
def first_info(c,dag,pr):
    ops=initial_heads(dag);ordered=make_chains(c)
    owner={}
    for i,seq in enumerate(ordered):
        for w in set(sum(seq,[])):
            check(w not in owner,'shared wire');owner[w]=i
    ids=[[j for j,w in enumerate(ops) if owner[w[0]]==i]for i in range(len(ordered))]
    meta,layout=experiment.describe(dag,pr)
    for seq,rids in zip(ordered,ids):
        check([ops[i]for i in rids]==seq,'PCB chain mismatch')
        for j,op in enumerate(rids):
            x=meta[op]
            check(x['predecessors']==rids[max(j-1,0):j] and x['needs_magic'] and x['pauli'][0][0]=='Z'*len(ops[op]),'Unexpected dependency, axis or operation')
    role={seq[0]:i for i,seq in enumerate(ids)}
    mem=first(dag,pr)
    check(set(mem['admit']['ready'])==set(role)==set(mem['admit']['admitted']),'Initial readiness')
    event=mem.get('drop')
    if event is None or len(event['active_routes'])!=len(ids):return None,'no_target'
    check(event['step']==event['drop_index']==0,'Bad first drop')
    check(all(w['criticality']==len(ids[role[w['operation']]]) for w in event['candidates']),'level')
    if c['block']=='E1s':
        if any(role[v['operation']]==2 for v in event['candidates']):return None,'spectator_conflict'
        event={**event,'active_routes':[a for a in event['active_routes']if role[a['operation']]!=2]}
    s=structure(event,role)
    if s['signature']!=c['expected_signature']:return None,'initial_geometry_changed'
    check(s['topology']==c['topology'] and s['center']==c['center'],'Geometry classification')
    return {'roles':ids,'initial':s},'matched'
def prepare(c):
    qc=circuit(c['heads'],make_chains(c))
    qc.name=c['pair_id']
    dag=create_dag(convert_a1(qc,fix_clifford=False,verbose=False))
    pr=make_processor(c)
    note,status=first_info(c,dag,pr)
    return c,status,note
def snapshot(c):
    name=c['pair_id']
    path=ROOT/'inputs'/(name+'.qpy')
    qc=circuit(c['heads'],make_chains(c));qc.name=name
    with path.open('xb')as out:qpy.dump(qc,out)
    case=dict(c,input=str(path))
    dag,pr=experiment.prepare(case)
    case['identity']=experiment.case_metadata(case,dag,pr)
    note,status=first_info(case,dag,pr)
    check(status=='matched' and note=={k:case[k]for k in ('roles','initial')},'QPY round trip')
    return case
def main():
    check(not (ROOT/'grid.json').exists(),'Already frozen')
    cand=list(grid()); accepted=[];screen=[];spec=collections.defaultdict(list)
    def track(row):
        c,status,note=row
        screen.append(dict(pair_id=c['pair_id'],block=c['block'],template=c['template'],spectator=c.get('spectator'),status=status))
        if note:
            c.update(note)
            if c['block']=='E1s':spec[(c['template'],c['spectator'])].append(c)
            else:accepted.append(c)
    with ProcessPoolExecutor(6) as pool:
        for res in pool.map(prepare,cand,chunksize=12):track(res)
        extras=[]
        for tid in sorted(set(i for i,w in spec)):
            good=[w for i,w in spec if i==tid and len(spec[i,w])==2]
            if not good:continue
            for c in spec[tid,min(good)]:
                accepted.append(c)
                for slack in (1,2,4):
                    base=next(t for t in read(E0/'selected.json') if t['id']==tid)
                    extras.append(design(base,'E1s',c['lengths'][:2]+[18+slack],1,'slack',heads=c['heads'],gap=c['gap'],extra=dict(slack=slack,spectator=c['spectator'])))
        for c,status,note in pool.map(prepare,extras,chunksize=4):
            screen.append(dict(pair_id=c['pair_id'],block='E1s',template=c['template'],spectator=c['spectator'],status=status))
            if note:accepted.append(dict(c,**note))
        ids={x['pair_id']for x in accepted}
        table(E0/'eligibility.csv',[dict(u,selected=int(u['pair_id']in ids))for u in screen])
        print('By status',Counter((u['block'],u['status'])for u in screen),flush=True)
        count=Counter(x['block']for x in accepted)
        print('planned',count,'runs',sum(v*len(PH[b])for b,v in count.items()),flush=True)
        check(len(ids)==len(accepted) and set(count)==set(PH),'Incomplete or repeated grid')
        (ROOT/'inputs').mkdir(exist_ok=True)
        cases=list(pool.map(snapshot,accepted,chunksize=10))
    seen=set();pilot=[]
    for c in cases:
        k=(c['block'],c['layout'],c['supply'])
        if k not in seen:seen.add(k);pilot.append(c['pair_id'])
    cfg=dict(plan_sha256=file_sha(PLAN),screen_rules=file_sha(E0/'screen_rules.md'),policies=PH,
        sources={str(p):file_sha(p)for p in [SRC/'grid_e.py',SRC/'common_e.py',E0/'selected.json',E0/'pcb.json',ROOT/'tail_screen/selected.json', ROOT/'tail_screen/ordered.json',ROOT/'tail_screen/exact.json',ROOT/'tail_screen/near.json']},
        cases=cases,pilot=pilot,frozen=utc_now())
    cfg['grid_id']=digest(cfg)
    save(ROOT/'grid.json',cfg)
    print('Grid frozen',cfg['grid_id'],len(pilot),flush=True)
if __name__=='__main__':main()
