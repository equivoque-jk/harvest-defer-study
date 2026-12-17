"""Freeze a transposed-layout study and execute the predeclared supply phases in order."""
import argparse
import csv
from collections import Counter,defaultdict
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
import os
from batch import verify_manifest,write_json,utc_now
from expanded_batch import execute,extra_provenance
import experiment
from experiment import file_sha,digest,POLICIES
from identity_batch import BASE,ROOT as A,convert_a1
from identity_check import indexed
from supply_batch import ROOT as B,inputs as a_inputs,load_stage as b_load,spatial
from verify_replay import check,read

ROOT=Path(os.environ.get("HARVEST_C_OUTPUT","results/followup/C"))
PLAN=Path("plans/C_layout_orientation_v2.md")
ORDER=("U","F1","F5")
WIDTHS=(12,20,24,32,40)
PILOT={"qft-20","qft-24","qaoa-20-s102000","qaoa-24-s102400"}
SQUARE={"qft-16","qaoa-16-s101600"}
BID="d660eefc50eaf09426ff56534f2da41a45169f0942e72864deaa48df447df8e8"


def snapshot():
    dest=ROOT/"preserved_sha256.json"
    if dest.exists():raise FileExistsError(dest)
    files={Path(k) for k in read(B/"preserved_sha256.json")}
    for sub in ("results","study","plans","reports","docs","inputs","harvest/src/harvest"):
        files.update(p for p in Path(sub).rglob("*") if p.is_file() and not p.name.startswith(".") and
                     "__pycache__" not in p.parts and ROOT not in p.parents)
    files.update(p for p in Path().iterdir() if p.is_file() and not p.name.startswith("."))
    ROOT.mkdir(exist_ok=True,parents=True)
    write_json(dest,{str(p):file_sha(p) for p in sorted(files)})


def preservation():
    files=read(ROOT/"preserved_sha256.json")
    for k,h in files.items():check(Path(k).is_file() and file_sha(Path(k))==h,"Modified protected file "+k)
    counts={}
    for folder in (BASE,A,B):
        found={str(f) for f in folder.rglob("*") if f.is_file() and not f.name.startswith(".")}
        check(found=={k for k in files if k.startswith(str(folder)+"/")},"Modified tree "+str(folder))
        counts[str(folder)]=len(found)
    return dict(protected=len(files),trees=counts)


def stamps():
    names=(Path("study/orientation_batch.py"),PLAN,ROOT/"preserved_sha256.json",ROOT/"layout_map.json",
           ROOT/"geometry_check.json",ROOT/"layout_resources.csv",Path("study/orientation_geometry.py"),
           A/"manifest.json",A/"preservation_check.json",B/"manifest.json",B/"preservation_check.json",
           B/"runs.csv",Path("study/identity_batch.py"),Path("study/supply_batch.py"))
    return {str(f):file_sha(f) for f in names}


def source():
    a=a_inputs();b=b_load("main")
    check(b["manifest_id"]==BID and read(B/"preservation_check.json")["passed"],"B identity")
    fixed=read(ROOT/"preserved_sha256.json")
    for parent,values in ((Path("."),read(B/"preserved_sha256.json")),
                          (Path("."),read(B/"preservation_check.json")["analysis_sources"]),
                          (B,read(B/"preservation_check.json")["artifacts"])):
        check(all(fixed[str(parent/p)]==h for p,h in values.items()),"Earlier B audit mismatch")
    by,cases={},{}
    for stage,mm in (("A1",a),("B",b)):
        for (k,pol),(c,s) in indexed(mm).items():
            if c["family"] not in ("qft","qaoa") or c["cooldown"] not in (None,1,5):continue
            mode="U" if c["cooldown"] is None else "F"+str(c["cooldown"])
            key=(c["instance"],c["layout"],mode)
            cases[key]=c
            by[k,pol]=(stage,mm["manifest_id"],c,s)
    with (B/"runs.csv").open(newline="") as f:
        rr={(r["pair_id"],r["policy"]):r for r in csv.DictReader(f)}
    refs={}
    for key,(stage,mid,c,s) in by.items():
        row=rr[key]
        check(row["run_id"]==s["run_id"] and row["status"]=="complete" and row["manifest_id"]==mid and
              row["source"]==stage,"Source ID mismatch")
        raw=Path(row["raw_file"]);rec=read(raw.with_name("record.json"))
        check(all(rec[k]==v for k,v in s.items()) and rec["manifest_id"]==mid and
              rec["completed"] and rec["num_nodes_completed"]==c["identity"]["operations"] and
              rec["makespan"]==int(row["makespan"]) and file_sha(raw)==row["raw_sha256"]==rec["raw_sha256"],"Raw reference")
        refs.setdefault(c["pair_id"],{})[s["policy"]]=dict(manifest_id=mid,run_id=s["run_id"],source=stage,
            attempt=rec["attempt"],raw_file=str(raw),raw_sha256=row["raw_sha256"],levels_sha256=row["levels_sha256"],
            makespan=rec["makespan"])
    check(len(cases)==len(refs)==756,"Rectangle plus square reference grid")
    return a,cases,refs


def oriented(c,direction,geo):
    name=f'{c["width"]}-{c["layout"]}-{direction}'
    g=geo[name]
    t=deepcopy(c);i=t["identity"];h=i["layout_details"]
    t.update(orientation=direction,original_pair_id=c["pair_id"],geometry_key=name)
    if direction=="T":t["shape"].reverse()
    check(list(g["shape"])==t["shape"],"Geometry shape")
    for k in ("area","width","height","graph_sha256","mapping","magic_terminals","magic_port_positions"):
        h[k]=g[k]
    if t["cooldown"] is not None:h["initial_supply"]={"cooldown":c["cooldown"],"ready_terminals":h["magic_terminals"]}
    i["layout_sha256"]=digest(h)
    mode="U" if not t["cooldown"] else "F"+str(t["cooldown"])
    t["mode"]=mode
    t["condition_id"]=digest([t["instance"],t["layout"],t["shape"],direction,mode,t["cooldown"],i])
    if direction=="O" or t["width"]==16:
        check(i==c["identity"],"Original or square layout differs from the source")
    else:
        check(i["layout_sha256"]!=c["identity"]["layout_sha256"] and
              i["layout_details"]["area"]==c["identity"]["layout_details"]["area"] and
              all(i[k]==c["identity"][k] for k in ("dag_sha256","input_sha256","operations","supply")),
              "Non-spatial identity changed")
        t["pair_id"]=f'{t["instance"]}-{t["layout"]}-T{t["shape"][0]}x{t["shape"][1]}-{mode}-{t["condition_id"][:10]}'
    return t


def folder(stage):
    return ROOT/stage if stage in ("square","pilot") else ROOT/"phases"/stage


def prior_used():
    return sum(read(d/"progress.json")["budget_seconds_used"] for d in (A,A/"pilot",B,B/"pilot"))


def freeze(stage):
    if stage not in ("square","pilot","main"):raise ValueError(stage)
    if not (ROOT/"preserved_sha256.json").exists():snapshot()
    if stage=="square" and not (ROOT/"layout_map.json").exists():
        from orientation_geometry import build
        build(ROOT)
    a,base,links=source()
    geo=read(ROOT/"layout_map.json")["layouts"]
    fp=stamps()
    cfg={k:a[k] for k in ("schema_version","environment","expansion","packer","pcb","policies","instrumentation",
                          "seeds","statistics","stop","timing_repetitions")}
    cfg.update(a1_manifest_id=a["manifest_id"],b_manifest_id=BID,sources=fp)
    if stage!="square":
        sq=read(folder("square")/"validation.json")
        check(sq["passed"] and sq["exact_reference_matches"]==24 and sq["manifest_id"]==load("square")["manifest_id"],"Square control")
        cfg["square_validation_sha256"]=file_sha(folder("square")/"validation.json")
    if stage=="main":
        pil=read(folder("pilot")/"validation.json")
        check(pil["passed"] and pil["valid_pairs"]==48 and pil["manifest_id"]==load("pilot")["manifest_id"],"Pilot validation")
        cfg["pilot_validation_sha256"]=file_sha(folder("pilot")/"validation.json")
    remaining=28800-prior_used()-sum(read(folder(s)/"progress.json")["budget_seconds_used"] for s in
                (() if stage=="square" else ("square",) if stage=="pilot" else ("square","pilot")))
    out=ROOT/"manifest.json"
    if stage=="main" and out.exists():raise FileExistsError(out)
    entries=[]
    for name in (ORDER if stage=="main" else (stage,)):
        dest=folder(name)/"manifest.json"
        if dest.exists():raise FileExistsError(dest)
        cases=[];refs={}
        for mode in ((name,) if stage=="main" else ORDER):
            for (inst,layout,s),c in base.items():
                if s!=mode:continue
                if stage=="main" and c["width"] not in WIDTHS:continue
                if stage=="square" and inst not in SQUARE:continue
                if stage=="pilot" and inst not in PILOT:continue
                ref=oriented(c,"O",geo)
                new=oriented(c,"T",geo)
                if stage=="pilot":cases.append(ref)
                cases.append(new)
                refs[c["pair_id"]]={"case":ref,"runs":links[c["pair_id"]]}
        check(len(cases)==(12 if stage=="square" else 48 if stage=="pilot" else 210) and
              len({c["pair_id"] for c in cases})==len(cases),"C grid")
        budget={"square":1200,"pilot":2400,"U":11000,"F1":3600,"F5":3600}[name]
        m=dict(**cfg,stage="orientation-"+name,frozen_utc=utc_now(),cases=cases,reference_links=refs,
            workers=1 if stage!="main" else 6,timeout_seconds=600,batch_budget_seconds=budget,
            shared_abc_budget_seconds=28800,remaining_before_stage_seconds=remaining)
        check(m["batch_budget_seconds"]<=remaining,"Shared budget")
        m["manifest_id"]=digest(m)
        dest.parent.mkdir(parents=True,exist_ok=True)
        write_json(dest,m)
        entries.append(dict(phase=name,manifest_id=m["manifest_id"],sha256=file_sha(dest),path=str(dest),
                            pairs=len(cases),budget=budget))
    if stage=="main":
        check(sum(e["budget"] for e in entries)<=remaining,"Phase budgets exceed remaining time")
        master=dict(stage="orientation-main",frozen_utc=utc_now(),phases=entries,order=list(ORDER),
            units=630,source_pairs=630,fresh_runs=1260,sources=fp,remaining_before_main_seconds=remaining,
            geometry_sha256=fp[str(ROOT/"layout_map.json")],pilot_sha256=cfg["pilot_validation_sha256"],
            square_sha256=cfg["square_validation_sha256"])
        master["manifest_id"]=digest(master)
        write_json(out,master)
    print(stage,entries,flush=True)


def load(name):
    m=read(folder(name)/"manifest.json")
    verify_manifest(m)
    check(m["stage"]=="orientation-"+name and m["sources"]==stamps() and extra_provenance()==m["expansion"],
          "Stage inputs changed")
    return m


def load_master():
    m=read(ROOT/"manifest.json")
    check(m["manifest_id"]==digest({k:v for k,v in m.items() if k!="manifest_id"}) and m["sources"]==stamps() and
          m["order"]==list(ORDER) and [e["phase"] for e in m["phases"]]==list(ORDER),"C master")
    for e in m["phases"]:
        check(file_sha(Path(e["path"]))==e["sha256"] and read(Path(e["path"]))["manifest_id"]==e["manifest_id"],"Phase hash")
    return m


def run(stage,retry):
    if stage=="main":load_master()
    for name in (ORDER if stage=="main" else (stage,)):
        m=load(name)
        dest=folder(name)
        print("Starting",name,len(m["cases"])*2,"runs",flush=True)
        execute(SimpleNamespace(manifest=dest/"manifest.json",retry_failed=retry))
        p=read(dest/"progress.json")
        check(p["state"]=="finished" and p["statuses"]=={"complete":2*len(m["cases"])},"Phase incomplete "+name)
        print("Completed",name,p["budget_seconds_used"],flush=True)


if __name__=="__mp_main__":
    experiment.convert_to_PCB=convert_a1
elif __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("action",choices=["freeze","execute"])
    p.add_argument("stage",choices=["square","pilot","main"])
    p.add_argument("--retry-failed",action="store_true")
    args=p.parse_args()
    if args.action=="freeze":freeze(args.stage)
    else:run(args.stage,args.retry_failed)
