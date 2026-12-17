"""G2 single-event effects. Run in conference/B with experiment_g/env.sh.

All events are kept in their original G0 order. Primary estimates average
within condition, then within circuit, then across circuits. Subsets use the
same draw multiplicities with ineligible circuits omitted from each draw.
"""
import json
from collections import Counter, defaultdict
from math import isclose
from statistics import mean, median

import numpy as np

from common_f import BASE, check, digest, read, rows, save, sha, table


G = BASE / "G"
OUT = BASE / "G2"
SEED = 151216
REPS = 10000
STRATA = (("D", 32), ("D", 40), ("NEW", 32), ("NEW", 40))


def grouped(items, *keys):
    result = defaultdict(list)
    for row in items:
        result[tuple(row[k] for k in keys)].append(row)
    return dict(result)


def eligible(r):
    return r["family"] == "qaoa" and r["supply"] == "F1" and r["block"] in ("D", "NEW")


def join(pairs, grid, branches):
    """Join by both event and condition. Do not replicate a G1 row as a G2 effect."""
    pairs = [p for p in pairs if eligible(p)]
    check(len(pairs) == len({p["pair_id"] for p in pairs}) == 160, "condition IDs")
    check(len(branches) == len({r["alternative_run_id"] for r in branches}) == 3735,
          "alternative runs")
    branch = {(r["pair_id"], r["event_id"]): r for r in branches}
    check(len(branch) == 3735, "duplicate G2 key")
    data = []
    for p in pairs:
        pid = p["pair_id"]
        seq = grid["events"][pid]
        n = len(seq) - 1
        check(6 <= n <= 52 and n + 1 == int(p["n_events"]), "event count")
        check(seq[0]["ordinal"] == 1 and seq[0]["event_id"] == p["event_id"]
              and int(p["Y"]) == int(p["T_A"]) - int(p["T_BC"]), "first event")
        for j, (prev, e) in enumerate(zip(seq, seq[1:]), start=2):
            eid = e["event_id"]
            r = branch.pop((pid, eid))
            ta, tb, y = (int(r[f]) for f in ("T_A", "T_BC", "Y"))
            check(j == e["ordinal"] and int(r["step"]) == e["step"] > prev["step"]
                  and int(r["idx"]) == e["idx"] > prev["idx"] and int(r["center"]) == e["center"]
                  and json.loads(r["leaves"]) == e["leaves"] and r["common_state_id"] == e["state"]
                  and int(r["F_before"]) == e["corrections_before"]
                  and p["baseline_run_id"] == r["baseline_run_id"]
                  and e["source_run_id"] == p["source_run_id"]
                  and eid == digest([pid, p["source_run_id"], e["step"], e["idx"], e["state"]]),
                  "event identity")
            check(ta == int(p["T_A"]) and y == ta-tb and min(ta, tb) > e["step"], "completion")
            scores = {op: (k, c) for op, k, c, size in e["scores"]}
            kappa, cells = scores[e["center"]]
            gap = kappa - max(scores[leaf][0] for leaf in e["leaves"])
            check(gap == e["gap"] >= 0 and cells >= 2
                  and cells == sum(scores[leaf][1] for leaf in e["leaves"]), "P3 scores")
            repeat = (e["step"] == prev["step"]+1 and set(e["leaves"]) == set(prev["leaves"]))
            known = int(p["seed"]) == 103200 and p["layout"] == "compact" and e["step"] == 21
            if known:
                check(j == 2 and ta == tb == 315, "original pilot anchor")
            data.append(dict(
                pair_id=pid, event_id=eid, ordinal=j, instance=p["instance"], seed=int(p["seed"]),
                width=int(p["width"]), block=p["block"], layout=p["layout"],
                step=e["step"], idx=e["idx"], center=e["center"], leaves=e["leaves"],
                gap=gap, c_A=cells, band=(j-2)*3//n, repeat=int(repeat),
                T_A=ta, T_BC=tb, Y=y, outcome="BC" if y > 0 else "A" if y < 0 else "tie",
                weight=1/(160*n), n=n, first_Y=int(p["Y"]), baseline_run_id=r["baseline_run_id"],
                alternative_run_id=r["alternative_run_id"], source_run_id=p["source_run_id"],
                common_state_id=e["state"], pre_edges_digest=r["pre_edges_digest"],
                F_before=e["corrections_before"], known=int(known), kappa_A=kappa,
                remaining_A=ta-e["step"], large_gap=int(gap >= 3), high_c=int(cells >= 3)))
    check(not branch and len({e["event_id"] for e in data}) == 3735, "event coverage")
    check(sum(e["repeat"] for e in data) == 723 and sum(e["known"] for e in data) == 1, "exclusions")
    check(Counter(e["band"] for e in data) == {0:1299, 1:1248, 2:1188}, "order")
    check(Counter((e["large_gap"], e["high_c"]) for e in data) ==
          {(0,0):1258, (0,1):581, (1,0):1307, (1,1):589}, "four cells")
    return data


class Bootstrap:
    def __init__(self, data):
        ids = []
        for b, w in STRATA:
            stratum = {(e["seed"], e["instance"]) for e in data if e["block"] == b and e["width"] == w}
            check(len(stratum) == 20, "stratum size")
            ids.extend(i for _, i in sorted(stratum))
        self.ids = ids
        self.index = {x: k for k, x in enumerate(ids)}
        check(len(self.index) == 80, "independent circuits")
        draws = np.random.default_rng(SEED).integers(0, 20, size=(REPS, 4, 20))
        self.sample_id = digest(draws.tolist())
        # Convert to multiplicities so all simultaneous contrasts keep the same draws.
        draws += np.arange(4)[None, :, None] * 20
        self.freq = np.zeros((REPS, 80), dtype=np.float64)
        np.add.at(self.freq, (np.arange(REPS)[:, None], draws.reshape(REPS, 80)), 1)
        check(np.all(self.freq.reshape(REPS,4,20).sum(axis=2) == 20), "resample counts")

    def estimates(self, result, records, names, oracle=False):
        """records must have one entry per independent circuit."""
        ids = [self.index[r["instance"]] for r in records]
        check(len(set(ids)) == len(ids) > 0, "matched circuit set")
        counts = np.ascontiguousarray(self.freq[:, ids])
        denominators = counts.sum(axis=1)
        check(np.all(denominators > 0), "empty resampled support")
        values = np.asarray([[r[k] for k in names] for r in records], dtype=float)
        means = dict(zip(names, values.mean(axis=0).tolist()))
        reps = dict(zip(names, ((counts @ values) / denominators[:, None]).T))
        if oracle:
            for item in (means, reps):
                item["U"] = np.minimum(item["X"], item["Z"])
                item["U_between"] = np.maximum(0, item["U"] - item["U_within"])
        for k in means:
            lo, hi = np.percentile(reps[k], [2.5, 97.5], method="linear")
            result[k] = float(means[k])
            result[k+"_lo"], result[k+"_hi"] = float(lo), float(hi)
        return result


def fields(r, names):
    return {key:r[key] for key in names.split()}


def means(data, names):
    return {k:mean(x[k] for x in data) for k in names}


def condition(es):
    p = es[0]
    n = len(es)
    ys = [e["Y"] for e in es]
    plus, minus = sum(y > 0 for y in ys), sum(y < 0 for y in ys)
    x, z = sum(max(y,0) for y in ys)/n, sum(max(-y,0) for y in ys)/n
    return dict(**fields(p, "pair_id block width seed instance layout T_A first_Y"),
                n=n, mean_Y=mean(ys), delta_first=mean(ys)-p["first_Y"],
                second_Y=ys[0], last_Y=ys[-1], X=x, Z=z, U_within=min(x,z),
                BC_wins=plus, A_wins=minus, ties=n-plus-minus,
                p_BC=plus/n, p_A=minus/n, p_tie=(n-plus-minus)/n,
                p_opposite=2*plus*minus/(n*(n-1)), reversal=int(plus>0 and minus>0),
                reversal_rate=int(plus>0 and minus>0), only_BC=int(plus>0 and minus==0),
                only_A=int(minus>0 and plus==0), all_tie=int(plus==minus==0),
                first_retained_ordinal=es[0]["ordinal"], last_retained_ordinal=es[-1]["ordinal"],
                mean_T_A=p["T_A"], mean_T_BC=mean(e["T_BC"] for e in es),
                mean_T_min=mean(min(e["T_A"], e["T_BC"]) for e in es),
                median_Y=median(ys), min_Y=min(ys), max_Y=max(ys))


METRICS = ("mean_Y first_Y delta_first second_Y last_Y X Z U_within p_opposite "
           "reversal_rate p_BC p_A p_tie mean_T_A mean_T_BC mean_T_min").split()


def circuit(cs):
    result = dict(**fields(cs[0], "instance seed block width"), conditions=len(cs),
                  events=sum(c["n"] for c in cs), **means(cs, METRICS))
    signs = []
    for c in cs:
        result[c["layout"]+"_Y"] = c["mean_Y"]
        signs.append(int(c["mean_Y"] > 0) - int(c["mean_Y"] < 0))
    if len(cs) == 2:
        result["layout_reversal"] = int(signs[0]*signs[1] < 0)
        result["layout_result"] = ("opposite" if result["layout_reversal"] else
                                   "both_tie" if set(signs) == {0} else
                                   "one_tie" if 0 in signs else "both_BC" if 1 in signs else "both_A")
    return result


def summary(boot, scope, es):
    cs = [condition(seq) for seq in grouped(es, "pair_id").values()]
    circuits = [circuit(seq) for seq in grouped(cs, "instance").values()]
    check(len(set(r["conditions"] for r in circuits)) == 1, "unbalanced scopes")
    y = [e["Y"] for e in es]
    losses = [-v for v in y if v < 0]
    d = dict(scope=scope, events=len(es), conditions=len(cs), circuits=len(circuits),
             **{k:sum(c[k] for c in cs) for k in
                ("BC_wins", "ties", "A_wins", "only_BC", "only_A", "reversal", "all_tie")},
             mean_event_Y=mean(y), median_event_Y=median(y), min_Y=min(y), max_Y=max(y),
             mean_event_loss=mean(losses) if losses else None,
             max_loss=max(losses, default=0), non_ties=len(y)-y.count(0))
    d["p_BC_if_changed_raw"] = d["BC_wins"]/d["non_ties"] if d["non_ties"] else None
    if len(cs) == 2*len(circuits):
        d.update({kind:sum(c["layout_result"] == kind for c in circuits)
                  for kind in ("both_BC","both_A","one_tie","both_tie","opposite")})
    boot.estimates(d, circuits, METRICS, oracle=True)
    d["weighted_loss_if_A_wins"] = d["Z"]/d["p_A"] if d["p_A"] else None
    d["p_BC_if_changed_weighted"] = d["p_BC"]/(d["p_BC"]+d["p_A"]) if d["p_BC"]+d["p_A"] else None
    check(abs(d["X"]-d["Z"]-d["mean_Y"]) < 1e-10 and
          abs(d["U"]-(min(d["mean_T_A"],d["mean_T_BC"])-d["mean_T_min"])) < 1e-10 and
          abs(d["U"]-d["U_within"]-d["U_between"]) < 1e-10 and
          abs(d["p_BC"]+d["p_A"]+d["p_tie"]-1) < 1e-10, "weighted identities")
    d["direction"] = "BC" if d["mean_Y_lo"] > 0 else "A" if d["mean_Y_hi"] < 0 else "uncertain"
    return d, cs, circuits


def partitions(es):
    return grouped(es, "pair_id").values()


def four_cells(es, minimum=1):
    return len(grouped(es,"large_gap","high_c")) == 4 and all(
        len(v) >= minimum for v in grouped(es,"large_gap","high_c").values())


def comparison(boot, scope, name, data, left, right, expected=None, band_match=False):
    """Contrast two event subsets on paired support. Average matched bands before layouts."""
    pair_means, keys = [], ("Y","remaining_A","kappa_A","gap","c_A")
    n_left = n_right = matches = singletons = 0
    for es in partitions(data):
        hits = []
        for part in (grouped(es, "band").values() if band_match else [es]):
            a, b = [e for e in part if left(e)], [e for e in part if right(e)]
            if not a or not b:
                continue
            n_left += len(a)
            n_right += len(b)
            matches += 1
            singletons += int(min(len(a),len(b)) == 1)
            r = {prefix+k:v for prefix, vals in (("left_",a),("right_",b))
                 for k,v in means(vals,keys).items()}
            r["diff"] = r["left_Y"]-r["right_Y"]
            hits.append(r)
        if hits:
            pair_means.append(dict(instance=es[0]["instance"], **means(hits, hits[0])))
    if expected is not None:
        check(len(pair_means)==expected, f"support {scope}/{name}: {len(pair_means)}")
    columns = [k for k in pair_means[0] if k != "instance"]
    circuit_means = [dict(instance=i, **means(vals,columns))
                     for (i,),vals in grouped(pair_means,"instance").items()]
    out = dict(scope=scope,contrast=name, left_events=n_left, right_events=n_right,
               conditions=len(pair_means), circuits=len(circuit_means), matched_units=matches,
               singleton_units=singletons, matched_by_band=int(band_match),
               **means(circuit_means,columns))
    boot.estimates(out, circuit_means, ["left_Y","right_Y","diff"])
    a, b = out["left_Y"], out["right_Y"]
    out["observed_flip"] = "BC_to_A" if a > 0 > b else "A_to_BC" if a < 0 < b else "none"
    out["both_directions_resolved"] = int(all(
        out[k+"_lo"] > 0 or out[k+"_hi"] < 0 for k in ("left_Y","right_Y")))
    return out


def slice_means(boot, scope, name, es):
    """Single-group descriptions on all available support, separate from matched contrasts."""
    ds = grouped(es,"pair_id")
    cm = [dict(instance=seq[0]["instance"], mean_Y=mean(e["Y"] for e in seq))
          for seq in ds.values()]
    averages = [dict(instance=i,mean_Y=mean(c["mean_Y"] for c in v))
                for (i,),v in grouped(cm,"instance").items()]
    counts = Counter(e["outcome"] for e in es)
    sizes = list(map(len, ds.values()))
    d = dict(scope=scope,group=name,events=len(es),conditions=len(ds),circuits=len(averages),
             BC_wins=counts["BC"],ties=counts["tie"],A_wins=counts["A"],
             min_n=min(sizes),median_n=median(sizes),max_n=max(sizes),singleton_cells=sizes.count(1),
             mean_event_Y=mean(e["Y"] for e in es),mean_condition_Y=mean(c["mean_Y"] for c in cm))
    return boot.estimates(d,averages,["mean_Y"])


def contrasts(boot, data, dedup):
    gap, position, desc, cells = [], [], [], []
    low = lambda e:e["gap"] <= 2
    high = lambda e:e["gap"] >= 3
    flat = lambda e:e["c_A"] == 2
    congested = lambda e:e["c_A"] >= 3
    for scope, es in [("ALL",data),("no_repeat",dedup)]+[
            (b,[e for e in data if e["block"] == b]) for b in ("D","NEW")]:
        gap.append(comparison(boot,scope,"gap",es,low,high,160 if scope in ("ALL","no_repeat") else 80))
        gap.append(comparison(boot,scope,"zero_gap",es,lambda e:e["gap"]==0,lambda e:e["gap"]>0))
        for label, f in [("zero",lambda e:e["gap"]==0), ("strict",lambda e:e["gap"]>0),
                         ("g1to2",lambda e:e["gap"] in (1,2)),("small_gap",low),("large_gap",high)]:
            desc.append(slice_means(boot,scope,label,[x for x in es if f(x)]))

    full = [v for v in partitions(data) if four_cells(v)]
    counts = Counter(v[0]["instance"] for v in full)
    check(len(counts) == 79, "four-cell circuits")
    for selection, source in [("ALL",data),("no_repeat",dedup)]:
        for es in partitions(source):
            row = dict(scope=selection,**fields(es[0],"pair_id block instance width layout seed"))
            for g in (0,1):
                for c in (0,1):
                    vals = [x["Y"] for x in es if x["large_gap"]==g and x["high_c"]==c]
                    prefix = f"g{g}_c{c}_"
                    row[prefix+"n"] = len(vals)
                    row[prefix+"Y"] = mean(vals) if vals else None
            row["four_cells"] = int(four_cells(es))
            row["min2"] = int(four_cells(es,2))
            cells.append(row)

    for scope, eligible_sets, n in [
        ("four_cells",full,134),
        ("both_layouts",[v for v in full if counts[v[0]["instance"]]==2],110),
        ("min2",[v for v in full if four_cells(v,2)],89),
        ("no_repeat_four_cells",[v for v in partitions(dedup) if four_cells(v)],129)]:
        es = [e for v in eligible_sets for e in v]
        for label, f in [("small_gap",low), ("large_gap",high)]:
            sub = [e for e in es if f(e)]
            gap.append(comparison(boot,scope,"congestion_"+label,sub,congested,flat,n))
            if scope=="four_cells":
                gap.append(comparison(boot,"matched_band","congestion_"+label,sub,congested,flat,
                                      129 if label=="small_gap" else 125, True))
            for tag,cut in [("c2",flat),("c3plus",congested)]:
                desc.append(slice_means(boot,scope,label+"_"+tag,[e for e in sub if cut(e)]))
        for label, f in [("c2",flat), ("c3plus",congested)]:
            gap.append(comparison(boot,scope,"gap_"+label,[e for e in es if f(e)],low,high,n))

    common = [e for es in partitions(data) if len(grouped(es,"band","large_gap"))==6 for e in es]
    for scope,es,n in [("ALL",data,160),("common_bands",common,126)]:
        position.append(comparison(boot,scope,"front_minus_back",es,lambda e:e["band"]==0,
                                   lambda e:e["band"]==2,n))
        for b,label in enumerate(("front","middle","back")):
            part = [e for e in es if e["band"]==b]
            desc.append(slice_means(boot,scope,label,part))
            position.append(comparison(boot,scope,"gap_"+label,part,low,high,
                                       [152,138,147][b] if scope=="ALL" else n))
    return gap, position, desc, cells


def calculate(data):
    boot = Bootstrap(data)
    primary, cs, circuits = summary(boot,"ALL",data)
    check(len(cs)==160 and len(circuits)==80 and all(abs(sum(e["weight"] for e in v)-1/160)<1e-12
          for v in partitions(data)), "condition weights")
    check(isclose(primary["first_Y"],0.78125), "G1 mean")
    check(min(mean(max(c["first_Y"],0) for c in cs),mean(max(-c["first_Y"],0) for c in cs))==0.4125,
          "G1 oracle")
    summaries = [primary]
    for keys in [("block",),("width",),("layout",),("block","width"),("block","width","layout")]:
        for values,es in sorted(grouped(data,*keys).items()):
            summaries.append(summary(boot,"_".join(map(str,values)),es)[0])
    dedup = [e for e in data if not e["repeat"]]
    sensitivity = []
    for scope,es in [("no_repeat",dedup),("no_known",[e for e in data if not e["known"]])]:
        sub = summary(boot,scope,es)[0]
        check(sub["conditions"]==160 and sub["events"]==(3012 if scope=="no_repeat" else 3734),
              "sensitivity count")
        sensitivity.append(sub)
    gap, position, desc, cells = contrasts(boot,data,dedup)
    metadata = dict(overall=primary,bootstrap=dict(seed=SEED,reps=REPS,strata=STRATA,
                    percentiles=[2.5,97.5],method="linear",draws_sha256=boot.sample_id),
                    gap=gap[0],sensitivity=sensitivity,
                    first_mean_event_replicated=mean(e["first_Y"] for e in data),
                    first_oracle=0.4125,units="logical steps per one intervention")
    tables = dict(events=data,conditions=cs,circuits=circuits,summary=summaries,by_gap=gap,
                  by_position=position,sensitivity=sensitivity,subgroups=desc,cell_counts=cells)
    return metadata,tables


def main():
    stage = OUT / "main"
    check(read(stage/"validation.json")["passed"], "G2 main validation")
    sources = [G/"grid.json",G/"pairs.csv",stage/"divergence.csv",stage/"validation.json"]
    data = join(rows(sources[1]),read(sources[0]),rows(sources[2]))
    metadata, tables = calculate(data)
    metadata["sources"] = {str(p):sha(p) for p in sources + [__file__]}
    for name, values in tables.items():
        table(OUT/(name+".csv"),values)
    save(OUT/"primary.json",metadata)
    print({k:metadata["overall"][k] for k in
           ("events","mean_Y","mean_Y_lo","mean_Y_hi","delta_first","X","Z","U","U_within","U_between")})


if __name__ == "__main__":
    main()
