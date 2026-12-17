"""Check frozen artifacts, all planned contrasts and H1–H6 against the time matrix."""
from collections import Counter,defaultdict
from pathlib import Path
import csv,json,hashlib,statistics,math,itertools
from policy_d import POLICIES
R=Path('results/followup/D')
def sha(f):
    with f.open('rb') as inp:return hashlib.file_digest(inp,'sha256').hexdigest()
def rows(f):
    with (R/f).open(newline='') as stream:return list(csv.DictReader(stream))
def load(f):
    return json.loads((R/f).read_text())
def same(a,b,label):
    if a!=b:raise ValueError((label,a,b))
def check(a,label):
    if not a:raise ValueError(label)
def save(filename,records):
    with (R/filename).open('w',newline='') as fp:
        w=csv.DictWriter(fp,fieldnames=list(records[0]));w.writeheader();w.writerows(records)
def run():
    pilot,proof=load('pilot/validation.json'),load('validation.json')
    for d,count,ref,path in [(pilot,160,32,'pilot/'),(proof,3200,160,'')]:
        check(d['passed'],'validation not passed')
        same(d['runs'],count,'verification coverage')
        same(d['runs_sha256'],sha(R/(path+'runs.csv')),'frozen table')
        same(d['source_sha256'],sha(Path('experiment_d/verify_d.py')),'verifier version')
        same(d['manifest_id'],load(path+'manifest.json')['manifest_id'],'linked validation')
        same(d['pilot_matches']+d['exact_reference_matches'],ref,'controls')
    timing=[]
    for ph,n in [('pilot',160),('D1',1920),('D2',640)]:
        m=load(ph+'/manifest.json'); p=load(ph+'/progress.json')
        same(p['manifest_id'],m['manifest_id'],ph); same(p['statuses'],{'complete':n},ph)
        same(p['state'],'finished',ph)
        check(all(sha(Path(f))==s for f,s in m['sources'].items()),ph+' source change')
        attempts=list((R/ph/'runs').glob('*/attempt-*/record.json'))
        a=[json.loads(f.read_text()) for f in attempts]
        timing.append(dict(phase=ph,planned=n,completed=p['recorded'],workers=m['workers'],
                         recorded_attempts=len(a),wall_seconds=p['budget_seconds_used'],
                         max_worker_seconds=max(t['worker_seconds'] for t in a),
                         max_rss_bytes=max(t['peak_rss_bytes'] for t in a)))
    save('phase_summary.csv',timing)
    runrows=rows('runs.csv')
    by={(r['pair_id'],r['policy']):r for r in runrows}
    same(len(by),3200,'grid')
    same(Counter(r['source']for r in runrows),dict(B=640,D1=1920,D2=640),'source totals')
    same(len(set(r['run_id']for r in runrows)),3200,'unique IDs')
    same(rows('failures.csv'),[],'failed runs')
    same(len({r['dag_sha256']for r in runrows}),80,'DAG count')
    same(len(rows('f2_progress.csv')),1600,'F2 runs')
    same(sum(int(x['steps']) for x in rows('f2_progress.csv')),
        sum(int(x['makespan'])for x in runrows if x['supply']=='F2'),'F2 step coverage')
    same(sum(int(x['defers'])for x in runrows),proof['totals']['drops'],'all defers')
    same(sum(int(x['makespan'])for x in runrows),proof['totals']['steps'],'all steps')
    check(all(r['passed']=='1' for r in rows('regression_checks.csv')),'regression tests')
    check(all(r['checked']=='1' and not r['violations'] for r in rows('f2_effect_checks.csv')),'F2')
    sm=load('analysis_summary.json');same(sm['all_ten_valid'],320,'matrix coverage')
    same(sm['valid_D1_comparisons'],3840,'D1 comparisons')
    same(sm['valid_D2_comparisons'],640,'D2 comparisons')
    same(sm['valid_traces'],4480,'trace coverage')
    wide=rows('makespans.csv')
    effects={a['pair_id']:a for a in rows('interactions.csv')}
    mat={a['pair_id']:{p:int(a[p]) for p in POLICIES} for a in wide}
    same(len(mat),320,'matrix height')
    old={a['pair_id']:a for a in rows('../B/summary.csv')}
    for i,mm in mat.items():
        for field in ['condition_id','dag_sha256','levels_sha256','input_sha256','layout_sha256']:
            same(len({by[i,p][field]for p in POLICIES}),1,(i,field))
        for p in POLICIES:same(mm[p],int(by[i,p]['makespan']),(i,p))
        same(mm['CL']-mm['KCL'],int(old[i]['delta_steps']),'reproduce B signed delta')
        v=effects[i]
        for f in 'KCL':
            effect=sum(t if f not in p else -t for p,t in mm.items() if p not in ('CK','CKL'))/4
            same(float(v['G_'+f]),effect,(i,f))
        same(int(v['B1_minus_B0']),mm['KCL']-mm['CL']-mm['KC']+mm['C'],i)
        same(int(v['B1_minus_B_noC']),mm['KCL']-mm['CL']-mm['KL']+mm['L'],i)
        same(int(v['P1_minus_P0']),mm['CKL']-mm['KCL']-mm['CK']+mm['KC'],i)
    div={(x['pair_id'],x['baseline'],x['variant']):x for x in rows('divergence.csv')}
    opp={(x['pair_id'],x['baseline'],x['variant']):x for x in rows('opportunities.csv')}
    same(len(div),4480,'divergences');same(len(opp),4480,'opportunities')
    con=rows('contrasts.csv')
    for c in con:
        i,a,b=c['pair_id'],c['baseline'],c['variant']
        d=mat[i][a]-mat[i][b]
        same(int(c['delta_steps']),d if c['stage']=='D1' else -d,(i,a,b))
        same(c['t_drop'],div[i,a,b]['t_drop'],'drop')
        same(bool(c['t_drop']),int(opp[i,a,b]['changed'])>0,'shadow split')
        same(bool(c['t_drop']),int(opp[i,a,b]['reverse_changed'])>0,'reverse split')
        same(int(opp[i,a,b]['drops']),int(by[i,a]['defers']),'all decisions retained')
    for r in rows('by_group.csv'):
        if r['stratum']!='all':continue
        subset=[a['pair_id'] for a in wide if all(r[k] in ('*',a[k])for k in ('supply','family','width','layout'))]
        name=r['metric']
        if name in ('P0','P1') or '_to_' in name:
            a,b=('CK','KC') if name=='P0' else ('CKL','KCL') if name=='P1' else name.split('_to_')
            vals=[mat[k][a]-mat[k][b]for k in subset]
        else: vals=[float(effects[k][name]) for k in subset]
        check(math.isclose(float(r['mean_delta_steps']),statistics.mean(vals),abs_tol=1e-9),'group mean '+name)
        for field,sign in [('improved',1),('equal',0),('worse',-1)]:
            same(int(r[field]),sum((int(v>0)-int(v<0))==sign for v in vals),(name,field))
    for d in rows('h6_cross.csv'):
        same(sum(int(d[k]) for k in ('both_same','same_set_diff_time','diff_set_tie','both_different')),int(d['split']),'H6')
    policy=[]
    for s,f,w,l in itertools.product(['F1','F2'],['qaoa','harvest_random'],['*','32','40'],['*','compact','spaced']):
        sample=[r for r in wide if r['supply']==s and r['family']==f and w in ('*',r['width']) and l in ('*',r['layout'])]
        for p in POLICIES:
            t=[int(a[p]) for a in sample]
            gap=[int(a[p])-int(a['fastest_steps']) for a in sample]
            policy.append(dict(supply=s,family=f,width=w,layout=l,policy=p,conditions=len(sample),
                        inputs=len(set(a['instance']for a in sample)),mean_steps=statistics.mean(t),median_steps=statistics.median(t),
                        fastest_including_ties=gap.count(0),unique_fastest=sum(r['fastest']==p for r in sample),
                        mean_gap_to_best=statistics.mean(gap),worst_gap_to_best=max(gap)))
    save('policy_summary.csv',policy)
    obj=dict(passed=True,conditions=len(wide),runs=len(by),comparisons=len(div),
             group_rows=len(rows('by_group.csv')),match_B=320,regression_rows=len(rows('regression_checks.csv')),
             files={p.name:sha(p)for p in sorted(R.glob('*.csv'))},
             analysis_code={p.name:sha(p)for p in sorted(Path('experiment_d').glob('*.py'))})
    (R/'audit.json').write_text(json.dumps(obj,indent=2)+'\n')
    print({k:v for k,v in obj.items()if not isinstance(v,dict)})
if __name__=='__main__':run()
