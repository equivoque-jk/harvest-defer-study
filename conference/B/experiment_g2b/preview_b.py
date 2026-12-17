"""Pure one-step sandbox. The baseline never chooses from the preview."""
from contextvars import ContextVar
from contextlib import contextmanager
from collections import Counter
from copy import copy,deepcopy
from itertools import combinations
from time import perf_counter
import random,hashlib,pickle
import numpy as np
import policy_g
from common_f import digest,check
from baseline import schedule_rows
from harvest.routing import scheduler as sch

RUN=ContextVar('g2b',default=None)
BRANCH=ContextVar('g2b_branch',default=None)
NUMERIC='g kA dk cA dc lenA lenBC ready n_A n_BC s_pos a_A j_A h_A a_BC j_BC h_BC e_A o_A f_A q_A e_BC o_BC f_BC q_BC admit_A admit_BC s_admit_pos initial_pairs_A initial_over_A initial_excess_A reroutes_A initial_pairs_BC initial_over_BC initial_excess_BC reroutes_BC'.split()
HEADER='pair_id event_id ordinal step block seed width instance layout'.split()+NUMERIC

@contextmanager
def probe(mode,pid,source):
    check(RUN.get() is None and mode in ('OFF','AB','BA'),'mode')
    data=dict(mode=mode,pid=pid,source=source,count=0,calls=0,previews=[],times=Counter())
    tok=RUN.set(data)
    try:yield data
    finally:
        data.pop('frame',None);data.pop('pred',None)
        RUN.reset(tok)

def bind(proc,dag,nodes,done,ready,admitted,t,ids,levels,corrections,observer):
    run=RUN.get()
    if not run:return
    check(BRANCH.get() is None and observer is not None,'unexpected nested scheduler')
    run['frame']=(proc,dag,nodes,done,ready,admitted,t,ids,levels,corrections,observer.__self__)
    if 'pred' not in run and run['mode']!='OFF':
        start=perf_counter()
        run['pred']={ids[v._node_id]:frozenset(ids[q._node_id] for q in dag.predecessors(v)if hasattr(q,'op')) for v in nodes}
        run['times']['pred_setup']+=perf_counter()-start

def record_routes(stage,ids,items,routes):
    b=BRANCH.get()
    if b is None:return
    check(stage not in b,'repeated routing')
    data=[]
    for i,term in items:
        r=routes[i]
        if r and r['success']:
            cells=sorted(n for n in r['sol_nodes'] if isinstance(n,tuple) and n not in term)
            edges=sorted([sorted(edge,key=repr)for edge in r['sol_edges']],key=repr)
            data.append(dict(operation=ids[i],terminals=list(term),route_cells=cells,edges=edges))
    b[stage]=data

def overlaps(data):
    cells={r['operation']:set(map(tuple,r['route_cells']))for r in data}
    usage=Counter(c for cs in cells.values() for c in cs)
    pairs=[(i,j)for i,j in combinations(cells,2) if cells[i]&cells[j]]
    return dict(pairs=pairs,over=sum(n>1 for n in usage.values()),excess=sum(max(n-1,0)for n in usage.values()))

def opened(pred,done,chosen):
    after=done|chosen
    return sorted(i for i,pre in pred.items() if i not in after and pre<=after and not pre<=done)

def arm_step(arm,now,ports,run):
    start=perf_counter()
    proc,dag,nodes,processed,ready,admitted,t,ids,levels,corrections,trace=run['frame']
    p=copy(proc)
    p.magic_source=factory=deepcopy(proc.magic_source)
    p.used_magic_terminals=set()
    p.processing_results=[]
    # All graph operations are on a fresh working graph; DAG and layout are read-only.
    done=processed.copy(); cs=corrections.copy()
    done_ids={ids[v._node_id] for v in done}
    current={ids[v._node_id] for v in ready}
    for v in admitted:
        k=ids[v._node_id]
        if k in now:
            check(factory.consume(ports[k]),'current port')
            done.add(v)
    check(len(done)==len(processed)+len(now),'wrong current action')
    factory.tick()
    available=factory.get_ready_terminals()
    check(available==list(proc.magic_terminals) and len(available)==3,'F1 availability')
    times=run['times']
    startN=perf_counter();times['clone_apply']+=startN-start
    new=opened(run['pred'],done_ids,now)
    next_ready=sch.get_ready_nodes(dag,nodes,done)
    rid=[ids[v._node_id]for v in next_ready]
    check(set(new)==set(rid)-(current-now) and set(rid)==(current-now)|set(new),'DAG support')
    admitted1=sch._filter_by_magic_availability(next_ready,factory,available)
    lid=[ids[v._node_id]for v in admitted1]
    count=min(3,len(current)-len(now)+len(new))
    check(lid==rid[:3] and 0<count==len(lid),'F1 admission')
    joins=[i for i in new if len(run['pred'][i])>=2]
    joint=[i for i in joins if run['pred'][i]-done_ids==now and len(now)==2]
    feat={'a':len(new),'j':len(joins),'h':max((levels[i] for i in new),default=0),'admit':count}
    z=dict(now_ids=sorted(now),opened=new,joins=joins,joint=joint,
           admission=dict(step=t+1,ready=rid,admitted=lid,ready_terminals=list(available)),decisions=[])
    def observer(what,row):
        check(row['step']==t+1 and what in ('drop','packing'),'virtual horizon')
        if what=='drop':z['decisions'].append(row)
        else:
            check('packing'not in z,'multiple packings')
            z['packing']=row
    check(BRANCH.get() is None,'recursive probe')
    token=BRANCH.set(z)
    route_start=perf_counter()
    times['dag_admit']+=route_start-startN
    try:
        with policy_g.capture(None) as sub:
            res=sch._process_time_step_with_harvest(p,dag,admitted1,t+1,p.graph.copy(),False,
                  ready_terminals=available,ids=ids,criticalities=levels,defer_policy='KCL-P3',
                  observer=observer,correction_state=cs)
        z['first']=sub['first']
    finally:BRANCH.reset(token)
    post=perf_counter();times['routing_'+arm]+=post-route_start
    fired=[row for row in res if row['success']]
    for row in fired:check(factory.consume(row['magic_terminal']),'next port')
    z['schedule']=schedule_rows(fired,ids)
    z['port_cooldowns']=dict(factory._cooldowns)
    z['correction_after']=cs['count']
    z['consumed_total']=factory.get_stats()['total_consumed']
    z['new_admitted']=sorted(set(new)&set(lid))
    z['new_committed']=sorted(set(new)&{r['operation']for r in z['schedule']})
    a=overlaps(z['active']);initial=overlaps(z['initial'])
    z['new_conflicts']=[pair for pair in a['pairs'] if set(pair)&set(new)]
    z['excess']=a['excess']
    live={x['operation']for x in z['active']}
    dropped={d['chosen']for d in z['decisions']}
    kept={r['operation']for r in z['schedule']}
    check(len(kept)>0 and not (kept&dropped) and live==kept|dropped and live<=set(lid),'allocation')
    check(cs['count']==corrections['count']+sum(int(d['shadow']['fired']) for d in z['decisions']),'virtual F')
    check(z['packing']['stats']['final_conflict_score']==0 and len(z['first'])==int(bool(dropped)),'decision')
    feat.update(e=len(a['pairs']),o=a['over'],f=len(lid)-len(live),q=int(len(live)>=2),
        n=len(kept),initial_pairs=len(initial['pairs']),initial_over=initial['over'],
        initial_excess=initial['excess'],reroutes=z['packing']['stats']['reroutes'])
    times['summarize']+=perf_counter()-post
    run['calls']+=1
    return z,{k+'_'+arm:v for k,v in feat.items()}

def stamp(run):
    p,dag,allnodes,done,ready,adm,t,ids,lv,cs,tr=run['frame']
    rng=hashlib.sha256(pickle.dumps((random.getstate(),np.random.get_state()))).hexdigest()
    rec=policy_g._current.get()
    return digest([t,sorted(ids[x._node_id]for x in done),sorted(p.used_magic_terminals),
         p.magic_source.get_stats(),p.magic_source._cooldowns,cs,tr.history,len(tr.decisions),len(tr.packing),
         rec['decisions'],len(rec['first']),rec['interventions'],rng])

def before_drop(t,active,route_ids,routes,shadow,usage):
    run=RUN.get()
    if run is None or BRANCH.get() is not None:return
    leaves=shadow['leaves']
    if not (shadow['p3'] and {shadow['first'],shadow['second']}==set(leaves)):return
    run['count']+=1
    if run['mode']=='OFF' or run['count']==1:return
    start=perf_counter()
    p,dag,nodes,done,ready,admitted,step,ids,lv,cs,tr=run['frame']
    center=shadow['center'];b,c=leaves
    check(t==step and not shadow['eligible'] and not shadow['fired'] and len(active)==3,'current event')
    ports={};before=[]
    for i,cells in active.items():
        terms=list(routes[route_ids.index(i)]['terminal_set'])
        before.append(dict(operation=i,terminals=terms,route_cells=sorted(cells)))
        ports[i]=terms[0]
    hot=[(v,usage[v])for v in sorted(usage)if usage[v]>1]
    state=digest([tr.history,dict(step=t,drop_index=0,active_routes=before,overfull=hot)])
    idx=len(tr.decisions)
    event_id=digest([run['pid'],run['source'],t,idx,state])
    seal=stamp(run)
    rec=dict(event_id=event_id,step=t,idx=idx,state=state,ordinal=run['count'],
             center=center,leaves=list(leaves),arms={},seal=seal)
    common=lambda k:len(active[k]&active[center])
    feat=dict(g=lv[center]-max(lv[b],lv[c]),kA=lv[center],dk=abs(lv[b]-lv[c]),
              cA=common(b)+common(c),dc=abs(common(b)-common(c)),lenA=len(active[center]),
              lenBC=(len(active[b])+len(active[c]))/2,ready=len(ready))
    for arm in (['A','BC']if run['mode']=='AB' else ['BC','A']):
        data,values=arm_step(arm,{center} if arm=='A'else set(leaves),ports,run)
        rec['arms'][arm]=data
        feat.update(values)
        check(stamp(run)==seal,'mutation of baseline')
    feat.update(s_pos=int(1+feat['n_BC']-feat['n_A']>0),
                s_admit_pos=int(1+feat['admit_BC']-feat['admit_A']>0))
    check(set(NUMERIC)==feat.keys(),'features')
    rec['features']=feat
    run['previews'].append(rec)
    run['times']['total']+=perf_counter()-start
