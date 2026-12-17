from copy import deepcopy
from types import SimpleNamespace
import pytest
from harvest.routing.magic_state_factory import MagicStateFactory
import harvest.routing.scheduler as scheduler
from supply_batch import A,condition,condition_id,validate_unit,spatial,read
from supply_metrics import bounds

@pytest.mark.parametrize("d",[1,2,3,5])
def test_port_cycle_and_admission(d,monkeypatch):
    ports=["p0","p1","p2"]
    f=MagicStateFactory(ports,preparation_cycles=d)
    monkeypatch.setattr(scheduler,"node_needs_magic_state",lambda _:True)
    ops=list(range(8))
    f.tick()
    assert f.get_ready_terminals()==ports
    assert scheduler._filter_by_magic_availability(ops,f,ports)==ops[:3]
    assert f.get_stats()["total_consumed"]==0
    assert f.consume("p0") and not f.consume("p0")
    for t in range(1,d):
        f.tick()
        assert f.get_ready_terminals()==ports[1:]
        assert scheduler._filter_by_magic_availability(ops,f,f.get_ready_terminals())==ops[:2]
    f.tick()
    assert f.get_ready_terminals()==ports and f.get_stats()["total_consumed"]==1


def test_manifest_keeps_spatial_layout():
    a=read(A/"manifest.json")
    u,f=a["cases"][:2]
    orig=deepcopy(f)
    unit=[condition(f,d) for d in (1,2,3)]+[f,u]
    validate_unit(unit)
    assert orig==f and len({condition_id(c) for c in unit})==5
    assert len({c["pair_id"] for c in unit})==5 and len({spatial(c) for c in unit})==1
    unit[0]["identity"]["layout_details"]["mapping"].reverse()
    with pytest.raises(ValueError):validate_unit(unit)


@pytest.mark.parametrize("d",[1,2,3,5])
def test_bounds_real_factory(d):
    for n in range(1,13):
        for cap in (1,3):
            f=MagicStateFactory(["a","b","c"],preparation_cycles=d)
            t,count=0,0
            while count<n:
                f.tick()
                for port in f.get_ready_terminals()[:min(n-count,cap)]:
                    assert f.consume(port)
                    count+=1
                t+=1
            q,r,lo,hi=bounds(n,d)
            assert lo<=t<=hi
            assert t==(hi if cap==1 else lo)
            assert q*3+r==n-1
