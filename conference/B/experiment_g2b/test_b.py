"""Preflight unit tests. No real target or evaluation files required."""
import os,sys,subprocess
from pathlib import Path
import pytest
import run_b as run
import preview_b as b
from harvest.routing.magic_terminal_selection import choose_optimal_magic_terminal
from harvest.routing.magic_state_factory import MagicStateFactory
from common_f import check,sha,save,now
from copy import deepcopy
import models_b

P={0:set(),1:set(),2:{0},3:{1},4:{0,1},5:{2},6:set([2,2,3])}
@pytest.mark.parametrize("done,selection,want",[
    (set(),{0},[2]),(set(),{1},[3]),(set(),{0,1},[2,3,4]),
    ({0},{1},[3,4]),({0,1},{2},[5]),({0,1,2},{3},[6]),({0,1,2,3},{4},[])])
def test_joins(done,selection,want):
    assert b.opened(P,done,selection)==want
    ready=lambda d: {k for k,v in P.items()if k not in d and v<=d}
    assert set(want)==ready(done|selection)-(ready(done)-selection)
@pytest.mark.parametrize("bags,expected",[
    ([],(0,0,0)), ([[1]],(0,0,0)), ([[1],[2]],(0,0,0)),
    ([[1],[1]],(1,1,1)),([[1,2],[1],[2]],(2,2,2)),([[1],[1],[1]],(3,1,2))])
def test_routes(bags,expected):
    r=b.overlaps([dict(operation=i,route_cells=[[v,1]for v in bag])for i,bag in enumerate(bags)])
    assert (len(r['pairs']),r['over'],r['excess'])==expected

def test_missing_and_recursion():
    d={};token=b.BRANCH.set(d)
    try:
        with b.probe('AB','t','x') as r:
            b.before_drop(9,None,None,None,None,None)
            assert r['count']==r['calls']==0
            b.record_routes('initial',[0,1],[(0,['p']),(1,['q'])],[None,dict(success=False)])
            assert d['initial']==[]
            with pytest.raises(ValueError):b.record_routes('initial',[],[],[])
            with pytest.raises(ValueError):
                with b.probe('AB','t','x'):pass
    finally:b.BRANCH.reset(token)

def test_isolated_supply():
    p=MagicStateFactory(['p','q','r'],preparation_cycles=1);p.tick()
    for consume in [['p'],['q','r']]:
        q=deepcopy(p)
        for t in consume:assert q.consume(t) and not q.consume(t)
        q.tick();assert q.get_ready_terminals()==['p','q','r']
    assert p.get_stats()['total_consumed']==0
    assert choose_optimal_magic_terminal({'p':(1,0),'q':(0,1),'x':(0,0)},['p','q'],set(),['x'])=='p'

def test_columns():
    assert len(b.NUMERIC)==36 and b.NUMERIC==models_b.FEATURES
    assert set(b.HEADER)==set(models_b.META+models_b.FEATURES)
    assert not set(b.HEADER)&{'n','Y','weight','known','band','repeat','remaining_A','T_A','T_BC'}
    assert len(models_b.ALL)==15 and len(models_b.RIDGE)==10

def test_data_restriction():
    run.ALLOW={run.QNN.resolve()}
    try:
        for folder in (run.G,run.OLD,run.B):
            with pytest.raises(PermissionError):run.watch('open',(str(folder/'events.csv'),'r',os.O_RDONLY))
        run.watch('open',(str(run.QNN),'r',os.O_RDONLY))
    finally:run.ALLOW=None

if __name__=='__main__':
    check(not (run.B/'protocol.json').exists(),'locked')
    tests=['experiment_g/test_policy_g.py','experiment_g/test_verify_g.py','experiment_g2b/test_b.py']
    cmd=[sys.executable,'-B','-m','pytest','-q','-p','no:cacheprovider',*tests]
    res=subprocess.run(cmd,capture_output=True,text=True)
    print(res.stdout,res.stderr,flush=True)
    check(res.returncode==0,'test suite')
    save(run.B/'unit_checks.json',dict(passed=True,cmd=cmd,files={p:sha(p)for p in tests},utc=now(),output=res.stdout))
