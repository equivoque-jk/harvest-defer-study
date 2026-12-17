"""Build a local copy of G runtime with three observation sites, never edit G."""
import difflib
from pathlib import Path
SRC=Path('experiment_g/runtime')
DST=Path('experiment_g2b/runtime')
def sub(s,a,b):
    assert s.count(a)==1,a
    return s.replace(a,b)
def build():
    changes=[]
    for p in sorted(SRC.rglob('*.py')):
        r=p.relative_to(SRC)
        dst=DST/r
        src=s=p.read_text()
        if str(r)=='harvest/routing/scheduler.py':
            marker='        time_step_results = _process_time_step_with_harvest('
            s=sub(s,marker,'''        import preview_b
        preview_b.bind(processor, dag, all_op_nodes, processed_nodes, ready_nodes,
                       executable_nodes, time_step, ids, criticalities, correction_state, observer)
'''+marker)
        if str(r)=='harvest/layout/engine.py':
            prefix,method,s=s.partition('    def steiner_packing_harvest(')
            assert method
            marker='        # --- HARVEST: selective reroute + early stopping'
            s=sub(s,marker,'''        import preview_b
        preview_b.record_routes("initial", operation_ids, indexed_sets, routes)

'''+marker)
            marker='        # --- Final conflict resolution: drop nets until capacity respected'
            s=sub(s,marker,'''        preview_b.record_routes("active", operation_ids, indexed_sets, routes)
'''+marker)
            marker='                chosen = choose(g_step, len(dropped), active, operation_ids, routes,'
            s=sub(s,marker,'''                if not dropped:
                    preview_b.before_drop(g_step, active, operation_ids, routes, shadow, usage)
'''+marker)
            s=prefix+method+s
        dst.parent.mkdir(exist_ok=True,parents=True)
        if dst.exists():assert dst.read_text()==s,str(dst)
        else:dst.write_text(s)
        changes.extend(difflib.unified_diff(src.splitlines(keepends=True),s.splitlines(keepends=True),str(p),str(dst)))
    diff=Path('experiment_g2b/harvest-G2b.patch')
    if diff.exists():assert diff.read_text()==''.join(changes)
    else:diff.write_text(''.join(changes))
if __name__=='__main__':build()
