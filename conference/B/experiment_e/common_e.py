"""Common, immutable experimental substrate. No synthetic scoring or PCB replacements."""
from pathlib import Path
from collections import Counter
import csv, json, hashlib, logging, gzip
import experiment
from identity_batch import convert_a1
from qiskit import QuantumCircuit, qpy
from harvest.compilation.pauli_block_conversion import create_dag
from harvest.routing.processor import DAGProcessor
from harvest.layout.presets import nxm_fixed_magic_count_layout_single_qubits as compact, nxm_fixed_magic_count_layout_single_qubits_large_spacing as spaced
from experiment import digest, file_sha
from batch import utc_now

ROOT=Path("results/followup/E")
PLAN=Path("plans/E_controlled_circuits_v2.md")
SRC=Path('experiment_e')
experiment.convert_to_PCB=convert_a1
logging.getLogger('HarvestMagicState').setLevel(logging.WARNING)
def save(p,value):
    t=p.with_suffix(p.suffix+'.tmp')
    t.write_text(json.dumps(value,sort_keys=True,indent=1,ensure_ascii=False)+'\n')
    t.replace(p)
def read(p):return json.loads(p.read_text())
def table(p,items,fields=None):
    t=p.with_suffix(p.suffix+'.tmp')
    with t.open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=fields or list(dict.fromkeys(k for r in items for k in r)))
        w.writeheader()
        for r in items:w.writerow({k:json.dumps(v,separators=(',',':')) if type(v) in (list,tuple,dict) else v for k,v in r.items()})
    t.replace(p)
def loadcsv(p):
    with p.open(newline='') as f:return list(csv.DictReader(f))
def check(ok,reason):
    if not ok:raise ValueError(reason)
def circuit(heads, chains, width=16):
    qc=QuantumCircuit(width)
    for depth in range(max(map(len,chains))):
        for chain in chains:
            if depth>=len(chain):continue
            support=chain[depth]
            *controls,t=support
            for q in controls:qc.cx(q,t)
            qc.t(t)
            for q in controls[::-1]:qc.cx(q,t)
    return qc
def make_processor(e):
    a,b=e["shape"]
    eng=(compact if e["layout"]=="compact" else spaced)(a,b,e["ports"],side=e["side"])
    return DAGProcessor(a,b,layout_engine=eng,magic_prep_cycles=e["cooldown"])
def structure(event,roles):
    # Canonicalize ID by the initial, disjoint support. Preserve actual tie order.
    R={roles[r['operation']]:set(map(tuple,r['route_cells'])) for r in event['active_routes']}
    peers={i:sorted(j for j in R if i!=j and (R[j]&a))for i,a in R.items()}
    counts=Counter(u for v in R.values() for u in v)
    sig=[(roles[r['operation']],r['terminals'],r['route_cells']) for r in event['active_routes']]
    degree=[len(peers[i]) for i in sorted(R)]
    n=len(R)
    typ={(2,(1,1)):'pair',(3,(0,1,1)):'edge',(3,(1,1,2)):'p3',(3,(2,2,2)):'triangle'}.get((n,tuple(sorted(degree))),'four' if n==4 else 'other')
    cr=[sum(counts[p]>1 for p in R[i])for i in sorted(R)]
    L=[len(R[i])for i in sorted(R)]
    cmax={i for i in range(n) if cr[i]==max(cr)};nmax={i for i in range(n)if degree[i]==max(degree)}
    pick=lambda ids:next(i for i in R if i in ids)
    return dict(topology=typ,signature=digest(sig),order=list(R),c=cr,L=L,degree=degree,
        center=degree.index(2) if typ=='p3' else None,peer_ids=peers,
        cn_kind=('strict' if not cmax&nmax else 'tie_split' if pick(cmax)!=pick(nmax) else 'agree'),
        initial_C=pick(cmax),initial_N=pick(nmax),initial_L=pick({i for i in R if cr[i]>0 and L[i]==max(L[j]for j in R if cr[j]>0)}))
class StopProbe(Exception):pass
def first(dag,pr):
    mem={}
    def collect(k,row):
        if k=='admission':mem['admit']=row
        if k in ('drop','packing'):
            mem[k]=row
            raise StopProbe
    try:pr.process_entire_dag(dag,mode='harvest',harvest_defer_policy='CL',harvest_observer=collect)
    except StopProbe:pass
    return mem
def initial_heads(dag):
    return [sorted(dag.find_bit(q).index for q in n.qargs) for n in dag.op_nodes()]
