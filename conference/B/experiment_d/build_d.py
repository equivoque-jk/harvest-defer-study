"""Construct a process-isolated Harvest package using two narrowly checked source edits."""
import difflib
from pathlib import Path
from hashlib import sha256

SRC=Path('harvest/src/harvest')
OUT=Path('experiment_d/runtime/harvest')
def replace(t,old,new):
    if t.count(old)!=1:raise ValueError('Unexpected source: '+old)
    return t.replace(old,new)
def edit(name,text):
    if name not in ('layout/engine.py','routing/scheduler.py'):return text
    indent = "        " if name.startswith("routing/") else "            "
    text=replace(text,indent+'raise ValueError(f"Unknown Harvest defer policy: {defer_policy}")' + chr(10), '')
    text=replace(text,'if defer_policy not in ("congestion", "criticality"):','''from policy_d import normalize
    defer_policy = normalize(defer_policy)''' if name.startswith("routing/") else '''from policy_d import normalize, score_for
        defer_policy = normalize(defer_policy)''')
    if name.startswith('routing/'):
        return replace(text,'if defer_policy == "criticality" or observer is not None:', 'if "K" in defer_policy or observer is not None:')
    text=replace(text,'if (defer_policy == "criticality" or observe_drop is not None)', 'if ("K" in defer_policy or observe_drop is not None)')
    text=replace(text,'''                score = congestion_key
                if defer_policy == "criticality":
                    score = (-criticalities[operation_ids[i]], *congestion_key)''','''                level = criticalities[operation_ids[i]] if "K" in defer_policy else None
                score = score_for(defer_policy, level, conflict_count, len(rnodes))''')
    return text
def build():
    delta=[]
    for f in sorted(SRC.rglob('*.py')):
        rel=f.relative_to(SRC);out=OUT/rel
        src=f.read_text(); dst=edit(str(rel),src)
        if dst!=src:
            delta.extend(difflib.unified_diff(src.splitlines(True),dst.splitlines(True),fromfile=str(f),tofile=str(out)))
        if out.exists() and out.read_text()!=dst: raise ValueError('D runtime changed: '+str(out))
        out.parent.mkdir(parents=True,exist_ok=True)
        if not out.exists():out.write_text(dst)
    patch=Path('experiment_d/harvest-D.patch')
    if not patch.exists():patch.write_text(''.join(delta))
    assert patch.read_text()==''.join(delta)
    print('D runtime',len(list(OUT.rglob('*.py'))),'sources, patch',sha256(patch.read_bytes()).hexdigest())
if __name__=='__main__':build()
