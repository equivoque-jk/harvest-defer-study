"""Frozen F v2 identifiers, paired reference rows and atomic I/O. Run from conference/B."""
import csv, gzip, hashlib, json, os
from pathlib import Path
from collections import Counter,defaultdict
from datetime import datetime, timezone

BASE=Path('results/followup')
F=BASE/'F'; CODE=Path('experiment_f'); PLAN=Path('plans/F_p3_criticality_v2.md')
PLAN_HASH='721b40aa8588bcc2a87957b2553483d5c1e401329aecbc6c3ad370ae4857ea3d'
V1='7a261a4d6997b15ee2eea28161ae0cb782fdb763805be6b5ed95f65612584837'
ID_HASH={'D':'b6491c79a8b6c71529e62acc061b5fc2141b9664509f822b39506bd8b858e489',
         'E':'06ba446562da897d1cbc37be31ef0c46b08d6508eb830a699d92da92c9eeee37'}
ONCE='KCL-P3-1'; REPEAT='KCL-P3'; NEWPOL=(ONCE,REPEAT)
FULL=('KCL',ONCE,REPEAT,'CKL','CL','CK')
EPILOT={'E3-c3_0010-8321d82f1daf0f':0,'E3-c3_0010-96973b6948b896':1,
'E3-c3_0004-bd5e8b4d71949e':0,'E3t-c3_0004-8d4e373a62ff8e':None}
def pilot_case(c):
    return c['pair_id'] in EPILOT or c.get('seed') in (103200,104000,203200,204000)
def expected_pilot(c):
    if c['pair_id'] in EPILOT:return EPILOT[c['pair_id']]
    return {(103200,'compact',1):12,(103200,'spaced',1):14,(104000,'compact',1):4,(104000,'spaced',1):8}.get((c['seed'],c['layout'],c['cooldown']))
def policies(c):return FULL if c['block'] in ('D','NEW') else FULL[:4]
def check(ok,msg):
    if not ok:raise ValueError(msg)
def now():return datetime.now(timezone.utc).isoformat(timespec='seconds')
def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def digest(o):return hashlib.sha256(json.dumps(o,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
def read(p):return json.loads(Path(p).read_bytes())
def rows(p):
    with Path(p).open(newline='') as f:return list(csv.DictReader(f))
def table(p,data,fields=None):
    data=list(data);tmp=p.with_suffix(p.suffix+'.tmp')
    fields=fields or list(dict.fromkeys(k for r in data for k in r))
    with tmp.open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=fields,extrasaction='ignore');w.writeheader()
        for r in data:w.writerow({k:json.dumps(x,separators=(',',':')) if type(x) in (dict,list,tuple) else x for k,x in r.items()})
    tmp.replace(p)
def save(p,obj):
    tmp=p.with_suffix(p.suffix+'.tmp')
    tmp.write_text(json.dumps(obj,ensure_ascii=False,sort_keys=True,indent=1,allow_nan=False)+'\n');tmp.replace(p)
def rawrow(r):
    b=Path(r['raw_file']).read_bytes()
    check(hashlib.sha256(b).hexdigest()==r['raw_sha256'],r['raw_file'])
    obj=json.loads(gzip.decompress(b))
    check(obj['run_id']==r['run_id'] and obj['pair_id']==r['pair_id'] and obj['status']==r['status']=='complete'
          and obj['makespan']==int(r['makespan']) and obj['completed'],r['run_id'])
    return obj
INFO=['pair_id','block','instance','family','width','seed','layout','supply','cooldown','template','gap','repeat','tier','leaf','mode','proposal','a','m','condition_id']
def info(c):
    return {**{k:c.get(k) for k in INFO},**{k:c['identity'][k] for k in ('dag_sha256','input_sha256','layout_sha256','operations')}}
def collect_prior():
    check(sha(PLAN)==PLAN_HASH and sha(PLAN.with_name('F_p3_criticality.md'))==V1,'Plan')
    check(not (F/'prior_grid.json').exists(),'already linked')
    grid={};links=[];seen=set();src={}
    for name in ('D','E'):
        p=BASE/name;m=read(p/'manifest.json')
        check(m['manifest_id']==digest({k:v for k,v in m.items()if k!='manifest_id'}) and sha(p/'runs.csv')==ID_HASH[name],name)
        src[name]=m['manifest_id']
        for old in m['cases']:
            if old.get('block','D') not in ('D','E3','E3t'):continue
            c=dict(old);i=c['pair_id']
            c.update(block=c.get('block','D'),supply='F'+str(c['cooldown']))
            c.setdefault('family','synthetic');c.setdefault('width',16);c.setdefault('instance',i)
            check(i not in grid and sha(c['input'])==c['identity']['input_sha256'] and c['ports']==3 and c['side']=='top','input '+i)
            grid[i]=c
        for r in rows(p/'runs.csv'):
            i=r['pair_id'];k=r['policy']
            if i not in grid or k not in policies(grid[i]) or k in NEWPOL:continue
            c=grid[i];check((i,k) not in seen and r['status']=='complete','reference')
            seen.add((i,k));c.setdefault('condition_id',r.get('condition_id') or digest([name,i]))
            check(sha(r['raw_file'])==r['raw_sha256'] and all(c['identity'][q]==r[q] for q in ('input_sha256','dag_sha256','layout_sha256')),'reference SHA')
            original=r.get('source',name)
            links.append(dict(info(c),source=original,original_policy={'KCL':'criticality','CL':'congestion'}.get(k,k) if original=='B' else k,
              **{x:r[x] for x in ('run_id','manifest_id','policy','attempt','status','makespan','defers','worker_seconds','peak_rss_bytes','raw_sha256','raw_file')}))
    check(len(links)==len({x['run_id']for x in links})==4016 and len(grid)==1688 and sum(map(pilot_case,grid.values()))==20,'prior count')
    check(seen=={(i,p)for i,c in grid.items()for p in policies(c) if p not in NEWPOL},'prior coverage')
    table(F/'reference_links.csv',links)
    cfg=dict(sources=src,plan=PLAN_HASH,cases=list(grid.values()),reference_sha256=sha(F/'reference_links.csv'))
    save(F/'prior_grid.json',dict(cfg,grid_id=digest(cfg)))
    print('Prior reference records',Counter(r['source']for r in links),'conditions',Counter(c['block']for c in grid.values()))
if __name__=='__main__':collect_prior()
