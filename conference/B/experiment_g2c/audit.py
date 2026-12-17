"""Read-only independent G2c post-score check. Run from conference/B.

The verifier uses no G2c producer functions. It checks outcomes against
G0/G2 records, solves for the centred ridge slopes by SVD, and reconstructs
policy values, paired intervals, and the selection from individual events.
"""
from collections import Counter, defaultdict
import csv
import hashlib
import json
import math
from pathlib import Path
import numpy as np

B = Path("results/followup/G2b")
C = B.parent / "G2c"
COLS = ("g kA dk cA dc lenA lenBC ready n_A n_BC s_pos "
        "a_A j_A h_A a_BC j_BC h_BC e_A o_A f_A q_A e_BC o_BC f_BC q_BC").split()
TAUS = ("0", "0.25", "0.5", "1", "2", "inf")
JCOLS = ("J0", "J025", "J05", "J1", "J2", "Jinf")
RATES = (0., .025, .05, .1, .15, .2, .25, 1.)
KEY = ("pair_id", "event_id")
META = KEY + ("instance", "layout", "seed", "width", "ordinal", "step")
PIN = "ceb146ecb898fb661d9ab80ef0392af93f75039c09d4e71a11c4a12cbe0d17b9"


def require(ok, name):
    if not ok:
        raise ValueError(name)


def same(a, b, what, tol=1e-10):
    require(abs(float(a)-float(b)) <= tol, f"{what}: {a} != {b}")


def sha(path):
    with Path(path).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def load(path):
    return json.loads(path.read_bytes())


def rows(path):
    with path.open(newline="", encoding="utf-8") as f:
        yield from csv.DictReader(f)


def index(path, cols=KEY, model=None):
    records = {}
    for r in rows(path):
        if model is not None and r["model"] != model:
            continue
        k = tuple(r[c] for c in cols)
        require(k not in records, f"duplicate in {path}: {k}")
        records[k] = r
    return records


def reference():
    require(sha(B/"manifest.json") == PIN, "G2b manifest")
    entries = load(B/"manifest.json")["sha256"]
    require(len(entries) == 822, "number of G2b files")
    for path, digest in entries.items():
        require(sha(path) == digest, path)
    cases = index(B.parent/"G2/events.csv")
    a = index(B.parent/"G/G0/runs.csv", ("pair_id",))
    bc = index(B.parent/"G2/main/runs.csv")
    require(len(cases) == 3735 and cases.keys() == bc.keys(), "G2 coverage")
    for k, r in cases.items():
        left, right = a[k[:1]], bc[k]
        require(left["status"] == right["status"] == "complete"
                and left["run_id"] == r["baseline_run_id"] == right["baseline_run_id"]
                and right["run_id"] == r["alternative_run_id"]
                and left["makespan"] == r["T_A"] and right["makespan"] == r["T_BC"]
                and int(r["Y"]) == int(r["T_A"])-int(r["T_BC"]), k)
    return cases


def matrix(data):
    return np.array([[float(r[c]) for c in COLS] for r in data])


def score(data):
    if data[0]["block"] == "NEW":
        model = load(B/"models/fit.json")["models"]["MSNR"]
        require(model["columns"] == COLS, "G2b input order")
        x = matrix(data)[:, [COLS.index(c) for c in model["kept"]]]
        return -model["intercept"] - ((x-model["mean"])/model["sd"]) @ model["coef"]
    # Fold assignment follows from the start of each contiguous D seed range.
    fold = np.array([r["f"] for r in data])
    x, y = matrix(data), np.array([int(r["Y"]) for r in data])
    pred = np.empty(len(x))
    for i, n in enumerate((354,344,393,355,373)):
        train = fold != i
        ids = [r["pair_id"] for r in data if r["f"] != i]
        counts = Counter(ids)
        require(len(counts) == 64 and (~train).sum() == n, f"D fold {i}")
        w = np.array([1/counts[k]/64 for k in ids])
        same(w.sum(), 1., "fold weight")
        centred = x - np.average(x[train], weights=w, axis=0)
        sd = np.linalg.norm(centred[train] * np.sqrt(w[:,None]), axis=0)
        z = centred[:,sd > 1e-12] / sd[sd > 1e-12]
        intercept = np.average(y[train], weights=w)
        u, s, vt = np.linalg.svd(z[train] * np.sqrt(w[:,None]), full_matrices=False)
        slope = vt.T @ ((s / (s*s + .1)) * (u.T @ (np.sqrt(w)*(y[train]-intercept))))
        pred[~train] = -intercept - z[~train] @ slope
    return pred


def events(block, cases):
    features = index(B/"learning"/(block+".csv"))
    labels = index(B/"learning"/(block+"_labels.csv"))
    acts = index(C/block/"actions.csv")
    old = index(B/("predictions.csv" if block=="NEW" else "models/D_predictions.csv"), model="MSNR")
    require(acts.keys() == features.keys() == labels.keys() == old.keys() ==
            {k for k,r in cases.items() if r["block"]==block}, block+" coverage")
    data = []
    for k, r in features.items():
        require(all(r[c] == old[k][c] == cases[k][c] == acts[k][c] for c in META), k)
        require(all(labels[k][j] == cases[k][j] for j in ("Y","repeat","T_A","T_BC")), k)
        seed, width = int(r["seed"]), int(r["width"])
        origin = {32:103200, 40:104000}[width] + (20 if block=="NEW" else 0)
        f = (seed-origin)%5 if block=="D" else -1
        require(0 <= seed-origin < 20 and int(acts[k]["fold"]) == f, k)
        require(int(r["ordinal"]) >= 2 and
                int(acts[k]["s"]) == 1+int(r["n_BC"])-int(r["n_A"]), k)
        data.append(dict(r, key=k, f=f, **labels[k]))
    data.sort(key=lambda r:(int(r["width"]),int(r["seed"]),r["layout"],int(r["ordinal"])))
    err = 0.
    for r, independent in zip(data, score(data), strict=True):
        k = r["key"]
        b = float(acts[k]["b"])
        require(math.isfinite(b), k)
        err = max(err, float(abs(b-independent)))
        same(independent, b, k, 1e-8)
        r["b"] = b
        r["J"] = tuple(int(acts[k][c]) for c in JCOLS)
        for v in (b, independent):
            require(r["J"] == tuple(int(v > float(t)+1e-12) for t in TAUS), k)
        if block=="NEW":
            require(-float(old[k]["prediction"]) == b and int(old[k]["I"]) == 1-r["J"][0]
                    and old[k]["action"] == ("A" if r["J"][0] else "BC"), k)
    return data, err


def check_baselines(scope, groups, avg, mu):
    baseline = index(C/scope/"baselines.csv", ("model",))
    old = index(B/"policy_value.csv", ("scope","model"))
    tag = scope.split("/")[-1]
    for model in ("A","BC","s"):
        def a(r):
            return model=="A" or (model=="s" and int(r["n_A"]) > int(r["n_BC"]))
        effect = avg([-sum(int(r["Y"]) for r in g if a(r))/len(g) for g in groups])
        p = avg([sum(a(r) for r in g)/len(g) for g in groups])
        vals = dict(delta_BC=effect,G=effect+mu)
        compare(baseline[model,],dict(vals,p=p),scope)
        compare(old[tag,model],vals,scope)
        same(old[tag,model]["p_BC"],1-p[0],"old baseline frequency")
    signs = index(C/scope/"s_details.csv", ("group",))
    for name, sign in (("s<0",-1), ("s=0",0), ("s>0",1)):
        arm = [[r for r in g if np.sign(1+int(r["n_BC"])-int(r["n_A"]))==sign]
               for g in groups]
        same(signs[name,]["count"],sum(map(len,arm)),"s count")
        sums = avg([sum(int(r["Y"]) for r in sub)/len(g) for g,sub in zip(groups,arm)])
        model_sums = avg([sum(int(r["Y"])*r["J"][0] for r in sub)/len(g)
                          for g,sub in zip(groups,arm)])
        compare(signs[name,],dict(mean_Y_contribution=sums, s_delta_BC=-sums*(sign<=0),
                                  MSNR_delta_BC=-model_sums),scope)


def check_views(scope, groups):
    """Recalculate direct policy values and circuit omissions from disjoint sets."""
    lookups = {}
    for name, fields in (
        ("conditions",("pair_id",)), ("circuits",("instance",)), ("leave_one",("excluded",)),
        ("subgroups",("field","value"))):
        lookups[name] = index(C/scope/(name+".csv"),("tau",)+fields)
    views = defaultdict(list)
    for i, g in enumerate(groups):
        r = g[0]
        views["conditions",r["pair_id"]].append(i)
        views["circuits",r["instance"]].append(i)
        for field in ("width","layout"):
            views["subgroups",field,r[field]].append(i)
    for g in groups[::2]:
        name = g[0]["instance"]
        views["leave_one",name] = [i for i,k in enumerate(groups) if k[0]["instance"]!=name]
    for j,t in enumerate(TAUS):
        rates = np.array([np.mean([r["J"][j] for r in g]) for g in groups])
        effect = np.array([np.mean([-int(r["Y"])*r["J"][j] for r in g]) for g in groups])
        for (name,*key),positions in views.items():
            actual = lookups[name][t,*key]
            same(actual["delta_BC"],effect[positions].mean(),(name,t,key))
            same(actual["p"],rates[positions].mean(),(name,t,key))
    require(sum(len(x) for x in lookups.values())==len(views)*6,"view coverage")


def verify_ratio(row, field, numerator, denominator):
    values = numerator[denominator>0]/denominator[denominator>0]
    if denominator[0]>0:
        same(row[field],values[0],field)
        values = values[1:]
    else:
        require(row[field] in ("","NA"),"undefined ratio")
    if len(numerator)>1:
        same(row[field+"_valid"],len(values),"valid draws")
        if len(values):
            lo,hi = np.quantile(values,[.025,.975])
            same(row[field+"_lo"],lo,field+" low")
            same(row[field+"_hi"],hi,field+" high")


def top_score(group, mass, field):
    # Traverse tied score blocks until the desired expected count is used.
    ties = defaultdict(list)
    for r in group:
        value = r["b"] if field=="predicted" else -int(r["Y"])
        ties[value].append(-int(r["Y"]))
    total = 0.
    for s in sorted(ties, reverse=True):
        if mass <= 0.:
            break
        taken = min(mass, len(ties[s]))
        total += taken * np.mean(ties[s])
        mass -= taken
    return total/len(group)


def weights(scope):
    uniform = np.full((1,40),1./40)
    if scope=="D":
        return uniform
    local = np.random.default_rng(161216).integers(20,size=(10000,2,20))
    sha_draws = hashlib.sha256(json.dumps(local.tolist(),separators=(",",":")).encode()).hexdigest()
    logs = list(rows(C/scope/"draws.csv"))
    require(len(logs)==1 and logs[0]["draws_sha256"] == sha_draws ==
            load(B/"audit.json")["draws_sha256"], "draws identity")
    ix = np.concatenate([local[:,0], local[:,1]+20],axis=1)
    counts = np.array([np.bincount(row, minlength=40) for row in ix])
    return np.vstack([uniform,counts/40.])


def compare(row, metrics, scope):
    for key, samples in metrics.items():
        same(row[key], samples[0], (scope,key))
        if len(samples)>1:
            if key in ("delta_BC","within","between","vs_zero","vs_random","selection"):
                require(key+"_lo" in row and key+"_hi" in row, "missing CI "+key)
            if key+"_lo" in row:
                for suffix,p in (("_lo",.025),("_hi",.975)):
                    same(row[key+suffix], np.quantile(samples[1:],p), (scope,key,suffix))


def verify_tables(scope, data):
    n = len(data)
    require(n == {"D":1819, "NEW":1916, "NEW/no_repeat":1522}[scope], scope)
    grouped = defaultdict(list)
    for r in data:
        grouped[(int(r["width"]),int(r["seed"]),r["layout"])].append(r)
    groups = [grouped[k] for k in sorted(grouped)]
    require(len(groups)==80 and len({r["instance"] for r in data})==40,scope)
    weight = weights(scope)
    def avg(values):
        return weight @ np.asarray(values).reshape(40,2).mean(axis=1)
    mu_i = np.array([np.mean([int(r["Y"]) for r in g]) for g in groups])
    mu = avg(mu_i)
    size = np.array([len(g) for g in groups])
    h = np.array([sum(r["J"][0] for r in g) for g in groups])
    base_i = np.array([-sum(r["J"][0]*int(r["Y"]) for r in g)/len(g) for g in groups])
    d0, p0 = avg(base_i), avg(h/size)
    check_baselines(scope, groups, avg, mu)
    check_views(scope, groups)
    table = index(C/scope/"threshold.csv",("tau",))
    bands = index(C/scope/"bands.csv",("from_tau","to_tau"))
    earlier = {}
    previous = None
    require(set(table) == {(tau,) for tau in TAUS}, scope+" thresholds")
    scores, rates = {}, {}
    for j,tau in enumerate(TAUS):
        row = table[tau,]
        picked = [[-int(r["Y"]) for r in g if r["J"][j]] for g in groups]
        k = np.array(list(map(len, picked)))
        p_i = k/size
        p = avg(p_i)
        delta = avg(np.array([sum(vals) for vals in picked])/size)
        s = avg([sum(v for v in vals if v>0)/m for vals,m in zip(picked,size)])
        u, match = -p*mu, avg(-p_i*mu_i)
        v = np.divide(p,p0,out=np.zeros_like(p),where=p0>0)*d0
        thin = avg(np.divide(k,h,out=np.zeros(80),where=h!=0)*base_i)
        oracle = avg([top_score(g,count,"actual") for g,count in zip(groups,k)])
        require(np.all(oracle+1e-10>=delta), scope+" quota upper bound")
        metrics = dict(p=p, delta_BC=delta, G=delta+mu, mu=mu, S=s, L=s-delta, U=u,
                       M=match, T=thin, V=v, frequency=v-d0, allocation=thin-v,
                       selection=delta-thin, between=match, within=delta-match,
                       condition_mix=match-u, vs_zero=delta-d0, oracle=oracle)
        compare(row, metrics, scope)
        for field,mask in [("active", k>0), ("partial",(k>0)&(k<h))]:
            same(row[field+"_circuits"],mask.reshape(40,2).any(axis=1).sum(),field)
            same(row[field+"_conditions"],mask.sum(),field)
        same(row["A_choices"],sum(k),"raw protections")
        flat = [x for g in picked for x in g]
        for key,count in (("saved_n",sum(x>0 for x in flat)),("tie_n",flat.count(0)),
                          ("missed_n",sum(x<0 for x in flat))):
            same(row[key],count,key)
        verify_ratio(row,"per_protection",delta,p)
        verify_ratio(row,"keep",p,p0)
        mask = tuple(r["J"][j] for r in data)
        require(row["first_identical_tau"] == earlier.setdefault(mask,tau),"same event decisions")
        same(row["selection_evaluable"],int(np.any((k>0)&(k<h))),"evaluable")
        same(row["no_original_conditions"],sum(h==0),"originally empty")
        same(row["retained_conditions"],sum((k==h)&(h>0)),"all kept")
        same(row["dropped_conditions"],sum((k==0)&(h>0)),"all dropped")
        same(row["changed_from_zero"],sum(h-k),"changed")
        if j>0:
            band = bands[TAUS[j-1],tau]
            change = dict(restored_BC=previous["L"]-metrics["L"],foregone_A=previous["S"]-s,
                          delta_change=delta-previous["delta_BC"],removed_share=previous["p"]-p)
            compare(band, change, scope)
        previous = metrics
        scores[tau],rates[tau] = float(delta[0]),float(p[0])
        if scope!="D" and j==0:
            archived = index(B/"policy_value.csv",("scope","model"))[scope.split("/")[-1],"MSNR"]
            compare(archived,{key:metrics[key] for key in ("G","delta_BC","within","between")},scope)
            same(archived["A_choices"],sum(k),"archived A choices")
    records = list(rows(C/scope/"rank.csv"))
    rank = {float(x["q"]):x for x in records}
    require(len(records)==len(RATES) and set(rank)==set(RATES),scope+" rates")
    for q,row in rank.items():
        effects = [avg([top_score(g,len(g)*q,kind) for g in groups])
                   for kind in ("predicted","actual")]
        rank_d, oracle = effects
        require(np.all(rank_d<=oracle+1e-10),scope+" rank upper bound")
        compare(row,dict(delta_BC=rank_d,random=-q*mu,oracle=oracle,vs_random=rank_d+q*mu),scope)
    return scores,rates


def choose(scores, rates):
    best = max(scores.values())
    if best <= 1e-12:
        return "inf"
    candidates = [t for t in TAUS if best-scores[t] <= 1e-12]
    minrate = min(rates[t] for t in candidates)
    return max((t for t in candidates if rates[t]-minrate <= 1e-12), key=float)


def verify_stability(data, excluded):
    require(len(excluded)==5 and {r["excluded"] for r in excluded}==set(range(5)),
            "fold omission coverage")
    selected = {}
    for rec in excluded:
        i = rec["excluded"]
        remaining = [r for r in data if r["f"]!=i]
        sizes = Counter(r["pair_id"] for r in remaining)
        require(len(sizes)==64, "fold omission conditions")
        candidates = {v["tau"]:v for v in rec["candidates"]}
        require(set(candidates)==set(TAUS) and len(rec["candidates"])==6,
                "fold omission candidates")
        rates, scores = {}, {}
        for j,t in enumerate(TAUS):
            chosen = [r for r in remaining if r["J"][j]]
            rates[t] = math.fsum(1/sizes[r["pair_id"]] for r in chosen)/64
            scores[t] = math.fsum(-int(r["Y"])/sizes[r["pair_id"]] for r in chosen)/64
            same(candidates[t]["p"],rates[t],"fold omission rate")
            same(candidates[t]["delta_BC"],scores[t],"fold omission value")
        selected[i] = choose(scores,rates)
        require(rec["tau"] == selected[i], f"omitted fold {i}")
    return [selected[i] for i in range(5)]


def main():
    cases = reference()
    d, err_d = events("D", cases)
    new, err_new = events("NEW", cases)
    require({r["instance"] for r in d}.isdisjoint(r["instance"] for r in new),"D/NEW overlap")
    tau = choose(*verify_tables("D", d))
    selection = load(C/"D/selection.json")
    require(selection["tau"] == tau, "selected action")
    omitted = verify_stability(d,selection["omit_one_fold"])
    values, protection = verify_tables("NEW", new)
    nr = [r for r in new if not int(r["repeat"])]
    nr_values,_ = verify_tables("NEW/no_repeat", nr)
    print(json.dumps(dict(
        passed=True, g2b_manifest=PIN, files_verified=822, matched_event_keys=len(cases),
        paired_draws=10000, draws_sha256=load(B/"audit.json")["draws_sha256"],
        d_folds=5, omit_one_fold_tau=omitted, max_absolute_error={"D":float(err_d),"NEW":float(err_new)},
        actions_verified=(len(d)+len(new))*6, action_mismatches=0, thresholds_verified=18, baseline_rows_verified=9, adjacent_verified=15,
        rank_rows_verified=24, tau=tau, delta_BC=values[tau], protection=protection[tau],
        no_repeat_n=len(nr), no_repeat_delta_BC=nr_values[tau],
        g2b_tau_zero_reproduced=["NEW","no_repeat"]
    ), sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()
