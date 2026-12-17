"""Read immutable A1 and independent B runs. Reconstruct supply, reporting one row per step."""
import argparse
import csv
import gzip
import json
import time
from collections import Counter,defaultdict
from pathlib import Path
from analyze import pair_rows, write_csv
from analyze_expanded import read_run
from batch import write_json
from experiment import POLICIES, digest, file_sha
from identity_analysis import splits, compact
from identity_check import indexed
from supply_batch import ROOT, A, ORDER, PRIOR, load_stage, inputs, validate_unit, spatial, condition_id
from supply_metrics import metrics
from verify_replay import read,check


def mode(c):
    return "F"+str(c["cooldown"]) if c["cooldown"] else "U"


def lookup():
    m=load_stage("main")
    a=inputs()
    refs={r["pair_id"]:r for r in m["reference_links"]}
    units=defaultdict(dict)
    for manifest in (m,a):
        for c in manifest["cases"]:
            name=c["instance"],c["layout"]
            check(mode(c) not in units[name],"Duplicate condition")
            units[name][mode(c)]=c
    check(len(units)==528 and len(refs)==1056,"Reference grid")
    for key,grid in units.items():
        validate_unit(list(grid.values()))
        for s in ("U","F5"):
            c=grid[s]
            r=refs[c["pair_id"]]
            check(r["source_manifest_id"]==PRIOR and r["spatial_sha256"]==spatial(c) and
                  r["condition_id"]==condition_id(c),"Wrong reference")
    jobs={**indexed(a),**indexed(m)}
    check(len(jobs)==5280 and len({v["run_id"] for _,v in jobs.values()})==5280,"Run uniqueness")
    return m,a,refs,units,jobs


def repeated(raw):
    counts=Counter(v["chosen"] for v in raw["decisions"])
    if not counts:
        return dict(max_defer_op=None,max_defer_count=0,max_defer_same_shadow=0,max_defer_equal_levels=0)
    op=min(counts,key=lambda i:(-counts[i],i))
    events=[v for v in raw["decisions"] if v["chosen"]==op]
    return dict(max_defer_op=op,max_defer_count=len(events),
                max_defer_same_shadow=sum(v["congestion"]==v["criticality"] for v in events),
                max_defer_equal_levels=sum(len({q["criticality"] for q in v["candidates"]})==1 for v in events))


def reduce_one(c,m,refs,jobs,emit,levels,a_summary):
    name=c["instance"]
    k=c["pair_id"]
    s=mode(c)
    ref=s in {"U","F5"}
    base=A if ref else ROOT
    mid=PRIOR if ref else m["manifest_id"]
    common=dict(pair_id=k,condition_id=condition_id(c),instance=name,family=c["family"],width=c["width"],
                seed=c["seed"],layout=c["layout"],supply=s,cooldown=c["cooldown"],
                source="A1" if ref else "B",manifest_id=mid,operations=c["identity"]["operations"],
                spatial_sha256=spatial(c),input_sha256=c["identity"]["input_sha256"],dag_sha256=c["identity"]["dag_sha256"],
                layout_sha256=c["identity"]["layout_sha256"])
    detailed=[]
    runs=[]
    for pol in POLICIES:
        rec,raw=read_run(base,*jobs[k,pol],mid)
        row={**common,**rec}
        if rec["status"]=="complete" and rec["makespan"]:
            if ref:
                check(all(rec[x]==v for x,v in refs[k]["runs"][pol].items()),"Reference change")
            check(digest([c["width"],raw["operations"]])==common["dag_sha256"],"Unexpected DAG")
            h=digest(raw["criticalities"])
            check(levels.setdefault(name,h)==h,"Bottom levels changed across conditions")
            row["levels_sha256"]=h
            row["raw_file"]=str(base/"runs"/rec["run_id"]/("attempt-%03d"%rec["attempt"])/"raw.json.gz")
            row.update(metrics(raw,lambda step:emit({"run_id":rec["run_id"],**step})))
            row.update(repeated(raw))
            detailed.append(compact(raw))
        else:
            check(not ref,"Missing reference result")
            detailed.append(raw)
        runs.append(row)
        del raw
    paired,evidence=pair_rows({"cases":[c]},detailed)
    pair={**paired[0],**common,"valid":k in evidence}
    for run in runs:
        p=run["policy"]+"_"
        for field in ("run_id","raw_sha256","wait_steps","admitted_steps","progress_violations","slack",
                      "ready_sum","admitted_sum","partial_admission_steps","repeat_defers",
                      "drop_step_pct","drop_admitted_pct","block_status"):
            pair[p+field]=run.get(field)
    if pair["valid"]:
        left,right,event=evidence[k]
        pair.update(splits(left,right,event))
        pair["resource_same_without_exec_difference"]=pair["t_exec"] is None and pair["t_resource_same"] is not None
        if pair["t_exec"] is None:pair["resource_same_before_exec"]=False
        pair["levels_sha256"]=levels[name]
        pair["dependency_depth"]=left["dependency_depth"]
        pair["opportunity"]="different_choice" if event else "same_choice" if left["defers"] else "no_drop"
        if event:
            peer=next(e for e in right["decisions"] if e["common_state_id"]==event["common_state_id"])
            check(event["candidates"]==peer["candidates"] and event["active_routes"]==peer["active_routes"],
                  "Different first state")
            first={v["operation"]:v for v in event["candidates"]}
            for pol in POLICIES:
                choice=first[event[pol]]
                pair[pol+"_first_defer"]=choice["operation"]
                pair[pol+"_first_port"]=choice["terminals"][0]
                pair[pol+"_first_level"]=choice["criticality"]
            pair["first_same_port"]=pair["congestion_first_port"]==pair["criticality_first_port"]
        if s!="U":
            a,b=runs
            pair.update(q=a["q"],r=a["r"],lower=a["lower"],upper=a["upper"],
                        bound_applicable=a["bound_applicable"] and b["bound_applicable"])
            if pair["bound_applicable"]:
                check(abs(pair["delta_steps"])<=a["upper"]-a["lower"],"Policy bound")
        if ref:
            for f in ("delta_steps","outcome","t_drop","t_exec","t_resource","t_resource_same"):
                v=pair.get(f)
                check(("" if v is None else str(v))==a_summary[k]["a1_"+f],"A1 disagreement "+k+" "+f)
    return pair,runs


def collect(follow):
    m,a,refs,units,jobs=lookup()
    def state():
        p=read(ROOT/"progress.json")
        check(p["manifest_id"]==m["manifest_id"],"Wrong batch")
        return p["state"]
    if state()=="running" and not follow:raise RuntimeError("Use --follow while batch is running")
    with (A/"summary.csv").open() as f:
        before={r["pair_id"]:r for r in csv.DictReader(f)}
    ordered=[grid[s] for grid in units.values() for s in ORDER]
    # Process each A1 reference once. Jobs not yet checkpointed are revisited later.
    pending={c["pair_id"]:c for c in (a["cases"]+m["cases"])}
    done,levels={},{}
    dest=ROOT/"step_metrics.jsonl.gz"
    tmp=dest.with_suffix(".gz.tmp")
    step_count=0
    def update(status):
        write_json(ROOT/"analysis_progress.json",dict(planned_pairs=2640,processed_pairs=len(done),
                   verified_steps=step_count,state=status,manifest_id=m["manifest_id"]))
    with tmp.open("wb") as file,gzip.GzipFile(filename="",fileobj=file,mode="wb",compresslevel=2,mtime=0) as out:
        def emit(step):
            nonlocal step_count
            out.write((json.dumps(step,separators=(",",":"),allow_nan=False)+"\n").encode())
            step_count+=1
        update("running")
        while pending:
            start=len(pending)
            running=state()=="running"
            for k in list(pending):
                if running and k not in refs and not all(any((ROOT/"runs"/jobs[k,pol][1]["run_id"]).glob("attempt-*/record.json"))
                                                          for pol in POLICIES):continue
                done[k]=reduce_one(pending.pop(k),m,refs,jobs,emit,levels,before)
                if len(done)%20==0:
                    update("running")
            if len(pending)==start:time.sleep(4)
    while state()=="running":time.sleep(1)
    rows=[];runs=[]
    for c in ordered:
        p,rr=done[c["pair_id"]]
        rows.append(p)
        runs.extend(rr)
    check(len(levels)==264 and len(rows)==2640 and len(runs)==5280 and
          sum(r["makespan"] or 0 for r in runs)==step_count,"Coverage mismatch")
    for r in runs:
        if r["source"]=="B":
            attempts=sorted((ROOT/"runs"/r["run_id"]).glob("attempt-*/record.json"))
            if attempts:check(read(attempts[-1]).get("attempt")==r.get("attempt"),"Retry during reduction")
    tmp.replace(dest)
    write_csv(ROOT/"runs.csv",runs)
    write_csv(ROOT/"summary.csv",rows)
    fields=["pair_id","run_id","policy","source","supply","status","error"]
    write_csv(ROOT/"failures.csv",[{k:r.get(k) for k in fields} for r in runs
                                  if r["status"]!="complete" or not r["makespan"]],fields)
    selectors=["pair_id","run_id","instance","layout","supply","policy","source","status","operations","makespan",
               "q","r","lower","upper","slack","consumed","wait_steps","progress_violations","first_progress_violation",
               "bound_applicable","first_block","first_block_step","remaining_after_block","later_full_blocks",
               "matching_later_blocks","pattern_persists","drops_after_block","block_status"]
    write_csv(ROOT/"supply_slack.csv",[{k:r.get(k) for k in selectors} for r in runs if r["supply"]!="U"],selectors)
    update("reduced")
    print(len(rows),"pairs",sum(r["valid"] for r in rows),"valid",step_count,"step records",file_sha(dest))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--follow",action="store_true")
    collect(p.parse_args().follow)
