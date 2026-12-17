"""Unit and integration checks for the postprocessing contrasts, not performance observations."""
from copy import deepcopy
from pathlib import Path
import json
import pytest

import identity_analysis as a
import identity_tables as t
from identity_batch import ROOT
from identity_check import indexed, manifests


def commit(i=0,step=0,port="T0"):
    return {"operation":i,"step":step,"terminals":[port,"q0","q1"],
            "nodes":[port,[0,1],[1,1],"q0","q1"],"edges":[[port,[0,1]],[[0,1],[1,1]]]}


def trace(schedule, choices=()):
    return {"schedule":schedule, "decisions":[dict(step=0,chosen=d) for d in choices]}


def test_route_normalization_and_port():
    x=commit()
    y=deepcopy(x)
    y["edges"]=[e[::-1] for e in reversed(y["edges"])]
    y["nodes"].reverse()
    y["terminals"][1:]=reversed(y["terminals"][1:])
    assert a.resource_key(x)==a.resource_key(y)
    assert a.resource_key(x)!=a.resource_key(commit(port="T1"))


FIRST=dict(step=0,drop_index=0,common_state_id="state")


def test_drop_order_then_split():
    x=trace([commit(),commit(1,1),commit(2,2)],[1,2])
    y=trace([commit(),commit(2,1),commit(1,2)],[2,1])
    s=a.splits(x,y,FIRST)
    assert s["only_drop_order_at_split"] and s["t_drop"]==0 and s["t_exec"]==s["t_resource"]==1
    assert s["t_resource_same"] is None and s["split_type"]=="delayed"


def test_only_port_earlier():
    x=trace([commit(),commit(1,1)],[1,2])
    y=trace([commit(port="T1"),commit(2,1)],[2,1])
    s=a.splits(x,y,FIRST)
    assert s["resource_same_before_exec"] and s["t_resource_same"]==s["t_resource"]==0
    assert s["t_exec"]==1
    with pytest.raises(ValueError):
        a.splits(x,y,None)


def test_equal_choice_and_distinct_order():
    x=trace([commit()],[1,2])
    y=trace([commit()],[2,1])
    s=a.splits(x,y,FIRST)
    assert s["split_type"]=="same_execution" and s["t_exec"] is None
    assert s["only_drop_order_at_split"] and s["t_resource"] is None
    assert a.splits(x,x,None)["split_type"]=="no_choice_difference"


def test_post_split_port_only():
    x=trace([commit(0,0),commit(1,1)],[5])
    y=trace([commit(2,0),commit(1,1,"T1")],[4])
    s=a.splits(x,y,FIRST)
    assert s["t_exec"]==s["t_resource"]==0 and s["resource_same_after_exec"]
    assert s["t_resource_same"]==1 and not s["resource_same_before_exec"]


def test_exclusions_and_zero_cells():
    rows=[dict(valid=True,a0_outcome="equal",a1_outcome="improved"),dict(valid=False)]
    m=list(t.transitions(rows))
    assert len(m)==9 and sum(r["count"] for r in m)==1
    assert [r for r in m if r["count"]]==[{"a0":"equal","a1":"improved","count":1}]


def test_diagnostic_integration(tmp_path,monkeypatch):
    old,new=manifests("pilot")
    stages={"a0":old,"a1":new}
    jobs={s:indexed(m) for s,m in stages.items()}
    maps={v["instance"]:v["source_op_id_to_a1_op_id"] for v in
          map(json.loads,(ROOT/"operation_map.jsonl").read_text().splitlines())}
    monkeypatch.setattr(a,"EXAMPLES",set())
    monkeypatch.setattr(a,"ROOT",ROOT/"pilot")
    before={r["pair_id"]:{k:str(v) for k,v in r.items()} for r in t.load_csv(a.BASE/"summary.csv")}
    runs=[]
    rows=[]
    for c in new["cases"]:
        row,records=a.process(c,jobs,stages,maps[c["instance"]],before[c["pair_id"]])
        rows.append(row)
        runs.extend(records)
    assert len(rows)==16 and len(runs)==32
    assert t.summarize(rows)["valid"]==16
    assert t.summarize([r for r in rows if not r["changed"]])["gap_unchanged"]==8
    assert sum(x.get("full_control_match") is True for x in runs)==16
    trial=next(x for x in rows if x["pair_id"]=="vqe_su2-12-compact-unlimited")
    assert [trial[x] for x in ("congestion_saving","criticality_saving","gap_change")]==[42,37,-5]
    assert trial["a1_outcome"]=="equal"
    t.write_json(tmp_path/"pilot.json",t.summarize(rows))
    assert json.loads((tmp_path/"pilot.json").read_text())["inputs"]==4
