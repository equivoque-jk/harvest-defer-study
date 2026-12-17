"""Independently reconcile the stored records, paired contrasts, step file, and protected trees."""
from collections import Counter,defaultdict
import gzip
import json
from pathlib import Path
from statistics import mean
from math import isclose
from experiment import file_sha, POLICIES
from batch import write_json
from verify_replay import read,check
from supply_batch import ROOT,A,PRIOR,ORDER,verify_snapshot,load_stage
from supply_analysis import lookup
from supply_tables import table


def audit():
    m,a,refs,units,jobs=lookup()
    pilot=load_stage("pilot")
    pilotproof=read(ROOT/"pilot/validation.json")
    check(pilotproof["manifest_id"]==pilot["manifest_id"] and pilotproof["passed"] and
          all(file_sha(Path(p))==v for p,v in pilotproof["source_sha256"].items()),"Pilot validation")
    saved=verify_snapshot()
    check(saved==m["protected"],"Snapshot drift")
    raw=table("runs.csv")
    runs={r["run_id"]:r for r in raw}
    pairs=table("summary.csv")
    check(len(raw)==len(runs)==5280 and len(pairs)==len({r["condition_id"] for r in pairs})==2640,"Unique records")
    check(len({p["pair_id"] for p in pairs})==2640 and all(p["valid"] for p in pairs),"Incomplete comparison")
    source=Counter(r["source"] for r in raw)
    check(source=={"B":3168,"A1":2112} and not table("failures.csv"),"Status")
    fresh={r["run_id"] for r in raw if r["source"]=="B"}
    check(fresh=={p.name for p in (ROOT/"runs").iterdir() if p.is_dir()} and
          not set(runs).intersection(p.name for p in (ROOT/"pilot/runs").iterdir()),"Batch isolation")
    trials=list((ROOT/"runs").glob("*/attempt-*/invocation.json"))
    for r in raw:
        c,s=jobs[r["pair_id"],r["policy"]]
        check(r["run_id"]==s["run_id"] and r["manifest_id"]==(PRIOR if r["source"]=="A1" else m["manifest_id"]),
              "Provenance")
        f=Path(r["raw_file"])
        data=read(f.parent/"record.json")
        check(r["raw_sha256"]==file_sha(f)==data["raw_sha256"] and r["manifest_id"]==data["manifest_id"] and
              data["status"]=="complete" and data["completed"] and r["makespan"]==data["makespan"] and
              r["committed_sum"]==c["identity"]["operations"]==data["num_nodes_completed"],"Raw integrity")
        if r["supply"]!="U":
            d=r["cooldown"]
            n=r["operations"]
            q,z=divmod(n-1,3)
            check(r["q"]==q and r["r"]==z and r["lower"]==1+d*q and r["upper"]==1+max(d,3)*q+z and
                  r["consumed"]==n and r["makespan"]-r["lower"]==r["slack"],"Supply identities")
            check(not r["bound_applicable"] or r["lower"]<=r["makespan"]<=r["upper"],"Bounds")
    grouped=defaultdict(list)
    outcomes=Counter()
    for p in pairs:
        u,v=[runs[p[pol+"_run_id"]] for pol in POLICIES]
        for pol,r in zip(POLICIES,(u,v)):
            check(p["condition_id"]==r["condition_id"] and r["policy"]==pol and r["makespan"]==p[pol+"_steps"]
                  and r["levels_sha256"]==p["levels_sha256"],"Matched condition")
        g=u["makespan"]-v["makespan"]
        win="improved" if g>0 else "worse" if g<0 else "equal"
        check(g==p["delta_steps"] and isclose(p["delta_pct"],100*g/u["makespan"]) and p["outcome"]==win,"Score")
        check(p["t_exec"] is not None or g==0,"Different lengths without execution split")
        grouped[p["instance"],p["layout"]].append(p)
        outcomes[p["supply"],win]+=1
    check(len(grouped)==528,"Incomplete grid")
    for key,seq in grouped.items():
        check(len(seq)==5 and {r["supply"] for r in seq}==set(ORDER) and
              all(len({r[k] for r in seq})==1 for k in ("dag_sha256","input_sha256","spatial_sha256","levels_sha256")),
              "Cross-cooldown identity")
    for r in table("by_supply.csv"):
        sub=[p for p in pairs if p["supply"]==r["supply"]]
        check(r["valid"]==len(sub)==528 and all(outcomes[r["supply"],k]==r[k] for k in ("improved","equal","worse")),
              "Outcome counts")
        cells=defaultdict(list)
        for p in sub:cells[p["family"],p["width"]].append(p["delta_pct"])
        check(len(cells)==36 and isclose(mean(mean(t) for t in cells.values()),r["balanced_delta_pct"],abs_tol=1.e-10),
              "Cell-weighted percentages")
    scores={(p["instance"],p["layout"],p["supply"]):p["delta_steps"] for p in pairs}
    contrasts=table("supply_contrasts.csv")+table("unlimited_vs_f1.csv")
    check(len(contrasts)==2640 and len(table("paired_grid.csv"))==528,"Contrasts")
    for r in contrasts:
        key=r["instance"],r["layout"]
        g,h=scores[(*key,r["supply"])],scores[(*key,"F1")]
        check(r["delta_vs_f1"]==g-h and r["abs_delta_vs_f1"]==abs(g)-abs(h) and r["reversal_vs_f1"]==(g*h<0),"Contrast")
    check(sum(r["pairs"] for r in table("unlimited_f1_transition.csv"))==528 and
          len(table("supply_slack.csv"))==4224 and len(table("f3_f5_alignment.csv"))==1056,"Diagnostics")
    fields=("ready_count","admitted_count","executed_count","drop_count","wait")
    totals=defaultdict(lambda:[0,0,0,0,0,0])
    path=ROOT/"step_metrics.jsonl.gz"
    with gzip.open(path,"rt") as f:
        for line in f:
            row=json.loads(line)
            rid=row["run_id"]
            v=totals[rid]
            check(v[0]==row["step"] and row["remaining"]==runs[rid]["operations"]-v[3] and
                  row["ready_count"]==len(row["ready"]) and row["admitted_count"]==len(row["admitted"])
                  and row["executed_count"]==len(row["executed"])==len(row["ports"]),"Step order or count")
            v[0]+=1
            for i,k in enumerate(fields,1):v[i]+=row[k] or 0
    check(len(totals)==5280,"Step coverage")
    for k,v in totals.items():
        x=runs[k]
        check(v==[x["makespan"],x["ready_sum"],x["admitted_sum"],x["operations"],x["defers"],x["wait_steps"] or 0],
              "Step reconciliation")
    sources=sorted(Path("study").glob("*supply*.py"))+[Path("plans/B_magic_supply_v2.md")]
    info={**saved,"passed":True,"a1_manifest_id":PRIOR,"b_manifest_id":m["manifest_id"],
          "new_runs":source["B"],"all_fresh_attempts":len(trials),"linked_runs":source["A1"],
          "pilot_runs_excluded":pilotproof["verified_new_runs"],"matched_units":len(grouped),"verified_pairs":len(pairs),
          "step_rows_reconciled":sum(r[0] for r in totals.values()),"raw_hashes_verified":len(runs),
          "progress_violations":sum(x["progress_violations"] or 0 for x in raw),
          "bound_applicable_runs":sum(x["bound_applicable"] is True for x in raw),
          "analysis_sources":{str(p):file_sha(p) for p in sources},
          "artifacts":{str(p.relative_to(ROOT)):file_sha(p) for p in sorted(ROOT.rglob("*"))
             if p.is_file() and "runs" not in p.relative_to(ROOT).parts and
                p.suffix in {".gz",".csv",".json",".png",".pdf"} and p.name!="preservation_check.json"}}
    write_json(ROOT/"preservation_check.json",info)
    print({k:v for k,v in info.items() if k not in ("analysis_sources","artifacts")})


if __name__=="__main__":
    audit()
