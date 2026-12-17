"""D: check the actual packed routes with/without diagnostics, including the five rare states."""
from pathlib import Path
import csv, gzip, json, random
from unittest.mock import Mock
import pytest
import experiment
from baseline import schedule_rows
from harvest.layout.engine import LayoutEngine
from harvest.routing.criticality import operation_ids
from policy_d import POLICIES,score_for
from identity_batch import convert_a1

@pytest.mark.parametrize('policy', POLICIES)
def test_ties_recompute(policy):
    def pack(routes,levels):
        eng=LayoutEngine(1,1)
        eng.steiner_tree=Mock(side_effect=[(r,set()) for r in routes])
        events=[]
        result,_,stats=eng.steiner_packing_harvest({},[['a','b']]*len(routes),max_iters=0,
          operation_ids=list(range(len(routes))),criticalities=dict(enumerate(levels)),
          defer_policy=policy,observe_drop=events.append)
        assert stats['final_conflict_score']==0
        return [e['chosen']for e in events]
    x,y=(1,2),(3,2)
    assert pack([{x},{x},{x}],[2,2,2])==[0,1]
    assert pack([{x},{y}],[1,2])==[]
    assert pack([{x,y},{x},{y}],[5,1,2])==([1,2] if policy.startswith('K') else [0])
    assert pack([{x},{x,y}],[1,2])==([1] if policy in ('L','CL') else [0])

@pytest.mark.parametrize('policy', POLICIES)
def test_observer(policy,monkeypatch):
    monkeypatch.setattr(experiment,'convert_to_PCB',convert_a1)
    case=dict(input='inputs/baseline.qpy',layout='compact',shape=(3,2),ports=1,cooldown=None)
    trace=experiment.Trace('observer-d')
    answers=[]
    for observer in (None,trace.observe):
        dag,pr=experiment.prepare(case)
        before=random.getstate()
        results=pr.process_entire_dag(dag,mode='harvest',harvest_defer_policy=policy,harvest_observer=observer)
        assert random.getstate()==before
        answers.append((schedule_rows(results,operation_ids(dag.op_nodes())),pr._scheduling_metadata))
    assert answers[0]==answers[1] and trace.decisions and len(answers[0][0])==9

def test_five_states():
    base=Path('results/followup/B')
    found=0
    for row in csv.DictReader((base/'runs.csv').open()):
        if row['supply']!='F2' or row['policy']!='congestion':continue
        if row['seed'] not in ('103210','203204','203207') or (row['seed']=='103210' and row['layout']!='compact'):continue
        d=json.load(gzip.open(row['raw_file']))['decisions'][0]
        x,y,z={'103210':(2,5,5),'203204':(23,23,29),'203207':(11,13,13)}[row['seed']]
        for p in POLICIES:
            selected=max(d['candidates'],key=lambda a:score_for(p,a['criticality'],a['conflict_count'],a['route_size']))
            assert selected['operation']==(z if p=='L' else x if p=='O' or p.startswith('K') else y)
            found+=1
    assert found==50
