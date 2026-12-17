"""Packer-only fixtures under pytest. CLI separately checks full observer parity on QAOA."""
import json
import os
from pathlib import Path
import random
from unittest.mock import Mock

import pytest
import experiment
import harvest
from baseline import schedule_rows
from harvest.layout.engine import LayoutEngine
from harvest.routing.criticality import operation_ids
from inputs_f import guard_a1
from policy_g import capture

CASE = "qaoa-32-s103200-compact-F1-080727c24e91"
OUT = Path("results/followup/G/observer_checks.json")
TARGETS = [
    dict(step=11,idx=4,center=24,leaves=[17,21],
         state="c351667370352cb594fb825f6947acf45e03ae1ac7e05b888609fc66105ec588"),
    dict(step=21,idx=15,center=23,leaves=[49,53],
         state="5ffb31642a226911ab1c2fb9e20e79f9db0ac64886a73c0c787b1cff2c38b2b8"),
]
SOURCE_ID = "03c6ee212aa17f10553a7f53"
for spec in TARGETS:
    spec.update(pair_id=CASE, source_run_id=SOURCE_ID,
                event_id=experiment.digest([CASE,SOURCE_ID,spec["step"],spec["idx"],spec["state"]]))
X, Y, Z = (1,1), (2,1), (3,1)
P3 = [{X,Y},{X},{Y}]


def pack(step, cells=P3, levels=(5,1,2), observed=True):
    engine = LayoutEngine(1,1)
    ids = [13,9,4][:len(cells)]
    engine.steiner_tree = Mock(side_effect=[(s,set()) for s in cells])
    events = []
    result, _, stats = engine.steiner_packing_harvest(
        {}, [["a","b"]] * len(cells), max_iters=0, operation_ids=ids,
        criticalities=dict(zip(ids, levels)), defer_policy="KCL-P3", g_step=step,
        observe_drop=events.append if observed else None)
    assert engine.steiner_tree.call_count == len(cells)
    assert stats["final_conflict_score"] == 0
    return [i for i, row in zip(ids,result) if row["success"]], events


def address(step=0, idx=0):
    return dict(step=step,idx=idx,center=13,leaves=[9,4],state="mock",event_id="unit")


@pytest.mark.parametrize("cells,levels,p3,qualifies,finish", [
    ([{X},{X}],(1,2),False,False,[9]),
    ([{X},{X},{Y}],(1,2,3),False,False,[9,4]),
    ([{X,Y},{X,Z},{Y,Z}],(1,2,3),False,False,[4]),
    (P3,(1,2,3),True,False,[9,4]),
    (P3,(2,1,3),True,False,[9,4]),
    (P3,(3,1,2),True,True,[13]),
    ([{X,Y},{X},{Y,Z}],(3,1,3),True,False,[9,4]),
    ([{X,Y},{X},{Y,Z,(4,1)}],(3,1,3),True,True,[13]),
])
def test_selection(cells, levels, p3, qualifies, finish):
    with capture() as log:
        actual, events = pack(0,cells,levels)
    assert actual == finish and len(events) == log["decisions"]
    assert len(log["first"]) == 1
    state = log["first"][0]
    assert (state["p3"],state["qualifies"],state["forced"]) == (p3,qualifies,False)
    if not qualifies:
        with pytest.raises(ValueError), capture(address()):
            pack(0,cells,levels)


@pytest.mark.parametrize("observed", [False,True])
def test_late_target_and_reset(observed):
    for _ in range(2):
        with capture(address(6,2)) as log:
            assert pack(3,observed=observed)[0] == [13]
            assert pack(6,observed=observed)[0] == [9,4]
            assert pack(7,observed=observed)[0] == [13]
        assert log["interventions"] == 1 and log["decisions"] == 5
        assert [v["idx"] for v in log["first"]] == [0,2,3]
        assert [v["forced"] for v in log["first"]] == [False,True,False]


@pytest.mark.parametrize("target", [address(3,0),address(0,1),address(0,5),
                                    dict(address(),center=14),dict(address(),leaves=[4,9])])
def test_wrong_address(target):
    with pytest.raises(ValueError),capture(target):
        pack(0)
    with capture() as log:
        pack(0)
    assert log["decisions"] == 2 and log["interventions"] == 0


def test_nested_probe_and_duplicate():
    with capture(address()) as primary:
        with capture(None) as probe:
            assert pack(0)[0] == [13]
        assert pack(0)[0] == [9,4]
        assert not probe["interventions"] and primary["interventions"] == 1
        with pytest.raises(ValueError,match="Duplicate"):
            pack(0)


def assert_frozen(log, decisions):
    target = log["target"]
    if target is None:
        assert not log["interventions"]
        return
    first = decisions[target["idx"]]
    assert first["step"] == target["step"] and first["drop_index"] == 0
    assert first["common_state_id"] == target["state"]
    assert first["chosen"] == target["center"] and first["shadow"]["leaves"] == target["leaves"]
    assert not first["shadow"]["fired"] and first["shadow"]["p3"]


def test_hash_failure():
    with capture(address()) as log:
        _,events = pack(0)
    events[0].update(step=0, common_state_id="different")
    with pytest.raises(AssertionError):
        assert_frozen(log,events)


def observer_checks():
    assert Path(harvest.__file__).resolve() == Path("experiment_g/runtime/harvest/__init__.py").resolve()
    assert os.environ["PYTHONHASHSEED"] == "0"
    guard = guard_a1()
    assert guard["passed"]
    manifest = json.loads(Path("results/followup/F/prior/manifest.json").read_text())
    case, = [c for c in manifest["cases"] if c["pair_id"] == CASE]
    assert experiment.file_sha(Path(case["input"])) == case["identity"]["input_sha256"]
    evidence = []
    prefix = {}
    for target in [None,*TARGETS]:
        before_run = None
        code = target["step"] if target else None
        for enabled in (True, False):
            dag, processor = experiment.prepare(case)
            assert experiment.digest(experiment.case_metadata(case,dag,processor)) == experiment.digest(case["identity"])
            trace = experiment.Trace(CASE) if enabled else None
            before = random.getstate()
            with capture(target) as log:
                results = processor.process_entire_dag(
                    dag, mode="harvest", harvest_defer_policy="KCL-P3",
                    harvest_observer=trace.observe if trace else None)
            assert random.getstate() == before
            meta = processor._scheduling_metadata
            assert meta["completed"] and experiment.validate(dag,processor,results,meta)
            schedule = schedule_rows(results, operation_ids(dag.op_nodes()))
            factory = processor.magic_source.get_stats()
            assert len(schedule) == factory["total_consumed"] == case["identity"]["operations"]
            assert meta["total_elapsed_steps"] == factory["current_time"] == 1+max(r["step"] for r in schedule)
            commits = {t:sorted(v["operation"] for v in schedule if v["step"]==t) for t in (11,12,21)}
            assert commits[11] == ([17,21] if code==11 else [24])
            if code!=11:
                assert commits[12] == [17,21]
                assert commits[21] == ([49,53] if code==21 else [23])
            for ref in TARGETS:
                if code is not None and ref["step"]>code:
                    continue
                state, = [r for r in log["first"] if r["step"]==ref["step"]]
                assert state["idx"] == ref["idx"] and state["qualifies"] and state["forced"] == (ref["step"]==code)
                assert state["corrections_before"] == int(ref["step"]==21)
                assert prefix.setdefault(ref["idx"],state["routes"]) == state["routes"]
                if trace:
                    assert trace.decisions[ref["idx"]]["common_state_id"] == ref["state"]
            if trace:
                assert_frozen(log,trace.decisions)
                assert len(trace.decisions)==log["decisions"]
            current = dict(schedule=schedule,factory=factory,metadata=meta,g=log)
            if before_run is None:
                before_run = current
            assert before_run == current
            evidence.append(dict(target_step=code,observer=enabled,commits=commits,metadata=meta,
                                 supply=factory,schedule_sha256=experiment.digest(schedule),
                                 first_routes_sha256=experiment.digest(log["first"]),
                                 interventions=log["interventions"],decisions=log["decisions"]))
    out = dict(passed=True,pair_id=CASE,guard=guard,pid=os.getpid(),role="observer",
               targets=TARGETS,runs=len(evidence),checks=evidence)
    tmp = OUT.with_suffix(".tmp")
    tmp.write_text(json.dumps(out,indent=2,sort_keys=True)+"\n")
    tmp.replace(OUT)
    print("Observer parity passed",len(evidence),"runs")


if __name__ == "__main__":
    observer_checks()
