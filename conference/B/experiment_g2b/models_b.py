"""G2b, phase-isolated learning and scoring. Cwd conference/B.

Inputs are strictly declared projections. Train cannot read NEW, predict has no
labels, and score can see NEW labels only after validating predictions and locks.
No Harvest runner or archived experiment module is imported.
"""
import csv
import hashlib
import json
import math
import os
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

ROOT = Path("results/followup/G2b")
L = ROOT / "learning"
FIT = ROOT / "models/fit.json"
DP = ROOT / "models/D_predictions.csv"
TRAIN = ROOT / "models/train_lock.json"
PR = ROOT / "predictions.csv"
LOCK = ROOT / "prediction_lock.json"
META = "pair_id event_id ordinal step block seed width instance layout".split()
KEY = ("pair_id", "event_id")
LABEL = [*KEY, "Y", "T_A", "T_BC", "repeat"]
BASE = "g kA dk cA dc lenA lenBC ready".split()
S = "n_A n_BC s_pos".split()
N = "a_A j_A h_A a_BC j_BC h_BC".split()
R = "e_A o_A f_A q_A e_BC o_BC f_BC q_BC".split()
ADMIT = "admit_A admit_BC s_admit_pos".split()
EXT = [f"{v}_{arm}" for arm in ("A","BC")
       for v in ("initial_pairs","initial_over","initial_excess","reroutes")]
FEATURES = BASE + S + N + R + ADMIT + EXT
RULES = ["A","BC","g0","g2","s"]
RIDGE = {"M0":BASE, "MS":BASE+S, "MN":BASE+N, "MR":BASE+R,
         "MSN":BASE+S+N, "MSR":BASE+S+R, "MNR":BASE+N+R, "MSNR":BASE+S+N+R,
         "MNA":BASE+N+ADMIT, "MEXT":BASE+S+N+R+EXT}
ALL = RULES + list(RIDGE)
PRED = [*META, "model", "prediction", "I", "action"]
COMPARISONS = [("MSNR",m) for m in ALL if m!="MSNR"] + [
    ("MS","M0"),("MN","M0"),("MR","M0"),("MEXT","MSNR"),("MNA","MN")]
LAMBDA, EPS, TOL = 0.1, 1e-12, 1e-8
SEED, REPS = 161216, 10000
LOG = []


def check(test, reason):
    if not test:
        raise ValueError(str(reason))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(",",":"),
                                     allow_nan=False).encode()).hexdigest()


def save(path, body):
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(body, sort_keys=True, ensure_ascii=False,
                              indent=1, allow_nan=False)+"\n", encoding="utf-8")
    os.replace(tmp, path)


def table(path, data):
    tmp = path.with_suffix(".csv.tmp")
    header = list(dict.fromkeys(k for row in data for k in row))
    check(bool(header), f"empty CSV {path}")
    with tmp.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=header)
        writer.writeheader()
        writer.writerows(data)
    os.replace(tmp,path)


def read_rows(path, required):
    with path.open(newline="", encoding="utf-8") as f:
        rd = csv.DictReader(f)
        check(sorted(rd.fieldnames)==sorted(required), f"header outside allow-list {path}: {rd.fieldnames}")
        return list(rd)


def restrict(phase):
    # Strict read barrier independent of which files happen to exist on disk.
    allows = {Path(__file__)}
    if phase == "train":
        allows.update([L/"D.csv", L/"D_labels.csv", FIT, DP])
    elif phase == "predict":
        allows.update([L/"NEW.csv", FIT, TRAIN, PR])
    else:
        allows.update([L/"D.csv", L/"NEW.csv", L/"D_labels.csv", FIT, TRAIN, DP, PR, LOCK])
    allowed = {p.resolve() for p in allows}
    # Modules needed by numpy's SVD and RNG are all independent of the inputs.
    libs = (Path(sys.base_prefix).resolve(),Path(sys.prefix).resolve())
    def hook(event, args):
        if event!="open" or not isinstance(args[0], (str,bytes,os.PathLike)):
            return
        name, mode, flags = args
        if flags is not None and flags & os.O_WRONLY:
            return
        p = Path(os.fsdecode(name)).resolve()
        if p in allowed:
            rel = str(p.relative_to(Path.cwd().resolve())) if Path.cwd().resolve() in p.parents else str(p)
            if rel not in LOG:
                LOG.append(rel)
            return
        if p.suffix in (".py", ".pyc", ".so", ".dylib") and any(d in p.parents for d in libs):
            return
        if p==Path("/dev/urandom"):
            return
        raise PermissionError(f"{phase}: forbidden data read {p}")
    sys.addaudithook(hook)
    return allowed


def seal(path, **entries):
    body = dict(entries, utc=datetime.now(timezone.utc).isoformat(), source_sha256=sha(Path(__file__)),
                reads=list(LOG))
    save(path,dict(body,lock_id=digest(body)))


def unseal(path):
    record = json.loads(path.read_bytes())
    check(record.pop("lock_id")==digest(record), "modified lock")
    check(record["source_sha256"]==sha(Path(__file__)), "code changed")
    return record


def key(r):
    return r["pair_id"],r["event_id"]


def sample(block):
    data = read_rows(L/(block+".csv"),META+FEATURES)
    n = {"D":1819,"NEW":1916}[block]
    check(len(data)==len({key(r) for r in data})==len({r["event_id"] for r in data})==n, "unique sample")
    data.sort(key=lambda r:(int(r["width"]),int(r["seed"]),r["layout"],int(r["ordinal"])))
    combos = defaultdict(set)
    orders = defaultdict(list)
    for r in data:
        check(r["block"]==block and int(r["width"]) in (32,40), "subset")
        combos[(r["width"],r["instance"],r["seed"])].add(r["layout"])
        orders[r["pair_id"]].append(int(r["ordinal"]))
        for c in FEATURES:
            r[c] = float(r[c])
            check(math.isfinite(r[c]), "nonfinite feature")
        check(r["s_pos"] == int(1+r["n_BC"]-r["n_A"]>0)
              and r["s_admit_pos"] == int(1+r["admit_BC"]-r["admit_A"]>0), "progress flag")
    check(Counter(w for w,_,_ in combos)=={"32":20,"40":20}
          and all(pair=={"compact","spaced"} for pair in combos.values()), "layout balance")
    check(len(orders)==80 and all(v==list(range(2,len(v)+2)) for v in orders.values()), "event order")
    return data


def labels(block, data):
    records = read_rows(L/(block+"_labels.csv"), LABEL)
    index = {key(r):r for r in records}
    check(len(records)==len(data)==len(index) and set(index)=={key(r) for r in data}, "label join")
    for row in data:
        r = index[key(row)]
        for f in ("Y","T_A","T_BC","repeat"):
            row[f] = int(r[f])
        check(row["Y"]==row["T_A"]-row["T_BC"] and row["repeat"] in (0,1), "outcome integrity")


def weights(data):
    n = Counter(r["pair_id"] for r in data)
    inst = defaultdict(float)
    check(len(n)==80,"conditions")
    w = np.asarray([1/(80*n[r["pair_id"]]) for r in data],dtype=np.float64)
    for r,mass in zip(data,w):
        inst[r["instance"]] += mass
    check(abs(w.sum()-1)<1e-12 and len(inst)==40 and
          all(abs(x-1/40)<1e-12 for x in inst.values()), "weight accounting")
    return w


def matrix(data, cols):
    return np.asarray([[r[k] for k in cols] for r in data],dtype=np.float64)


def fit(data, w, y, cols):
    X = matrix(data,cols)
    mu = w @ X
    sd = np.sqrt(w @ ((X-mu)**2))
    # A constant feature is dropped based on training only.
    use = sd > EPS
    kept = [k for k,t in zip(cols,use) if t]
    dropped = [k for k,t in zip(cols,use) if not t]
    Z = (X[:,use]-mu[use])/sd[use]
    D = np.column_stack([np.ones(len(y)),Z])
    reg = np.diag([0.0]+[LAMBDA]*len(kept))
    beta = np.linalg.solve(D.T @ (w[:,None]*D)+reg, D.T @ (w*y))
    # A second solution uses a square-root weighted augmented matrix and SVD.
    u = np.sqrt(w)
    second = np.linalg.lstsq(np.vstack([D*u[:,None],np.sqrt(reg)]),
                             np.r_[u*y,np.zeros(D.shape[1])],rcond=None)[0]
    return dict(columns=cols, kept=kept,dropped=dropped,mean=mu[use].tolist(),sd=sd[use].tolist(),
                intercept=float(beta[0]),coef=beta[1:].tolist(),
                check_intercept=float(second[0]),check_coef=second[1:].tolist())


def predict(data, models):
    decisions = []
    checks = {}
    for model in ALL:
        yh = [None]*len(data)
        if model in RULES:
            selected = [model=="BC" or (model=="g0" and r["g"]==0) or
                        (model=="g2" and r["g"]<=2) or (model=="s" and r["s_pos"]==1)
                        for r in data]
        else:
            m = models[model]
            Z = (matrix(data,m["kept"])-m["mean"])/np.asarray(m["sd"])
            yh = m["intercept"]+Z @ np.asarray(m["coef"])
            ref = m["check_intercept"]+Z @ np.asarray(m["check_coef"])
            selected = yh>=-EPS
            maxerr = float(np.max(np.abs(yh-ref)))
            check(maxerr<=TOL and np.array_equal(selected,ref>=-EPS), "independent fit "+model)
            checks[model]=dict(max_error=maxerr, decisions_disagree=0)
        for r,y,b in zip(data,yh,selected,strict=True):
            decisions.append(dict({k:r[k] for k in META},model=model,
                                  prediction=None if y is None else float(y), I=int(b),action="BC" if b else "A"))
    return decisions,checks


def train():
    check(not TRAIN.exists() and not LOCK.exists(),"training lock already exists")
    FIT.parent.mkdir(parents=True,exist_ok=True)
    data = sample("D")
    labels("D",data)
    w = weights(data)
    y = np.asarray([r["Y"] for r in data],dtype=np.float64)
    models = {model:fit(data,w,y,cols) for model,cols in RIDGE.items()}
    decisions,checks = predict(data,models)
    table(DP, decisions)
    save(FIT, dict(models=models, penalty=LAMBDA, cutoff=-EPS,tolerance=TOL,
                   order=ALL,columns=FEATURES,training_n=len(data),training_pairs=80,
                   training_circuits=40,weight_sum=float(w.sum()),checks=checks))
    seal(TRAIN,feature_sha256=sha(L/"D.csv"),labels_sha256=sha(L/"D_labels.csv"),
         predictions_sha256=sha(DP),model_sha256=sha(FIT))


def predict_new():
    check(not LOCK.exists(),"predictions already locked")
    t = unseal(TRAIN)
    check(t["model_sha256"]==sha(FIT),"fit changed")
    data = sample("NEW")
    decisions,checks = predict(data,json.loads(FIT.read_bytes())["models"])
    table(PR,decisions)
    seal(LOCK,model_sha256=sha(FIT),feature_sha256=sha(L/"NEW.csv"),
         predictions_sha256=sha(PR),train_lock_sha256=sha(TRAIN),checks=checks,
         events=len(data),predictions=len(decisions))

def restore(block,lockrec,path):
    data = sample(block)
    check(sha(L/(block+".csv"))==lockrec["feature_sha256"] and
          sha(path)==lockrec["predictions_sha256"], "sample or predictions changed")
    labels(block,data)
    if block=="D":
        check(sha(L/"D_labels.csv")==lockrec["labels_sha256"],"D labels changed")
    decisions = read_rows(path,PRED)
    by_id = {key(r):r for r in data}
    for r in decisions:
        z = by_id[key(r)]
        check(all(r[n]==z[n] for n in META) and r["model"] in ALL and r["model"] not in z,
              "foreign or duplicated prediction")
        y = float(r["prediction"]) if r["model"] in RIDGE else None
        i = int(r["I"])
        check(i in (0,1) and r["action"]==("BC" if i else "A")
              and (y is None or i==int(y>=-EPS)), "action mismatch")
        z[r["model"]] = i
        z["y_"+r["model"]] = y
    check(len(decisions)==len(data)*len(ALL), "prediction coverage")
    return data


def averages(seq,names):
    return np.mean(np.asarray([[r[k] for k in names] for r in seq],dtype=np.float64),axis=0)


def partitions(seq,keyname):
    out = defaultdict(list)
    for r in seq:
        out[r[keyname]].append(r)
    return list(out.values())


def pair_value(group,model,scope):
    r = group[0]
    d = {k:r[k] for k in ("pair_id","instance","width","seed","layout","block")}
    a = np.array([e[model] for e in group],dtype=np.float64)
    y = np.array([e["Y"] for e in group],dtype=np.float64)
    if model in RIDGE:
        yh = np.array([e["y_"+model] for e in group],dtype=np.float64)
        d["mse"] = float(np.mean((yh-y)**2))
    else:
        d["mse"] = None
    gain = a*y
    delta = gain-y
    q,p,g = float(a.mean()),float(y.mean()),float(gain.mean())
    d.update(scope=scope,model=model,n=len(group),mean_Y=p,p_BC=q,
             G=g, delta_BC=g-p,within=g-q*p,between=(q-1)*p,
             regret=float((np.maximum(y,0)-gain).mean()),
             correct_mass=float(np.mean(((a==1)&(y>0))|((a==0)&(y<0)))),
             tie_rate=float(np.mean(y==0)), saved_gain=float(np.maximum(delta,0).mean()),
             missed_gain=float(np.maximum(-delta,0).mean()),
             saved_weight=float((delta>0).mean()),missed_weight=float((delta<0).mean()),
             mean_T=float(np.mean([z["T_A"] for z in group])-g))
    return d


def draws():
    idx = np.random.default_rng(SEED).integers(0,20,size=(REPS,2,20))
    token = digest(idx.tolist())
    count = np.zeros((REPS,40))
    np.add.at(count,(np.arange(REPS)[:,None],(idx+np.array([0,20])[None,:,None]).reshape(REPS,40)),1)
    check(np.all(count.reshape(REPS,2,20).sum(axis=2)==20),"bootstrap strata")
    return count/40,token


def interval(row,name,samples):
    lo,hi = np.percentile(samples,[2.5,97.5],method="linear")
    row[name+"_lo"],row[name+"_hi"] = float(lo),float(hi)


def evaluate(scope,data,boot):
    w = weights(data)
    check(len(data)=={"D":1819,"NEW":1916,"no_repeat":1522}[scope],"analysis scope")
    folds = partitions(data,"pair_id")
    ys = np.asarray([e["Y"] for e in data],dtype=np.float64)
    values,conditions,comparisons = [],[],[]
    point,reps = {},{}
    for model in ALL:
        pairs = [pair_value(group,model,scope) for group in folds]
        conditions.extend(pairs)
        circuits = sorted(partitions(pairs,"instance"),
                          key=lambda v:(int(v[0]["width"]),int(v[0]["seed"])))
        check(len(circuits)==40 and all(len(c)==2 for c in circuits),"paired layouts")
        cols = ("G delta_BC regret within between p_BC mean_Y correct_mass tie_rate "
                "saved_gain missed_gain saved_weight missed_weight mean_T").split()
        if model in RIDGE:
            cols.append("mse")
        z = np.asarray([averages(v,cols) for v in circuits])
        means = {k:float(v) for k,v in zip(cols,z.mean(axis=0))}
        point[model] = means
        vals = np.asarray([r[model] for r in data],dtype=np.float64)
        delta = (vals-1)*ys
        nt = int(np.sum(ys!=0))
        check(abs(means["G"] - np.dot(w,vals*ys))<1e-10 and
              abs(means["delta_BC"]-np.dot(w,delta))<1e-10 and
              abs(means["within"]+means["between"]-means["delta_BC"])<1e-10 and
              abs(means["saved_gain"]-means["missed_gain"]-means["delta_BC"])<1e-10 and
              abs(means["G"]+means["regret"]-np.dot(w,np.maximum(0,ys)))<1e-10,"weighted identities")
        raw_correct = int(np.sum(((vals==1)&(ys>0))|((vals==0)&(ys<0))))
        d = dict(scope=scope,model=model,events=len(data),conditions=80,circuits=40,
                 **means,non_ties=nt,BC_choices=int(vals.sum()),A_choices=int(len(vals)-vals.sum()),
                 saved_n=int((delta>0).sum()),missed_n=int((delta<0).sum()),
                 saved_sum=int(delta[delta>0].sum()),missed_sum=int(-delta[delta<0].sum()),
                 max_saved=int(max(0,delta.max())),max_missed=int(max(0,-delta.min())),
                 max_gain=int(max(0,(vals*ys).max())),max_loss=int(max(0,-(vals*ys).min())),
                 raw_accuracy=raw_correct/nt if nt else None,
                 weighted_accuracy=means["correct_mass"]/(1-means["tie_rate"]) if nt else None)
        d.setdefault("mse",None)
        if boot is not None:
            b = dict(zip(cols,(boot @ z).T))
            reps[model] = b
            for k,v in b.items():
                interval(d,k,v)
        values.append(d)
    if boot is not None:
        for left,right in COMPARISONS:
            diff = point[left]["G"]-point[right]["G"]
            row = dict(scope=scope,left=left,right=right,diff=diff,
                       switched=sum(r[left]!=r[right] for r in data))
            interval(row,"diff",reps[left]["G"]-reps[right]["G"])
            if left in RIDGE and right in RIDGE:
                row["delta_mse"] = point[left]["mse"]-point[right]["mse"]
                interval(row,"delta_mse",reps[left]["mse"]-reps[right]["mse"])
            row["direction"] = "left" if row["diff_lo"]>0 else "right" if row["diff_hi"]<0 else "uncertain"
            comparisons.append(row)
    return values,conditions,comparisons


def subgroups(data):
    out = []
    for group,match in [("32",lambda e:e["width"]=="32"),("40",lambda e:e["width"]=="40"),
                        ("compact",lambda e:e["layout"]=="compact"),("spaced",lambda e:e["layout"]=="spaced"),
                        ("g_le_2",lambda e:e["g"]<=2),("g_ge_3",lambda e:e["g"]>=3)]:
        eligible = [r for r in data if match(r)]
        for m in ALL:
            if not eligible:
                out.append(dict(scope=group,model=m,events=0,conditions=0,circuits=0))
                continue
            ps = [pair_value(v,m,group) for v in partitions(eligible,"pair_id")]
            cs = partitions(ps,"instance")
            names = ["G","delta_BC","regret","within","between","p_BC","mean_Y"]
            cm = [averages(v,names) for v in cs]
            out.append(dict(scope=group,model=m,events=len(eligible),conditions=len(ps),circuits=len(cs),
                            **dict(zip(names,map(float,np.mean(cm,axis=0))))))
    return out


def pick(data):
    cases = []
    for right in ["BC","MNR","MSR","MSN"]:
        for sign in (1,-1):
            opts = [(r,(r["MSNR"]-r[right])*r["Y"]) for r in data]
            ranked = sorted(((r,v) for r,v in opts if sign*v>0),
                            key=lambda kv:(-sign*kv[1],kv[0]["pair_id"],int(kv[0]["ordinal"])))
            row = dict(left="MSNR",right=right,kind="saved" if sign>0 else "missed",
                       candidates=len(ranked),observed=int(bool(ranked)))
            if ranked:
                r,v = ranked[0]
                row.update({k:r[k] for k in META+FEATURES+LABEL[2:]})
                row.update(diff=v,I_left=r["MSNR"],I_right=r[right],prediction=r["y_MSNR"])
            cases.append(row)
    return cases


def feature_report(d,new):
    res = []
    for k in FEATURES:
        limits = [r[k] for r in d]
        for scope,es in (("D",d),("NEW",new)):
            w = weights(es)
            x = np.asarray([r[k] for r in es])
            mu = float(x @ w)
            sd = float(np.sqrt((x-mu)**2 @ w))
            res.append(dict(scope=scope,feature=k,n=len(es),nonzero=int((x!=0).sum()),
                            distinct=len(np.unique(x)),minimum=float(x.min()),maximum=float(x.max()),
                            below_train=int((x<min(limits)).sum()),above_train=int((x>max(limits)).sum()),
                            mean=mu,sd=sd,constant=int(sd<=EPS)))
    return res


def score(allowed):
    # Nothing below this point may join outcomes without a verified prediction lock.
    t = unseal(TRAIN)
    p = unseal(LOCK)
    check(t["model_sha256"]==p["model_sha256"]==sha(FIT) and
          p["train_lock_sha256"]==sha(TRAIN) and p["predictions_sha256"]==sha(PR) and
          p["feature_sha256"]==sha(L/"NEW.csv"),"prediction lock changed")
    allowed.add((L/"NEW_labels.csv").resolve())
    d = restore("D",t,DP)
    new = restore("NEW",p,PR)
    for k in ("pair_id","instance","seed","event_id"):
        check({x[k] for x in d}.isdisjoint({x[k] for x in new}),"split overlap "+k)
    boot,h = draws()
    policies,within,contrasts = [],[],[]
    for scope,data in (("NEW",new),("D",d),("no_repeat",[r for r in new if not r["repeat"]])):
        ps,ws,ab = evaluate(scope,data,None if scope=="D" else boot)
        policies.extend(ps)
        within.extend(ws)
        contrasts.extend(ab)
    table(ROOT/"policy_value.csv",policies)
    table(ROOT/"within.csv",within)
    table(ROOT/"ablation.csv",contrasts)
    table(ROOT/"subgroups.csv",subgroups(new))
    table(ROOT/"feature_report.csv",feature_report(d,new))
    table(ROOT/"selected_cases.csv",pick(new))
    key_rows = {r["model"]:r for r in policies if r["scope"]=="NEW"}
    refs = {s:next(r for r in policies if r["scope"]==s and r["model"]=="BC")
            for s in ("NEW","D","no_repeat")}
    main = key_rows["MSNR"]
    summary = dict(primary=main,contrasts=[r for r in contrasts if r["scope"]=="NEW"],
                   bootstrap=dict(seed=SEED,reps=REPS,method="linear",draws_sha256=h,
                                  order="width,seed,layout,ordinal",unit="circuit",strata=[32,40]),
                   all_BC=refs, locked_predictions=sha(LOCK), NEW_labels_sha256=sha(L/"NEW_labels.csv"),
                   reads=list(LOG), direction=("MSNR" if main["delta_BC_lo"]>0 else
                                      "BC" if main["delta_BC_hi"]<0 else "uncertain"))
    save(ROOT/"summary.json",summary)
    print("MSNR vs BC",main["delta_BC"],main["delta_BC_lo"],main["delta_BC_hi"])


if __name__=="__main__":
    phase, = sys.argv[1:]
    check(phase in ("train","predict","score"),"select train, predict or score")
    allow = restrict(phase)
    if phase=="train":
        train()
    elif phase=="predict":
        predict_new()
    else:
        score(allow)
    print(phase, "OK",LOG)
