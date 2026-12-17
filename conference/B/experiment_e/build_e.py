"""Isolate E. Add N without changing D's lexicographic choices or traces."""
from pathlib import Path
import difflib
src=Path("experiment_d/runtime/harvest")
dest=Path("experiment_e/runtime/harvest")
def single(data,old,new):
    assert data.count(old)==1,old
    return data.replace(old,new)
def build():
    patch=[]
    for p in sorted(src.rglob("*.py")):
        o=dest/p.relative_to(src)
        t=s=p.read_text()
        if p.name in ('engine.py','scheduler.py'):
            t=single(t,'from policy_d import normalize','from policy_e import normalize')
        if p.name=='engine.py':
            t=single(t,'                score = score_for(defer_policy, level, conflict_count, len(rnodes))','''                if defer_policy == "N":
                    peers = sum(1 for j, ts in indexed_sets
                                if j != i and j not in dropped and routes[j] and routes[j].get("success", False)
                                and not rnodes.isdisjoint(_routing_nodes_used(routes[j]["sol_nodes"], ts)))
                    score = (peers,)
                else:
                    score = score_for(defer_policy, level, conflict_count, len(rnodes))''')
        if s!=t:patch.extend(difflib.unified_diff(s.splitlines(True),t.splitlines(True),fromfile=str(p),tofile=str(o)))
        o.parent.mkdir(parents=True,exist_ok=True)
        if o.exists():assert o.read_text()==t
        else:o.write_text(t)
    pf=Path("experiment_e/harvest-E.patch")
    if pf.exists():assert pf.read_text()==''.join(patch)
    else:pf.write_text(''.join(patch))
if __name__=='__main__':build()
