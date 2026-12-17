"""Compare the independent A1 pilot with its A0 controls before releasing the full batch."""
import json
from pathlib import Path
from collections import Counter

from analyze import pair_rows, write_csv
from analyze_expanded import read_run
from batch import jobs, verify_manifest, write_json
from experiment import file_sha, digest, POLICIES
import identity_batch as ib
from verify_replay import check, compare_records, read, verify_trace


def indexed(manifest):
    result = {(c["pair_id"], s["policy"]): (c, s) for c, s in jobs(manifest)}
    check(len(result) == 2 * len(manifest["cases"]), "Job duplicates or missing policy")
    return result


def manifests(stage):
    root = ib.ROOT / "pilot" if stage == "pilot" else ib.ROOT
    old = ib.verified_baseline()
    new = read(root / "manifest.json")
    verify_manifest(new)
    check(new["stage"] == "A1-" + stage and new["a0_manifest_id"] == old["manifest_id"]
          and new["preprocessing"] == ib.input_fingerprint()
          and new["filter_code_sha256"] == file_sha(Path(ib.__file__))
          and new["expansion"] == old["expansion"] and new["packer"] == old["packer"], "Stage or source mismatch")
    if stage == "main":
        check(file_sha(ib.ROOT / "pilot/validation.json") == new["pilot_validation_sha256"], "Pilot audit changed")
    allowed = [c for c in old["cases"] if stage == "main" or c["instance"] in ib.PILOT]
    check(len(allowed) == len(new["cases"]) == (16 if stage == "pilot" else 1056), "Grid")
    for a,b in zip(allowed,new["cases"]):
        check(all(b[k] == v for k,v in a.items() if k not in {"identity","structural_sha256"}), "Condition changed")
        m,n = a["identity"],b["identity"]
        check(n == {**m,"dag_sha256":n["dag_sha256"],"operations":m["operations"]-b["removed"]}
              and m["dag_sha256"] == b["a0_dag_sha256"]
              and bool(b["removed"]) == (n["dag_sha256"] != m["dag_sha256"]), "Identity changed")
    return old,new


def verify_pair_of_runs(a, b, case, mapping):
    check(a["run_id"] != b["run_id"] and a["pair_id"] == b["pair_id"] == case["pair_id"]
          and a["policy"] == b["policy"], "Run identity")
    for raw in (a,b):
        check(raw["completed"] and raw["status"] == "complete"
              and digest([case["width"],raw["operations"]]) == raw["identity"]["dag_sha256"], "DAG")
    if case["removed"]:
        ib.compare_occurrences(a["operations"], b["operations"], mapping)
    else:
        compare_records({k:v for k,v in a.items() if k != "run_id"},
                        {k:v for k,v in b.items() if k != "run_id"}, case["pair_id"])


def pilot():
    root = ib.ROOT / "pilot"
    old,new = manifests("pilot")
    p = read(root / "progress.json")
    check(p["manifest_id"] == new["manifest_id"] and p["state"] == "finished" and p["planned"] == p["recorded"] == 32
          and p["statuses"] == {"complete":32}, "Pilot not ready")
    a,b = indexed(old),indexed(new)
    maps = {x["instance"]:x["source_op_id_to_a1_op_id"] for x in map(json.loads,(ib.ROOT/"operation_map.jsonl").read_text().splitlines())}
    rows, runs = [], []
    for c in new["cases"]:
        key = c["pair_id"]
        pre, post = [], []
        for policy in POLICIES:
            idx = key,policy
            _,r0 = read_run(ib.BASE,*a[idx],old["manifest_id"])
            rec,r1 = read_run(root,*b[idx],new["manifest_id"])
            verify_pair_of_runs(r0,r1,c,maps[c["instance"]])
            verify_trace(r1,policy)
            runs.append(rec)
            pre.append(r0)
            post.append(r1)
        for batch in (pre,post):
            check(batch[0]["criticalities"] == batch[1]["criticalities"], "Policy levels")
        r = {"pair_id":key,"removed":c["removed"],"full_control_match":True if not c["removed"] else None}
        for label,batch in [("a0",pre),("a1",post)]:
            pair = pair_rows({"cases":[c]},batch)[0][0]
            for field in ("congestion_steps","criticality_steps","delta_steps","outcome"):
                r[label+"_"+field] = pair[field]
        rows.append(r)
    ctrl = sum(not r["removed"] for r in rows)
    check(ctrl == 8 and len(runs)==32, "Unexpected controls")
    write_csv(root/"comparison.csv",rows)
    proof = {"manifest_id":new["manifest_id"],"reference_manifest_id":old["manifest_id"],
             "passed":True,"valid_pairs":len(rows),"complete_runs":len(runs),"full_control_matches":2*ctrl,
             "changed_pairs":len(rows)-ctrl,"verified_traces":len(runs),"preprocessing":new["preprocessing"],
             "max_worker_seconds":max(x["worker_seconds"] for x in runs),
             "max_rss_bytes":max(x["peak_rss_bytes"] for x in runs),
             "budget_seconds_used":p["budget_seconds_used"],"comparison_sha256":file_sha(root/"comparison.csv"),
             "checker_sha256":file_sha(Path(__file__))}
    target = root/"validation.json"
    if target.exists():
        check(read(target)==proof,"Prior pilot validation differs")
    else:
        write_json(target,proof)
    print({k:v for k,v in proof.items() if k!="preprocessing"})


if __name__=="__main__":
    pilot()
