"""Verify every A0/A1 run, and compute pre/post policy contrasts and actual schedule splits."""
import argparse
import csv
import json
import time
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean, median

from analyze import first_case_evidence, pair_rows, write_csv
from analyze_expanded import read_run, equal_cell_weights, OUTCOMES
from batch import write_json
from experiment import POLICIES, file_sha, digest
from identity_batch import BASE, ROOT
from identity_check import indexed, manifests, verify_pair_of_runs
from verify_replay import read, check

EXAMPLES = {"vqe_su2-12-compact-unlimited","qnn-12-compact-unlimited"}
STAGES = ("a0","a1")


def resource_key(row):
    def item(x):
        return tuple(x) if isinstance(x,list) else x
    return (row["terminals"][0], frozenset(row["terminals"]),
            frozenset(map(item,row["nodes"])),
            frozenset(frozenset(map(item,e)) for e in row["edges"]))


def splits(left,right,first):
    tables = []
    for rec in (left,right):
        tab = defaultdict(dict)
        for x in rec["schedule"]:
            check(x["operation"] not in tab[x["step"]], "Duplicate commit")
            tab[x["step"]][x["operation"]] = resource_key(x)
        tables.append(tab)
    a,b = tables
    steps = sorted(set(a)|set(b))
    ex = next((t for t in steps if a[t].keys() != b[t].keys()), None)
    res = next((t for t in steps if a[t] != b[t]),None)
    same = [t for t in steps if a[t].keys()==b[t].keys() and a[t]!=b[t]]
    d = first["step"] if first else None
    check(res is None or (d is not None and res>=d), "Execution changed before policy choice")
    check(ex is None or res is not None and res<=ex, "Resource comparison")
    if d is None:
        category = "no_choice_difference"
    elif ex is None:
        category = "same_execution"
    else:
        category = "immediate" if ex==d else "delayed"
    drops = [[v["chosen"] for v in r["decisions"] if v["step"]==d] for r in (left,right)] if first else [[],[]]
    order_only = bool(first and drops[0]!=drops[1] and set(drops[0])==set(drops[1])
                      and a[d].keys()==b[d].keys())
    return dict(t_drop=d,drop_index=first["drop_index"] if first else None,
                first_state_id=first["common_state_id"] if first else None,
                t_exec=ex,t_resource=res,t_resource_same=same[0] if same else None,
                resource_same_before_exec=any(ex is None or t<ex for t in same),
                resource_same_after_exec=any(ex is not None and t>ex for t in same),
                split_type=category,only_drop_order_at_split=order_only,
                exec_lag=(ex-d if ex is not None else None))


def compact(raw):
    # Up to and including the first common-state disagreement, retain all decisions.
    # Discard later route trees as soon as each policy has been checked.
    end = next((v["step"] for v in raw["decisions"] if v["congestion"] != v["criticality"]),None)
    small = {k:v for k,v in raw.items() if k not in ("packing","decisions")}
    small["decisions"] = [v for v in raw["decisions"] if end is None or v["step"]<=end]
    return small


def supply_audit(raw):
    if not raw["factory"]:
        return {}
    available = {p:0 for p in raw["identity"]["layout_details"]["magic_terminals"]}
    S = defaultdict(list)
    for row in raw["schedule"]:
        S[row["step"]].append(row["terminals"][0])
    N,L = len(raw["operations"]),raw["makespan"]
    check(len(available)==3 and raw["factory"]["preparation_cycles"]==5 and
          all(o["needs_magic"] for o in raw["operations"]) and
          raw["factory"]["total_consumed"]==len(raw["schedule"])==N, "F5 consumption")
    q,r = divmod(N-1,3)
    slack = L-1-5*q
    check(0<=slack<=r and len(raw["admission"])==L,"F5 model bound")
    idle = 0
    for t,adm in enumerate(raw["admission"]):
        ready = {p for p,when in available.items() if when<=t}
        used = S[t]
        check(adm["step"]==t and set(adm["ready_terminals"])==ready and adm["ready"]
              and adm["admitted"]==adm["ready"][:len(ready)], "F5 ready")
        check(bool(ready)==bool(used) and len(set(used))==len(used) and set(used)<=ready, "F5 progress")
        idle += not used
        for p in used:
            available[p]=t+5
    check(idle == raw["factory"]["total_wait_cycles"] == raw["scheduler_idle_admissions"],"F5 idle count")
    return dict(f5_remainder=r,f5_slack=slack,verified_supply_wait=idle)


def case_files(key, records, mapping):
    folder = ROOT/"cases"/key
    folder.mkdir(parents=True,exist_ok=True)
    timeline, traces, occurrence_rows = [],{},[]
    inverse = [i for i,x in enumerate(mapping) if x is not None]
    for stage in STAGES:
        con,crit = records[stage]
        _,ev = pair_rows({"cases":[{"pair_id":key,"size":12,"layout":"compact","cooldown":None,
                                     "family":key.split("-")[0]}]},[con,crit])
        first = ev[key][2]
        traces[stage] = {"splits":splits(con,crit,first),"first":first_case_evidence(con,crit,first)}
        for raw in (con,crit):
            src = inverse if stage=="a1" else list(range(len(mapping)))
            for x in raw["schedule"]:
                j=x["operation"]
                source=src[j]
                timeline.append(dict(stage=stage,policy=raw["policy"],step=x["step"],op_id=j,
                                     source_op_id=source,a1_op_id=mapping[source],removed=mapping[source] is None,
                                     port=x["terminals"][0],route_cells=sum(isinstance(n,list) for n in x["nodes"]),
                                     level=raw["criticalities"][str(j)],run_id=raw["run_id"]))
    for i,j in enumerate(mapping):
        out = dict(source_op_id=i,a1_op_id=j,removed=j is None)
        for row in timeline:
            if row["source_op_id"]==i:
                k=row["stage"]+"_"+row["policy"]
                out[k+"_step"]=row["step"]
                out[k+"_port"]=row["port"]
                out[row["stage"]+"_level"]=row["level"]
        occurrence_rows.append(out)
    write_csv(folder/"timeline.csv",timeline)
    write_csv(folder/"occurrences.csv",occurrence_rows)
    write_json(folder/"first_split.json",traces)


def process(c, jobs, manifests_by_stage, mapping, prior):
    key = c["pair_id"]
    recs = {s:[] for s in STAGES}
    runs = []
    out = {k:c[k] for k in ("pair_id","instance","family","width","seed","layout","removed")}
    out.update(supply="F5" if c["cooldown"] else "U",changed=bool(c["removed"]),
               a0_operations=len(mapping),a1_operations=c["identity"]["operations"],
               a0_dag_sha256=c["a0_dag_sha256"],a1_dag_sha256=c["identity"]["dag_sha256"])
    for pol in POLICIES:
        i=key,pol
        s0,x=read_run(BASE,*jobs["a0"][i],manifests_by_stage["a0"]["manifest_id"])
        s1,y=read_run(ROOT,*jobs["a1"][i],manifests_by_stage["a1"]["manifest_id"])
        check(x["status"]=="complete", "A0 must remain complete")
        run={**s1,**{k:out[k] for k in ("instance","family","width","seed","layout","supply","changed","removed")},
             "input_sha256":c["identity"]["input_sha256"], "dag_sha256":out["a1_dag_sha256"],
             "layout_sha256":c["identity"]["layout_sha256"],
             "a0_run_id":s0["run_id"],"a0_raw_sha256":s0["raw_sha256"],"a0_makespan":s0["makespan"]}
        valid = s1["status"]=="complete" and bool(s1["makespan"])
        if valid:
            verify_pair_of_runs(x,y,c,mapping)
            run["full_control_match"] = True if not c["removed"] else None
            run["steps_saved"] = x["makespan"]-y["makespan"]
        for label,raw in (("a0",x),("a1",y)):
            out[label+"_"+pol+"_run_id"]=raw["run_id"]
            if label=="a0" or valid:
                run.update({label+"_"+k:v for k,v in supply_audit(raw).items()})
                recs[label].append(compact(raw))
            else:
                recs[label].append(raw)
        runs.append(run)
        del x,y,raw
    for stage in STAGES:
        pair,ev = pair_rows({"cases":[c]},recs[stage])
        p = pair[0]
        if key in ev:
            con,crit,first=ev[key]
            check(con["criticalities"]==crit["criticalities"], "Unequal levels")
            if first:
                peer=next(e for e in crit["decisions"] if e["common_state_id"]==first["common_state_id"])
                check(first["candidates"]==peer["candidates"], "Unequal candidates at first split")
            p.update(splits(con,crit,first))
            p.update(depth=con["dependency_depth"],opportunity="different_choice" if first else
                     "same_choice" if con["defers"] else "no_drop")
        for k,v in p.items():
            if k not in ("pair_id","size","family","layout","supply","first_divergence_step"):
                out[stage+"_"+k]=v
    for f in ("congestion_steps","criticality_steps","outcome","delta_steps","decision_changed"):
        check(str(out["a0_"+f])==prior[f], "A0 comparison mismatch "+key+" "+f)
    out["valid"] = "a1_outcome" in out
    if out["valid"]:
        for pol in POLICIES:
            out[pol+"_saving"] = out["a0_"+pol+"_steps"]-out["a1_"+pol+"_steps"]
        out["gap_change"]=out["a1_delta_steps"]-out["a0_delta_steps"]
        out["rate_change_pp"]=out["a1_delta_pct"]-out["a0_delta_pct"]
        out["outcome_change"]=out["a0_outcome"]!=out["a1_outcome"]
        out["reversal"]=out["a0_delta_steps"]*out["a1_delta_steps"]<0
        check(out["gap_change"]==out["criticality_saving"]-out["congestion_saving"],"Gap change")
        if key in EXAMPLES:
            case_files(key,recs,mapping)
    return out,runs


def collect(follow):
    old,new = manifests("main")
    stages={"a0":old,"a1":new}
    jobs={s:indexed(m) for s,m in stages.items()}
    mapping={j["instance"]:j["source_op_id_to_a1_op_id"] for j in
             map(json.loads,(ROOT/"operation_map.jsonl").read_text().splitlines())}
    with (BASE/"summary.csv").open() as f:
        previous={r["pair_id"]:r for r in csv.DictReader(f)}
    pending={c["pair_id"]:c for c in new["cases"]}
    gathered={}
    def progress():
        return read(ROOT/"progress.json")
    while pending:
        before=len(pending)
        p=progress()
        check(p["manifest_id"]==new["manifest_id"],"Progress mismatch")
        if p["state"]=="running" and not follow:
            raise RuntimeError("Wait for main or request --follow")
        for k in list(pending):
            if p["state"]=="running" and not all(any((ROOT/"runs"/jobs["a1"][k,pol][1]["run_id"]).glob("attempt-*/record.json"))
                                              for pol in POLICIES):
                continue
            c=pending.pop(k)
            gathered[k]=process(c,jobs,stages,mapping[c["instance"]],previous[k])
            if len(gathered)%24==0:
                write_json(ROOT/"analysis_progress.json",dict(pairs=len(gathered),planned=1056,manifest_id=new["manifest_id"]))
        if len(pending)==before:
            time.sleep(5)
    while progress()["state"]=="running":
        time.sleep(2)
    rows,runs=[],[]
    for c in new["cases"]:
        r,rs=gathered[c["pair_id"]]
        rows.append(r)
        runs.extend(rs)
    check(len(rows)==1056 and len({r["run_id"] for r in runs})==2112,"Coverage")
    for run in runs:
        latest=sorted((ROOT/"runs"/run["run_id"]).glob("attempt-*/record.json"))
        if latest:
            check(read(latest[-1]).get("attempt")==run.get("attempt"),"Attempt changed during analysis")
    write_csv(ROOT/"runs.csv",runs)
    write_csv(ROOT/"summary.csv",rows)
    write_csv(ROOT/"failures.csv",[{k:r.get(k) for k in ("pair_id","run_id","policy","status","error")}
              for r in runs if r.get("status")!="complete" or not r.get("makespan")],
              ["pair_id","run_id","policy","status","error"])
    write_json(ROOT/"analysis_progress.json",dict(pairs=len(rows),planned=1056,
        manifest_id=new["manifest_id"],valid=sum(x["valid"] for x in rows),state="reduced"))
    print("Pairs",len(rows),"valid",sum(x["valid"] for x in rows),"control matches",sum(bool(x.get("full_control_match")) for x in runs))
    return rows


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--follow",action="store_true")
    collect(parser.parse_args().follow)
