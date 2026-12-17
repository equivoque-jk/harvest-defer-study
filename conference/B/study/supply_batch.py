"""Experiment B. Freeze finite cooldown controls using the verified A1 PCB and launch Harvest."""
import argparse
import csv
from collections import Counter
from copy import deepcopy
from pathlib import Path
import os

from batch import jobs, verify_manifest, write_json, utc_now
from expanded_batch import execute, extra_provenance
import experiment
from experiment import digest, file_sha
from identity_batch import ROOT as A, BASE, convert_a1
from identity_check import indexed, manifests
from verify_replay import read, check

ROOT = Path(os.environ.get("HARVEST_B_OUTPUT","results/followup/B"))
PLAN = Path("plans/B_magic_supply_v2.md")
PILOT = {"qft-12","qft-16","qft-24","harvest_random-12-s201202","qaoa-12-s101200"}
ORDER = ("F1","F2","F3","F5","U")
PRIOR = "7489afab4b38ed46567b461ac61a3a810732945eb908b0951b40db2dafa2bb7c"


def snapshot():
    dest=ROOT/"preserved_sha256.json"
    if dest.exists():
        raise FileExistsError(dest)
    files={Path(k) for k in read(A/"preserved_sha256.json")}
    for sub in ("results","study","plans","reports","docs","inputs","harvest/src/harvest"):
        files.update(f for f in Path(sub).rglob("*") if f.is_file() and not f.name.startswith(".")
                     and "__pycache__" not in f.parts and ROOT not in f.parents)
    files.update(f for f in Path().iterdir() if f.is_file() and not f.name.startswith("."))
    ROOT.mkdir(exist_ok=True,parents=True)
    write_json(dest,{str(f):file_sha(f) for f in sorted(files)})


def verify_snapshot():
    files=read(ROOT/"preserved_sha256.json")
    for path,value in files.items():
        check(Path(path).is_file() and file_sha(Path(path))==value,"Protected file changed: "+path)
    counts={}
    for folder in (BASE,A):
        actual={str(f) for f in folder.rglob("*") if f.is_file() and not f.name.startswith(".")}
        check(actual=={f for f in files if f.startswith(str(folder)+"/")},"Protected file set "+str(folder))
        counts[str(folder)]=len(actual)
    return {"protected_sha256_verified":len(files),"protected_trees":counts}


def spatial(case):
    details=case["identity"]["layout_details"]
    return digest({k:v for k,v in details.items() if k!="initial_supply"})


def condition(c,d):
    check(c["cooldown"]==5 and d in (1,2,3),"Expected F5 parent")
    x=deepcopy(c)
    x["cooldown"]=d
    ident=x["identity"]
    ident["supply"]["cooldown"]=d
    detail=ident["layout_details"]
    detail["initial_supply"]["cooldown"]=d
    ident["layout_sha256"]=digest(detail)
    x["pair_id"]=f'{c["instance"]}-{c["layout"]}-F{d}-'+condition_id(x)[:12]
    return x


def condition_id(c):
    return digest([c["instance"],PRIOR,c["identity"]["dag_sha256"],c["shape"],c["layout"],
                   c["ports"],c["side"],spatial(c),"finite" if c["cooldown"] else "unlimited",c["cooldown"]])


def validate_unit(cases):
    c=cases[0]
    check(len(cases)==5 and {x["cooldown"] for x in cases}=={None,1,2,3,5},"Incomplete grid")
    for v in cases:
        for k in ("instance","family","width","seed","shape","side","ports","layout","input","structural_sha256"):
            check(v[k]==c[k],"Fixed case field "+k)
        for k in ("input_sha256","dag_sha256","operations"):
            check(v["identity"][k]==c["identity"][k],"Operation identity "+k)
        layout=v["identity"]["layout_details"]
        check(v["ports"]==3 and v["side"]=="top" and spatial(v)==spatial(c)
              and len(set(layout["magic_terminals"]))==3 and digest(layout)==v["identity"]["layout_sha256"],
              "Layout or spatial graph mismatch")
        d=v["cooldown"]
        check(v["identity"]["supply"]["cooldown"]==d and layout["initial_supply"]==
              ({"cooldown":d,"ready_terminals":layout["magic_terminals"]} if d else None),"Initial stock")
    check(len({condition_id(c) for c in cases})==5,"Ambiguous condition ID")


def inputs():
    _,a=manifests("main")
    check(a["manifest_id"]==PRIOR and a["expansion"]==extra_provenance(),"A1 environment")
    fingerprint=read(A/"preservation_check.json")
    check(fingerprint["passed"] and fingerprint["a1_manifest_id"]==PRIOR
          and fingerprint["a1_valid_pairs"]==1056,"A1 incomplete")
    protected=read(ROOT/"preserved_sha256.json")
    for folder,values in ((Path(),read(A/"preserved_sha256.json")),(Path(),fingerprint["analysis_sources_and_revised_plans"]),
                          (A,fingerprint["derived_sha256"])):
        check(all(protected[str(folder/k)]==v for k,v in values.items()),"Prior fingerprint changed")
    return a


def source_links(a):
    lookup=indexed(a)
    with (A/"runs.csv").open(newline="") as file:
        runs={(r["pair_id"],r["policy"]):r for r in csv.DictReader(file)}
    check(len(runs)==2112 and runs.keys()==lookup.keys(),"A1 run coverage")
    links={}
    for key,(c,setting) in lookup.items():
        r=runs[key]
        p=A/"runs"/setting["run_id"]/("attempt-%03d"%int(r["attempt"]))
        record=read(p/"record.json")
        check(all(record[k]==v for k,v in setting.items()) and record["manifest_id"]==r["manifest_id"]==PRIOR
              and record["status"]==r["status"]=="complete" and record["completed"] and
              record["num_nodes_completed"]==c["identity"]["operations"] and
              record["makespan"]==int(r["makespan"]) and record["raw_sha256"]==r["raw_sha256"]==file_sha(p/"raw.json.gz"),
              "A1 link "+str(p))
        links.setdefault(key[0],{})[key[1]]=dict(run_id=setting["run_id"],attempt=record["attempt"],
            raw_sha256=record["raw_sha256"],makespan=record["makespan"])
    return links


def stamps():
    paths=(Path(__file__).resolve().relative_to(Path.cwd().resolve()), PLAN,
           Path("study/identity_batch.py"),Path("study/identity_check.py"),
           A/"manifest.json",A/"preservation_check.json",A/"runs.csv",ROOT/"preserved_sha256.json")
    return {str(p):file_sha(p) for p in paths}


def freeze(args):
    pilot=args.stage=="pilot"
    dest=(ROOT/"pilot" if pilot else ROOT)/"manifest.json"
    if dest.exists(): raise FileExistsError(dest)
    if not (ROOT/"preserved_sha256.json").exists():
        snapshot()
    a=inputs()
    info=verify_snapshot()
    links=source_links(a)
    parent={(c["instance"],c["layout"],c["cooldown"]):c for c in a["cases"]}
    cases,refs=[],[]
    for (name,layout,d),f in parent.items():
        if d!=5 or (pilot and name not in PILOT):continue
        unit=[condition(f,t) for t in (1,2,3)]+[f,parent[name,layout,None]]
        validate_unit(unit)
        cases.extend(unit if pilot else unit[:3])
        refs.extend(dict(pair_id=c["pair_id"],condition_id=condition_id(c),spatial_sha256=spatial(c),
                         source_manifest_id=PRIOR,runs=links[c["pair_id"]]) for c in unit[3:])
    check(len(cases)==len({x["pair_id"] for x in cases})==(50 if pilot else 1584),"New grid")
    check(len(refs)==(20 if pilot else 1056),"Linked grid")
    m={k:a[k] for k in ("schema_version","environment","expansion","packer","pcb","policies",
                          "instrumentation","seeds","statistics","stop","timing_repetitions")}
    used=sum(read(f/"progress.json")["budget_seconds_used"] for f in (A,A/"pilot"))
    if not pilot:
        pil=load_stage("pilot")
        validation=read(ROOT/"pilot/validation.json")
        check(validation["passed"] and validation["manifest_id"]==pil["manifest_id"] and
              validation["verified_new_runs"]==100 and validation["exact_reference_matches"]==40,
              "Verified pilot required")
        used+=read(ROOT/"pilot/progress.json")["budget_seconds_used"]
        m["pilot_validation_sha256"]=file_sha(ROOT/"pilot/validation.json")
    check(args.workers>=1 and 0<args.timeout<=args.budget<=28800-used,"Run budget")
    m.update(stage="supply-"+args.stage,frozen_utc=utc_now(),a1_manifest_id=PRIOR,
             sources=stamps(),protected=info,cases=cases,reference_links=refs,
             supply="3 top ports, initially full, F1 F2 F3 F5; U is separate",
             workers=1 if pilot else args.workers,timeout_seconds=args.timeout,
             batch_budget_seconds=args.budget,shared_abc_budget_seconds=28800,
             remaining_before_stage_seconds=round(28800-used,3))
    m["manifest_id"]=digest(m)
    dest.parent.mkdir(exist_ok=True,parents=True)
    write_json(dest,m)
    print(m["stage"],m["manifest_id"],len(cases),"fresh pairs",len(refs),"A1 reference pairs",info)


def load_stage(stage):
    path=(ROOT/"pilot" if stage=="pilot" else ROOT)/"manifest.json"
    m=read(path)
    verify_manifest(m)
    check(m["stage"]=="supply-"+stage and m["sources"]==stamps() and m["a1_manifest_id"]==PRIOR
          and m["expansion"]==extra_provenance(),"B sources, plan, or environment changed")
    if stage=="main":
        check(m["pilot_validation_sha256"]==file_sha(ROOT/"pilot/validation.json"),"Pilot changed")
    return m


def launch(args):
    load_stage(args.stage)
    args.manifest=(ROOT/"pilot" if args.stage=="pilot" else ROOT)/"manifest.json"
    execute(args)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(required=True)
    f=sub.add_parser("freeze")
    f.add_argument("stage",choices=["pilot","main"])
    f.add_argument("--workers",type=int,default=6)
    f.add_argument("--timeout",type=int,default=480)
    f.add_argument("--budget",type=int,default=14400)
    f.set_defaults(func=freeze)
    l=sub.add_parser("execute")
    l.add_argument("stage",choices=["pilot","main"])
    l.add_argument("--retry-failed",action="store_true")
    l.set_defaults(func=launch)
    a=p.parse_args()
    a.func(a)


if __name__=="__mp_main__":
    experiment.convert_to_PCB=convert_a1
elif __name__=="__main__":
    main()
