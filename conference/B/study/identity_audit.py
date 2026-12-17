"""Independent end-of-batch checks against the original manifest, run records and protected files."""
import csv
from collections import Counter
from pathlib import Path
import math
import json
import re
from batch import write_json
from experiment import file_sha
from identity_batch import BASE, ROOT, verify_preservation
from identity_check import manifests, indexed
from verify_replay import read, check


def records(path):
    with path.open(newline="") as f:
        return list(csv.DictReader(f))


def audit():
    old,new=manifests("main")
    count=verify_preservation()
    snapshot=read(ROOT/"preserved_sha256.json")
    old_files={str(f) for f in BASE.rglob("*") if f.is_file() and not f.name.startswith(".")}
    check(old_files=={f for f in snapshot if f.startswith(str(BASE)+"/")},"A0 file set changed")
    progress=read(ROOT/"progress.json")
    check(progress["state"]=="finished" and progress["manifest_id"]==new["manifest_id"]
          and progress["recorded"]==progress["planned"]==2112,"Batch unfinished")
    check(progress["statuses"]=={"complete":2112}, "Some runs need separate handling")
    report=read(ROOT/"summary.json")
    check(report["manifest_id"]==new["manifest_id"] and report["valid_pairs"]==1056
          and report["exact_control_runs"]==2016 and not records(ROOT/"failures.csv"), "Unverified pairs")
    before={r["pair_id"]:r for r in records(BASE/"summary.csv")}
    pairs={r["pair_id"]:r for r in records(ROOT/"summary.csv")}
    runs={(r["pair_id"],r["policy"]):r for r in records(ROOT/"runs.csv")}
    truth=indexed(new)
    source=indexed(old)
    pilot={s["run_id"] for c,s in indexed(read(ROOT/"pilot/manifest.json")).values()}
    check(len(pairs)==1056 and before.keys()==pairs.keys() and len(runs)==2112
          and runs.keys()==truth.keys()==source.keys(),"Pair and run coverage")
    check({r["run_id"] for r in runs.values()}=={p.name for p in (ROOT/"runs").iterdir() if p.is_dir()}
          and pilot.isdisjoint(r["run_id"] for r in runs.values()),"Independent runs")
    totals=Counter()
    for key,(c,s) in truth.items():
        r=runs[key]
        k,policy=key
        check(r["run_id"]==s["run_id"]!=r["a0_run_id"]==source[key][1]["run_id"],"Run link")
        folder=ROOT/"runs"/r["run_id"]/("attempt-%03d"%int(r["attempt"]))
        rec=read(folder/"record.json")
        check(rec["status"]=="complete" and rec["completed"] and rec["manifest_id"]==new["manifest_id"]
              and rec["raw_sha256"]==r["raw_sha256"]==file_sha(folder/"raw.json.gz"),"Raw data")
        check(rec["makespan"]==int(r["makespan"])==int(pairs[k]["a1_"+policy+"_steps"])
              and rec["num_nodes_completed"]==rec["num_nodes_total"]==c["identity"]["operations"],"Schedule")
        check(int(pairs[k]["a0_"+policy+"_steps"])==int(before[k][policy+"_steps"])==int(r["a0_makespan"]),"A0 steps")
        check(r["full_control_match"]==("True" if not c["removed"] else ""),"Control")
        check(int(r["steps_saved"])==int(r["a0_makespan"])-int(r["makespan"])==int(pairs[k][policy+"_saving"]),"Saving")
        totals["completed_operations"]+=rec["num_nodes_completed"]
        totals["drop_events"]+=rec["defers"]
        totals["f5_steps" if c["cooldown"] else "u_steps"]+=rec["makespan"]
        totals["f5_wait_steps"]+=int(r["a1_verified_supply_wait"] or 0)
    check(len({p["instance"] for p in pairs.values()})==264 and
          all(x==4 for x in Counter(p["instance"] for p in pairs.values()).values()),"Four conditions")
    flags=Counter()
    for k,p in pairs.items():
        check(p["valid"]=="True" and p["a0_outcome"]==before[k]["outcome"],"A0 outcome")
        for s in ("a0","a1"):
            con=int(p[s+"_congestion_steps"])
            gap=con-int(p[s+"_criticality_steps"])
            outcome="improved" if gap>0 else "worse" if gap<0 else "equal"
            check(int(p[s+"_delta_steps"])==gap and p[s+"_outcome"]==outcome and
                  math.isclose(float(p[s+"_delta_pct"]),100*gap/con),"Gap")
        check(int(p["gap_change"])==int(p["a1_delta_steps"])-int(p["a0_delta_steps"])==
              int(p["criticality_saving"])-int(p["congestion_saving"]),"Gap identity")
        for section in ("all","changed" if int(p["removed"]) else "unchanged"):
            flags[section,p["a0_outcome"],p["a1_outcome"]]+=1
    table=records(ROOT/"transition.csv")
    cells={(r["subset"],r["a0"],r["a1"]) for r in table}
    names=("improved","equal","worse")
    sizes={"all":1056,"changed":48,"unchanged":1008}
    check(len(table)==27 and cells=={(group,u,v) for group in sizes for u in names for v in names}
          and all(sum(int(r["count"]) for r in table if r["subset"]==k)==n for k,n in sizes.items())
          and all(flags[r["subset"],r["a0"],r["a1"]]==int(r["count"]) for r in table),"Transition")
    check(len(records(ROOT/"changed_pairs.csv"))==48 and len(records(ROOT/"changed_trace.csv"))==96
          and len(records(ROOT/"by_instance.csv"))==264,"Detail coverage")
    inv=read(ROOT/"inventory_checks.json")
    check(inv["passed"] and inv["a1_manifest_id"]==new["manifest_id"] and all(
          file_sha(ROOT/f)==value for f,value in inv["output_sha256"].items()),"Inventory")
    check(totals["completed_operations"]==inv["totals"]["a1_operations"]*8,"Operation coverage")
    plans=sorted(Path("plans").glob("*_v2.md"))
    check(len(plans)==3,"Plan files")
    for plan in plans:
        for link in re.findall(r"\]\(([^)]+)\)",plan.read_text()):
            if "://" not in link:
                check((plan.parent/link.split("#")[0]).exists(),"Broken plan link "+link)
    sources=[*sorted(Path("study").glob("*identity*.py")),*plans]
    checked={"passed":True,"a0_manifest_id":old["manifest_id"],"a1_manifest_id":new["manifest_id"],
             "a0_file_set_unchanged":len(old_files),"protected_sha256_verified":count,
             "a0_manifest_sha256":file_sha(BASE/"manifest.json"),"a0_summary_sha256":file_sha(BASE/"summary.csv"),
             "a1_raw_sha256_verified":len(runs),"a1_valid_pairs":len(pairs),
             "unchanged_diagnostic_matches":report["exact_control_runs"],"pilot_excluded":len(pilot),
             "sign_transition_cells_verified":len(table),"totals":dict(totals),
             "analysis_sources_and_revised_plans":{str(p):file_sha(p) for p in sources},
             "derived_sha256":{str(p.relative_to(ROOT)):file_sha(p) for p in sorted(ROOT.rglob("*"))
                 if p.is_file() and "runs" not in p.relative_to(ROOT).parts and
                 p.suffix in {".json",".csv",".gz",".png",".pdf",".jsonl"} and p.name!="preservation_check.json"}}
    write_json(ROOT/"preservation_check.json",checked)
    print({k:v for k,v in checked.items() if k not in {"analysis_sources_and_revised_plans","derived_sha256"}})


if __name__=="__main__":
    audit()
