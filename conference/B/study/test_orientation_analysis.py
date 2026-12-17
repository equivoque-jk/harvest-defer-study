from copy import deepcopy
from collections import Counter
from pathlib import Path
import pytest
from orientation_analysis import classify,cell_usage,resource_splits
from orientation_batch import oriented,ROOT,read,A
from orientation_tables import summarize

@pytest.mark.parametrize("a,b,expected",[(1,-1,"reversal"),(-2,4,"reversal"),(0,1,"emerged"),(0,-2,"emerged"),
                                       (3,0,"disappeared"),(-1,0,"disappeared"),(0,0,"both_tied"),
                                       (2,6,"retained"),(-2,-3,"retained")])
def test_classification(a,b,expected):
    assert classify(a,b)==expected

def make(i,t,p="P",cell=(1,0)):
    return dict(operation=i,step=t,terminals=[p,"q"],nodes=[p,"q",list(cell)],edges=[[p,list(cell)],[list(cell),"q"]])

def test_per_step_cells():
    g=dict(accessible_coordinates=[[1,0],[2,0]],accessible_cells=2)
    x={"run_id":"r","makespan":3,"schedule":[make(0,0),make(1,2,cell=(2,0))]}
    rows=[]
    out=cell_usage(x,g,rows.append)
    assert [v["used_cells"] for v in rows]==[1,0,1]
    assert out["peak_cells"]==1 and out["mean_use_pct"]==100/3
    x["schedule"].append(make(2,0))
    with pytest.raises(ValueError): cell_usage(x,g,lambda _:None)

def test_ports_vs_routes():
    orig={"schedule":[make(0,0),make(1,1),make(2,2)]}
    trans={"schedule":[make(5,0),make(1,1,cell=(0,0)),make(2,2,p="R")]}
    r=resource_splits(orig,trans)
    assert r["t_port_same"]==2 and r["t_route_same"]==1 and r["t_terminal_same"]==2
    assert r["same_set_resource_steps"]==2

def test_spatial_identity():
    geometry=read(ROOT/"layout_map.json")["layouts"]
    cases=read(A/"manifest.json")["cases"]
    for w in (16,24):
        c=next(c for c in cases if c["width"]==w and c["family"]=="qft" and c["cooldown"]==5)
        before=deepcopy(c)
        o,t=(oriented(c,d,geometry) for d in ("O","T"))
        assert o["shape"]==t["shape"][::-1] and c==before
        assert (o["identity"]==t["identity"])==(w==16)
        assert o["identity"]["dag_sha256"]==t["identity"]["dag_sha256"]
        assert o["identity"]["supply"]==t["identity"]["supply"] and o["condition_id"]!=t["condition_id"]

def test_empty_group_has_no_reversal_percentage():
    r=summarize([{"valid":False}])
    assert r["invalid"]==1 and r["reversal_pct"] is None and r["reversal_pct_both_nontie"] is None
