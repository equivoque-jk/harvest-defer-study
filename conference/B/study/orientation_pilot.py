"""Release the next stage only after auditing original controls and the transposed schedules."""
import argparse
from pathlib import Path
import gzip,json
from collections import Counter
from analyze import write_csv,pair_rows
from analyze_expanded import read_run
from batch import write_json
from experiment import POLICIES,digest,file_sha
from identity_check import indexed
from identity_analysis import splits
from orientation_batch import ROOT,folder,load,oriented,source
from supply_metrics import metrics
from verify_replay import read,check,compare_records

def validate(stage):
    m=load(stage);path=folder(stage)
    prog=read(path/"progress.json")
    check(prog["state"]=="finished" and prog["statuses"]=={"complete":2*len(m["cases"])} and
          prog["manifest_id"]==m["manifest_id"],"Incomplete validation stage")
    jobs=indexed(m)
    refs=m["reference_links"]
    geo=read(ROOT/"layout_map.json")["layouts"]
    control=0;runs=[];pairs=[]
    for c in m["cases"]:
        k=c["pair_id"];ref=refs[c["original_pair_id"]];batch=[]
        for pol in POLICIES:
            rec,raw=read_run(path,*jobs[k,pol],m["manifest_id"])
            info=ref["runs"][pol]
            check(raw["status"]=="complete" and raw["run_id"]!=info["run_id"] and
                  digest(raw["criticalities"])==info["levels_sha256"] and
                  digest([c["width"],raw["operations"]])==ref["case"]["identity"]["dag_sha256"],"Frozen input or levels")
            if stage=="square" or c["orientation"]=="O":
                p=Path(info["raw_file"])
                check(file_sha(p)==info["raw_sha256"],"Source hash")
                x=json.loads(gzip.decompress(p.read_bytes()))
                compare_records({k:v for k,v in x.items() if k!="run_id"},
                                {k:v for k,v in raw.items() if k!="run_id"},k)
                control+=1
            rr=metrics(raw)
            check(not rr["progress_violations"],"Pilot progress")
            runs.append(rec);batch.append(raw)
        p,ev=pair_rows({"cases":[c]},batch)
        e=p[0]
        e.update(orientation=c["orientation"],supply=c["mode"],instance=c["instance"],
                 shape="x".join(map(str,c["shape"])),**splits(*ev[k]))
        pairs.append(e)
    square=None
    if stage=="square":
        _,base,_=source()
        checks=[]
        for (instance,preset,s),c in base.items():
            if c["width"]!=16:continue
            o=oriented(c,"O",geo);t=oriented(c,"T",geo)
            check(o["identity"]==t["identity"] and o["shape"]==t["shape"],"Square mismatch")
            checks.append(dict(instance=instance,layout=preset,supply=s,source_id=c["pair_id"],dag_sha256=c["identity"]["dag_sha256"],
                               layout_sha256=c["identity"]["layout_sha256"],identity_equal=True))
        check(len(checks)==126 and len({c["instance"] for c in checks})==21,"Square grid")
        write_csv(path/"square_controls.csv",checks);square=len(checks)
    check(control==(24 if stage=="square" else 48),"Expected independent controls")
    write_csv(path/"comparison.csv",pairs)
    qft={e["layout"]+"-"+e["orientation"]:[e["congestion_steps"],e["criticality_steps"]] for e in pairs
         if e["instance"]=="qft-24" and e["supply"]=="U"}
    proof=dict(passed=True,manifest_id=m["manifest_id"],exact_reference_matches=control,
        valid_pairs=len(pairs),runs=len(runs),square_source_conditions=square,qft24_U=qft,
        max_seconds=max(r["worker_seconds"] for r in runs),max_rss_bytes=max(r["peak_rss_bytes"] for r in runs),
        elapsed_seconds=prog["budget_seconds_used"],checker_hash=file_sha(Path(__file__)),
        comparison_sha256=file_sha(path/"comparison.csv"))
    dest=path/"validation.json"
    if dest.exists():check(read(dest)==proof,"Frozen pilot validation")
    else:write_json(dest,proof)
    print(proof,flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("stage",choices=["square","pilot"])
    validate(p.parse_args().stage)
