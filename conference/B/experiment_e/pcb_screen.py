"""Subset of precomputed frontier probes compatible with A1 operation order. No schedule."""
from common_e import *
import itertools
from concurrent.futures import ProcessPoolExecutor
F=ROOT/'tail_screen';OUT=ROOT/'e0'
def orders(h,q,center,am):
    a,m=am
    labels=list('BC');labels.insert(center,'A')
    chains=[[w]+[t]*((a if i==center else m)-1) for i,(w,t) in enumerate(zip(h,q))]
    dag=create_dag(convert_a1(circuit(h,chains),fix_clifford=False,verbose=False))
    supports=initial_heads(dag)
    positions={s:[i for i,w in enumerate(supports)if w==z]for s,z in zip(labels+[k.lower()for k in labels],h+q)}
    check(sum(map(len,positions.values()))==19,'chain lengths')
    check(sorted(labels,key=lambda k:positions[k][0])==labels,'head order changed')
    out=set()
    for front in ('aBC','Abc','abc','ab','ac','Ab','Ac','bc'):
        for nums in itertools.product(*(positions[k] for k in front)):
            out.add(''.join(s for _,s in sorted(zip(nums,front))))
    return out
def batch(job):
    idx,t=job
    hits=[];proof=[]
    for line in gzip.open(F/f'template_{idx:02d}'/'proposals.jsonl.gz'):
        trial=json.loads(line);q=trial['tails'];flags=trial['targets']
        tests={kind:set(k['failed_orders'])for kind,k in flags.items()}
        # If every order of any one frontier fails a target, no DAG order can pass.
        possible=[k for k,bad in tests.items()if not any(all(''.join(x) in bad for x in itertools.permutations(f))
                                    for f in ('aBC','Abc','abc','ab','ac','Ab','Ac','bc'))]
        subset=set()
        if possible:
            for am in [(7,6),(9,5),(11,4)]:
                subset|=orders(t['heads'],q,t['center'],am)
                possible=[k for k in possible if not tests[k]&subset]
                if not possible:break
        proof.append(dict(template=t['id'],proposal=trial['proposal'],role_orders=sorted(subset),passed=possible))
        for k in possible:
            if not any(z['target']==k for z in hits):
                hits.append(dict(id=t['id'],proposal=trial['proposal'],target=k,tails=q,match='pcb',orders=sorted(subset)))
    return hits,proof
if __name__=='__main__':
    templates=read(OUT/'p3.json')
    with ProcessPoolExecutor(5) as pool:res=list(pool.map(batch,enumerate(templates,1)))
    hits=[r for hx,_ in res for r in hx]; all_rows=[r for _,pr in res for r in pr]
    table(OUT/'pcb_order_checks.csv',all_rows)
    save(OUT/'pcb.json',hits)
    print('tested',len(all_rows),'passed',Counter(k for r in all_rows for k in r['passed']),'selected',[(r['id'],r['proposal'],r['target'])for r in hits])
