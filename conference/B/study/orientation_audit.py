"""Verify archived raw identities, classification denominators, pilot repeats and resource rows."""
from collections import Counter,defaultdict
from math import isclose
from pathlib import Path
import gzip,json
from experiment import POLICIES,digest,file_sha
from batch import write_json
from identity_check import indexed
from analyze_expanded import read_run
from orientation_batch import ROOT,BASE,A,B,ORDER,folder,load,load_master,preservation
from orientation_analysis import classify
from orientation_tables import rows
from verify_replay import check,compare_records,read

def audit():
    master=load_master()
    protection=preservation()
    pairs=rows("orientation_pairs.csv");summaries={r["pair_id"]:r for r in rows("summary.csv")}
    runs=rows("runs.csv")
    check(len(runs)==len({r["run_id"] for r in runs})==2520 and len(pairs)==630 and len(summaries)==1260,"Coverage")
    check(all(r["valid"] for r in pairs) and not rows("failures.csv"),"Missing results must be reported separately")
    byrun={r["run_id"]:r for r in runs};lk={(r["pair_id"],r["policy"]):r for r in runs}
    modes={s:load(s) for s in ORDER}
    exclusions=set()
    for stage,n in (("square",24),("pilot",96)):
        m=load(stage);v=read(folder(stage)/"validation.json")
        check(v["passed"] and v["manifest_id"]==m["manifest_id"] and v["runs"]==n and v["checker_hash"]==
              file_sha(Path("study/orientation_pilot.py")) and v["comparison_sha256"]==file_sha(folder(stage)/"comparison.csv"),
              "Validation stage")
        exclusions.update(s["run_id"] for _,s in indexed(m).values())
    check(len(exclusions)==120 and not exclusions.intersection(byrun),"Reused control as observation")
    source_counts=Counter();trial_counts={};elapsed={};window={}
    for s,m in modes.items():
        path=folder(s);progress=read(path/"progress.json")
        check(progress["state"]=="finished" and progress["statuses"]=={"complete":420}
              and progress["manifest_id"]==m["manifest_id"],"Phase incomplete")
        fresh=indexed(m);base=m["reference_links"]
        check({j["run_id"] for _,j in fresh.values()}=={p.name for p in (path/"runs").iterdir() if p.is_dir()},"Run set")
        ts=[];ends=[]
        for (k,pol),(c,j) in fresh.items():
            r=lk[k,pol]
            original=base[c["original_pair_id"]]
            oc=original["case"];o=lk[oc["pair_id"],pol]; link=original["runs"][pol]
            check(r["source"]=="C" and r["orientation"]=="T" and o["orientation"]=="O" and
                  r["levels_sha256"]==o["levels_sha256"]==link["levels_sha256"] and
                  o["source"]==link["source"]==("B" if s=="F1" else "A1") and
                  o["run_id"]==link["run_id"] and r["run_id"]==j["run_id"],"Source pairing")
            check(c["shape"]==oc["shape"][::-1] and c["shape"]!=oc["shape"] and r["condition_id"]!=o["condition_id"] and
                  oc["ports"]==c["ports"]==3 and oc["side"]==c["side"]=="top" and
                  oc["identity"]["supply"]==c["identity"]["supply"],"Direction controls")
            for x,case,mid in ((r,c,m["manifest_id"]),(o,oc,link["manifest_id"])):
                src=Path(x["raw_file"]);rec=read(src.with_name("record.json"))
                check(rec["status"]=="complete" and rec["manifest_id"]==x["manifest_id"]==mid and rec["completed"]
                      and rec["run_id"]==x["run_id"] and rec["makespan"]==x["makespan"]
                      and rec["num_nodes_completed"]==rec["num_nodes_total"]==x["operations"]==case["identity"]["operations"]
                      and file_sha(src)==rec["raw_sha256"]==x["raw_sha256"],"Raw pointer or integrity")
                source_counts[x["source"]]+=1
                if x is o:check(link["raw_sha256"]==x["raw_sha256"] and link["attempt"]==x["attempt"] and str(src)==link["raw_file"],"Origin lost")
                if x is r:
                    ts.append(read(src.with_name("invocation.json"))["started_utc"]);ends.append(rec["finished_utc"])
                for field in ("dag_sha256","layout_sha256","input_sha256"):
                    check(x[field]==case["identity"][field],"Hash discrepancy")
                check(x["accessible_cells"]>0 and x["peak_use_pct"]<=100 and
                      isclose(100*x["cell_steps"]/(x["accessible_cells"]*x["makespan"]),x["mean_use_pct"]),"Cell utilization")
                if s=="F5":
                    n=x["operations"];q,mod=divmod(n-1,3)
                    check(x["consumed"]==n and x["progress_violations"]==0 and x["bound_applicable"] and x["r"]==mod and
                          1+5*q<=x["makespan"]<=1+5*q+mod,"F5 bound")
        trial_counts[s]=sum(1 for _ in (path/"runs").glob("*/attempt-*/invocation.json"))
        elapsed[s]=progress["budget_seconds_used"];window[s]=(min(ts),max(ends))
    check(source_counts=={"C":1260,"A1":840,"B":420} and window["U"][1]<=window["F1"][0] and
          window["F1"][1]<=window["F5"][0],"Supplies or run ordering")
    transitions=Counter()
    for v in pairs:
        deltas=[];rates=[]
        for di in ("O","T"):
            k=v[di+"_pair_id"];a,b=[lk[k,pol] for pol in POLICIES]
            p=summaries[k]
            check(v["dag_sha256"]==a["dag_sha256"]==b["dag_sha256"] and
                  a["levels_sha256"]==b["levels_sha256"]==v[di+"_levels_sha256"],"Frozen input or levels")
            g=a["makespan"]-b["makespan"];R=100*g/a["makespan"]
            label="improved" if g>0 else "worse" if g<0 else "equal"
            check(g==p["delta_steps"]==v["D_"+di] and isclose(v["R_"+di],R) and v[di+"_outcome"]==p["outcome"]==label,"Score")
            deltas.append(g);rates.append(R)
        x,y=deltas
        check(v["O_levels_sha256"]==v["T_levels_sha256"] and v["gap_change"]==y-x and
              isclose(v["rate_change_pp"],rates[1]-rates[0]) and v["classification"]==classify(x,y)
              and v["strict_reversal"]==(x*y<0) and v["both_nontie"]==(x*y!=0),"Transition")
        transitions[v["supply"],v["O_outcome"],v["T_outcome"]]+=1
    flow=[r for r in rows("transition.csv") if r["axis"]=="all"]
    check(len({(r["supply"],r["O"],r["T"]) for r in flow})==len(flow)==27 and
          all(r["units"]==transitions[r["supply"],r["O"],r["T"]] for r in flow),"3x3 transitions")
    for r in rows("by_group.csv"):
        if r["axis"]!="all":continue
        selected=[v for v in pairs if v["supply"]==r["supply"]]
        b=sum(v["D_O"]!=0 and v["D_T"]!=0 for v in selected);n=len(selected)
        check(n==210 and r["valid"]==n and r["both_nontie"]==b and r["reversal"]==sum(v["D_O"]*v["D_T"]<0 for v in selected),
              "Denominators")
        check((r["reversal_pct_both_nontie"] is None if b==0 else isclose(r["reversal_pct_both_nontie"],100*r["reversal"]/b)),
              "Zero denominator")
    agg=defaultdict(lambda:[0,0,0])
    with gzip.open(ROOT/"resource_steps.jsonl.gz","rt") as f:
        for line in f:
            v=json.loads(line);r=byrun[v["run_id"]];data=agg[v["run_id"]]
            check(data[0]==v["step"] and v["accessible_cells"]==r["accessible_cells"] and
                  isclose(v["use_pct"],100*v["used_cells"]/v["accessible_cells"]),"Step")
            data[0]+=1;data[1]+=v["used_cells"];data[2]=max(data[2],v["used_cells"])
    check(set(agg)==set(byrun) and all(dat==[byrun[rid]["makespan"],byrun[rid]["cell_steps"],byrun[rid]["peak_cells"]]
                                    for rid,dat in agg.items()),"Per-step resources")
    # Raw main T vs pilot T reproduction including full routing/choice traces.
    pil=load("pilot");pidx=indexed(pil);count=0
    ms={s:indexed(m) for s,m in modes.items()}
    for (k,pol),(c,j) in pidx.items():
        if c["orientation"]!="T":continue
        s=c["mode"];_,a=read_run(folder("pilot"),c,j,pil["manifest_id"])
        _,b=read_run(folder(s),*ms[s][k,pol],modes[s]["manifest_id"])
        compare_records({k:v for k,v in a.items() if k!="run_id"},{k:v for k,v in b.items() if k!="run_id"},k)
        count+=1
    check(count==48,"Pilot repeats")
    sources=sorted(Path("study").glob("*orientation*.py"))+[Path("plans/C_layout_orientation_v2.md")]
    info={**protection,"passed":True,"manifest_id":master["manifest_id"],"phase_elapsed_seconds":elapsed,
          "new_source_counts":dict(source_counts),"attempts":trial_counts,"phase_windows_utc":window,
          "matched_units":len(pairs),"unique_inputs":len({r["instance"] for r in pairs}),
          "raw_hashes_verified":len(runs),"step_rows_reconciled":sum(x[0] for x in agg.values()),"pilot_T_matches":count,
          "excluded_control_pilot_runs":len(exclusions),"source_sha256":{str(p):file_sha(p) for p in sources},
          "derived_sha256":{str(p.relative_to(ROOT)):file_sha(p) for p in sorted(ROOT.rglob("*"))
               if p.is_file() and "runs" not in p.relative_to(ROOT).parts and p.suffix in {".gz",".csv",".json",".png",".pdf"}
               and p.name!="preservation_check.json"}}
    write_json(ROOT/"preservation_check.json",info)
    print({k:v for k,v in info.items() if k not in {"source_sha256","derived_sha256","phase_windows_utc"}})

if __name__=="__main__":
    audit()
