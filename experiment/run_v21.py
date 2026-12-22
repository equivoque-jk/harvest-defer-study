"""PLAN_UPSTREAM_V2_1 runner: six conditions, checkpoint/resume, and a freeze check.

    PYTHONHASHSEED=0 ../.venv/bin/python run_v21.py <batch> [--workers N]

Batches: tie, cost (Phase 2.1) | main (2,016 runs), s1 (288 runs) (Phase 3) | freeze (write freeze_v21.json)
Phase 3 batches refuse to start unless the current code matches freeze_v21.json.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import platform
import sys
import traceback
from concurrent.futures import ProcessPoolExecutor, as_completed
from importlib.metadata import version
from pathlib import Path
from time import perf_counter
from typing import Any, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parent
HARVEST_SRC = ROOT.parent / "harvest" / "src"
for _p in (str(ROOT), str(HARVEST_SRC)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from qiskit import qpy  # noqa: E402

from dag_utils import build_anticomm_a2_dag, build_wire_dag, remove_identities  # noqa: E402
from harvest.compilation.pauli_block_conversion import convert_to_PCB  # noqa: E402
from harvest.layout.presets import (  # noqa: E402
    nxm_fixed_magic_count_layout_single_qubits,
    nxm_fixed_magic_count_layout_single_qubits_large_spacing,
    nxm_ring_layout_single_qubits,
)
from harvest.routing.processor import DAGProcessor  # noqa: E402
from scheduler_v2 import METHODS_V21, run_scheduler  # noqa: E402
from verify_schedule import compute_metrics, verify_schedule  # noqa: E402

MANIFEST_PATH = ROOT / "manifest_v2_56.json"
INPUT_DIR = ROOT / "inputs"
OUT_DIR = ROOT / "results_v21"
FREEZE_PATH = ROOT / "freeze_v21.json"
RUN_CAP_SEC = 120.0  # operational budget: flagged, never killed
CODE_FILES = ("scheduler_v2.py", "dag_utils.py", "verify_schedule.py", "run_v21.py", "manifest_v2_56.json")

# condition -> (layout family, magic ports or None for ring, cooldown mu)
CONDITIONS: Dict[str, Tuple[str, Optional[int], int]] = {
    "C3": ("compact", 3, 1),
    "C6": ("compact", 6, 1),
    "C9": ("compact", 9, 1),
    "S3": ("spaced", 3, 1),
    "R1": ("ring", None, 1),
    "R15": ("ring", None, 15),
}
DAG_BUILDERS = {"W": build_wire_dag, "C": build_anticomm_a2_dag}

MANIFEST = json.loads(MANIFEST_PATH.read_text())
SHAPES = {int(k): tuple(v) for k, v in MANIFEST["shapes"].items()}
CIRCUITS = {c["instance"]: c for c in MANIFEST["circuits"]}
DESIGN_CIRCUITS = (
    "qaoa-32-s103200", "qaoa-40-s104000", "qft-32", "qft-40",
    "harvest_random-32-s203200", "vqe_su2-32", "qaoa-20-s102000",
)


def make_processor(condition: str, width: int) -> Tuple[DAGProcessor, int]:
    family, ports, mu = CONDITIONS[condition]
    rows, cols = SHAPES[width]
    if family == "compact":
        eng = nxm_fixed_magic_count_layout_single_qubits(rows, cols, ports, side="top")
    elif family == "spaced":
        eng = nxm_fixed_magic_count_layout_single_qubits_large_spacing(rows, cols, ports, side="top")
    else:
        eng = nxm_ring_layout_single_qubits(rows, cols)
    proc = DAGProcessor(rows, cols, layout_engine=eng, magic_prep_cycles=mu)
    if ports is not None and len(proc.magic_terminals) != ports:
        raise RuntimeError(f"{condition} at {width}q: expected {ports} ports, got {len(proc.magic_terminals)}")
    return proc, mu


def load_dag(instance: str, dag: str):
    with (INPUT_DIR / CIRCUITS[instance]["filename"]).open("rb") as f:
        qc, = qpy.load(f)
    pcb_a1, _, _ = remove_identities(convert_to_PCB(qc, fix_clifford=False, verbose=False))
    return DAG_BUILDERS[dag](pcb_a1)


def task(dag: str, instance: str, condition: str, method: str, **options: Any) -> Dict[str, Any]:
    return {"dag": dag, "instance": instance, "condition": condition, "method": method, "options": options}


def task_key(t: Dict[str, Any]) -> str:
    return json.dumps([t["dag"], t["instance"], t["condition"], t["method"], t["options"]], sort_keys=True)


def execute(t: Dict[str, Any]) -> Dict[str, Any]:
    """Run, verify and measure one task. Never raises: failures become status="failed" rows."""
    entry = CIRCUITS[t["instance"]]
    row: Dict[str, Any] = {
        "dag": t["dag"], "instance": t["instance"], "family": entry["family"], "width": entry["width"],
        "condition": t["condition"], "method": t["method"], "options": json.dumps(t["options"], sort_keys=True),
        "status": "ok", "error": "",
    }
    t0 = perf_counter()
    try:
        dep = load_dag(t["instance"], t["dag"])
        proc, mu = make_processor(t["condition"], entry["width"])
        results, stats = run_scheduler(dep, proc, t["method"], **t["options"])
        verify_schedule(dep, proc, results, cooldown=mu, declared_makespan=stats["makespan"])
        row.update(compute_metrics(dep, proc, results, cooldown=mu, makespan=stats["makespan"]))
        row.update({k: v for k, v in stats.items() if k not in row})
        row["solver_timeout"] = stats["timeout_feasible_count"] > 0 or stats["fallback_count"] > 0
        row["over_run_cap"] = stats["total_sec"] > RUN_CAP_SEC
    except Exception:  # noqa: BLE001 - every failure must be recorded, not lost
        row.update(status="failed", error=traceback.format_exc(limit=4))
    row["task_wall_sec"] = round(perf_counter() - t0, 3)
    return row


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def code_state() -> Dict[str, Any]:
    """Hash every file that can change a result, after checking inputs and HARVEST against the manifest."""
    files = {name: _sha(ROOT / name) for name in CODE_FILES}
    for rel, want in MANIFEST["harvest_src_sha256"].items():
        if _sha(ROOT.parent / rel) != want:
            raise RuntimeError(f"HARVEST source differs from manifest: {rel}")
    for c in MANIFEST["circuits"]:
        if _sha(INPUT_DIR / c["filename"]) != c["qpy_sha256"]:
            raise RuntimeError(f"Input differs from manifest: {c['filename']}")
    packages = {p: version(p) for p in ("scipy", "highspy", "numpy", "qiskit", "rustworkx")}
    packages["python"] = platform.python_version()
    blob = json.dumps({"files": files, "packages": packages}, sort_keys=True).encode()
    return {"code_hash": hashlib.sha256(blob).hexdigest(), "files": files, "packages": packages}


def s1_circuits() -> List[str]:
    out: List[str] = []
    for w in (12, 20):
        for fam in ("qaoa", "harvest_random", "qft", "vqe_su2", "qnn", "cdkm_ripple_carry_adder"):
            names = sorted(c for c, e in CIRCUITS.items() if e["family"] == fam and e["width"] == w)
            out += names[:2] if fam in ("qaoa", "harvest_random") else names[:1]
    return out


def build_batch(name: str) -> List[Dict[str, Any]]:
    if name == "main":
        tasks = [task("W", i, c, m) for i in CIRCUITS for c in CONDITIONS for m in METHODS_V21]
    elif name == "s1":
        tasks = [task("C", i, c, m) for i in s1_circuits() for c in ("C3", "C6", "R1") for m in METHODS_V21]
    elif name == "tie":
        # F-M1 equals U-M1 on R1, so F-M1 is measured where admission binds.
        tasks = [
            task("W", i, c, m, **({} if s is None else {"tie_shuffle_seed": s}))
            for i in ("qaoa-32-s103200", "qaoa-40-s104000", "qft-32", "vqe_su2-32")
            for m, conds in (("U-M1", ("C6", "R1")), ("F-M1", ("C3", "C6")))
            for c in conds
            for s in (None, 0, 1, 2, 3, 4)
        ]
    elif name == "cost":
        tasks = [task("W", "qft-40", c, m) for c in CONDITIONS for m in ("U-M1", "F-M1")]
        tasks += [task("C", "qft-20", "C6", m) for m in ("U-M1", "F-M1")]
    else:
        raise ValueError(f"Unknown batch: {name}")
    weight = {"U-M1": 10, "F-M1": 6}
    tasks.sort(key=lambda t: -CIRCUITS[t["instance"]]["a1_ops"] * weight.get(t["method"], 1))
    return tasks


# The cost batch answers "is it fast enough?" only; completion times are dropped so it cannot inform design.
COST_COLUMNS = (
    "dag", "instance", "family", "width", "condition", "method", "options", "status", "error", "code_hash", "key",
    "total_sec", "route_gen_sec", "milp_sec", "solver_timeout", "over_run_cap", "task_wall_sec",
)


def run_batch(name: str, tasks: List[Dict[str, Any]], out_dir: Path, workers: int, code_hash: str) -> List[Dict[str, Any]]:
    out_dir.mkdir(parents=True, exist_ok=True)
    log_path = out_dir / f"{name}.jsonl"
    done: Dict[str, Dict[str, Any]] = {}
    if log_path.exists():
        text = log_path.read_text()
        if text and not text.endswith("\n"):  # last write was cut off by an interruption
            text = text[: text.rfind("\n") + 1]
            log_path.write_text(text)
        for line in text.splitlines():
            row = json.loads(line)
            if row["code_hash"] != code_hash:
                raise RuntimeError(f"{log_path} was written by different code; move it aside before running again")
            done[row["key"]] = row
    pending = [t for t in tasks if done.get(task_key(t), {}).get("status") != "ok"]
    print(f"[{name}] {len(tasks)} tasks, {len(tasks) - len(pending)} already done, workers={workers}", flush=True)

    t0 = perf_counter()
    if pending:
        with log_path.open("a") as log, ProcessPoolExecutor(max_workers=workers) as ex:
            futs = {ex.submit(execute, t): t for t in pending}
            for n, fut in enumerate(as_completed(futs), 1):
                row = fut.result()
                row["key"], row["code_hash"] = task_key(futs[fut]), code_hash
                if name == "cost":
                    row = {k: row[k] for k in COST_COLUMNS if k in row}
                done[row["key"]] = row
                log.write(json.dumps(row) + "\n")
                log.flush()
                if row["status"] != "ok":
                    print(f"[{name}] FAILED {row['key']}\n{row['error']}", flush=True)
                if n % 50 == 0 or n == len(pending):
                    print(f"[{name}] {n}/{len(pending)} ({perf_counter() - t0:.0f}s)", flush=True)

    rows = [done[k] for k in sorted(task_key(t) for t in tasks)]
    fields: List[str] = []
    for r in rows:
        fields += [k for k in r if k not in fields]
    with (out_dir / f"{name}.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    bad = [r for r in rows if r["status"] != "ok"]
    print(
        f"[{name}] ok={len(rows) - len(bad)} failed={len(bad)} "
        f"solver_timeout={sum(bool(r.get('solver_timeout')) for r in rows)} "
        f"over_{RUN_CAP_SEC:.0f}s={sum(bool(r.get('over_run_cap')) for r in rows)} "
        f"max_run={max((r.get('total_sec', 0.0) for r in rows), default=0.0):.1f}s",
        flush=True,
    )
    return rows


def main() -> None:
    if os.environ.get("PYTHONHASHSEED") != "0":
        raise SystemExit("PYTHONHASHSEED=0 is required")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("batch", choices=("tie", "cost", "main", "s1", "freeze"))
    ap.add_argument("--workers", type=int, default=4)
    args = ap.parse_args()

    state = code_state()
    if args.batch == "freeze":
        FREEZE_PATH.write_text(json.dumps({"plan": "PLAN_UPSTREAM_V2_1", **state}, indent=2) + "\n")
        print(f"frozen: {state['code_hash']}")
        return
    if args.batch in ("main", "s1"):
        if not FREEZE_PATH.exists():
            raise SystemExit("Not frozen yet: run `run_v21.py freeze` after Phase 2.1 passes")
        if json.loads(FREEZE_PATH.read_text())["code_hash"] != state["code_hash"]:
            raise SystemExit("Code, inputs or packages differ from freeze_v21.json (see plan section 0.1)")
    rows = run_batch(args.batch, build_batch(args.batch), OUT_DIR, args.workers, state["code_hash"])
    if any(r["status"] != "ok" for r in rows):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
