"""Independent read-only F v2 audit. Only results/followup/F/audit.json is written.

Run after analysis from conference/B: .venv/bin/python -B experiment_f/audit_f.py
Uses no Harvest, F runner, validator or analysis imports.
"""
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path
from statistics import median
import csv
import gzip
import hashlib
import json
import math

import numpy as np


F = Path("results/followup/F")
CODE = Path("experiment_f")
PRIMARY = ("KCL", "KCL-P3-1", "KCL-P3", "CKL", "CL", "CK")
BASELINE, ONCE, REPEAT, *_ = PRIMARY
ARMS = (ONCE, REPEAT)
STRATA = (("qaoa", 32), ("qaoa", 40), ("harvest_random", 32), ("harvest_random", 40))
GAINS = {"G_1": (BASELINE, ONCE), "G_R": (BASELINE, REPEAT), "G_plus": (ONCE, REPEAT)}
for control in ("CKL", "CL", "CK"):
    GAINS["repeat_vs_"+control] = (control, REPEAT)
    GAINS["once_vs_"+control] = (control, ONCE)
STAGES = {"pilot": (20, 112, 72), "prior": (1688, 3376, 40), "new": (320, 1920, 0)}
PLAN = "721b40aa8588bcc2a87957b2553483d5c1e401329aecbc6c3ad370ae4857ea3d"
D_HASH = "b6491c79a8b6c71529e62acc061b5fc2141b9664509f822b39506bd8b858e489"
E_HASH = "06ba446562da897d1cbc37be31ef0c46b08d6508eb830a699d92da92c9eeee37"


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def close(x, y, msg):
    require(math.isclose(float(x), float(y), abs_tol=1e-11, rel_tol=1e-12), f"{msg}: {x} vs {y}")


def load(p):
    return json.loads(Path(p).read_bytes())


def rows(p):
    with Path(p).open(newline="") as stream:
        return list(csv.DictReader(stream))


def unique(items, *keys):
    index = {tuple(x[k] for k in keys): x for x in items}
    require(len(index) == len(items), f"duplicate key in {keys}")
    return index


def keyed(items, key="pair_id"):
    return {k[0]: row for k, row in unique(items, key).items()}


def digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(",", ":"),
                                     allow_nan=False).encode()).hexdigest()


@lru_cache(None)
def sha(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def signed(path, field):
    data = load(path)
    require(data[field] == digest({k: v for k, v in data.items() if k != field}), f"{path} {field}")
    return data


def verify_guard(g):
    require(g["passed"] and g["pid"] > 0 and g["instance"] == "qnn-12" and
            (g["a0_operations"], g["removed"], g["a1_operations"]) == (96,24,72)
            and g["input_sha256"] == sha("results/expanded/main/inputs/qnn-12.qpy")
            and g["a1_dag_sha256"] == "e297e4bdb9b0f6bd44a4a226a8769e1f26d446ae987eed262e8643166ad14445"
            and g["a1_structural_sha256"] == "668673932a1afd1a07f378acf315eb5a2f371eb7a2b0aff6e9f752b9f0ec4c8e",
            "A1 guard")


def arm_set(case):
    return PRIMARY if case["block"] in ("D", "NEW") else PRIMARY[:4]


def grids():
    require(sha("plans/F_p3_criticality_v2.md") == PLAN, "F v2 plan hash")
    prior = signed(F/"prior_grid.json", "grid_id")
    new = signed(F/"new_grid.json", "grid_id")
    require(prior["plan"] == PLAN and prior["reference_sha256"] == sha(F/"reference_links.csv"),
            "archived grid links")
    for name, expected in (("D", D_HASH), ("E", E_HASH)):
        folder = F.parent/name
        m = signed(folder/"manifest.json", "manifest_id")
        require(m["manifest_id"] == prior["sources"][name] and sha(folder/"runs.csv") == expected,
                f"prior {name} source hash")
    require(all(sha(path) == value for path, value in new["sources"].items()) and
            new["input_checks_sha256"] == sha(F/"input_checks.csv"), "held-out source digests")
    verify_guard(new["guard"])
    require(new["guard"]["role"] == "input_parent", "held-out parent guard")
    grid = keyed(prior["cases"] + new["cases"])
    require(Counter(c["block"] for c in grid.values()) == {"D":320, "E3":1248, "E3t":120, "NEW":320},
            "condition totals")
    for i, c in grid.items():
        u = c["identity"]
        require(sha(c["input"]) == u["input_sha256"] and digest(u["layout_details"]) == u["layout_sha256"]
                and c["cooldown"] == u["supply"]["cooldown"] and c["supply"] == f"F{c['cooldown']}",
                f"condition provenance {i}")
    require(len(set(x["condition_id"] for x in new["cases"])) == 320, "held-out condition IDs")
    require(len(new["historical_pilot"]) == 4 and new["historical_main_inputs"] == 264, "historical inventory")
    hashes = ("input_sha256", "a1_dag_sha256", "a1_structural_sha256")
    old = rows(F.parent/"A"/"preprocessing.csv") + new["historical_pilot"]
    known = {(int(r["width"]), k, r[k]) for r in old for k in hashes}
    attempts = rows(F/"input_checks.csv")
    accepted = keyed([r for r in attempts if int(r["selected"])], "instance")
    require(len(accepted) == 80 and len(attempts) == new["attempts"], "held-out attempts")
    planned = [base + width*100 + j for fam,width in STRATA
               for base in [100000 if fam=="qaoa" else 200000] for j in range(20,40)]
    require([int(r["seed"]) for r in attempts[:80]] == planned, "seed order")
    reserve = Counter()
    for r in attempts:
        w = int(r["width"])
        idx = int(r["index"])
        f = r["family"]
        if idx >= 40:
            require(idx == 40+reserve[f,w] and idx <= 99, "replacement order")
            reserve[f,w] += 1
        require(int(r["seed"]) == (100000 if f=="qaoa" else 200000)+w*100+idx
                and sha(r["input"]) == r["input_sha256"], "attempt identity")
        collision = any((w, k, r[k]) in known for k in hashes)
        require(collision == (r["selected"] == "0"), "held-out duplicate selection")
        if not collision:
            known.update((w, k, r[k]) for k in hashes)
    require(Counter((x["family"],int(x["width"])) for x in accepted.values()) ==
            {s:20 for s in STRATA}, "four balanced strata")
    slots, fixed = set(), {}
    for c in new["cases"]:
        x = c["identity"]
        name = c["instance"]
        ref = accepted[name]
        require((ref["input_sha256"],ref["a1_dag_sha256"],ref["a1_structural_sha256"]) ==
                (x["input_sha256"],x["dag_sha256"],c["structural_sha256"])
                and int(ref["seed"]) == c["seed"] and int(ref["width"]) == c["width"]
                and ref["family"] == c["family"] and int(ref["a1_operations"]) == x["operations"],
                "held-out hashes")
        d = c["cooldown"]
        cid = digest(["F-v2",name,x["input_sha256"],x["dag_sha256"],c["shape"],c["layout"],
                      c["ports"],c["side"],x["layout_sha256"],d])
        require(cid == c["condition_id"] and c["pair_id"] ==
                f"F-new-{name}-{c['layout']}-F{d}-{cid[:12]}", "held-out condition hash")
        slots.add((name,c["layout"],d))
        spatial = digest({k:v for k,v in x["layout_details"].items() if k!="initial_supply"})
        require(fixed.setdefault((name,c["layout"]),spatial) == spatial, "supply geometry")
    require(slots == {(n,l,d) for n in accepted for l in ("compact","spaced") for d in (1,2)},
            "held-out layout x cooldown grid")
    return prior, new, grid


def controls_and_stages(prior, new, grid):
    observer = load(F/"observer_checks.json")
    verify_guard(observer["guard"])
    require(load(F/"unit_checks.json")["passed"] and observer["passed"] and
            observer["runs"] == 6 and observer["second_opportunity"] == 142, "observability controls")
    for policy in ARMS:
        data = [x for x in observer["checks"] if x["policy"]==policy]
        require([x["observer"] for x in data] == [True,False,True] and
                len({digest([x["schedule_sha256"],x["supply"],x["metadata"]]) for x in data})==1 and
                all(x["committed_step12"] == [17,21] and x["pid"] == observer["pid"] for x in data)
                and data[0]["trace_sha256"] == data[2]["trace_sha256"], "observer reproduction")
    refs = unique(rows(F/"reference_links.csv"), "pair_id", "policy")
    require(Counter(x["source"] for x in refs.values()) == {"B":640, "D2":640, "E":2736}, "origins")
    require(set(refs) == {(i,p) for i,c in grid.items() if c["block"]!="NEW"
                          for p in arm_set(c) if p not in ARMS}, "reference coverage")
    for name in ("D","E"):
        orig = unique(rows(F.parent/name/"runs.csv"), "pair_id","policy")
        for key, r in refs.items():
            if (grid[key[0]]["block"]=="D") == (name=="D"):
                base = orig[key]
                require(all(r[k]==base[k] for k in ("run_id","raw_file","raw_sha256","manifest_id",
                                                    "makespan","status","attempt")), f"source {key}")
    evidence, stages = {}, {}
    for stage,(nc,nr,nctrl) in STAGES.items():
        folder = F/stage
        spec = signed(folder/"manifest.json","manifest_id")
        m = spec["manifest_id"]
        require(spec["stage"] == stage and spec["grid_id"] == (new if stage=="new" else prior)["grid_id"]
                and len(spec["cases"]) == nc and spec["expected_jobs"] == nr, f"{stage} manifest")
        for path, expected in {**spec["core"], **spec["extra"]}.items():
            require(sha(path) == expected, f"{stage} source hash {path}")
        manifest_cases = keyed(spec["cases"])
        require(all(c == grid[i] for i,c in manifest_cases.items()), "stage case equality")
        expected = {(i,p) for i,c in manifest_cases.items() for p in
                    (ARMS if stage=="prior" else arm_set(c))}
        index = unique(rows(folder/"runs.csv"), "pair_id", "policy")
        require(set(index) == expected and len(index) == nr and not rows(folder/"failures.csv"),
                f"{stage} index")
        proof = load(folder/"validation.json")
        require(proof["passed"] and proof["index_sha256"] == sha(folder/"runs.csv") and
                proof["manifest_id"] == m and proof["matched_controls"] == nctrl
                and proof["jobs"] == nr and proof["conditions"] == nc, f"{stage} validation")
        guard_files = {}
        for path in (folder/"a1").glob("*.json"):
            g = load(path)
            verify_guard(g)
            require(g["stage"]==stage and g["role"] in ("parent","worker","resume_parent"), "guard stage")
            guard_files[str(path)] = g
        require(guard_files[spec["a1"]]["role"]=="parent", f"{stage} parent guard")
        require({r["guard_file"] for r in index.values()} == set(proof["guards"]), "worker coverage")
        for (i,p), r in index.items():
            require(r["source"]==stage and r["manifest_id"]==m and
                    r["run_id"]==digest([m,stage,i,p,0])[:24], "job signature")
            g = guard_files[r["guard_file"]]
            inv = load(Path(r["raw_file"]).with_name("invocation.json"))
            require(g["role"]=="worker" and g["pid"]==inv["pid"] and inv["run_id"]==r["run_id"]
                    and inv["manifest_id"]==m and inv["policy"]==p and inv["pair_id"]==i,
                    f"worker provenance {i} {p}")
        stages[stage] = index
        evidence[stage] = dict(manifest_id=m, raw=nr, cases=nc, control_matches=nctrl,
                               parent_and_worker_guards=len(guard_files), workers=len(proof["guards"]),
                               attempts=dict(Counter(r["attempt"] for r in index.values())))
    return refs, stages, evidence


def raw_checks(grid, refs, stages):
    """Anchor every endpoint to its stored record and raw digest. Compare controls directly."""
    all_rows = [*refs.values(), *(r for stage in stages.values() for r in stage.values())]
    require(len({r["run_id"] for r in all_rows}) == len(all_rows) == 9424, "job ID disjointness")
    for r in all_rows:
        p = Path(r["raw_file"])
        rec = load(p.with_name("record.json"))
        require(sha(p)==r["raw_sha256"]==rec["raw_sha256"] and
                rec["status"] == r["status"] == "complete" and rec["makespan"] == int(r["makespan"])
                and rec["policy"]==r["original_policy"] and rec["attempt"] == int(r["attempt"])
                and all(rec[k]==r[k] for k in ("pair_id","run_id","manifest_id")),
                f"raw record {r['run_id']}")
        c = grid[r["pair_id"]]
        require(all(r[k] == c["identity"][k] for k in ("input_sha256","layout_sha256","dag_sha256")),
                "run index and frozen input")
    def result(r):
        with gzip.open(r["raw_file"]) as stream:
            obj = json.load(stream)
        require(obj["run_id"] == r["run_id"] and obj["makespan"] == int(r["makespan"])
                and max(x["step"] for x in obj["schedule"])+1==obj["makespan"], "raw endpoint")
        return obj
    for phase, lookup, expected in (("pilot",refs,72),("prior",stages["pilot"],40)):
        ctrl = unique(rows(F/phase/"control_matches.csv"),"pair_id","policy")
        require(set(ctrl)==set(stages[phase]).intersection(lookup) and len(ctrl)==expected,
                f"{phase} controls")
        for key,x in ctrl.items():
            a,b = stages[phase][key],lookup[key]
            require(x["matched"]=="1" and x["new_id"]==a["run_id"] and x["against"]==b["run_id"],
                    "control linkage")
            left, right = result(a), result(b)
            require(all(left[k]==right[k] for k in ("identity","operations","criticalities","admission",
                                                   "packing","schedule","factory","makespan")),
                    f"control trajectory {key}")
            require([{k:v for k,v in d.items() if k!="shadow"} for d in left["decisions"]] ==
                    [{k:v for k,v in d.items() if k!="shadow"} for d in right["decisions"]],
                    "control decisions")
    merged = unique(rows(F/"runs.csv"),"pair_id","policy")
    originals = {**refs, **stages["prior"], **stages["new"]}
    require(len(merged)==9312 and merged.keys()==originals.keys() and not rows(F/"failures.csv"),
            "merged coverage")
    for key,r in originals.items():
        require(all(merged[key][k]==v for k,v in r.items()), "index changed during merge")
    return {i:{p:int(originals[i,p]["makespan"]) for p in arm_set(c)} for i,c in grid.items()}


def trace_checks(grid, endpoint):
    for name in ("divergence", "opportunities", "f2_checks"):
        require(rows(F/(name+".csv")) ==
                rows(F/"prior"/(name+".csv")) + rows(F/"new"/(name+".csv")), "merged "+name)
    pilot = rows(F/"pilot/divergence.csv")
    anchors = {"E3-c3_0010-8321d82f1daf0f":0, "E3-c3_0010-96973b6948b896":1,
               "E3-c3_0004-bd5e8b4d71949e":0, "E3t-c3_0004-8d4e373a62ff8e":None}
    anchor_grid = {(103200,"compact"):12,(103200,"spaced"):14,
                   (104000,"compact"):4,(104000,"spaced"):8}
    require(len(pilot)==20 and sum(bool(x["state"]) for x in pilot)==7 and
            set(anchors) <= {r["pair_id"] for r in pilot}, "pilot trigger count")
    for x in pilot:
        c = grid[x["pair_id"]]
        t = anchors.get(x["pair_id"])
        if c["block"]=="D" and c["supply"]=="F1":
            t = anchor_grid.get((c["seed"],c["layout"]))
        require(x["first_step"] == (str(t) if t is not None else ""), "pilot trigger")
    events = defaultdict(list)
    for x in rows(F/"opportunities.csv"):
        require(x["policy"] in ARMS, "event policy")
        events[x["pair_id"],x["policy"]].append(x)
        if int(x["applied"]):
            require(x["eligible"]=="1" and x["actual"] == x["center"] and
                    set(json.loads(x["commit"]))==set(json.loads(x["leaves"])), "local execution gain")
    div = keyed(rows(F/"divergence.csv"))
    require(div.keys()==grid.keys(), "divergence coverage")
    triggers, strict = Counter(), Counter()
    for i, d in div.items():
        c = grid[i]
        tag = c["block"]+"-"+c["supply"]
        a = [e for e in events[i,ONCE] if e["eligible"]=="1"]
        fired = [[x for x in events[i,p] if int(x["applied"])] for p in ARMS]
        require(len(a)==int(d["once_eligible"]) and len(fired[1]) == int(d["repeat_count"])
                and fired[0] == a[:1] and bool(d["state"])==bool(a)==bool(int(d["KCL_eligible"])),
                "first and repeat eligibility")
        require((a[1]["state"] if len(a)>1 else "") == d["next_state"] ==
                (fired[1][1]["state"] if len(fired[1])>1 else ""), "second state on treated path")
        t = endpoint[i]
        if a:
            require(fired[0][0]["state"] == fired[1][0]["state"] == d["state"] and
                    set(json.loads(d["original_commit"])) < set(json.loads(d["actual_commit"]))
                    and int(d["gap_at_first"])<=0, "first correction")
            triggers[tag] += 1
            strict[tag] += int(int(d["gap_at_first"])<0)
        else:
            require(t[BASELINE] == t[ONCE] == t[REPEAT], "nontrigger identity")
        if not d["next_state"]:
            require(t[ONCE] == t[REPEAT], "no second intervention")
    expected = {"D-F1":121,"D-F2":0,"E3-F1":459,"E3-F2":252,"E3t-F1":2}
    require(all(triggers[k]==n for k,n in expected.items()) and strict["D-F1"]==57,
            "legacy eligibility")
    f2 = keyed(rows(F/"f2_checks.csv"))
    require(set(f2)=={i for i,c in grid.items() if c["supply"]=="F2"} and len(f2)==944,
            "F2 coverage")
    e3 = Counter()
    for i,x in f2.items():
        t = endpoint[i]
        q = "CKL" if div[i]["state"] else "KCL"
        require(x["matched"]=="1" and int(x["trigger"])==int(bool(div[i]["state"])) and
                t[REPEAT] == t[ONCE] == t[q] and x["expected"]==q and
                int(x["gain"])==t[BASELINE]-t[q], "F2 equivalent")
        if x["block"]=="E3":
            e3[int(x["gain"])] += 1
    require(e3=={0:461,1:126,2:22,3:7,-1:8}, "E3 F2 gains")
    return div, dict(triggered=dict(triggers), strict=dict(strict), F2=len(f2),
                     E3_F2_gains=dict(e3), pilot_triggered=7)


def metrics(times):
    return {key:times[a]-times[b] for key,(a,b) in GAINS.items() if a in times and b in times}


def summary_check(observed, ids, metric, times, values):
    a,b = GAINS[metric]
    gains = [values[i][metric] for i in ids]
    n = len(gains)
    require(observed["baseline"]==a and observed["variant"]==b, "summary policy order")
    checks = dict(conditions=n, wins=sum(x>0 for x in gains), ties=gains.count(0),
                  losses=sum(x<0 for x in gains), sum_gain=sum(gains), min_gain=min(gains),
                  max_gain=max(gains), median_gain=median(gains), mean_gain=sum(gains)/n,
                  mean_base=sum(times[i][a] for i in ids)/n, mean_variant=sum(times[i][b] for i in ids)/n,
                  mean_relative_pct=math.fsum(100*values[i][metric]/times[i][a] for i in ids)/n,
                  opposite=sum(values[i]["G_plus"]*values[i]["G_1"]<0 for i in ids))
    for k,v in checks.items():
        close(observed[k],v,metric+" "+k)


def summaries(grid, times, div):
    values = {i:metrics(t) for i,t in times.items()}
    table = keyed(rows(F/"makespans.csv"))
    require(table.keys()==grid.keys(), "makespan coverage")
    for i,r in table.items():
        d, v = div[i], values[i]
        require(all(int(r[p])==s for p,s in times[i].items()) and all(int(r[k])==x for k,x in v.items())
                and v["G_R"] == v["G_1"]+v["G_plus"] and r["repeat_count"]==d["repeat_count"]
                and r["state"]==d["state"] and
                int(r["opposite"])==int(v["G_1"]*v["G_plus"]<0), "signed decomposition")
        require(all(r[k]==str(grid[i][k]) for k in ("block","supply","layout","family","width","instance")),
                "metadata mismatch")
    contrasts = unique(rows(F/"contrasts.csv"),"pair_id","contrast")
    require(len(contrasts)==sum(map(len,values.values()))==12600, "contrast count")
    for i,v in values.items():
        for k,x in v.items():
            r = contrasts[i,k]
            a,b = GAINS[k]
            require((r["baseline"],r["variant"])==(a,b) and int(r["T_base"])==times[i][a] and
                    int(r["T_variant"])==times[i][b] and int(r["gain"])==x, "contrast direction")
            close(r["relative_pct"],100*x/times[i][a],"relative gain")
    # Independent all-row means, including each family-width stratum.
    pooled = defaultdict(list)
    circuits = defaultdict(dict)
    for i,c in grid.items():
        keys = [("*","*")]
        if c["block"] in ("D","NEW"):
            f,w = c["family"],str(c["width"])
            keys.extend([(f,w),("*",w),(f,"*")])
            circuits[c["block"],c["supply"],c["instance"]][c["layout"]] = i
        for f,w in keys:
            for metric in values[i]:
                pooled[c["block"],c["supply"],f,w,metric].append(i)
    groups = [x for x in rows(F/"by_group.csv") if x["axis"]=="all"]
    lookup = unique(groups,"block","supply","family","width","contrast")
    require(pooled.keys()==lookup.keys(), "summary coverage")
    for key, ids in pooled.items():
        summary_check(lookup[key],ids,key[-1],times,values)
    require(rows(F/"summary.csv")==[x for x in groups if x["width"]=="*"], "summary extract")
    effects = unique(rows(F/"circuit_effects.csv"),"block","supply","instance","contrast")
    require(len(circuits)==320 and len(effects)==2880, "circuit effects")
    for key,pair in circuits.items():
        for name in GAINS:
            r = effects[(*key,name)]
            a,b = values[pair["compact"]][name], values[pair["spaced"]][name]
            label = "opposite" if a*b<0 else ("both_win" if a>0 else "both_loss") if a*b>0 else (
                "both_tie" if a==b else "one_tie")
            require((int(r["compact"]),int(r["spaced"]),float(r["mean_gain"]),r["agreement"])==
                    (a,b,(a+b)/2,label), "paired layout effects")
    return values, len(contrasts), len(lookup)


def primary(grid, times, values):
    report = load(F/"primary.json")
    eligible = [i for i,c in grid.items() if c["block"]=="NEW" and c["supply"]=="F1"]
    require(len(eligible)==160 and report["bootstrap_seed"]==151215 and
            report["bootstrap_samples"]==10000, "primary target")
    strata = {s:defaultdict(dict) for s in STRATA}
    for i in eligible:
        c = grid[i]
        strata[c["family"],c["width"]][c["seed"]][c["layout"]] = values[i]["G_R"]
    require([list(x) for x in STRATA]==report["strata"] and
            [sorted(strata[s]) for s in STRATA]==report["ascending_seeds"], "bootstrap strata")
    # Work with integer two-layout totals, accumulate resampled sums per stratum,
    # and interpolate the sorted order statistics explicitly.
    draws = np.random.default_rng(151215).integers(0,20,size=(10000,4,20))
    require(hashlib.sha256(draws.tobytes()).hexdigest()==report["draws_sha256"], "draws")
    sampled = np.zeros(10000,dtype=np.int64)
    total = 0
    for pos,s in enumerate(STRATA):
        entries = strata[s]
        require(len(entries)==20 and all(set(pair)=={"compact","spaced"} for pair in entries.values()),
                "paired sampling unit")
        doubled = np.array([sum(entries[seed].values()) for seed in sorted(entries)],dtype=np.int64)
        total += int(doubled.sum())
        sampled += np.take(doubled,draws[:,pos,:]).sum(axis=1)
    sampled.sort()
    ci = []
    for q in (0.025,0.975):
        z = (len(sampled)-1)*q
        lo = int(z)
        ci.append(float((sampled[lo]+(z-lo)*(sampled[lo+1]-sampled[lo]))/160))
    close(report["primary_mean"], total/160, "primary mean")
    for a,b in zip(ci, report["ci95"], strict=True):
        close(a,b,"manual percentiles")
    require((ci[0]>0)==report["positive_interval"], "interval sign")
    families = {}
    for family in ("all", "qaoa", "harvest_random"):
        ids = [i for i in eligible if family=="all" or grid[i]["family"]==family]
        entry = report["families"][family]
        for metric in GAINS:
            summary_check(entry[metric],ids,metric,times,values)
        sums = {p:sum(times[i][p] for i in ids) for p in PRIMARY}
        for p,v in sums.items():
            close(entry["mean_times"][p],v/len(ids),"mean policy time")
        best_control = min(sums[p] for p in ("KCL","CKL","CL","CK"))
        decisions = dict(repeat_beats_four=sums[REPEAT]<best_control, once_beats_four=sums[ONCE]<best_control,
                         additional=sums[REPEAT]<sums[ONCE])
        require(all(entry[k]==v for k,v in decisions.items()), f"decision {family}")
        families[family] = dict(decisions, means={k:sum(values[i][k] for i in ids)/len(ids)
                                                  for k in ("G_R","G_plus","G_1")})
    both = [families[k] for k in ("qaoa","harvest_random")]
    adoption = dict(repeat_candidate=all(x["repeat_beats_four"] for x in both),
                    once_candidate=all(x["once_beats_four"] for x in both),
                    recommend_repeat=all(x["repeat_beats_four"] and x["additional"] for x in both))
    require(all(report[k]==v for k,v in adoption.items()), "overall adoption decisions")
    return dict(mean=total/160, ci95=ci, bootstrap_draws=len(sampled), families=families, **adoption)


def main():
    prior,new,grid = grids()
    refs,stages,evidence = controls_and_stages(prior,new,grid)
    times = raw_checks(grid,refs,stages)
    div,events = trace_checks(grid,times)
    values,n,groups = summaries(grid,times,div)
    result = primary(grid,times,values)
    sources = [*F.glob("*.csv"), F/"primary.json", F/"new_grid.json", F/"prior_grid.json",
               *CODE.glob("*.py"), *(F/stage/"validation.json" for stage in STAGES)]
    report = dict(passed=True, plan_sha256=PLAN, conditions=len(grid), exposures=9312,
                  linked=len(refs), new_runs=5296, pilot_runs=112, checked_raw_sha256=9424,
                  matched_control_pairs=112, contrasts=n, verified_pooled_rows=groups,
                  circuits_with_paired_layout_effects=320, stages=evidence, events=events, primary=result,
                  sources={str(p):sha(p) for p in sorted(sources)})
    tmp = F/"audit.json.tmp"
    tmp.write_text(json.dumps(report,indent=2,sort_keys=True,ensure_ascii=False,allow_nan=False)+"\n")
    tmp.replace(F/"audit.json")
    print("F v2 independent checks passed",report["conditions"],"conditions,",n,"contrasts")
    print("Primary G_R",result["mean"],"CI",result["ci95"],"recommend_repeat",result["recommend_repeat"])


if __name__=="__main__":
    main()
