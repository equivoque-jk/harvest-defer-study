"""Split, checkpoint and prefix regression tests using existing G records."""
import pytest
from copy import deepcopy
from run_g2 import *
from validate_g import pair
from verify_g import verify

@pytest.fixture(scope='module')
def data():
    x=g.grid()
    cases=[c for c in x['cases']if c['family']=='qaoa'and c['supply']=='F1']
    return x,cases

def test_split(data):
    x,cases=data
    keys=[]
    for stage,n in [('pilot',25),('main',3735)]:
        cs=select(cases,x,stage)
        manifest=dict(stage=stage,cases=cs,manifest_id=stage)
        q=list(jobs(manifest))
        assert len(q)==n and len({s['run_id']for c,s in q})==n
        keys.append({(s['pair_id'],s['event_id'])for c,s in q})
        if stage=='pilot':
            assert sum(c['target'] is None for c,s in q)==5
            assert sum((c['target']or {}).get('ordinal')==1 for c,s in q)==5
    assert len(keys[0]&keys[1])==15

@pytest.mark.parametrize('field,value',[('idx',4),('ordinal',1),('ordinal',23),('state','bad'),('event_id','bad'),('step',11)])
def test_invalid(data,field,value):
    x,cases=data
    seq=x['events'][cases[0]['pair_id']]
    with pytest.raises(ValueError):
        allow('main',dict(seq[1],**{field:value}),seq,(103200,'compact'))

def test_stages(data):
    x,cases=data
    seq=x['events'][cases[0]['pair_id']]
    allow('pilot',seq[0],seq,(103200,'compact'))
    with pytest.raises(ValueError):allow('main',seq[0],seq,(103200,'compact'))
    with pytest.raises(ValueError):allow('main',None,seq,(103200,'compact'))
    with pytest.raises(ValueError):allow('pilot',seq[2],seq,(103200,'compact'))

def test_archive_t21(data):
    x,cases=data
    c=cases[0]; k=c['pair_id']
    target=x['events'][k][1]
    a=rawrow(next(r for r in rows(G/'G0/runs.csv') if r['pair_id']==k))
    b=rawrow(next(r for r in rows(G/'pilot/runs.csv') if r['pair_id']==k and r['step']=='21'))
    assert verify(b,c,target)['interventions']==1 and pair(a,b,target)['Y']==0
    b['g']['interventions']=2
    with pytest.raises(ValueError):pair(a,b,target)
    b['g']['interventions']=1
    b['admission'][0]['altered']=1
    with pytest.raises(ValueError):pair(a,b,target)

def test_resume(tmp_path):
    f=tmp_path/'attempt-001'
    f.mkdir()
    setting={'run_id':'event'}
    save(f/'record.json',dict(setting,status='complete',manifest_id='locked'))
    assert prior(tmp_path,setting,'locked')['status']=='complete'
    with pytest.raises(ValueError):prior(tmp_path,dict(run_id='different'),'locked')
    with pytest.raises(ValueError):prior(tmp_path,setting,'stale')

if __name__=='__main__':
    import subprocess,sys
    check(not (OUT/'protocol.json').exists(),'tests already locked')
    cmd=[sys.executable,'-B','-m','pytest','-p','no:cacheprovider','-q',
         'experiment_g/test_policy_g.py','experiment_g/test_verify_g.py','experiment_g2/test_g2.py']
    r=subprocess.run(cmd,capture_output=True,text=True)
    print(r.stdout,r.stderr)
    check(r.returncode==0,'tests')
    save(OUT/'unit_checks.json',dict(passed=True,cmd=cmd,files={k:sha(k)for k in cmd[-3:]},output=r.stdout,utc=now()))
