"""Validate the lineage and tabulate stages for the final semester-project report."""
from pathlib import Path
import csv
from collections import Counter
from statistics import mean,median
from analyze import write_csv
from batch import jobs,write_json
from experiment import file_sha,POLICIES
from orientation_batch import ROOT,A,B,BASE,ORDER
from orientation_tables import rows
from verify_replay import check,read

def csvrows(p):
    with p.open(newline="") as f:return list(csv.DictReader(f))

def reduce(name,data,c,d,source,inputs):
    ds=[int(x[c])-int(x[d]) for x in data]
    ratios=[100*v/int(x[c]) for x,v in zip(data,ds)]
    return dict(scope=name,input_count=inputs,pairs=len(ds),criticality_wins=sum(x>0 for x in ds),
                ties=sum(x==0 for x in ds),congestion_wins=sum(x<0 for x in ds),
                mean_steps=mean(ds),median_steps=median(ds),mean_pct=mean(ratios),median_pct=median(ratios),source=str(source))

def build():
    small=Path("results/main"); ss=csvrows(small/"summary.csv");e=csvrows(BASE/"summary.csv")
    ap=csvrows(A/"summary.csv");bp=csvrows(B/"summary.csv");cp=rows("summary.csv")
    sets={}
    def add(label,ids):
        unique=set(ids)
        check(not any(unique&x for x in sets.values()),"Duplicate fresh diagnostic run")
        sets[label]=unique
    add("initial_16",[s["run_id"] for c,s in jobs(read(small/"manifest.json")) if s["instrumentation"]=="diagnostic"])
    add("A0",[r["run_id"] for r in csvrows(BASE/"runs.csv")])
    add("A1",[r["run_id"] for r in csvrows(A/"runs.csv")])
    b=csvrows(B/"runs.csv")
    add("B_new",[r["run_id"] for r in b if r["source"]=="B"])
    check({r["run_id"] for r in b if r["source"]=="A1"}==sets["A1"],"A1 to B")
    cr=rows("runs.csv")
    add("C_new",[r["run_id"] for r in cr if r["source"]=="C"])
    for source,label in (("A1","A1"),("B","B_new")):
        check({r["run_id"] for r in cr if r["source"]==source}<=sets[label],"Mismatched C reference")
    check([len(v) for v in sets.values()]==[32,2112,2112,3168,1260],"Fresh coverage")
    smalln=len({c["identity"]["input_sha256"] for c in read(small/"manifest.json")["cases"]})
    out=[reduce("initial_16",ss,"congestion_steps","criticality_steps",small/"summary.csv",smalln),
         reduce("A0",e,"congestion_steps","criticality_steps",BASE/"summary.csv",264),
         reduce("A1",ap,"a1_congestion_steps","a1_criticality_steps",A/"summary.csv",264)]
    for mode in ("F1","F2","F3","F5","U"):
        items=[x for x in bp if x['supply']==mode]
        out.append(reduce("B_"+mode,items,"congestion_steps","criticality_steps",B/"summary.csv",264))
    for mode in ORDER:
        for ori in ("O","T"):
            items=[r for r in cp if r["supply"]==mode and r["orientation"]==ori]
            out.append(reduce("C_"+mode+"_"+ori,items,"congestion_steps","criticality_steps",ROOT/"summary.csv",105))
    write_csv(ROOT/"integrated_stage_results.csv",out)
    paths=[small/"summary.csv",BASE/"summary.csv",A/"summary.csv",B/"summary.csv",ROOT/"summary.csv",ROOT/"orientation_pairs.csv"]
    write_json(ROOT/"integrated_evidence.json",dict(fresh_diagnostic_runs={k:len(v) for k,v in sets.items()},
        total_unique_diagnostic_runs=sum(len(v) for v in sets.values()),
        followup_fresh_runs=sum(len(sets[k]) for k in ("A1","B_new","C_new")),
        initial_and_expanded_fresh_runs=len(sets["A0"])+len(sets["initial_16"]),
        note="Reused A1 and B observations, square controls, pilots, timing repeats are excluded from fresh counts.",
        summary_sha256={str(p):file_sha(p) for p in paths},statistics_file=str(ROOT/"integrated_stage_results.csv")))
    print([(k,len(v)) for k,v in sets.items()])
if __name__=="__main__":
    build()
