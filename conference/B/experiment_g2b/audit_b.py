"""Independent, post-score audit for G2b. Run in conference/B after scoring.

Read-only replay of the tables and prior reference traces. The only output is
results/followup/G2b/audit.json. No scheduler or model module is imported.
"""
import csv
import gzip
import hashlib
import json
import math
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np


B = Path("results/followup/G2b")
G = B.parent / "G"
P = B.parent / "G2"
LEARN = B / "learning"
MODELS = B / "models"
PLAN = Path("plans/G2b_one_step_lookahead_v2.md")
KEY = ("pair_id", "event_id")
IDENT = KEY + ("ordinal", "step", "block", "seed", "width", "instance", "layout")
BASE = "g kA dk cA dc lenA lenBC ready".split()
S = "n_A n_BC s_pos".split()
N = "a_A j_A h_A a_BC j_BC h_BC".split()
R = "e_A o_A f_A q_A e_BC o_BC f_BC q_BC".split()
ADMIT = "admit_A admit_BC s_admit_pos".split()
EXT = [s + "_" + arm for arm in ("A","BC")
       for s in ("initial_pairs","initial_over","initial_excess","reroutes")]
NAMES = BASE + S + N + R + ADMIT + EXT
COLS = {"M0":BASE, "MS":BASE+S, "MN":BASE+N, "MR":BASE+R, "MSN":BASE+S+N,
        "MSR":BASE+S+R, "MNR":BASE+N+R, "MSNR":BASE+S+N+R,
        "MNA":BASE+N+ADMIT, "MEXT":BASE+S+N+R+EXT}
POLICIES = ["A", "BC", "g0", "g2", "s", *COLS]
PAIRS = {("MSNR",k) for k in POLICIES if k!="MSNR"} | {
    ("MS","M0"), ("MN","M0"), ("MR","M0"), ("MEXT","MSNR"), ("MNA","MN")}
COVERAGE = {"D":1819, "NEW":1916, "no_repeat":1522}


def require(condition, what):
    if not condition:
        raise ValueError(what)


def equal(x, y, label, tol=1e-9):
    if not np.allclose(np.asarray(x,dtype=float), np.asarray(y,dtype=float),
                       atol=tol, rtol=0, equal_nan=False):
        raise ValueError(f"{label} mismatch: {str(x)[:160]} vs {str(y)[:160]}")


def sha(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def digest(x):
    return hashlib.sha256(json.dumps(x,sort_keys=True,separators=(",",":"),
                                     allow_nan=False).encode()).hexdigest()


def read(path):
    return json.loads(Path(path).read_bytes())


def rows(path):
    with path.open(encoding="utf-8",newline="") as stream:
        yield from csv.DictReader(stream)


def unique(seq, fields=KEY):
    out = {}
    for row in seq:
        key = tuple(row[f] for f in fields)
        require(key not in out, f"Duplicate {key}")
        out[key] = row
    return out


def locked(path, key):
    d = read(path)
    require(d[key]==digest({k:v for k,v in d.items() if k!=key}),str(path))
    return d


def integrity():
    protocol = locked(B/"protocol.json","protocol_id")
    require(protocol["files"][str(PLAN)]==sha(PLAN), "G2b plan")
    require(protocol["files"]["experiment_g2b/audit_b.py"]==sha(__file__), "Auditor source")
    for stage,count,total in (("pilot",98,392),("main",3735,7470)):
        d=B/stage
        result=read(d/"validation.json")
        require(result["passed"] and result["events"]==count and result["virtual_steps"]==total,
                stage+" validation")
        for key,file in (("index","runs"),("features","features"),("parity","parity")):
            require(result[key+"_sha256"]==sha(d/(file+".csv")),stage+" "+key)
    train = locked(MODELS/"train_lock.json","lock_id")
    pred = locked(B/"prediction_lock.json","lock_id")
    require(pred["train_lock_sha256"]==sha(MODELS/"train_lock.json"),"train lock")
    require(train["labels_sha256"]==sha(LEARN/"D_labels.csv"),"D response lock")
    scorer_sha=sha("experiment_g2b/models_b.py")
    require(pred["source_sha256"]==train["source_sha256"]==scorer_sha,"model code drift")
    require(all(Path(k).name not in ("NEW.csv","NEW_labels.csv") for k in train["reads"])
            and not any(Path(k).name.endswith("_labels.csv") for k in pred["reads"]),
            "restricted reads")
    for lock,block,pr in [(train,"D",MODELS/"D_predictions.csv"),(pred,"NEW",B/"predictions.csv")]:
        require(lock["feature_sha256"]==sha(LEARN/(block+".csv")) and
                lock["model_sha256"]==sha(MODELS/"fit.json") and
                lock["predictions_sha256"]==sha(pr),block+" stage SHA256")
    for path,expected,watch in (
        (P,"739e4d93e7295716362c1b8320c477006be65bbbeda6386037f1443fa89f46cb",
         ["events.csv","targets.csv","main/runs.csv","cases/windows.csv","audit.json"]),
        (G,"c01d3c4c400ad6bb9b063bbb9debe60b0ba85ecb8f4e6ca94022fcc26a833356",["G0/runs.csv"])):
        require(sha(path/"manifest.json")==expected,str(path))
        sources = read(path/"manifest.json")["sha256"]
        for file in watch:
            require(sha(path/file)==sources[str(path/file)],file)
    require(read(P/"audit.json")["passed"],"prior G2 audit")
    return protocol["protocol_id"]


def reference_check():
    """Rebuild targets and labels, then verify feature handoff against G0/G2."""
    events = unique(rows(P/"events.csv"))
    targets = unique(rows(P/"targets.csv"))
    bc = unique(rows(P/"main/runs.csv"))
    a = unique(rows(G/"G0/runs.csv"),("pair_id",))
    full = unique(rows(B/"main/features.csv"))
    require(len(full)==3735 and full.keys()==targets.keys()==events.keys()==bc.keys(),
            "target coverage")
    windows = unique((d for d in rows(P/"cases/windows.csv") if d['offset'] in ('0','1')),
                     KEY+("arm","offset"))
    require(len(windows)==4*len(events),"windows")
    groups = defaultdict(list)
    for key in full:
        groups[key[0]].append(key)
    require(len(groups)==160,"condition count")
    split = {}
    for block in ("D","NEW"):
        features = unique(rows(LEARN/(block+".csv")))
        labels = unique(rows(LEARN/(block+"_labels.csv")))
        require(len(features)==COVERAGE[block] and features.keys()==labels.keys()==
                {k for k in events if events[k]['block']==block},"data split")
        require(Counter(r['instance'] for r in features.values()).keys().isdisjoint(
                {d['instance'] for d in events.values() if d['block']!=block}),"circuit leakage")
        split[block] = []
        for k,f in features.items():
            require(set(f)==set(full[k])==set(IDENT)|set(NAMES),"feature whitelist")
            require(all(f[s]==full[k][s]==events[k][s] for s in IDENT),"metadata alignment")
            equal([f[n] for n in NAMES],[full[k][n] for n in NAMES],k,0.)
            r = labels[k]
            require(set(r)==set(KEY)|{"T_A","T_BC","Y","repeat"},"label whitelist")
            require(all(int(r[j])==int(events[k][j]) for j in ("T_A","T_BC","Y","repeat")),
                    "label mismatch")
            split[block].append({**f,"Y":int(r["Y"]),"repeat":int(r["repeat"])})
        split[block].sort(key=lambda r:(int(r["width"]),int(r["seed"]),r["layout"],int(r["ordinal"])))
    signed = Counter()
    for pid,keys in groups.items():
        az = a[(pid,)]
        require(sha(az["raw_file"])==az["raw_sha256"] and az["status"]=="complete","G0 raw")
        with gzip.open(az["raw_file"],"rb") as stream:
            raw = json.load(stream)
        ops = raw["operations"]
        levels = {int(k):int(v) for k,v in raw["criticalities"].items()}
        require(raw["run_id"]==az["run_id"] and raw["makespan"]==int(az["makespan"]),"G0 identity")
        require(sorted(int(events[k]['ordinal']) for k in keys)==list(range(2,len(keys)+2)),
                "followup sequence")
        for k in keys:
            e,t,b,f = events[k],targets[k],bc[k],full[k]
            require(az["run_id"]==e["baseline_run_id"]==b["baseline_run_id"] and
                    b["run_id"]==e["alternative_run_id"] and b["status"]=="complete" and
                    e["T_A"]==az["makespan"] and e["T_BC"]==b["makespan"] and
                    int(e["T_A"])-int(e["T_BC"])==int(e["Y"]) and int(t["repeated"])==int(e["repeat"]),
                    "arm linkage")
            equal(e["weight"],1/(160*len(keys)),k,1e-13)
            scores = {i:(h,c,l) for i,h,c,l in json.loads(t["scores"])}
            ka,ca,la=scores[int(t["center"])]
            (kb,cb,lb),(kc,cc,lc)=[scores[i] for i in json.loads(t["leaves"])]
            pre = windows[k+("A","0")]
            ready = set(json.loads(pre["ready"]))
            expect = dict(g=ka-max(kb,kc),kA=ka,dk=abs(kb-kc),cA=ca,dc=abs(cb-cc),
                          lenA=la,lenBC=(lb+lc)/2,ready=len(ready))
            for arm in ("A","BC"):
                w = windows[k+(arm,"1")]
                h = windows[k+(arm,"0")]
                require(w["observed"]=="1" and int(w["step"])==int(e["step"])+1
                        and pre["ready"]==h["ready"],"clock")
                new = set(json.loads(w["ready"])) - (ready-set(json.loads(h["committed"])))
                a_count = len(json.loads(w["admitted"]))
                n = len(json.loads(w["committed"]))
                f_count = a_count - n - int(w["drops"])
                diag = dict(n=n,admit=a_count,a=len(new),
                    j=sum(len(set(ops[i]["predecessors"]))>=2 for i in new),
                    h=max((levels[i] for i in new),default=0),
                    f=f_count,q=int(a_count-f_count>=2),reroutes=int(w["reroutes"]))
                expect.update({key+"_"+arm:val for key,val in diag.items()})
                require((float(f["e_"+arm])>0)==(int(w["drops"])>0)==(float(f["o_"+arm])>0),
                        "residual conflicts")
                require((float(f["initial_pairs_"+arm])>0)==(int(w["reroutes"])>0)==
                        (float(f["initial_over_"+arm])>0)==(float(f["initial_excess_"+arm])>0),
                        "initial conflicts")
            s = 1+expect["n_BC"]-expect["n_A"]
            signed[e["block"],int(s>0)-int(s<0)] += 1
            expect.update(s_pos=int(s>0),s_admit_pos=int(1+expect["admit_BC"]-expect["admit_A"]>0))
            equal([f[c] for c in expect],list(expect.values()),k,0.)
    require(signed=={("D",1):1352,("D",0):417,("D",-1):50,
                     ("NEW",1):1433,("NEW",0):426,("NEW",-1):57},"count contrast")
    return split


def event_weights(items):
    n = Counter(x['pair_id'] for x in items)
    require(len(n)==80,"paired weights")
    w = np.asarray([1/(80*n[x["pair_id"]]) for x in items],dtype=np.float64)
    equal(w.sum(),1.0,"weight sum",1e-13)
    return w


def ridge_svd(X,y,w):
    """Solve the weighted problem by direct SVD shrinkage after centering."""
    mu = np.average(X,axis=0,weights=w)
    sd = np.sqrt(np.average((X-mu)**2,axis=0,weights=w))
    kept = sd>1e-12
    Z = (X[:,kept]-mu[kept])/sd[kept]
    intercept = np.average(y,weights=w)
    root = np.sqrt(w)
    U,d,Vt = np.linalg.svd(root[:,None]*Z,full_matrices=False)
    beta = Vt.T @ ((d/(d*d+.1))*(U.T@(root*(y-intercept))))
    return mu,sd,kept,intercept,beta


def matrix(items, names):
    return np.array([[r[n] for n in names] for r in items],dtype=np.float64)


def compute(split, fitted):
    train = split["D"]
    y = np.array([r['Y'] for r in train],dtype=np.float64)
    w = event_weights(train)
    counts = {}
    require(set(fitted)==set(COLS),"fitted model family")
    for model,names in COLS.items():
        fit=fitted[model]
        mu,sd,keep,intercept,beta=ridge_svd(matrix(train,names),y,w)
        cols = [n for n,k in zip(names,keep) if k]
        require(fit["columns"]==names and fit["kept"]==cols and
                set(fit["dropped"])==set(names)-set(cols),model+" training columns")
        counts[model]=len(cols)
        for field,value in [("mean",mu[keep]),("sd",sd[keep]),("intercept",intercept),("coef",beta)]:
            equal(fit[field],value,model+" "+field,1e-8)
        for block,items in split.items():
            z = (matrix(items,cols)-mu[keep])/sd[keep]
            pred = z @ beta + intercept
            for r,p in zip(items,pred,strict=True):
                r.setdefault("pred",{})[model] = float(p)
    error=0.0
    for block,items in split.items():
        path=MODELS/"D_predictions.csv" if block=="D" else B/"predictions.csv"
        obs = unique(rows(path),KEY+("model",))
        require(len(obs)==len(items)*len(POLICIES),block+" prediction coverage")
        for row in items:
            actions = dict(A=0,BC=1,g0=int(float(row["g"])==0),g2=int(float(row["g"])<=2),
                           s=int(1+float(row["n_BC"])-float(row["n_A"])>0))
            for model in POLICIES:
                p=obs[row["pair_id"],row["event_id"],model]
                if model in COLS:
                    v = row["pred"][model]
                    actions[model] = int(v>=-1e-12)
                    equal(p['prediction'],v,block+" "+model+" score",1e-8)
                    error=max(error,abs(float(p['prediction'])-v))
                else:
                    require(p["prediction"]=="","fixed rule has fitted prediction")
                a=actions[model]
                require(int(p["I"])==a and p["action"]==("BC" if a else "A"),
                        f"action {row['event_id']} {model}")
            row["choice"]=actions
    return counts,error


def resamples():
    sample=np.random.default_rng(161216).integers(0,20,size=(10000,2,20))
    return (sample+np.array([0,20])[None,:,None]).reshape((10000,40)),digest(sample.tolist())


def panel(items,model,scope,details):
    """Condition means from scalar arithmetic. Two layouts then form a circuit."""
    grouped=defaultdict(list)
    for r in items:
        grouped[r['pair_id']].append(r)
    stats=defaultdict(list)
    for pid,rs in grouped.items():
        n=len(rs)
        g=debt=correct=trials=chosen=avoided=missed=0
        residuals=[]
        ys=[r['Y'] for r in rs]
        for y,r in zip(ys,rs):
            i=r["choice"][model]
            chosen+=i
            g+=i*y
            debt+=max(0,y)-i*y
            avoided+=max(0,-y)*(1-i)
            missed+=max(0,y)*(1-i)
            if y:
                trials+=1
                correct+=int(i==(y>0))
            if model in COLS:
                residuals.append((r['pred'][model]-y)**2)
        ybar=sum(ys)/n
        between=(chosen/n-1)*ybar
        within=(g/n)-(chosen/n*ybar)
        item=dict(n=n,mean_Y=ybar,p_BC=chosen/n,G=g/n,delta_BC=(avoided-missed)/n,
                  within=within,between=between)
        for name,val in item.items():
            equal(details[scope,pid,model][name],val,f"{scope}/{pid}/{model}/{name}")
        equal(item["delta_BC"],within+between,"within decomposition")
        item.update(regret=debt/n,correct=correct/n,trials=trials/n,
                    saved_gain=avoided/n,missed_gain=missed/n)
        if model in COLS:
            item["mse"]=math.fsum(residuals)/n
        stats[int(rs[0]["width"]),int(rs[0]["seed"])].append(item)
    require(len(grouped)==80 and len(stats)==40 and all(len(v)==2 for v in stats.values())
            and Counter(q[0] for q in stats)=={32:20,40:20},"panel dimensions")
    return {name:np.array([(stats[k][0][name]+stats[k][1][name])/2 for k in sorted(stats)])
            for name in item if name!="n"}


def endpoints(values,draws):
    return np.percentile(values[draws].mean(axis=1),[2.5,97.5],method="linear")


def verify_stat(row,key,values,draws,interval=True):
    value=float(values.mean())
    equal(row[key],value,key)
    out={key:value}
    if draws is not None and interval:
        for suf,v in zip(("_lo","_hi"),endpoints(values,draws)):
            equal(row[key+suf],v,key+suf)
            out[key+suf]=float(v)
    return out


def analysis(split):
    policy = unique(rows(B/"policy_value.csv"),("scope","model"))
    cross = unique(rows(B/"ablation.csv"),("scope","left","right"))
    within = unique(rows(B/"within.csv"),("scope","pair_id","model"))
    bidx,h = resamples()
    primary={}
    effects={}
    controls={}
    for scope,n in COVERAGE.items():
        items=split[scope] if scope!="no_repeat" else [r for r in split["NEW"] if not r['repeat']]
        draws=bidx if scope!="D" else None
        require(len(items)==n,"scope size")
        values={}
        for model in POLICIES:
            row=policy[scope,model]
            require((int(row["events"]),int(row["conditions"]),int(row["circuits"]))==(n,80,40),
                    "scope metadata")
            cs=panel(items,model,scope,within)
            values[model]=cs["G"]
            computed={}
            for key in ("G","delta_BC","regret","within","between","p_BC","saved_gain","missed_gain"):
                computed.update(verify_stat(row,key,cs[key],draws))
            choices=sum(x["choice"][model] for x in items)
            require(int(row["BC_choices"])==choices and int(row["A_choices"])==n-choices, "choice counts")
            equal(row["weighted_accuracy"],cs["correct"].mean()/cs["trials"].mean(),"non-tie accuracy")
            if model in COLS:
                equal(row["mse"],cs["mse"].mean(),model+" MSE",1e-8)
            if scope=="NEW" and model=="MSNR":
                primary=computed
        equal(values["A"],0,"always A")
        controls[scope]=float(values["BC"].mean())
        if scope in ("D","NEW"):
            fixed,limit={"D":(.3017645273750483,1.1702522295837559),
                         "NEW":(.6656893804244637,1.3254298435200726)}[scope]
            equal(controls[scope],fixed,scope+" BC identity")
            equal(fixed+float(policy[scope,"BC"]["regret"]),limit,scope+" oracle")
        if draws is not None:
            for left,right in sorted(PAIRS):
                row=cross[scope,left,right]
                verified=verify_stat(row,"diff",values[left]-values[right],draws)
                if scope=="NEW":effects[left+"-"+right]=verified
    summ=read(B/"summary.json")
    require(summ["bootstrap"]["draws_sha256"]==h and summ["locked_predictions"]==sha(B/"prediction_lock.json")
            and summ["NEW_labels_sha256"]==sha(LEARN/"NEW_labels.csv"), "summary provenance")
    for k,v in primary.items():equal(summ["primary"][k],v,k)
    return dict(primary=primary,controls=controls,new_ablation=effects,
                verified_policy_rows=len(POLICIES)*len(COVERAGE),
                verified_contrasts=2*len(PAIRS),paired_draws=10000,
                draws_sha256=h)


def main():
    protocol=integrity()
    split=reference_check()
    counts,err=compute(split,read(MODELS/"fit.json")["models"])
    result=analysis(split)
    files=[PLAN,Path("experiment_g2b/audit_b.py"),P/"manifest.json",G/"manifest.json",
           G/"G0/runs.csv",P/"main/runs.csv",P/"events.csv",P/"cases/windows.csv",
           *(B/k for k in ("protocol.json","pilot/validation.json","main/validation.json","main/features.csv",
             "models/train_lock.json","models/fit.json","models/D_predictions.csv",
             "prediction_lock.json","predictions.csv","policy_value.csv","ablation.csv",
             "within.csv","summary.json","learning/D.csv","learning/NEW.csv",
             "learning/D_labels.csv","learning/NEW_labels.csv"))]
    result.update(passed=True,protocol_id=protocol,plan_sha256=sha(PLAN),
                  feature_events=3735,matched_branches=7470,
                  prediction_rows=(1819+1916)*len(POLICIES),
                  prediction_mismatches=0,max_abs_prediction_error=err,
                  fitted_columns=counts,sources={str(f):sha(f) for f in files})
    tmp=B/"audit.json.tmp"
    tmp.write_text(json.dumps(result,indent=2,sort_keys=True,allow_nan=False)+"\n",encoding="utf-8")
    tmp.replace(B/"audit.json")
    print("Independent G2b audit passed",result["primary"],flush=True)


if __name__=="__main__":
    main()
