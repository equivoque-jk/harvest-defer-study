"""Reproduce frozen B conditions, then run policy-only D jobs using the study checkpoint loop."""
import argparse,csv,gzip,json,os,sys
from pathlib import Path
from types import SimpleNamespace
import harvest, experiment, expanded_batch as engine
from batch import write_json, verify_manifest, utc_now, provenance
from experiment import file_sha,digest
from identity_batch import convert_a1
from supply_batch import condition_id,spatial
from policy_d import D1,D2,POLICIES,normalize
from verify_replay import read,check
B=Path('results/followup/B')
ROOT=B.parent/'D'
CODE=Path('experiment_d')
PLAN=Path('plans/D_defer_ablation_v2.md')
B_ID='d660eefc50eaf09426ff56534f2da41a45169f0942e72864deaa48df447df8e8'
REFERENCE=('CL','KCL')
PHASES={'pilot':POLICIES,'D1':tuple(p for p in D1 if p not in REFERENCE),'D2':D2}
def directory(s):return ROOT if s=='main' else ROOT/s
def write_csv(p,rows,fields=None):
    tmp=p.with_suffix('.tmp')
    with tmp.open('w',newline='') as f:
        out=csv.DictWriter(f,fieldnames=fields or list(rows[0]),extrasaction='ignore')
        out.writeheader();out.writerows(rows)
    tmp.replace(p)
def source_hashes():
    src=[PLAN,B/'manifest.json',B/'runs.csv',ROOT/'preserved_sha256.json',ROOT/'unit_tests.log',
         CODE/'policy_d.py',CODE/'test_policy_d.py',CODE/'build_d.py',CODE/'harvest-D.patch',CODE/'run_d.py']
    src+=sorted((CODE/'runtime').rglob('*.py'))+[Path('study')/(k+'.py') for k in ('supply_batch','identity_batch','identity_check')]
    return {str(p):file_sha(p) for p in src}
def check_sources():
    check((CODE/'runtime/harvest/__init__.py').resolve()==Path(harvest.__file__).resolve(),'Select D version of Harvest')
    check(os.environ.get('PYTHONHASHSEED')=='0','Require frozen hash seed')
    check('passed' in (ROOT/'unit_tests.log').read_text(),'Unit test evidence required')
    m=read(B/'manifest.json')
    check(m['manifest_id']==B_ID and m['packer']==experiment.PACKER,'B version')
    verify_manifest(m)
    check(engine.extra_provenance()==m['expansion'],'B thread and source settings')
    return m
def base_fields(c):
    return {**{k:c[k] for k in ('pair_id','instance','family','width','seed','layout','cooldown')},
        'supply':'F'+str(c['cooldown']),'condition_id':condition_id(c),'spatial_sha256':spatial(c),
        **{k:c['identity'][k] for k in ('input_sha256','dag_sha256','layout_sha256','operations')}}
def grid(m,pilot):
    cases=[c for c in m['cases'] if c['family'] in ('qaoa','harvest_random') and c['width'] in (32,40)
           and c['cooldown'] in (1,2) and (not pilot or c['seed']%100==0)]
    check(len(cases)==len(set(condition_id(c) for c in cases))==(16 if pilot else 320),'Grid size')
    check(len(set(c['identity']['dag_sha256'] for c in cases))==(4 if pilot else 80),'DAG count')
    lookup={c['pair_id']:c for c in cases}
    links=[];seen=set();lev={};sp={}
    with (B/'runs.csv').open(newline='') as f:
        for r in csv.DictReader(f):
            c=lookup.get(r['pair_id'])
            if c is None:continue
            bf=base_fields(c)
            check(all(str(v)==r[k] for k,v in bf.items()),'Condition id/geometry')
            check(sp.setdefault((c['instance'],c['layout']),bf['spatial_sha256'])==bf['spatial_sha256'],'Physical identity')
            check(lev.setdefault(c['instance'],r['levels_sha256'])==r['levels_sha256'],'Levels changed')
            check(r['manifest_id']==B_ID and r['status']=='complete','B run')
            p=Path(r['raw_file']);rec=read(p.with_name('record.json'))
            check(rec['raw_sha256']==r['raw_sha256']==file_sha(p) and rec['run_id']==r['run_id'] and
                  rec['attempt']==int(r['attempt']) and rec['makespan']==int(r['makespan']) and
                  rec['completed'] and rec['num_nodes_completed']==c['identity']['operations'],'B raw')
            pol=normalize(r['policy'])
            check((c['pair_id'],pol) not in seen and pol in REFERENCE,'Duplicate reference')
            seen.add((c['pair_id'],pol))
            links.append({**bf,'policy':pol,'source':'B','manifest_id':B_ID,'raw_file':str(p),'levels_sha256':r['levels_sha256'],
                          **{k:rec[k] for k in ('run_id','attempt','status','raw_sha256','makespan','defers','worker_seconds','peak_rss_bytes')}})
    check(len(links)==2*len(cases),'Missing B control')
    return cases,links
def jobs(m):
    for i,c in enumerate(m['cases']):
        # Cycle policy order to avoid a constant position for each key.
        ps=m['policies']; k=i%len(ps)
        for p in ps[k:]+ps[:k]:
            setting=dict(pair_id=c['pair_id'],policy=p,instrumentation='diagnostic',repetition=0)
            setting['run_id']=digest([m['manifest_id'],setting])[:24]
            yield c,setting
def do_run(case,setting,attempt):
    experiment.convert_to_PCB=convert_a1
    result=experiment.run(case,setting['policy'],'diagnostic')
    result.update(setting)
    if result['status']!='complete':
        result['status']='invalid'
    if any(d['chosen']!=max(d['candidates'],key=lambda r:tuple({'K':-r['criticality'],'C':r['conflict_count'],'L':r['route_size'],'O':0}[k] for k in setting['policy']))['operation'] for d in result['decisions']):
        result.update(status='invalid',error='Unexpected final drop')
    raw=attempt/'raw.json.gz'; t=attempt/'raw.json.gz.tmp'
    t.write_bytes(gzip.compress(json.dumps(result,separators=(',',':'),allow_nan=False).encode(),compresslevel=1,mtime=0))
    t.replace(raw)
    return {**{k:v for k,v in result.items() if not isinstance(v,(list,dict))},
            'levels_sha256':digest({str(k):v for k,v in result['criticalities'].items()}),
            'raw_sha256':file_sha(raw),'raw_bytes':raw.stat().st_size}
def freeze(stage,workers,budget):
    pilot=stage=='pilot'
    path=directory(stage)/'manifest.json'
    if path.exists():raise FileExistsError(path)
    b=check_sources()
    cases,refs=grid(b,pilot)
    src=source_hashes()
    if not pilot:
        proof=read(ROOT/'pilot/validation.json')
        pm=load('pilot')
        check(proof['passed'] and proof['exact_reference_matches']==32 and proof['runs']==160,'Check pilot')
        check(pm['sources']==src and proof['runs_sha256']==file_sha(ROOT/'pilot/runs.csv'),'Pilot changed')
        src.update({str(f):file_sha(f) for f in [ROOT/'pilot/validation.json',ROOT/'pilot/manifest.json',CODE/'verify_d.py']})
    m={k:b[k] for k in ('packer','seeds','environment','pcb','expansion','a1_manifest_id')}
    m.update(cases=cases,reference_links=refs,source_manifest_id=B_ID,sources=src,stage=stage,
         workers=1 if pilot else workers,timeout_seconds=480,batch_budget_seconds=budget,instrumentation='diagnostic',
         policies=POLICIES,policy_order='K=-bottom_level,C=overfull_count,L=route_size, O=empty. Lexicographic max, stable first.',
         frozen_utc=utc_now(),phases=['pilot'] if pilot else ['D1','D2'])
    m['manifest_id']=digest(m)
    path.parent.mkdir(parents=True,exist_ok=True)
    write_json(path,m);write_csv(path.parent/'reference_links.csv',refs)
    if not pilot:
        for ph in m['phases']:
            mm={**m,'stage':ph,'policies':PHASES[ph],'parent_manifest_id':m['manifest_id']}
            del mm['manifest_id'];mm['manifest_id']=digest(mm)
            directory(ph).mkdir(exist_ok=True)
            write_json(directory(ph)/'manifest.json',mm)
    print('Frozen',stage,len(cases),'conditions,',len(refs),'linked reference runs,',m['manifest_id'],flush=True)
def load(s):
    m=read(directory(s)/'manifest.json')
    verify_manifest(m)
    check(m['stage']==s and all(file_sha(Path(k))==v for k,v in m['sources'].items()),'Source change')
    check(m['expansion']==engine.extra_provenance(),'Worker thread limits or runner changed')
    return m
def rows(s):
    m=load(s);path=directory(s)
    levels={r['instance']:r['levels_sha256'] for r in m['reference_links']}
    for c,setting in jobs(m):
        sub=path/'runs'/setting['run_id']
        rec=engine.previous_result(sub,setting,m['manifest_id']) if sub.exists() else None
        if not rec:rec={**setting,'status':'missing','attempt':0,'manifest_id':m['manifest_id']}
        if rec['status']=='complete':
            check(rec['levels_sha256']==levels[c['instance']] and rec['num_nodes_completed']==c['identity']['operations'],'Level or count mismatch')
        yield {**base_fields(c), 'source':s,'raw_file':str(sub/('attempt-%03d'%rec['attempt'])/'raw.json.gz'),**rec}
def collect(stage):
    path=directory(stage)
    m=load(stage);rs=[] if stage=='pilot' else m['reference_links'][:]
    for ph in m['phases']:rs.extend(rows(ph))
    check(len(rs)==len(set(r['run_id'] for r in rs))==len(set((r['pair_id'],r['policy']) for r in rs))==10*len(m['cases']),'Coverage')
    fields=list(m['reference_links'][0])+['error']
    write_csv(path/'runs.csv',rs,fields)
    bad=[r for r in rs if r['status']!='complete']
    write_csv(path/'failures.csv',bad,fields)
    print('Indexed',len(rs),'runs, failures',len(bad),flush=True)
    check(not bad,'Unfinished records; inspect failures.csv')
def execute(stage,retry):
    m=load(stage)
    for ph in m['phases']:
        sub=load(ph)
        check(ph=='pilot' or sub['parent_manifest_id']==m['manifest_id'],'Phase mismatch')
        path=directory(ph)
        print('Starting',ph,len(sub['policies'])*len(sub['cases']),'runs',flush=True)
        engine.execute(SimpleNamespace(manifest=path/'manifest.json',retry_failed=retry))
        status=read(path/'progress.json')
        print(status,flush=True)
        if status['statuses']!={'complete':status['planned']}:break
    collect(stage)
def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('action',choices=['freeze','execute','collect','start'])
    parser.add_argument('stage',choices=['pilot','main'])
    parser.add_argument('--workers',type=int,default=6)
    parser.add_argument('--budget',type=int,default=14400,help='wall-clock seconds per phase')
    parser.add_argument('--retry-failed',action='store_true')
    a=parser.parse_args()
    if a.action in ('start','freeze'):freeze(a.stage,a.workers,a.budget)
    if a.action in ('start','execute'):execute(a.stage,a.retry_failed)
    elif a.action=='collect':collect(a.stage)

# Parent and every spawn child install the same jobs and A1 converter.
engine.jobs=jobs
engine.do_run=do_run
experiment.convert_to_PCB=convert_a1
if __name__=='__main__':main()
