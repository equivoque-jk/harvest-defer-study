"""Validate 100 fresh runs, including 40 direct A1 controls."""
from pathlib import Path
from collections import Counter
from analyze import pair_rows,write_csv
from analyze_expanded import read_run
from batch import write_json
from experiment import digest,file_sha,POLICIES
from identity_analysis import splits
from identity_check import indexed
from supply_batch import ROOT,A,PRIOR,inputs,load_stage,spatial
from supply_metrics import metrics
from verify_replay import compare_records,check,read


def validate():
    root=ROOT/"pilot"
    m=load_stage("pilot")
    a=inputs()
    p=read(root/"progress.json")
    check(p["state"]=="finished" and p["statuses"]=={"complete":100} and p["manifest_id"]==m["manifest_id"],"Pilot not complete")
    ref,new=indexed(a),indexed(m)
    rows=[]
    runs=[]
    controls=0
    check(set(ref)&set(new)=={(r["pair_id"],p) for r in m["reference_links"] for p in POLICIES},"Wrong pilot controls")
    structure={}
    for c in m["cases"]:
        k=c["pair_id"]
        records=[]
        d=c["cooldown"]
        for pol in POLICIES:
            job=(k,pol)
            rec,raw=read_run(root,*new[job],m["manifest_id"])
            check(raw["status"]=="complete" and raw["completed"],k)
            check(digest([c["width"],raw["operations"]])==c["identity"]["dag_sha256"],"DAG")
            unit=(c["instance"],c["layout"])
            proof=(spatial(c),c["identity"]["dag_sha256"],digest(raw["criticalities"]))
            check(structure.setdefault(unit,proof)==proof,"Spatial graph or bottom-level changed")
            checkrec=metrics(raw)
            check(not checkrec["progress_violations"] and (d!=1 or not checkrec["wait_steps"]),"Factory progress")
            if job in ref:
                _,control=read_run(A,*ref[job],PRIOR)
                check(control["run_id"]!=raw["run_id"],"Control was not rerun")
                compare_records({k:v for k,v in control.items() if k!="run_id"},
                                {k:v for k,v in raw.items() if k!="run_id"},k)
                controls+=1
            runs.append({**rec,**checkrec})
            records.append(raw)
        pairs,events=pair_rows({"cases":[c]},records)
        item=pairs[0]
        item.update(instance=c["instance"],width=c["width"],supply="F"+str(d) if d else "U",
                    linked_control=d in (None,5),**splits(*events[k]))
        rows.append(item)
    check(len(structure)==10 and len(rows)==50 and len(runs)==100 and controls==40,"Coverage")
    write_csv(root/"summary.csv",rows)
    write_csv(root/"runs.csv",runs)
    qft={x["supply"]:[x["congestion_steps"],x["criticality_steps"]] for x in rows
         if x["instance"]=="qft-16" and x["layout"]=="compact"}
    out=dict(passed=True,manifest_id=m["manifest_id"],verified_new_runs=len(runs),valid_pairs=len(rows),
             exact_reference_matches=controls,verified_units=len(structure),
             max_worker_seconds=max(r["worker_seconds"] for r in runs),
             max_rss_bytes=max(r["peak_rss_bytes"] for r in runs),budget_seconds_used=p["budget_seconds_used"],
             qft16_compact=qft, exploratory_values_reproduced=qft["U"]==[262,250] and qft["F1"]==[155,163],
             source_sha256={str(f):file_sha(f) for f in (Path("study/supply_pilot.py"),Path("study/supply_metrics.py"),
             root/"summary.csv",root/"runs.csv")})
    dest=root/"validation.json"
    if dest.exists(): check(out==read(dest),"Saved pilot validation differs")
    else: write_json(dest,out)
    print({k:v for k,v in out.items() if k!="source_sha256"})


if __name__=="__main__":
    validate()
