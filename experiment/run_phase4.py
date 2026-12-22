"""PLAN_UPSTREAM_V2_1 Phase 4: side experiments, single-process compile timing, and three traced cases.

    PYTHONHASHSEED=0 ../.venv/bin/python run_phase4.py ablation --workers 8
    PYTHONHASHSEED=0 ../.venv/bin/python run_phase4.py timing        (one task at a time; keep the machine idle)
    PYTHONHASHSEED=0 ../.venv/bin/python run_phase4.py cases
    PYTHONHASHSEED=0 ../.venv/bin/python run_phase4.py pmax --workers 8   (NOT in the plan; see pmax_extra_tasks)

Uses the frozen scheduler, verifier and runner unchanged.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
from collections import defaultdict
from typing import Any, Dict, List

from run_v21 import CIRCUITS, CONDITIONS, FREEZE_PATH, OUT_DIR, code_state, load_dag, make_processor, run_batch, task
from scheduler_v2 import METHODS_V21, run_scheduler
from verify_schedule import verify_schedule

CIRCUITS8 = (
    "qaoa-20-s102000", "qaoa-32-s103200", "qaoa-40-s104000", "qft-32", "qft-40",
    "harvest_random-20-s202000", "harvest_random-32-s203200", "vqe_su2-32",
)
CONDS3 = ("C3", "C6", "R1")
# Largest member of each family among the eight representative circuits.
TIMING4 = ("qaoa-40-s104000", "qft-40", "harvest_random-32-s203200", "vqe_su2-32")


def ablation_tasks() -> List[Dict[str, Any]]:
    grid = [(i, c) for i in CIRCUITS8 for c in CONDS3]
    objective = [task("W", i, c, m, k_route_override=3) for i, c in grid for m in ("U-S0", "U-S2")]
    selection = [task("W", i, c, "U-M1", selector="greedy") for i, c in grid]
    routes = [task("W", i, c, "U-M1", k_route_override=k) for i, c in grid for k in (2, 5)]
    ports = [task("W", i, c, "U-M1", p_max=p) for i, c in grid if c != "C3" for p in (2, 3, 6)]
    assert [len(x) for x in (objective, selection, routes, ports)] == [48, 24, 48, 48]
    tasks = objective + selection + routes + ports
    return sorted(tasks, key=lambda t: -CIRCUITS[t["instance"]]["a1_ops"] * (t["options"].get("k_route_override") or 3))


def timing_tasks() -> List[Dict[str, Any]]:
    tasks = [task("W", i, c, m) for i in TIMING4 for c in CONDS3 for m in METHODS_V21]
    assert len(tasks) == 72
    return tasks


def pmax_extra_tasks() -> List[Dict[str, Any]]:
    """UNPLANNED, exploratory. Phase 4 showed U-M1 is sensitive to P_max, so G-CP gets the same sweep.

    P_max caps the two methods differently: G-CP tries the nearest ports still free, U-M1 a list fixed per op.
    On C6 P=6 is every port. On R1 both also run at P=12, and G-CP with no cap (P=100 > 56 ports).
    """
    tasks = [task("W", i, c, "G-CP", p_max=p) for i in CIRCUITS8 for c in ("C6", "R1") for p in (2, 3, 6)]
    tasks += [task("W", i, "R1", m, p_max=12) for i in CIRCUITS8 for m in ("G-CP", "U-M1")]
    tasks += [task("W", i, "R1", "G-CP", p_max=100) for i in CIRCUITS8]
    assert len(tasks) == 72
    return sorted(tasks, key=lambda t: (t["method"] != "U-M1", -CIRCUITS[t["instance"]]["a1_ops"]))


def trace(instance: str, condition: str, method: str) -> Dict[str, Any]:
    """Re-run one deterministic schedule and record every step's queue, ports and routes."""
    dep = load_dag(instance, "W")
    proc, mu = make_processor(condition, CIRCUITS[instance]["width"])
    results, stats = run_scheduler(dep, proc, method)
    verify_schedule(dep, proc, results, cooldown=mu, declared_makespan=stats["makespan"])
    by_step: Dict[int, List[Dict[str, Any]]] = defaultdict(list)
    for r in results:
        by_step[r["time_step"]].append(r)
    done: set = set()
    steps = []
    for t in range(stats["makespan"]):
        ready = [i for i in range(dep.num_ops) if i not in done and all(p in done for p in dep.preds[i])]
        ran = sorted(by_step.get(t, []), key=lambda r: r["op_id"])
        ran_ids = {r["op_id"] for r in ran}
        steps.append({
            "t": t, "ready": len(ready), "ran": len(ran), "top_cp": max(dep.cp[i] for i in ready),
            "ran_top_cp": any(dep.cp[i] == max(dep.cp[j] for j in ready) for i in ran_ids),
            "deferred": [i for i in ready if i not in ran_ids],
            "ops": [{
                "op": r["op_id"], "cp": dep.cp[r["op_id"]], "qubits": r["qubits"], "port": r["magic_terminal"],
                "cells": sorted(n for n in r["steiner_nodes"] if isinstance(n, tuple)), "route_rank": r["route_rank"],
            } for r in ran],
        })
        done |= ran_ids
    return {"instance": instance, "condition": condition, "method": method, "makespan": stats["makespan"],
            "num_ops": dep.num_ops, "ports": len(proc.magic_terminals), "steps": steps}


def pick_cases(rows: List[Dict[str, str]]) -> List[Dict[str, Any]]:
    """Fixed rule from the plan: biggest win and biggest loss against G-CP, biggest win against F-M1."""
    ms = {(r["instance"], r["condition"], r["method"]): int(r["makespan"]) for r in rows}
    pairs = sorted((i, c) for i in CIRCUITS for c in CONDITIONS)
    ratio = lambda other: {p: ms[(*p, "U-M1")] / ms[(*p, other)] for p in pairs}
    g, f = ratio("G-CP"), ratio("F-M1")
    chosen = [("max_win_vs_gcp", "G-CP", min(pairs, key=g.get)), ("max_loss_vs_gcp", "G-CP", max(pairs, key=g.get)),
              ("max_win_vs_fm1", "F-M1", min(pairs, key=f.get))]
    return [{"case": n, "other": o, "instance": p[0], "condition": p[1], "U-M1": ms[(*p, "U-M1")], "other_makespan": ms[(*p, o)]}
            for n, o, p in chosen]


def run_cases() -> None:
    with (OUT_DIR / "main.csv").open(newline="") as f:
        cases = pick_cases(list(csv.DictReader(f)))
    for c in cases:
        a, b = (trace(c["instance"], c["condition"], m) for m in ("U-M1", c["other"]))
        if (a["makespan"], b["makespan"]) != (c["U-M1"], c["other_makespan"]):
            raise RuntimeError(f"Trace does not reproduce main.csv: {c}")
        key = lambda s: [(o["op"], o["port"], o["cells"]) for o in s["ops"]]
        c["first_different_step"] = next(t for t, (x, y) in enumerate(zip(a["steps"], b["steps"])) if key(x) != key(y))
        path = OUT_DIR / f"case_{c['case']}.json"
        path.write_text(json.dumps({**c, "traces": {"U-M1": a, c["other"]: b}}) + "\n")
        print(json.dumps(c, ensure_ascii=False), "->", path.name)


def main() -> None:
    if os.environ.get("PYTHONHASHSEED") != "0":
        raise SystemExit("PYTHONHASHSEED=0 is required")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("part", choices=("ablation", "timing", "cases", "pmax"))
    ap.add_argument("--workers", type=int, default=4)
    args = ap.parse_args()
    code_hash = code_state()["code_hash"]
    if json.loads(FREEZE_PATH.read_text())["code_hash"] != code_hash:
        raise SystemExit("Code, inputs or packages differ from freeze_v21.json (see plan section 0.1)")
    if args.part == "cases":
        run_cases()
        return
    if args.part == "timing":
        print("load average before timing:", os.getloadavg(), flush=True)
        rows = run_batch("p4_timing", timing_tasks(), OUT_DIR, 1, code_hash)
        print("load average after timing:", os.getloadavg(), flush=True)
    elif args.part == "pmax":
        rows = run_batch("p4_pmax_extra", pmax_extra_tasks(), OUT_DIR, args.workers, code_hash)
    else:
        rows = run_batch("p4_ablation", ablation_tasks(), OUT_DIR, args.workers, code_hash)
    if any(r["status"] != "ok" for r in rows):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
