"""Geometry checks that the schedule validator does not cover."""
import pytest
from orientation_geometry import geometry, inspect_graph


@pytest.mark.parametrize("preset,ncells,edges,shape,spacing",[
    ("compact",138,298,(15,11),2),
    ("spaced",253,520,(20,14),3),
])
def test_rectangular_access_and_qubit_remapping(preset,ncells,edges,shape,spacing):
    o,t = [geometry(24,preset,d) for d in ("O","T")]
    assert (o["width"],o["height"]) == shape
    assert (t["width"],t["height"]) == shape[::-1]
    assert o["area"] == t["area"]
    assert o["mapping"][4] == [[2+spacing,2]]
    assert t["mapping"][4] == [[2,2+4*spacing]]
    assert o["geometry_sha256"] != t["geometry_sha256"]
    for rec in (o,t):
        assert rec["accessible_cells"] == rec["routing_cells"] == ncells
        assert len(rec["weighted_edges"]) == rec["cell_edges"]+rec["cell_terminal_edges"] == edges
        assert len(set(map(tuple, rec["accessible_coordinates"]))) == ncells
        assert len(rec["positions"]) == rec["terminals"] == 4*24+3
        assert rec["nearest"][0]["center"] == [2.5,2.5]
        assert rec["mean_distance"] == pytest.approx(sum(q["distance"] for q in rec["nearest"])/24)
        for port in rec["magic_terminals"]:
            [(x,y)] = rec["ingress"][port]
            assert y == 1
            assert rec["positions"][port] == [x+.5,1.05]
    assert o["mean_distance"] < t["mean_distance"]


@pytest.mark.parametrize("preset",["compact","spaced"])
def test_square_all_fields_equal_except_orientation(preset):
    o,t = [geometry(16,preset,d) for d in ("O","T")]
    assert {k:v for k,v in o.items() if k!="orientation"} == {k:v for k,v in t.items() if k!="orientation"}


def test_component_requires_data_and_magic_terminal():
    x,y,z = (0,0),(1,0),(2,0)
    graph={"d":[(x,0)],"p":[(y,0)],x:[("d",0),(y,1)],y:[(x,1),("p",0)],z:[("e",0)],"e":[(z,0)]}
    rec=inspect_graph(graph,["p"])
    assert rec["accessible_coordinates"] == [x,y]
    assert rec["routing_cells"] == 3 and rec["vertices"] == 6 and rec["edges"] == 4


@pytest.mark.parametrize("bad",[
    {"p":[((1,0),0)], (1,0):[]},
    {"p":[((1,0),0)], (1,0):[("p",1)]},
    {"p":[((1,0),0),((1,0),0)], (1,0):[("p",0)]},
])
def test_malformed_weighted_graph(bad):
    with pytest.raises(ValueError):
        inspect_graph(bad,["p"])
