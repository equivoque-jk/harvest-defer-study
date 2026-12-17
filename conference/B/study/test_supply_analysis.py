import pytest
from copy import deepcopy
from supply_tables import compare,stats,pct,cast
from supply_cases import structural_trace
from supply_analysis import repeated


def test_direction_change_and_tie():
    x={"delta_steps":-8,"delta_pct":-5.16,"outcome":"worse"}
    y={"delta_steps":2,"delta_pct":0.78,"outcome":"improved"}
    z={"delta_steps":0,"delta_pct":0.0,"outcome":"equal"}
    v=compare(x,y)
    assert v["delta_vs_f1"]==10 and v["abs_delta_vs_f1"]==-6 and v["reversal_vs_f1"]
    assert not compare(x,z)["reversal_vs_f1"] and compare(x,z)["outcome_changed_vs_f1"]
    assert pct(0,0) is None


def test_no_makespan_for_invalid():
    t=stats([dict(valid=False)])
    assert t["valid"]==0 and t["excluded"]==1 and t["mean_delta_pct"] is None


def test_distinguish_step_zero_from_absence():
    assert cast("t_exec","0")==0 and cast("t_exec","") is None
    assert cast("run_id","001203")=="001203"


def test_repeat_shadow_not_conflated_with_count():
    events=[dict(chosen=1,congestion=1,criticality=v,candidates=[{"criticality":2},{"criticality":v}]) for v in (1,2,2)]
    x=repeated({"decisions":events})
    assert x["max_defer_count"]==3 and x["max_defer_same_shadow"]==1 and x["max_defer_equal_levels"]==2


def example(step):
    return {"admission":[dict(step=step,ready=[7],admitted=[7],ready_terminals=["m"])],
            "decisions":[],"schedule":[dict(operation=7,step=step,terminals=["m","q"],nodes=["m","q"],edges=[["q","m"]])]}


def test_alignment_keeps_routes_and_port():
    x,y=example(2),example(4)
    assert structural_trace(x)==structural_trace(y)
    y["schedule"][0]["edges"]=[["m","q"]]
    assert structural_trace(x)==structural_trace(y)
    y["schedule"][0]["terminals"][0]="n"
    assert structural_trace(x)[0]==structural_trace(y)[0]
    assert structural_trace(x)[1]!=structural_trace(y)[1]
