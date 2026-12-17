"""E0. Fixed-budget search using only the post-reroute geometry at t=0."""
from common_e import *
import itertools,random,sys
from concurrent.futures import ProcessPoolExecutor
OUT=ROOT/'e0'
def propose():
    rng=random.Random(151200)
    for n,reps in [(2,512),(3,1024),(4,2500)]:
        for layout in ('compact','spaced'):
            known=set()
            for j in range(reps):
                lens=[2]*n if n<4 else [rng.randint(2,4)for _ in range(n)]
                a=rng.sample(range(16),sum(lens));heads=[]
                for m in lens:heads.append(sorted(a[:m]));a=a[m:]
                key=digest(sorted(heads))
                item=dict(id=f'{layout[0]}{n}_{j:04d}',n=n,shape=[4,4],ports=max(3,n),layout=layout,side='top',cooldown=1,
                          original=heads,index=j,duplicate=key in known)
                known.add(key);yield item
def probe(e):
    if e['duplicate']:return dict(e,status='duplicate')
    qc=circuit(e['original'],[[s]for s in e['original']])
    dag=create_dag(convert_a1(qc,fix_clifford=False,verbose=False))
    heads=initial_heads(dag);check(sorted(heads)==sorted(e['original']),'head support')
    mem=first(dag,make_processor(e))
    check(mem['admit']['admitted']==list(range(e['n'])),'unexpected admission')
    if 'drop' not in mem:
        good=all(r['success'] for r in mem['packing']['routes']) and len(mem['packing']['routes'])==e['n']
        return dict(e,heads=heads,status='uncontested' if good else 'unrouted')
    evt=mem['drop']
    if len(evt['active_routes'])!=e['n']:return dict(e,status='unrouted')
    return dict(e,heads=heads,status='collision',**structure(evt,dict(enumerate(heads)) if False else {i:i for i in range(len(heads))}))
def select(rows):
    chosen=[]
    for shape in ('pair','edge','p3','triangle','four'):
        for layout in ('compact','spaced'):
            group=[r for r in rows if r.get('topology')==shape and r['layout']==layout]
            if shape=='p3':
                cols=[[r for r in group if r['center']==i] for i in range(3)]
                group=[r for part in itertools.zip_longest(*cols) for r in part if r]
            if shape=='pair':group.sort(key=lambda r:len(set(r['L'])))
            if shape=='triangle':group.sort(key=lambda r:len(set(r['c']))==1)
            if shape=='four':group.sort(key=lambda r:('strict','tie_split','agree').index(r['cn_kind']))
            chosen.extend(group[:6])
    return chosen
if __name__=='__main__':
    OUT.mkdir(exist_ok=True)
    check(not (OUT/'selected.json').exists(),'frozen screen exists')
    grid=list(propose())
    save(OUT/'search.json',dict(seed=151200,started=utc_now(),plan_sha256=file_sha(PLAN),source={p.name:file_sha(p)for p in (Path(__file__),SRC/'common_e.py')},grid_sha256=digest(grid),proposals=len(grid)))
    results=[]
    with ProcessPoolExecutor(6) as pool:
        for i,r in enumerate(pool.map(probe,grid,chunksize=12)):
            results.append(r)
            if (i+1)%1000==0:print(i+1,Counter(x.get('topology',x['status'])for x in results),flush=True)
    chosen=select(results)
    ids={x['id']for x in chosen}
    table(OUT/'trials.csv',[dict(r,selected=int(r['id']in ids)) for r in results])
    save(OUT/'selected.json',chosen)
    for n in (2,3,4):
        for l in ('compact','spaced'):
            print(n,l,Counter((r.get('topology',r['status']),r.get('cn_kind','') if n==4 else '') for r in results if r['n']==n and r['layout']==l))
    print('selected',Counter((r['topology'],r['layout']) for r in chosen))
    save(OUT/'p3.json',[r for r in chosen if r['topology']=='p3'])
