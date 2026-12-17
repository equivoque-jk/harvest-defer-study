"""Small trace fixtures for supply validation. No Harvest experiment is launched."""
from copy import deepcopy

import pytest

from supply_metrics import bounds, metrics, _pattern


def fixture(d,n,serial=False,drop=False,fail=False):
    ports=["a","b","c"]
    supply={"cooldown":d,"ready_terminals":ports} if d else None
    ops=[dict(id=i,needs_magic=True,predecessors=[i-1] if serial and i else []) for i in range(n)]
    adm,packing,schedule,decisions=[],[],[],[]
    cooldowns={p:0 for p in ports}
    t=0
    done=set()
    while len(done)<n:
        available=[p for p in ports if not cooldowns[p]] if d else None
        ready=[i for i in range(n) if i not in done and (not serial or not i or i-1 in done)]
        admitted=ready[:len(available)] if d else ready
        adm.append(dict(step=t,ready=ready,admitted=admitted,ready_terminals=available))
        routes=[]
        for j,op in enumerate(admitted):
            p=available[j] if d else ports[j%3]
            dropped=drop and t==0 and j==0
            success=not (dropped or fail and not t)
            routes.append(dict(operation=op,terminals=[p],success=success))
            if dropped:
                decisions.append(dict(step=t,chosen=op))
            if success:
                done.add(op)
                schedule.append(dict(step=t,operation=op,terminals=[p]))
                if d:
                    cooldowns[p]=d
        if admitted:
            packing.append(dict(step=t,routes=routes,stats={"dropped":int(drop and not t),"reroutes":0}))
        t+=1
        if len(done)<n:
            for p in ports:
                cooldowns[p]=max(0,cooldowns[p]-1)
    waits=sum(not x["admitted"] for x in adm)
    factory=dict(preparation_cycles=d,unlimited=False,num_terminals=3,total_consumed=n,total_wait_cycles=waits,
                 current_time=t,num_ready=sum(not c for c in cooldowns.values())) if d else None
    return dict(status="complete",completed=True,num_nodes_total=n,num_nodes_completed=n,total_elapsed_steps=t,
                makespan=t,operations=ops,factory=factory,identity={
                    "supply":{"cooldown":d},"layout_details":{"initial_supply":supply,"magic_terminals":ports}},
                admission=adm,packing=packing,schedule=schedule,decisions=decisions,drop_steps=len(decisions),
                defers=len(decisions),deferred_repeats=0,reroutes=0,scheduler_idle_admissions=waits,
                supply_admission_blocks=sum(len(x["ready"])-len(x["admitted"]) for x in adm))


@pytest.mark.parametrize("d",[1,2,3,5])
@pytest.mark.parametrize("n",[1,2,3,4,5,6,10,11,12])
def test_simultaneous_and_serial_endpoints(d,n):
    q,r,lo,hi=bounds(n,d)
    assert (q,r)==divmod(n-1,3)
    for serial in (False,True):
        rec=fixture(d,n,serial=serial)
        rows=[]
        result=metrics(rec,rows.append)
        assert len(rows)==rec["makespan"]==(hi if serial else lo)
        assert result["bound_applicable"] and result["progress_violations"]==0
        assert result["consumed"]==n==sum(s["consumed"] for s in rows)
        assert all(s["consumed"]==s["executed_count"] for s in rows)
        assert all(s["admitted_count"]<=3 for s in rows)
        if not serial and n>=4:
            assert rows[0]["consumed_ports"]==["a","b","c"] and rows[d]["available_ports"]==["a","b","c"]
            assert all(r["wait"] for r in rows[1:d])
            assert result["wait_steps"]==q*(d-1)
        if d>=3 and serial and n>=6:
            assert result["first_block"]==0 and result["pattern_persists"] is True
            assert result["remaining_after_block"]==n-3


def test_short_period_counterexample():
    r=metrics(fixture(1,4,serial=True))
    assert r["lower"]==2 and r["upper"]==4 and r["slack"]==2 and r["r"]==0


def test_failed_route_is_not_supply_wait_or_consumption():
    rec=fixture(1,4,serial=True,fail=True)
    rows=[]
    r=metrics(rec,rows.append)
    assert not r["bound_applicable"] and r["progress_violations"]==1
    assert r["first_progress_violation"]==0 and r["routing_failure_steps"]==1
    assert not rows[0]["wait"] and rows[0]["consumed"]==0 and r["wait_steps"]==0
    assert rec["makespan"]>r["upper"]


def test_drop_does_not_consume():
    rows=[]
    r=metrics(fixture(5,5,drop=True),rows.append)
    assert rows[0]["dropped"]==[0] and rows[0]["consumed_ports"]==["b","c"]
    assert rows[1]["available_ports"]==["a"] and rows[1]["executed"]==[0]
    assert r["drop_steps"]==1 and r["consumed"]==5 and r["routing_failure_steps"]==0
    assert r["drop_step_pct"]==100/len(rows)
    assert r["drop_admitted_pct"]==100/r["admitted_steps"]


def test_unlimited_not_finite():
    rows=[]
    result=metrics(fixture(None,6),rows.append)
    assert rows[0]["admitted_count"]==6
    assert all(result[k] is None for k in ("available_sum","wait_steps","progress_violations","consumed",
                                           "bound_applicable","q","r","lower","upper","slack","block_status"))
    assert rows[0]["consumed_ports"] is None and len(rows[0]["ports"])==6


def test_duplicate_port_and_early_reuse_rejected():
    rec=fixture(5,6)
    for row in (rec["packing"][0]["routes"][1],rec["schedule"][1]):
        row["terminals"]=["a"]
    with pytest.raises(ValueError,match="duplicate"):
        metrics(rec)
    rec=fixture(5,6)
    rec["admission"][1]["ready_terminals"]=["a"]
    with pytest.raises(ValueError,match="cooldown"):
        metrics(rec)


def test_wrong_factory_totals_and_order_rejected():
    base=fixture(1,6)
    rec=deepcopy(base)
    rec["factory"]["total_consumed"]-=1
    with pytest.raises(ValueError,match="Factory counters"):
        metrics(rec)
    rec=deepcopy(base)
    rec["admission"][0]["admitted"].reverse()
    with pytest.raises(ValueError,match="admission"):
        metrics(rec)
    base["status"]="incomplete"
    with pytest.raises(ValueError,match="Incomplete"):
        metrics(base)


def test_pattern_count_from_end_of_first_complete_block():
    result=_pattern(5,[0,0,1,5,6,7,10,11,12,15],{5:1,7:2,10:3,15:4})
    assert result["block_status"]=="persists" and result["first_block"]==1
    assert result["remaining_after_block"]==4 and result["drops_after_block"]==7
    assert result["later_full_blocks"]==result["matching_later_blocks"]==1
    assert _pattern(5,[0,1,2,5],{})["block_status"]=="last_full"
    assert _pattern(3,[0,0,0],{})["block_status"]=="not_observed"
    assert _pattern(3,[0,1,2,3,3,4],{})["block_status"]=="broken"
