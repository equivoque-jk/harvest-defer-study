"""G v2 independent archive audit. Run from conference/B after the G1 analysis.

Uses only stored files and the standard library. No scheduler, experiment code
or external validators are imported. The sole output is results/followup/G/audit.json.
"""
import argparse
import csv
import gzip
import hashlib
import json
import math
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from functools import cache
from pathlib import Path
from statistics import median


G = Path("results/followup/G")
F = G.parent/"F"
MATCH = G.parent/"E/e3_tail/matched.csv"
PLAN = Path("plans/G_center_vs_leaves_v2.md")
PLAN_HASH = "097434c3f24036dd7169143da80621329a85fc519a6b9dcbef21a80c0938c358"
F_ID = "43ae4db5343c405f7eba918e14ac3eac2051ad61a13cc6788552dd649bf4cbaa"
# Number of paired conditions, first targets, >=2 targets, all eligible decisions.
COUNTS = {"D-F1":(160,122,107,1996), "NEW-F1":(160,118,95,2060),
          "D-F2":(160,3,0,3), "NEW-F2":(160,1,0,1), "E3-F1":(624,393,309,1671),
          "E3-F2":(624,276,0,276), "E3t-F1":(120,120,9,143)}
SIZES = {"pilot":28, "G0":2008, "G1":1033}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def read(p):
    return json.loads(Path(p).read_bytes())


def rows(p):
    with Path(p).open(newline="") as f:
        return list(csv.DictReader(f))


def unique(records, key="pair_id"):
    src = {r[key]:r for r in records}
    require(len(src)==len(records), f"duplicate {key}")
    return src


def digest(data):
    blob = json.dumps(data,sort_keys=True,separators=(",",":"),allow_nan=False).encode()
    return hashlib.sha256(blob).hexdigest()


@cache
def sha(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream,"sha256").hexdigest()


def signed(path, field="manifest_id"):
    data = read(path)
    require(data[field]==digest({k:v for k,v in data.items() if k!=field}), f"invalid {field} {path}")
    return data


def check_guard(guard):
    require(guard["passed"] and guard["pid"]>0 and guard["instance"]=="qnn-12" and
            (guard["a0_operations"],guard["removed"],guard["a1_operations"])==(96,24,72) and
            guard["input_sha256"]==sha("results/expanded/main/inputs/qnn-12.qpy") and
            guard["a1_dag_sha256"]=="e297e4bdb9b0f6bd44a4a226a8769e1f26d446ae987eed262e8643166ad14445" and
            guard["a1_structural_sha256"]=="668673932a1afd1a07f378acf315eb5a2f371eb7a2b0aff6e9f752b9f0ec4c8e",
            "A1 preprocessing guard")


def observer():
    unit, data = read(G/"unit_checks.json"),read(G/"observer_checks.json")
    require(unit["passed"] and unit["observer"]==sha(G/"observer_checks.json") and
            all(sha(p)==s for p,s in unit["sha256"].items()), "unit tests")
    check_guard(data["guard"])
    require(data["passed"] and data["runs"]==len(data["checks"])==6, "observer count")
    for t in (None,11,21):
        a,b = [x for x in data["checks"] if x["target_step"]==t]
        require(a["observer"] and not b["observer"] and
                {k:v for k,v in a.items() if k!="observer"}=={k:v for k,v in b.items() if k!="observer"}
                and a["interventions"]==int(t is not None), "observer parity")


def source_grid():
    require(sha(PLAN)==PLAN_HASH, "G v2 plan hash")
    inv = signed(F/"manifest.json","inventory_id")
    require(inv["inventory_id"]==F_ID and all(sha(p)==s for p,s in inv["files"].items()), "F inventory")
    proof = read(F/"audit.json")
    require(proof["passed"] and all(sha(p)==s for p,s in proof["sources"].items()), "F audit links")
    spec = signed(G/"grid.json","grid_id")
    require(spec["source_inventory_id"]==F_ID and all(sha(p)==s for p,s in spec["sources"].items()) and
            spec["reference_sha256"]==sha(G/"reference_links.csv") and
            spec["events_sha256"]==sha(G/"source_events.csv"), "G grid links")
    orig = []
    for stage in ("prior","new"):
        m = signed(F/stage/"manifest.json")
        require(m["manifest_id"]==inv["stages"][stage], "F source stage")
        orig.extend(m["cases"])
    require(orig==spec["cases"], "F input grid order")
    cases = unique(orig)
    source_rows = rows(F/"runs.csv")
    src = unique([x for x in source_rows if x["policy"]=="KCL-P3"])
    alt = unique([x for x in source_rows if x["policy"]=="CKL"])
    require(src==unique(rows(G/"reference_links.csv")) and src.keys()==alt.keys()==cases.keys() and
            len(src)==2008, "KCL-P3 source links")
    events = spec["events"]
    event_table = unique(rows(G/"source_events.csv"),"event_id")
    require(len(event_table)==6150 and set(events)==cases.keys(), "event index")
    ids = set()
    totals, first, earliest = defaultdict(list), defaultdict(Counter), 0
    for i,c in cases.items():
        s = src[i]
        require(sha(c["input"])==c["identity"]["input_sha256"]==s["input_sha256"] and
                s["manifest_id"]==inv["stages"][s["source"]] and
                s["run_id"]==digest([s["manifest_id"],s["source"],i,"KCL-P3",0])[:24], "source identity")
        seq = events[i]
        totals[c["block"]+"-"+c["supply"]].append(len(seq))
        if c["block"] in ("D","NEW") and c["supply"]=="F1" and seq:
            first[c["block"],c["family"]][seq[0]["gap"]>0] += 1
            earliest += int(seq[0]["first_p3"])
        for j,x in enumerate(seq):
            eid = digest([i,s["run_id"],x["step"],x["idx"],x["state"]])
            require(eid==x["event_id"] and eid not in ids and event_table[eid]["pair_id"]==i and
                    x["ordinal"]==j+1 and x["source_run_id"]==s["run_id"] and x["gap"]>=0 and
                    (j==0 or (x["idx"]>seq[j-1]["idx"] and x["step"]>seq[j-1]["step"])),
                    f"event ID or ordering {i}/{j}")
            ids.add(eid)
    require(ids==event_table.keys() and earliest==94 and
            {k:(len(v),sum(n>0 for n in v),sum(n>=2 for n in v),sum(v)) for k,v in totals.items()}==COUNTS,
            "source exposure counts")
    require({k:(v[True],v[False]) for k,v in first.items()}==
            {("D","qaoa"):(68,12),("D","harvest_random"):(34,8),
             ("NEW","qaoa"):(71,9),("NEW","harvest_random"):(27,11)}, "first K gap")
    return spec, cases, src, alt


def pilots(cases, events):
    matched = {}
    for row in rows(MATCH):
        if row["metric"]=="P1" and row["both_strict"]=="1":
            for mode in ("parallel","serial"):
                pid = row[mode+"_id"]
                require(pid not in matched and cases[pid]["mode"]==mode, "matched E3t identity")
                matched[pid] = (mode,int(row["a"]))
    require(len(matched)==30 and len({cases[i]["template"] for i in matched})==5,"matched E3t grid")
    selected = {}
    requested = {("D",103200,"compact","F1"):[11,21], ("D",203200,"compact","F1"):[8],
                 ("D",203201,"spaced","F1"):[], ("D",103210,"compact","F2"):[2],
                 ("D",203207,"spaced","F2"):[8], ("NEW",204031,"compact","F2"):[6]}
    for i,c in cases.items():
        k = c["block"],c.get("seed"),c["layout"],c["supply"]
        if k in requested:
            selected[i]=requested[k]
        if i in matched and c["template"]=="c3_0004":
            require(int(c["proposal"])=={"parallel":59,"serial":95}[c["mode"]], "pilot tier")
            selected[i]=[0]
    selected.update({"E3-c3_0010-d3d91b35e6e713":[5],"E3-c3_0004-49f4c3b32ea3d5":[0]})
    chosen = {}
    for i,steps in selected.items():
        require([x["step"] for x in events[i][:len(steps)]]==steps and bool(events[i])==bool(steps),
                "pilot choice")
        chosen.update({x["event_id"]:i for x in events[i][:len(steps)]})
    require(len(selected)==len(chosen)==14 and sum(bool(x) for x in selected.values())==13,
            "pilot counts")
    return set(selected),chosen,matched


def stage_indexes(spec,cases,src,pids,pevents):
    require(set(spec["pilot_cases"])==pids and set(spec["pilot_events"])==pevents.keys(),
            "pilot selection")
    require(not (G/"G2").exists() and not (G/"G3").exists(), "unexpected extra phase")
    base,variant,control,summary = {},{},defaultdict(list),{}
    used = {r["run_id"] for r in rows(F/"runs.csv")}
    require(len(used)==9312,"F run identifiers")
    for stage,size in SIZES.items():
        folder=G/stage
        m = signed(folder/"manifest.json")
        require(m["grid_id"]==spec["grid_id"] and m["expected_jobs"]==size and m["stage"]==stage and
                all(sha(p)==s for p,s in {**m["core"],**m["extra"]}.items()), f"frozen code {stage}")
        g=read(m["parent_guard"])
        check_guard(g)
        require(g["role"]=="parent" and g["stage"]==stage,"parent guard")
        index = rows(folder/"runs.csv")
        require(len(index)==size and not rows(folder/"failures.csv"),"run count or failures")
        proof = read(folder/"validation.json")
        require(proof["passed"] and proof["index_sha256"]==sha(folder/"runs.csv") and
                proof["manifest_id"]==m["manifest_id"] and
                proof["validator_sha256"]==sha(CODE/"validate_g.py"), "phase proof")
        jobs,guards=set(),set()
        for row in index:
            i,arm,eid = row["pair_id"],row["arm"],row["event_id"]
            rid = digest([m["manifest_id"],stage,i,arm,eid,0])[:24]
            require(row["run_id"]==rid and rid not in used and row["manifest_id"]==m["manifest_id"]
                    and row["stage"]==stage and row["status"]=="complete" and row["policy"]=="KCL-P3"
                    and row["source_run_id"]==src[i]["run_id"], "job identifier")
            used.add(rid)
            jobs.add((i,eid))
            path = Path(row["raw_file"])
            inv,rec = read(path.with_name("invocation.json")),read(path.with_name("record.json"))
            require(rec["status"]=="complete" and int(row["attempt"])==rec["attempt"] and
                    rec["raw_sha256"]==row["raw_sha256"] and rec["makespan"]==int(row["makespan"]) and
                    all(rec[k]==inv[k]==row[k] for k in ("pair_id","run_id","policy","arm","event_id","manifest_id")),
                    "attempt provenance")
            guard=read(row["guard_file"])
            check_guard(guard)
            require(guard["pid"]==inv["pid"] and guard["role"]=="worker" and guard["stage"]==stage,
                    "worker guard")
            guards.add(row["guard_file"])
            require((arm=="A" and eid=="baseline" and row["baseline_run_id"]==rid) or
                    (arm=="BC" and eid!="baseline"), "arm")
            if stage=="pilot":
                control[i].append(row)
            elif stage=="G0":
                base[i]=row
            else:
                require(row["baseline_run_id"]==base[i]["run_id"], "G0 linkage")
                variant[i]=row
        expected = ({(i,"baseline") for i in pids}|{(i,e) for e,i in pevents.items()} if stage=="pilot"
                    else {(i,"baseline") for i in cases} if stage=="G0"
                    else {(i,x[0]["event_id"]) for i,x in spec["events"].items() if x})
        require(jobs==expected and len(expected)==size,f"{stage} branch grid")
        manifest_jobs=set()
        for c in m["cases"]:
            i=c["pair_id"]
            require(all(c[k]==v for k,v in cases[i].items()) and c["source_run_id"]==src[i]["run_id"],
                    "frozen input mismatch")
            for event in c["branches"]:
                if event:
                    require(event in spec["events"][i],"unsigned intervention target")
                manifest_jobs.add((i,event["event_id"] if event else "baseline"))
        require(manifest_jobs==expected,"branch manifest mismatch")
        summary[stage]=dict(manifest_id=m["manifest_id"],cases=len(m["cases"]),raw_runs=size,
                            worker_guards=len(guards),attempts=dict(Counter(r["attempt"] for r in index)))
    for i,records in control.items():
        anchor, = [r["run_id"] for r in records if r["arm"]=="A"]
        require(all(r["baseline_run_id"]==anchor for r in records),"pilot baseline ID")
    return base,variant,control,summary


def raw(row):
    data = Path(row["raw_file"]).read_bytes()
    require(hashlib.sha256(data).hexdigest()==row["raw_sha256"],"raw SHA "+row["run_id"])
    z = json.loads(gzip.decompress(data))
    require(z["run_id"]==row["run_id"] and z["policy"]==row["policy"] and z["pair_id"]==row["pair_id"]
            and z["completed"] and z["status"]=="complete" and
            z["makespan"]==int(row["makespan"])==1+max(x["step"] for x in z["schedule"]) and
            z["factory"]["total_consumed"]==len(z["schedule"])==z["num_nodes_total"],"raw timing")
    if "arm" in row:
        require(z["arm"]==row["arm"] and z["event_id"]==row["event_id"] and
                z["g"]["interventions"]==int(row["interventions"])==int(row["arm"]=="BC"),
                "arm metadata")
    return z


def identical(a,b,physical_only=False):
    for k in ("identity","operations","criticalities","admission","packing","factory","schedule","makespan"):
        require(a[k]==b[k],f"schedule discrepancy {a['pair_id']} {k}")
    if physical_only:
        for x,y in zip(a["decisions"],b["decisions"],strict=True):
            require({k:v for k,v in x.items() if k!="shadow"}=={k:v for k,v in y.items() if k!="shadow"},
                    "CKL actual choices")
    else:
        require(a["decisions"]==b["decisions"],"baseline decisions")
        if "g" in a and "g" in b:
            require(a["g"]==b["g"],"independent pilot match")


def verify_event_list(z, events):
    # Recompute all P3 opportunities from physical contact and actual commitment.
    commits=defaultdict(list)
    for x in z["schedule"]:
        commits[x["step"]].append(x["operation"])
    candidates=[]
    for j,d in enumerate(z["decisions"]):
        if d["drop_index"] or len(d["active_routes"])!=3:
            continue
        cells={v["operation"]:set(map(tuple,v["route_cells"])) for v in d["active_routes"]}
        leaves=[v for v,w in cells.items() if sum(bool(w & s) for s in cells.values())==2]
        if len(leaves)!=2:
            continue
        center, = set(cells)-set(leaves)
        if not all(cells[center] & cells[o] for o in leaves):
            continue  # One edge plus an isolated route.
        if commits[d["step"]]!=[center]:
            continue
        gap = z["criticalities"][str(center)] - max(z["criticalities"][str(a)] for a in leaves)
        candidates.append((j,d["step"],center,leaves,d["common_state_id"],gap))
    require(candidates==[(e["idx"],e["step"],e["center"],e["leaves"],e["state"],e["gap"]) for e in events],
            "F committed center reconstruction")
    require([x["idx"] for x in z["g"]["first"] if x["qualifies"]]==[e["idx"] for e in events] and
            not any(x["forced"] for x in z["g"]["first"]), "G0 target reconstruction")


def branch(a,b,target):
    i, t, j = a["pair_id"],target["step"],target["idx"]
    require(b["g"]["target"]==target and a["identity"]==b["identity"], "alternative target")
    require(a["decisions"][:j]==b["decisions"][:j] and
            a["admission"][:t+1]==b["admission"][:t+1], f"pre-decision prefix {i}")
    for field in ("schedule","packing"):
        require([x for x in a[field] if x["step"]<t]==[x for x in b[field] if x["step"]<t],
                "pre-intervention trajectory")
    before,after = a["decisions"][j], b["decisions"][j]
    require(before["common_state_id"]==target["state"] and before["drop_index"]==0 and
            before["step"]==t and dict(before,chosen=target["center"])==after and
            before["chosen"] in target["leaves"] and not after["shadow"]["fired"] and
            not after["shadow"]["eligible"], "intervention decision")
    record, = [x for x in a["g"]["first"] if x["idx"]==j]
    forced, = [x for x in b["g"]["first"] if x["forced"]]
    require(dict(record,forced=True)==forced and forced["corrections_before"]==target["corrections_before"],
            "pre-drop terminals, edges or F correction count")
    for z,expected in ((a,[target["center"]]),(b,target["leaves"])):
        observed=sorted(x["operation"] for x in z["schedule"] if x["step"]==t)
        require(observed==sorted(expected),"target commits")
    require([x["chosen"] for x in a["decisions"] if x["step"]==t]==target["baseline_drops"]
            and [x["chosen"] for x in b["decisions"] if x["step"]==t]==[target["center"]],
            "target drop sequence")


def audit_one(task):
    c, ref, g0, g1, events, pilots, compare_ckl = task
    a = raw(g0)
    require(a["identity"]==c["identity"], "input identity")
    identical(a,raw(ref))
    verify_event_list(a,events)
    b=None
    if g1:
        b=raw(g1)
        branch(a,b,events[0])
        if compare_ckl:
            identical(b,raw(compare_ckl),physical_only=True)
    for r in pilots:
        sample=raw(r)
        if r["arm"]=="A":
            identical(sample,a)
        elif r["event_id"]==events[0]["event_id"]:
            identical(sample,b)
        else:
            require(r["step"]=="21" and c.get("seed")==103200,"pilot-only second target")
            branch(a,sample,events[1])
    return c["pair_id"],a["makespan"],b["makespan"] if b is not None else None


def compare_float(v, w, text):
    if w is None:
        require(v in ("",None), text+" missing denominator")
    else:
        require(math.isclose(float(v),float(w),abs_tol=1e-11,rel_tol=1e-11), f"{text}: {v} / {w}")


def stats(cases,times,ids):
    """Compare the two fixed actions to a per-input hindsight choice, two ways."""
    eligible = [i for i in ids if times[i][1] is not None]
    n, e = len(ids),len(eligible)
    gains = [times[i][0]-times[i][1] for i in eligible]
    a = sum(times[i][0] for i in ids)
    b = sum(times[i][1] if times[i][1] is not None else times[i][0] for i in ids)
    floor = sum(min(times[i]) if times[i][1] is not None else times[i][0] for i in ids)
    x = sum(max(v,0) for v in gains)
    z = sum(max(-v,0) for v in gains)
    require(x-z==a-b and x==a-floor and z==b-floor and
            min(x,z)==min(a,b)-floor, "oracle identity")
    result = dict(conditions=n, exposed=e, no_target=n-e, BC_wins=sum(y>0 for y in gains),
                  ties=gains.count(0), A_wins=sum(y<0 for y in gains), X=x, Z=z,
                  total_gain=x-z, mean_gain=(x-z)/n if n else None, mean_exposed=(x-z)/e if e else None,
                  median_exposed=median(gains) if e else None, minimum=min(gains,default=None),
                  maximum=max(gains,default=None),oracle_all=min(x,z)/n if n else None,
                  oracle_exposed=min(x,z)/e if e else None, total_A=a,total_BC=b,total_min=floor)
    if ids and cases[ids[0]]["block"] in ("D","NEW"):
        result["exposed_circuits"]=len({cases[i]["instance"] for i in eligible})
        result["circuits"]=len({cases[i]["instance"] for i in ids})
        for i in ids:
            require(cases[i]["block"] in ("D","NEW"),"synthetic cohort mixed with benchmarks")
    return result


def expected_pairs(spec,cases,base,variant,times,matched):
    joined = unique(rows(G/"pairs.csv"))
    require(joined.keys()==cases.keys()==times.keys(),"condition coverage")
    raw_index = unique(rows(G/"runs.csv"),"run_id")
    original = {v["run_id"]:v for v in (*base.values(),*variant.values())}
    require(len(raw_index)==3041 and raw_index.keys()==original.keys(), "pilot or later-stage leakage")
    for rid, r in original.items():
        require(all(raw_index[rid][k]==r[k] for k in
                    ("raw_file","pair_id","raw_sha256","arm","event_id","makespan","status","stage")),
                "merged raw provenance")
    links = unique(rows(G/"G1/divergence.csv"))
    require(links.keys()==variant.keys(), "G1 divergence coverage")
    f2 = defaultdict(Counter)
    e3t = Counter()
    for i,c in cases.items():
        r = joined[i]
        a,b = times[i]
        require(all(str(c[k])==r[k] for k in ("block","family","supply","layout","instance","width"))
                and r["baseline_run_id"]==base[i]["run_id"] and int(r["T_A"])==a and
                int(r["exposed"])==int(b is not None), f"input timing {i}")
        if b is None:
            require(all(not r[k] for k in ("event_id","alternative_run_id","T_BC","Y","center_gap"))
                    and int(r["gain"])==0 and not spec["events"][i],f"no-target timing {i}")
            continue
        event = spec["events"][i][0]
        link = links[i]
        y = a-b
        require(r["event_id"]==event["event_id"]==link["event_id"]==variant[i]["event_id"] and
                int(r["center_gap"])==event["gap"] and
                r["alternative_run_id"]==variant[i]["run_id"]==link["alternative_run_id"] and
                link["baseline_run_id"]==r["baseline_run_id"] and int(link["T_A"])==a and
                int(link["T_BC"])==int(r["T_BC"])==b and int(r["Y"])==int(r["gain"])==int(link["Y"])==y,
                f"first intervention sign {i}")
        if c["supply"]=="F2":
            require(event["idx"]==0 and len(spec["events"][i])==1,"F2 target not first drop")
            f2[c["block"]][y]+=1
        if i in matched:
            mode,k = matched[i]
            expected = ((k,k+1) if mode=="parallel" else
                        {7:(12,11),9:(10,10),11:(11,12)}[k])
            require((a,b)==expected and event["step"]==0, "E3t archived outcome")
            e3t[mode,k]+=1
    require(f2=={"D":{1:2,0:1},"NEW":{-1:1},"E3":{1:124,0:145,-1:7}}, "F2 gains")
    require(e3t=={(m,k):5 for m in ("serial","parallel") for k in (7,9,11)},"E3t matched results")
    return dict(F2=dict(f2), E3t_matched=sum(e3t.values()))


def cohort_checks(cases,times):
    pools = defaultdict(list)
    for i,c in cases.items():
        pools[c["block"],c["supply"],"*"].append(i)
        if c["block"] in ("D","NEW"):
            pools[c["block"],c["supply"],c["family"]].append(i)
            pools["BENCH",c["supply"],"*"].append(i)
            pools["BENCH",c["supply"],c["family"]].append(i)
    results = {k:stats(cases,times,ids) for k,ids in pools.items()}
    verified = set()
    for row in rows(G/"summary.csv"):
        key = row["block"],row["supply"],row["family"]
        require(key in results and key not in verified,f"unknown or duplicate cohort {key}")
        verified.add(key)
        for fld in ("conditions","exposed","BC_wins","ties","A_wins","X","Z",
                    "mean_gain","mean_exposed","median_exposed","oracle_all","oracle_exposed"):
            compare_float(row[fld],results[key][fld],f"{key} {fld}")
        for fld, actual in (("min_Y","minimum"),("max_Y","maximum"),("sum_gain","total_gain"),
                            ("unexposed","no_target"),("circuits","circuits"),
                            ("exposed_circuits","exposed_circuits")):
            if actual in results[key]:
                compare_float(row[fld],results[key][actual],f"{key} {fld}")
    require(verified==pools.keys(), "G summary cohorts")
    by_family = rows(G/"oracle.csv")
    require(len(by_family)==len({(x["block"],x["supply"]) for x in by_family})==6,"oracle cohorts")
    for row in by_family:
        block,supply = row["block"], row["supply"]
        whole = results[block,supply,"*"]
        regret = sum(min(v["X"], v["Z"]) for v in (results[block,supply,f]
                     for f in ("qaoa","harvest_random")))
        small = regret / whole["conditions"]
        compare_float(row["global_fixed_oracle"], whole["oracle_all"], "pooled oracle")
        compare_float(row["family_fixed_oracle"], small, "family-conditioned oracle")
        compare_float(row["advantage_of_family_fixed"], whole["oracle_all"]-small,"family advantage")
    circuits=rows(G/"circuit_effects.csv")
    require(len(circuits)==len({(r["instance"],r["supply"]) for r in circuits})==320,"circuit panel")
    index = {(c["instance"],c["supply"],c["layout"]):i for i,c in cases.items()
             if c["block"] in ("D","NEW")}
    for r in circuits:
        val=[]
        for layout in ("compact","spaced"):
            a,b = times[index[r["instance"],r["supply"],layout]]
            v = 0 if b is None else a-b
            require(int(r[layout])==v and int(r[layout+"_exposed"])==int(b is not None),
                    "paired circuit effect")
            val.append(v)
        compare_float(r["mean_gain"], sum(val)/2, "two-layout mean")
        require((r["signs"]=="opposite")== (val[0]*val[1]<0), "layout reversal")
    ids = pools["D","F1","*"]+pools["NEW","F1","*"]
    complete = stats(cases,times,ids)
    require(complete["conditions"]==320 and complete["circuits"]==160 and complete["exposed"]==240,
            "F1 benchmark totals")
    family, cells = {}, defaultdict(lambda:defaultdict(dict))
    for i in ids:
        c = cases[i]
        a,b = times[i]
        cells[c["block"],c["family"],c["width"]][c["instance"]][c["layout"]] = 0 if b is None else a-b
    require(len(cells)==8 and all(len(rows_)==20 for rows_ in cells.values()), "balanced strata")
    stratum_means = []
    for members in cells.values():
        require(all(set(r)=={"compact","spaced"} for r in members.values()), "paired layouts")
        stratum_means.append(sum((r["compact"]+r["spaced"])/2 for r in members.values())/20)
    compare_float(sum(stratum_means)/8,complete["mean_gain"],"paired balanced mean")
    for f in ("qaoa","harvest_random"):
        family[f] = stats(cases,times,[i for i in ids if cases[i]["family"]==f])
    family_cost = sum(min(x["X"],x["Z"]) for x in family.values())
    require(family_cost<=min(complete["X"],complete["Z"]), "family conditional oracle ordering")
    return dict(groups={"|".join(k):v for k,v in results.items()}, benchmark_F1=complete,
                benchmark_F1_by_family=family, family_oracle_all=family_cost/320,
                family_oracle_exposed=family_cost/240)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers",type=int,default=3)
    args=parser.parse_args()
    observer()
    spec,cases,src,alt=source_grid()
    events=spec["events"]
    pids,pevents,matched=pilots(cases,events)
    base,variant,control,stages=stage_indexes(spec,cases,src,pids,pevents)
    tasks = [(c,src[i],base[i],variant.get(i),events[i],control.get(i,[]),
              alt[i] if i in matched or (c["supply"]=="F2" and i in variant) else None)
             for i,c in cases.items()]
    times={}
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for n,(i,a,b) in enumerate(pool.map(audit_one,tasks,chunksize=3),1):
            times[i]=(a,b)
            if not n%400:
                print(f"G raw checks {n}/{len(cases)}",flush=True)
    controls=expected_pairs(spec,cases,base,variant,times,matched)
    summary=cohort_checks(cases,times)
    files=[PLAN,G/"pairs.csv",G/"runs.csv",G/"summary.csv",G/"grid.json",G/"reference_links.csv",
           G/"oracle.csv",G/"circuit_effects.csv",G/"primary.json",
           G/"source_events.csv",F/"manifest.json",F/"audit.json",MATCH,*CODE.glob("*.py"),
           *(G/s/f for s in SIZES for f in ("manifest.json","runs.csv","validation.json"))]
    report=dict(passed=True, plan_sha256=PLAN_HASH, stages=stages,
                conditions=len(cases),first_targets=len(variant),no_target=len(cases)-len(variant),
                target_events=sum(map(len,events.values())), verified_main_runs=len(base)+len(variant),
                pilot_runs=28,pilot_overlap_A=14,pilot_overlap_BC=13,pilot_only_later_BC=1,
                verified_F_source_raw=len(src),verified_F_CKL_controls=310,
                controls=controls, **summary,
                sources={str(p):sha(p) for p in sorted(files)})
    tmp=G/"audit.json.tmp"
    tmp.write_text(json.dumps(report,indent=2,sort_keys=True,ensure_ascii=False,allow_nan=False)+"\n")
    tmp.replace(G/"audit.json")
    print("G0/G1 audit complete",report["conditions"],report["first_targets"],summary["benchmark_F1"])


if __name__=="__main__":
    main()
