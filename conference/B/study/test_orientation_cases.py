from copy import deepcopy
from pathlib import Path

import pytest

from orientation_cases import select_cases, event_record, linked_operations, repeat_evidence, xy


def pair(name,layout="compact",supply="U",width=24,classification="retained",gap=0,valid=True):
    return dict(instance=name,family=name.split("-")[0],width=width,layout=layout,supply=supply,
                classification=classification,gap_change=gap,valid=valid)


def test_extreme_and_control_use_paired_conditions():
    qft=[pair("qft-24",l) for l in ("compact","spaced")]
    invalid=pair("qaoa-aaa",classification="reversal",gap=99,valid="False")
    flip=pair("qaoa-1",classification="reversal",gap=-18)
    other=pair("qaoa-2",classification="reversal",gap=18)
    matched=pair("qaoa-3",gap=-3)
    less_matched=pair("qaoa-4",supply="F1",gap=0)
    out=select_cases([*qft,invalid,other,flip,less_matched,matched])
    assert out["qft24_spaced"] is qft[1]
    assert out["qaoa_reversal"] is flip and out["qaoa_control"] is matched


def test_absent_types_and_qft():
    result=select_cases([pair("qaoa-1")])
    assert all(v is None for v in result.values())
    x=pair("qaoa-1",classification="reversal",gap=3)
    assert select_cases([x])["qaoa_control"] is None


def test_occurrence_join_retains_port_geometry_and_children():
    a,b="m","t"
    def layout(dx):
        return dict(positions={a:[dx,0],b:[dx,1]},ingress={a:[[dx,1]]})
    layouts={"O":layout(1),"T":layout(2)}
    def at(step):
        return {"operation":0,"step":step,"terminals":[a,b],"nodes":[a,b,[3,1]],"edges":[]}
    schedules={d:{p:{0:at(0),1:at(i+1)} for p in ("congestion","criticality")}
               for i,d in enumerate(("O","T"))}
    event={"congestion":0,"criticality":1}
    evidence={d:{"first_differing_drop":event} for d in layouts}
    ops=[{"id":0,"predecessors":[],"qubits":[0]},{"id":1,"predecessors":[0],"qubits":[0]}]
    r,s=linked_operations("trial",layouts,ops,{"0":2,"1":1},evidence,schedules)
    assert s=={0:[1],1:[]}
    assert r[1]["O_congestion_step"]==1 and r[1]["T_congestion_step"]==2
    assert r[0]["T_congestion_port_xy"]=="[2, 0]"
    assert r[0]["O_criticality_route_cells"]==1
    assert xy([3,1],layouts["O"])==(3.5,1.5)


def test_hot_cell_requires_port_ingress_intersection():
    layout=dict(positions={"p":[1.5,1.05],"q":[1.5,3.95]},ingress={"p":[[1,1]]})
    candidate={"operation":7,"terminals":["p","q"],"route_cells":[[1,1],[1,2],[1,3]]}
    event=dict(step=0,drop_index=0,common_state_id="x",overfull=[[[1,1],2],[[1,2],2]],
               congestion=7,criticality=7,active_routes=[candidate],candidates=[candidate],chosen=7)
    sample=dict(decisions=[event],admission=[dict(ready=[7],admitted=[7],ready_terminals=["p"])],schedule=[])
    result=event_record(event,{p:sample for p in ("congestion","criticality")},layout)
    assert result["candidates"][0]["overfull_port_ingress"]==[(1,1)]
    assert result["policies"]["congestion"]["committed"]==[]
    foreign=deepcopy(sample)
    foreign["decisions"][0]["candidates"][0]["route_cells"].clear()
    with pytest.raises(ValueError):
        event_record(event,{"criticality":foreign},layout)


def test_repeats_compare_shadow_on_observed_state():
    def event(step,op,con,crit,levels):
        return dict(step=step,drop_index=0,chosen=op,congestion=con,criticality=crit,
                    candidates=[{"operation":i,"criticality":v} for i,v in enumerate(levels)])
    events=[event(0,1,1,1,[3,3]),event(1,1,2,1,[4,3])]
    data=repeat_evidence({"decisions":events})
    assert data["count"]==2 and data["same_choice"]==data["all_candidate_levels_equal"]==1
    assert repeat_evidence({"decisions":[]})["count"]==0
