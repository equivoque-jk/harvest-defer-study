"""G2c staged retrospective analysis. Run each phase from conference/B."""
import csv
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import numpy as np
import measures
import model
from model import require, key, TAUS

HOME = Path("experiment_g2c")
PLAN = Path("plans/G2c_center_protection_threshold_v2.md")
B = Path("results/followup/G2b")
C = B.parent/"G2c"
D, NEW = C/"D", C/"NEW"
PIN = "ceb146ecb898fb661d9ab80ef0392af93f75039c09d4e71a11c4a12cbe0d17b9"
ACCESS = {
    "pilot": ["learning/D.csv","learning/D_labels.csv"],
    "train": ["learning/D.csv","learning/D_labels.csv"],
    "predict": ["learning/NEW.csv","prediction_lock.json","predictions.csv"],
    "score": ["learning/NEW_labels.csv","policy_value.csv","audit.json",
              "models/D_predictions.csv","learning/D_labels.csv"],
}
PHASES = ("freeze","pilot","train","predict","score","audit","figures","finish")
READS = []
CREATED = []


def utc():
    return datetime.now(timezone.utc).isoformat()


def sha(p):
    with Path(p).open("rb") as stream:
        return hashlib.file_digest(stream,"sha256").hexdigest()


def digest(data):
    return hashlib.sha256(json.dumps(data,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()


def load(p):
    return json.loads(p.read_bytes())


def read(p):
    with p.open(newline="",encoding="utf-8") as f:
        return list(csv.DictReader(f))


def save(p,obj):
    p.parent.mkdir(parents=True,exist_ok=True)
    content = json.dumps(obj,indent=2,sort_keys=True,ensure_ascii=False,allow_nan=False)
    with p.open("x",encoding="utf-8") as f:
        f.write(content+"\n")
    CREATED.append(p)


def table(p,rows):
    p.parent.mkdir(parents=True,exist_ok=True)
    require(rows,f"empty table {p}")
    cols = list(dict.fromkeys(k for r in rows for k in r))
    with p.open("x",newline="",encoding="utf-8") as f:
        writer = csv.DictWriter(f,fieldnames=cols)
        writer.writeheader()
        writer.writerows(rows)
    CREATED.append(p)


def guard(phase):
    """Limit original data reads to the phase's explicit list. Never write in G2b."""
    source = { (B/p).resolve() for p in ACCESS[phase] }
    cwd = Path.cwd().resolve()
    out = C.resolve()
    libs = [Path(sys.prefix).resolve(),Path(sys.base_prefix).resolve()]
    def hook(name,args):
        if name!="open" or not isinstance(args[0],(str,bytes,os.PathLike)):
            return
        raw,mode,flags = args
        path = Path(os.fsdecode(raw)).resolve()
        if flags is not None and flags & (os.O_WRONLY|os.O_RDWR):
            if out not in path.parents:
                raise PermissionError(f"output outside G2c: {path}")
            return
        if path in source:
            READS.append(str(path.relative_to(cwd)))
            return
        if out in path.parents or path == Path('/dev/urandom'):
            return
        if path.suffix in ('.py','.so','.dylib','.pyc') and any(d in path.parents for d in libs):
            return
        raise PermissionError(f"{phase} forbidden read {path}")
    sys.addaudithook(hook)


def verify_archive():
    require(sha(B/'manifest.json')==PIN,'G2b archive changed')
    files = load(B/'manifest.json')['sha256']
    require(len(files)==822,'G2b count')
    for path,expected in files.items():
        require(sha(path)==expected,f'G2b mismatch {path}')
    return len(files)


def check_inputs():
    """Metadata checker is separate from fitting. No labels or metrics leave this phase."""
    count = verify_archive()
    summary = {}
    instances = set()
    for tag in ('D','NEW'):
        rows = model.sample(read(B/'learning'/f'{tag}.csv'),tag)
        keys = set(model.unique(rows))
        labels = read(B/'learning'/f'{tag}_labels.csv')
        require(keys==set(model.unique(labels)), 'label coverage')
        fname = 'models/D_predictions.csv' if tag=='D' else 'predictions.csv'
        pr = read(B/fname)
        require(len(pr)==len({(*key(p),p['model']) for p in pr})==15*len(rows),'prediction count')
        preds = model.unique([p for p in pr if p['model']=='MSNR'])
        require(keys==set(preds) and all(all(str(r[k])==preds[key(r)][k] for k in model.META)
                                            for r in rows),'prediction identity')
        ids = {r['instance'] for r in rows}
        require(not ids & instances,'D/NEW overlap')
        instances.update(ids)
        summary[tag]=dict(n=len(keys),circuits=len(ids),conditions=len({r['pair_id'] for r in rows}))
    for file, fields in [
        ('models/train_lock.json',{'labels':'learning/D_labels.csv','feature':'learning/D.csv',
          'predictions':'models/D_predictions.csv','model':'models/fit.json'}),
        ('prediction_lock.json',{'feature':'learning/NEW.csv','predictions':'predictions.csv',
          'model':'models/fit.json','train_lock':'models/train_lock.json'})]:
        lock = load(B/file)
        require(lock.pop('lock_id')==digest(lock),'prior lock id')
        require(sha('experiment_g2b/models_b.py')==lock['source_sha256'],'prior code')
        for k,path in fields.items():
            require(sha(B/path)==lock[k+'_sha256'],file+' '+path)
    return dict(files_verified=count,counts=summary,passed=True,manifest=PIN)


def code_state():
    paths = sorted(HOME.glob("*.py")) + [PLAN, HOME/"env.sh"]
    return dict(sha256={str(p):sha(p) for p in paths},python=sys.version,numpy=np.__version__,
                env={k:os.environ.get(k) for k in ('OPENBLAS_NUM_THREADS','OMP_NUM_THREADS',
                      'VECLIB_MAXIMUM_THREADS','PYTHONHASHSEED')})


def freeze():
    require(not (C/'protocol.json').exists(), 'existing freeze')
    inputs = check_inputs()
    result = subprocess.run([sys.executable,"-B","-m","unittest","discover","-s",str(HOME),
                             "-p","test_*.py","-v"],text=True,capture_output=True)
    print(result.stderr, file=sys.stderr)
    require(result.returncode==0 and "test_measures" in result.stderr
            and "test_model" in result.stderr, 'tests failed or absent')
    save(C/'unit_checks.json',dict(passed=True,log=result.stderr.splitlines()))
    return dict(inputs=inputs,code=code_state(),access=ACCESS,taus=TAUS,qs=measures.QS,
                eps=model.EPS,lambda_ridge=.1,folds=model.SIZES,features=model.COLS,
                bootstrap_seed=measures.SEED,repetitions=measures.REPS,
                sources={p:sha(B/p) for p in sorted({p for names in ACCESS.values() for p in names})},
                selector="positive >1e-12, max delta, min p, max tau with 1e-12 tie")


def train_data():
    data = model.sample(read(B/'learning/D.csv'),'D')
    labs = read(B/'learning/D_labels.csv')
    return model.attach(data,labs),labs


def pilot():
    data,_ = train_data()
    fit, out = model.fit_fold(data,0)
    require(len(model.unique(out))==354 and len(fit['kept'])>0, 'pilot prediction count')
    save(C/'pilot/fit.json',fit)
    table(C/'pilot/actions.csv',model.flatten(out))
    return dict(fold=0,train=fit['train'],test=len(out),train_mass=fit['train_weight'],
                test_mass=fit['test_weight'],overlap=fit['overlap'],
                max_error=fit['max_abs_prediction_diff'],disagreements=fit['action_disagreements'])


def summarize(path,data,boot):
    result = measures.analyze(data,boot=boot)
    for name,rows in result.items():
        table(path/(name+'.csv'),rows)
    table(path/'identical.csv',model.comparisons(data))
    for r in result['conditions']:
        require(r['oracle']+1e-10>=max(r['M'],r['delta_BC']),'quota bound')
    return result


def train():
    data, labs = train_data()
    folds = {r['pair_id']:{k:r[k] for k in ('fold','instance','seed','width','pair_id','layout')} for r in data}
    table(D/'folds.csv',list(folds.values()))
    # The pilot was sealed under this same protocol and used no validation scores.
    estimates = model.reload_actions(read(C/'pilot/actions.csv'))
    fits = [load(C/'pilot/fit.json')]
    for f in range(1,5):
        fit, oof = model.fit_fold(data,f)
        estimates.extend(oof)
        fits.append(fit)
    save(D/'fits.json',fits)
    ix = model.unique(estimates)
    require(ix.keys()==model.unique(data).keys(),'OOF keys')
    rows = [ix[key(r)] for r in data]
    require(all(a['fold']==b['fold'] for a,b in zip(rows,data,strict=True)),'fold mismatch')
    table(D/'actions.csv',model.flatten(rows))
    save(D/'oof_lock.json',dict(utc=utc(),sha256=sha(D/'actions.csv'),events=len(rows)))
    model.attach(rows,labs)
    selected = model.select(rows,80)
    result = summarize(D,rows,False)
    require(selected['tau']==model.choose(result['threshold']),'selection disagreement')
    selected['omit_one_fold'] = [dict(excluded=i,**model.select([r for r in rows if r['fold']!=i],64))
                                 for i in range(5)]
    save(D/'selection.json',selected)
    return dict(tau=selected['tau'],n=len(rows),fold_sizes=[f['test'] for f in fits],
                max_error=max(f['max_abs_prediction_diff'] for f in fits),
                disagreements=sum(f['action_disagreements'] for f in fits))


def predict():
    tau = load(D/'selection.json')['tau']
    records = model.sample(read(B/'learning/NEW.csv'),'NEW')
    lock = load(B/'prediction_lock.json')
    require(sha(B/'predictions.csv')==lock['predictions_sha256'] and
            sha(B/'learning/NEW.csv')==lock['feature_sha256'],'changed source')
    preds = model.unique([r for r in read(B/'predictions.csv') if r['model']=='MSNR'])
    out = []
    for r in records:
        p = preds[key(r)]
        require(all(str(r[k])==p[k] for k in model.META),'metadata')
        v = model.event(r,-float(p['prediction']))
        require(v['J'][0]==1-int(p['I'])==int(p['action']=='A'),'original action')
        out.append(v)
    require(len(out)==len(preds)==1916,'predict size')
    table(NEW/'actions.csv',model.flatten(out))
    return dict(tau=tau,n=len(out),action_table=sha(NEW/'actions.csv'),original_match=len(out))

def score():
    tau = load(D/'selection.json')['tau']
    rows = model.reload_actions(read(NEW/'actions.csv'))
    model.attach(rows,read(B/'learning/NEW_labels.csv'))
    j = TAUS.index(tau)
    annotated = model.flatten(rows)
    for a,r in zip(annotated,rows,strict=True):
        a['selected_action'] = 'A' if r['J'][j] else 'BC'
        a['selected_delta'] = -r['J'][j]*r['Y']
        a['selected_time'] = r['T_BC']-a['selected_delta']
    table(NEW/'events.csv',annotated)
    all_rows = summarize(NEW,rows,True)
    reduced = [r for r in rows if not r['repeat']]
    require(len(reduced)==1522,'repeat exclusion')
    nr = summarize(NEW/'no_repeat',reduced,True)
    old = {r['scope']:r for r in read(B/'policy_value.csv') if r['model']=='MSNR'}
    # In-sample reference is unlocked only AFTER scoring the frozen policy.
    original = [r for r in read(B/'models/D_predictions.csv') if r['model']=='MSNR']
    model.attach(original,read(B/'learning/D_labels.csv'))
    w = model.weight(original,80)
    p_i = np.array([1-int(r['I']) for r in original])
    y = np.array([r['Y'] for r in original])
    require(all(actions_match(r,a) for r,a in zip(original,p_i,strict=True)),'in-sample actions')
    mu_i = {}
    for r in original:
        mu_i.setdefault(r['pair_id'],[]).append(r['Y'])
    avg = {k:sum(v)/len(v) for k,v in mu_i.items()}
    between = float(w @ (-p_i*np.array([avg[r['pair_id']] for r in original])))
    d0 = float(w @ (-p_i*y))
    d_ref = dict(A_choices=int(p_i.sum()),delta_BC=d0,between=between,within=d0-between,G=float(w@y)+d0)
    for k,v in d_ref.items():
        require(abs(v-float(old['D'][k]))<1e-10,k+' D archive')
    ref = {'D_in_sample':d_ref}
    for name,res in [('NEW',all_rows),('no_repeat',nr)]:
        require(res['draws'][0]['draws_sha256']==load(B/'audit.json')['draws_sha256'],'draws')
        v = res['threshold'][0]
        for field in ('delta_BC','G','within','between'):
            for ext in ('','_lo','_hi'):
                require(abs(v[field+ext]-float(old[name][field+ext]))<1e-10,'prior '+field+ext)
        require(v['A_choices']==int(old[name]['A_choices']),'A count')
        ref[name]=dict(n=v['events'],A_choices=v['A_choices'],delta_BC=v['delta_BC'],
                       lo=v['delta_BC_lo'],hi=v['delta_BC_hi'])
    save(NEW/'reproduction.json',ref)
    row=all_rows['threshold'][j]
    save(C/'primary.json',dict(tau=tau,full=row,no_repeat=nr['threshold'][j],
                               paired_draws=all_rows['draws'][0]))
    return dict(tau=tau,n=len(rows),no_repeat=len(reduced),delta_BC=row['delta_BC'],
                interval=[row['delta_BC_lo'],row['delta_BC_hi']],p=row['p'])


def actions_match(r,a):
    return int(float(r['prediction']) < -model.EPS)==a==int(r['action']=='A')


def audit():
    p = subprocess.run([sys.executable,"-B",str(HOME/"audit.py")],text=True,
                       stdout=subprocess.PIPE,check=True)
    audit = json.loads(p.stdout)
    require(audit['passed'] and audit['tau']==load(C/'primary.json')['tau'],'audit')
    save(C/'audit.json',audit)
    return {'verified':audit['passed'],'actions':audit['actions_verified']}


def figures():
    subprocess.run([sys.executable,"-B",str(HOME/"figures.py")],check=True)
    for f in ('threshold','rank'):
        path=C/'figures'/(f+'.png')
        require(path.stat().st_size>10000,'missing plot')
        CREATED.append(path)
    return dict(panels=2)


def lock_path(phase):
    return C/{"freeze":"protocol.json","pilot":"pilot/validation.json","train":"D/train_lock.json",
              "predict":"prediction_lock.json","score":"score_lock.json","audit":"audit_lock.json",
              "figures":"figure_lock.json","finish":"manifest.json"}[phase]


def history(phase):
    parent = None
    for step in PHASES[:PHASES.index(phase)]:
        rec = load(lock_path(step))
        require(rec.pop('lock_id')==digest(rec) and rec['passed'] and rec['parent']==parent,step+' seal')
        if step=='freeze':
            require(rec['code']==code_state(),'frozen code, environment or plan changed')
        for path, sha256 in rec['artifacts'].items():
            require(sha(path)==sha256,'changed '+path)
        parent=sha(lock_path(step))
    return parent


def finish():
    require(verify_archive()==822,'preservation')
    paths = [p for p in C.rglob('*') if p.is_file() and p.name!='.DS_Store']
    paths += list(HOME.glob('*.py'))+[HOME/'env.sh',PLAN,Path('reports/B_experiment_G2c.md')]
    require((C/'README.md') in paths,'readme')
    return dict(relative_to='conference/B',prior_manifest=PIN,prior_rechecked=822,
                files=len(paths),sha256={str(p):sha(p) for p in sorted(paths)})


def main(phase):
    started = utc()
    require(sys.flags.optimize==0,'run without -O')
    require(phase in PHASES and not lock_path(phase).exists(),'unknown or completed phase')
    parent = history(phase)
    if phase in ACCESS:
        args = load(C/'protocol.json')
        guard(phase)
        for name in ACCESS[phase]:
            require(sha(B/name)==args['sources'][name],'input hash mismatch')
    result = globals()[phase]()
    record = dict(phase=phase,started=started,completed=utc(),passed=True,parent=parent,
                  prior_reads=sorted(set(READS)),artifacts={str(p):sha(p) for p in CREATED},**result)
    save(lock_path(phase),dict(record,lock_id=digest(record)))
    print(phase,'PASS',sha(lock_path(phase)),{k:v for k,v in result.items() if k not in
                                              ('code','inputs','sources','features','sha256','access')})


if __name__=='__main__':
    main(sys.argv[1])
