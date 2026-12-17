"""Unit tests exercise the packer on frozen route shapes; the CLI checks observer independence."""
from collections import Counter
from itertools import permutations
from pathlib import Path
from unittest.mock import Mock
import json
import os
import random
import pytest

import experiment
import harvest
from baseline import schedule_rows
from harvest.routing.criticality import operation_ids
from harvest.layout.engine import LayoutEngine
from inputs_f import guard_a1
from policy_f import NEW, normalize, rescue

PID = "qaoa-32-s103200-compact-F1-080727c24e91"
OUT = Path("results/followup/F/observer_checks.json")
X, Y, Z, U, V = [(0, i) for i in range(5)]


def observer_checks():
    """Run two policies in one worker. Obtain the schedule directly, even without Trace."""
    assert Path(harvest.__file__).resolve() == Path("experiment_f/runtime/harvest/__init__.py").resolve()
    assert os.environ["PYTHONHASHSEED"] == "0"
    guard = guard_a1()
    assert guard["passed"]
    manifest = json.loads(Path("results/followup/D/manifest.json").read_text())
    case, = [c for c in manifest["cases"] if c["pair_id"] == PID]
    assert experiment.file_sha(Path(case["input"])) == case["identity"]["input_sha256"]
    evidence = []
    traces = {}
    for policy in NEW:
        baseline = diag = None
        for iteration, enabled in enumerate((True,False,True)):
            dag, processor = experiment.prepare(case)
            assert experiment.digest(experiment.case_metadata(case,dag,processor)) == experiment.digest(case["identity"])
            trace = experiment.Trace(PID) if enabled else None
            before = random.getstate()
            results = processor.process_entire_dag(
                dag, mode="harvest", harvest_defer_policy=policy,
                harvest_observer=trace.observe if trace else None)
            assert random.getstate() == before
            meta = processor._scheduling_metadata
            assert meta["completed"] and experiment.validate(dag,processor,results,meta)
            schedule = schedule_rows(results, operation_ids(dag.op_nodes()))
            factory = processor.magic_source.get_stats()
            commits = sorted(r["operation"] for r in schedule if r["step"] == 12)
            assert commits == [17,21]
            assert len(schedule) == factory["total_consumed"] == case["identity"]["operations"]
            assert meta["total_elapsed_steps"] == factory["current_time"] == 1+max(r["step"] for r in schedule)
            current = dict(schedule=schedule, factory=factory, metadata=meta)
            if baseline is None:
                baseline = current
            assert current == baseline
            result = dict(policy=policy, index=iteration, observer=enabled, pid=os.getpid(),
                          schedule_sha256=experiment.digest(schedule), supply=factory, metadata=meta,
                          committed_step12=commits, makespan=meta["total_elapsed_steps"])
            if enabled:
                events = trace.decisions
                corrected = [d for d in events if d["shadow"]["fired"]]
                assert corrected and corrected[0]["step"] == 12 and corrected[0]["drop_index"] == 0
                assert corrected[0]["chosen"] == 32 and corrected[0]["criticality"] == 17
                assert corrected[0]["shadow"]["second"] == 32
                assert not corrected[0]["shadow"]["used_before"]
                assert [d["step"] for d in events if d["step"] < 12 and d["shadow"]["p3"]] == [4,5,11]
                assert corrected[0]["common_state_id"].startswith("11924af911fa")
                eligible = [d for d in events if d["shadow"]["eligible"]]
                assert corrected == (eligible[:1] if policy == NEW[0] else eligible)
                assert all(d["chosen"] == d["criticality"] for d in events if not d["shadow"]["fired"])
                path = experiment.digest([trace.admission,trace.packing,trace.decisions])
                if diag is None:
                    diag = path
                assert path == diag
                result.update(trace_sha256=path, first_common_state_id=corrected[0]["common_state_id"],
                              eligible_steps=[d["step"] for d in eligible],
                              corrected_steps=[d["step"] for d in corrected])
                traces[policy] = eligible
            evidence.append(result)
    one, repeated = [traces[k] for k in NEW]
    assert len(one)>1 and len(repeated)>1 and one[1]["common_state_id"] == repeated[1]["common_state_id"]
    assert one[1]["shadow"]["reason"] == "already_used" and repeated[1]["shadow"]["fired"]
    output = dict(passed=True, pair_id=PID, pid=os.getpid(), guard=guard, role="observer",
                  runs=len(evidence), checks=evidence, second_opportunity=one[1]["step"])
    temp = OUT.with_suffix(".tmp")
    temp.write_text(json.dumps(output,indent=2,sort_keys=True)+"\n")
    temp.replace(OUT)
    print("Observer checks passed",len(evidence),"runs, second opportunity",one[1]["step"])


if __name__ == "__main__":
    observer_checks()


def packed(sets, levels, policy, *, state=None, observe=True, sizes=None, ids=None):
    """Pack hand-specified cells without routing a circuit."""
    if ids is None:
        ids = [13, 9, 4, 30][:len(sets)]
    if sizes is None:
        sizes = [2] * len(sets)
    engine = LayoutEngine(1,1)
    tree = dict(zip(ids,sets))
    engine.steiner_tree = Mock(side_effect=lambda graph, ts, **kw: (tree[ts[0]], set()))
    events = []
    outcome, _, stats = engine.steiner_packing_harvest(
        {}, [[i]*n for i,n in zip(ids, sizes)], max_iters=0, operation_ids=ids,
        criticalities=dict(zip(ids,levels)), defer_policy=policy,
        observe_drop=events.append if observe else None, correction_state=state)
    assert stats["final_conflict_score"] == 0 and engine.steiner_tree.call_count == len(ids)
    assert stats["dropped"] == sum(not r["success"] for r in outcome)
    return events, [i for i,r in zip(ids,outcome) if r["success"]]


@pytest.mark.parametrize("policy", NEW)
@pytest.mark.parametrize("sets,levels,picks", [
    ([{X},{Y}], [1,2], []),
    ([{X},{X,Y}], [1,2], [13]),
    ([{X},{X,Y},{Z}], [1,2,2], [13]),
    ([{X,Y},{Y,Z},{Z,X}], [1,2,3], [13,9]),
    ([{X},{X},{X}], [1,1,1], [13,9]),
    ([{X,Y},{X},{Y}], [1,2,2], [13]),
    ([{X,Y},{X},{Y}], [2,2,2], [13]),
    ([{X,Y},{X},{Y}], [3,1,2], [9,4]),
    ([{X,Y},{X},{Y}], [2,1,3], [13]),
    # After dropping the short leaf, the other leaf has a larger route.
    ([{X,Y},{X},{Y,Z,U}], [3,1,3], [9,4]),
    # Extra isolated successful path disqualifies an apparent three-candidate P3.
    ([{X,Y},{X},{Y},{Z}], [2,1,3,2], [9,13]),
])
def test_shapes(policy,sets,levels,picks):
    events, done = packed(sets,levels,policy)
    assert [d["chosen"] for d in events] == picks
    assert done == packed(sets,levels,policy,observe=False)[1]
    assert all(not d["shadow"]["p3"] for d in events[1:])


@pytest.mark.parametrize("order", list(permutations(range(3))))
def test_complete_tie(order):
    cells = [{X,Y},{X},{Y,Z}]
    levels = [3,1,3]
    ids = [32,17,21]
    events,_ = packed([cells[i] for i in order],[levels[i] for i in order],NEW[1],
                      ids=[ids[i] for i in order])
    shadow = events[0]["shadow"]
    assert shadow["first"] == 17
    assert {tuple(v[1:]) for v in shadow["residual"]} == {(3,1,2)}
    assert shadow["fired"] == (order.index(0)<order.index(2))


def test_stable_min_size():
    events,done = packed([{X,Y},{X},{Y,Z}],[3,1,3],NEW[1],sizes=[3,2,2])
    assert events[0]["shadow"]["second"] == 4
    assert done == [13]


@pytest.mark.parametrize("policy", NEW)
def test_count(policy):
    state = {"count":0}
    sets = [{X,Y},{X},{Y}]
    packed(sets,[4,1,2],policy,state=state)
    assert not state["count"]
    first,done = packed(sets,[2,1,3],policy,state=state)
    assert first[0]["shadow"]["fired"] and done == [9,4]
    assert state["count"] == 1
    later,done = packed(sets,[2,1,3],policy,state=state)
    if policy == NEW[0]:
        assert later[0]["shadow"]["reason"] == "already_used"
        assert done == [4] and state["count"] == 1
    else:
        assert done == [9,4] and state["count"] == 2
    assert packed(sets,[2,1,3],policy)[1] == [9,4]


def test_usage_untouched():
    active = {20:{X,Y}, 10:{X}, 30:{Y}}
    original = Counter([X,X,Y,Y])
    usage = original.copy()
    chosen,shadow = rescue(NEW[1],0,0,10,active,{20:2,10:1,30:3},usage,1)
    assert chosen == 20 and shadow["eligible"] and usage == original
    assert active == {20:{X,Y}, 10:{X}, 30:{Y}}


@pytest.mark.parametrize("name,canonical", [("criticality","KCL"),("congestion","CL"),("CK","CK"),("CKL","CKL")])
def test_legacy(name,canonical):
    assert normalize(name) == canonical
    events, _ = packed([{X,Y},{X},{Y}],[2,1,3],name)
    assert [e["chosen"] for e in events] == ([9,13] if canonical=="KCL" else [13])
    assert not any("shadow" in x for x in events)
