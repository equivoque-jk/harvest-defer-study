"""Run the follow-up with the frozen scheduler of ../experiment.

    export PYTHONHASHSEED=0 PYTHONPATH=../harvest/src
    ../.venv/bin/python run_followup.py wide     --workers 8   # MILP with more candidate ports, 56 circuits: 168 runs
    ../.venv/bin/python run_followup.py new      --workers 8   # 40 new circuits x 6 layouts x 3 methods: 720 runs
    ../.venv/bin/python run_followup.py combined --workers 8   # greedy + path repair, all 96 circuits: 576 runs
    ../.venv/bin/python run_followup.py settings --workers 8   # 21 settings of the repair step, 56 circuits: 7,056 runs
    ../.venv/bin/python run_followup.py timing                 # one run at a time, nothing else running
"""
import argparse
import csv
import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "experiment"))
import run_v21 as R  # noqa: E402
from combined import SETTING, run_combined  # noqa: E402

# Candidate ports per operation. C3 and S3 have three ports, so the main experiment's limit of 4 already covers them.
# R15 keeps the limit of 4.
WIDE = {"C6": 6, "C9": 9, "R1": 12}
NEW = {c["instance"]: c for c in json.loads((HERE / "circuits" / "manifest.json").read_text())}
R.CIRCUITS.update(NEW)
R.SHAPES.update({16: (4, 4), 24: (6, 4), 28: (7, 4), 36: (6, 6)})
MAIN_INPUTS = R.INPUT_DIR
TIMED = ("qaoa-32-s103200", "qaoa-40-s104000", "qft-32", "vqe_su2-32")
SETTINGS = {(n, i, s, 4) for n in (8, 16, 32) for i in (False, True) for s in (False, True)}
SETTINGS |= {(4, True, True, 4), (64, True, True, 4), (16, True, True, 100), (32, True, True, 100)}  # first round: 16 settings
SETTINGS |= {(64, False, True, 4)} | {(n, i, True, 4) for n in (128, 256) for i in (False, True)}  # the best was at the edge: 5 more
KEEP = ("instance", "family", "width", "condition", "method", "status", "makespan", "L_LB", "solver_timeout", "total_sec")


def wide(instance, condition):
    options = {"p_max": WIDE[condition]} if condition in WIDE else {}
    return {**R.task("W", instance, condition, "U-M1", **options), "label": "U-M1-wide"}


def plain(instance, condition, method):
    return {**R.task("W", instance, condition, method), "label": method}


def combined(instance, condition, label="combined", **setting):
    return {"instance": instance, "condition": condition, "combined": setting or SETTING, "label": label}


def batch(name):
    main = [i for i in R.CIRCUITS if i not in NEW]
    if name == "combined":
        return [combined(i, c) for i in R.CIRCUITS for c in R.CONDITIONS]
    if name == "settings":
        fields = ("searches", "insert_first", "skip_restore", "p_max")
        return [combined(i, c, "/".join(str(int(v)) for v in s), **dict(zip(fields, s))) for i in main for c in R.CONDITIONS for s in sorted(SETTINGS)]
    if name == "wide":
        return [wide(i, c) for i in main for c in WIDE]
    if name == "new":
        return [t for i in NEW for c in R.CONDITIONS for t in (plain(i, c, "B0"), plain(i, c, "G-CP"), wide(i, c))]
    return [t for i in TIMED for c in ("C3", "C6", "R1") for t in (plain(i, c, "B0"), plain(i, c, "G-CP"), plain(i, c, "U-M1"), wide(i, c), combined(i, c))]


def run(task):
    R.INPUT_DIR = HERE / "circuits" if task["instance"] in NEW else MAIN_INPUTS
    if "combined" in task:
        entry = R.CIRCUITS[task["instance"]]
        dep = R.load_dag(task["instance"], "W")
        processor, mu = R.make_processor(task["condition"], entry["width"])
        records, row = run_combined(dep, processor, **task["combined"])
        R.verify_schedule(dep, processor, records, cooldown=mu, declared_makespan=row["makespan"])
        row.update(instance=task["instance"], family=entry["family"], width=entry["width"], condition=task["condition"], status="ok",
                   L_LB=R.compute_metrics(dep, processor, records, cooldown=mu, makespan=row["makespan"])["L_LB"], solver_timeout=False)
    else:
        row = R.execute(task)
    return {**{k: row.get(k) for k in KEEP}, "method": task["label"]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("batch", choices=("wide", "new", "combined", "settings", "timing"))
    parser.add_argument("--workers", type=int, default=1)
    args = parser.parse_args()
    if os.environ.get("PYTHONHASHSEED") != "0":
        sys.exit("set PYTHONHASHSEED=0")
    if args.batch == "timing" and args.workers != 1:
        sys.exit("timing runs use one worker")
    for c in NEW.values():
        assert R._sha(HERE / "circuits" / c["filename"]) == c["qpy_sha256"], c["filename"]
    frozen = json.loads(R.FREEZE_PATH.read_text())
    assert R.code_state()["code_hash"] == frozen["code_hash"], "scheduler, inputs or packages differ from the frozen experiment"
    tasks = sorted(batch(args.batch), key=lambda t: -R.CIRCUITS[t["instance"]]["a1_ops"])
    if args.workers == 1:
        rows = [run(t) for t in tasks]
    else:
        with ProcessPoolExecutor(args.workers) as pool:
            rows = list(pool.map(run, tasks, chunksize=4))
    bad = [r for r in rows if r["status"] != "ok" or r["solver_timeout"]]
    assert not bad, bad[:3]
    rows.sort(key=lambda r: (r["instance"], r["condition"], r["method"]))
    with (HERE / "results" / f"{args.batch}.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, KEEP, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    print(args.batch, len(rows), "runs, all verified")
