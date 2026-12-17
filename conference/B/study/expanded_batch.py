"""Run the frozen expansion with bounded local workers and compressed diagnostic records."""
import argparse
import fcntl
import gzip
import json
import multiprocessing as mp
import os
import time
import traceback
from collections import Counter, deque
from itertools import product
from multiprocessing.connection import wait
from pathlib import Path

from batch import jobs, provenance, utc_now, verify_manifest, write_json
from expanded_inputs import BASIS, FAMILIES, ROOT, SEEDED, condition, materialize
from experiment import PACKER, digest, file_sha, run
from verify_replay import verify_trace

SOURCES = ["expanded_inputs.py", "expanded_batch.py", "verify_replay.py"]
THREAD_VARS = ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "RAYON_NUM_THREADS",
               "VECLIB_MAXIMUM_THREADS")


def extra_provenance():
    return {"sources": {name: file_sha(Path(__file__).with_name(name)) for name in SOURCES},
            "thread_limits": {key: os.environ.get(key) for key in THREAD_VARS}}


def freeze(args):
    if args.manifest.exists():
        raise FileExistsError(args.manifest)
    if os.environ.get("PYTHONHASHSEED") != "0":
        raise ValueError("Use PYTHONHASHSEED=0 with the frozen inputs")
    if min(args.seeds, args.workers, args.timeout, args.budget) <= 0:
        raise ValueError("Counts and time limits must be positive")
    seen, cases = {}, []
    for width in args.widths:
        for family in FAMILIES:
            count = args.seeds if family in SEEDED else 1
            for index in range(count):
                seed = (100000 * (1 + SEEDED.index(family)) + width * 100 + index
                        if family in SEEDED else None)
                instance = materialize(args.manifest.parent / "inputs", family, width, seed)
                conditions = [condition(instance, layout, cooldown)
                              for layout, cooldown in product(("compact", "spaced"), (None, 5))]
                structure = conditions[0]["structural_sha256"]
                if structure in seen:
                    raise ValueError(f"Duplicate PCB structure: {seen[structure]} and {instance['instance']}")
                seen[structure] = instance["instance"]
                if len({case["identity"]["dag_sha256"] for case in conditions}) != 1:
                    raise ValueError("DAG changed between layout conditions")
                cases.extend(conditions)
        print(width, "qubits,", len(seen), "distinct PCB inputs so far", flush=True)
    manifest = {
        "stage": "expanded", "schema_version": 2, "environment": provenance(),
        "expansion": extra_provenance(), "frozen_utc": utc_now(), "packer": PACKER,
        "cases": cases, "workers": args.workers, "batch_budget_seconds": args.budget,
        "timeout_seconds": args.timeout, "timing_repetitions": 0,
        "instrumentation": "diagnostic", "policies": ["congestion", "criticality"],
        "supply": "three top ports; unlimited or initially full with cooldown 5",
        "pcb": {"fix_clifford": False, "mqt_basis": BASIS, "optimization_level": 1},
        "seeds": {"qaoa": "100000+100*width+index, Max-Cut graph, two repetitions",
                  "harvest_random": "200000+100*width+index, gate and wire sampling, depth=width",
                  "per_seeded_family_width": args.seeds, "other_families": "one circuit per width",
                  "mqt_parameters": 10, "transpiler": 17, "hash": 0, "router": None},
        "statistics": "equal weight per paired condition; also equal weight per family-width cell",
        "stop": "stop on invalid schedule; unstarted jobs remain missing at budget exhaustion",
        "pilot_sha256": file_sha(ROOT / "pilot/progress.json"),
    }
    manifest["manifest_id"] = digest(manifest)
    write_json(args.manifest, manifest)
    print("Frozen", len(seen), "circuits,", len(cases), "pairs,", manifest["manifest_id"])


def do_run(case, setting, attempt):
    result = run(case, setting["policy"], setting["instrumentation"])
    if result["status"] == "complete":
        try:
            verify_trace(result, setting["policy"])
        except Exception as exc:
            result.update(status="invalid", error=str(exc), makespan=None)
    result.update(setting)
    raw = attempt / "raw.json.gz"
    temp = attempt / "raw.json.gz.tmp"
    with gzip.open(temp, "wt", compresslevel=1) as file:
        json.dump(result, file, separators=(",", ":"), allow_nan=False)
    temp.replace(raw)
    summary = {key: value for key, value in result.items() if not isinstance(value, (list, dict))}
    summary["raw_sha256"] = file_sha(raw)
    summary["raw_bytes"] = raw.stat().st_size
    return summary


def worker(pipe):
    # Every task builds a fresh circuit, processor, layout, router history and factory.
    while True:
        request = pipe.recv()
        if request is None:
            return
        case, setting, attempt = request
        try:
            row = do_run(case, setting, attempt)
        except Exception as exc:
            (attempt / "traceback.log").write_text(traceback.format_exc())
            row = {"status": "error", "error": str(exc), "makespan": None}
        pipe.send(row)


def start_worker():
    context = mp.get_context("spawn")
    parent, child = context.Pipe()
    process = context.Process(target=worker, args=(child,), daemon=True)
    process.start()
    child.close()
    return process, parent


def stop_worker(process, pipe):
    if process.is_alive():
        process.terminate()
    process.join(timeout=3)
    if process.is_alive():
        process.kill()
        process.join()
    pipe.close()


def previous_result(folder, setting, manifest_id):
    attempts = sorted(folder.glob("attempt-*"))
    for attempt in reversed(attempts):
        path = attempt / "record.json"
        if not path.exists():
            write_json(path, {**setting, "manifest_id": manifest_id, "attempt": int(attempt.name[8:]),
                              "status": "interrupted", "makespan": None})
            continue
        record = json.loads(path.read_text())
        if record["manifest_id"] != manifest_id or any(record[k] != v for k, v in setting.items()):
            raise ValueError(f"Stale checkpoint at {path}")
        if record["status"] == "interrupted":
            continue
        if record.get("raw_sha256") and file_sha(attempt / "raw.json.gz") != record["raw_sha256"]:
            raise ValueError(f"Damaged checkpoint at {path}")
        return record
    return None


def execute(args):
    manifest = json.loads(args.manifest.read_text())
    verify_manifest(manifest)
    if extra_provenance() != manifest["expansion"]:
        raise ValueError("Expanded runner or thread settings differ from manifest")
    output = args.manifest.parent
    with (output / "batch.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        execute_locked(output, manifest, args.retry_failed)


def execute_locked(output, manifest, retry_failed):
    progress = output / "progress.json"
    manifest_id = manifest["manifest_id"]
    previous = json.loads(progress.read_text()) if progress.exists() else {}
    if previous and previous["manifest_id"] != manifest_id:
        raise ValueError("Progress belongs to another batch")
    elapsed = previous.get("budget_seconds_used", 0)
    start = time.monotonic()
    pending, counts = deque(), Counter()
    for case, setting in jobs(manifest):
        folder = output / "runs" / setting["run_id"]
        record = previous_result(folder, setting, manifest_id)
        if record and record["status"] == "invalid":
            raise ValueError(f"Invalid schedule at {folder}")
        if record and (record["status"] == "complete" or not retry_failed):
            counts[record["status"]] += 1
        else:
            pending.append((case, setting, folder))
    total = len(pending) + sum(counts.values())
    pool, active = {}, {}
    timeout = manifest["timeout_seconds"]

    def used():
        return elapsed + time.monotonic() - start

    def update(state):
        write_json(progress, {"manifest_id": manifest_id, "planned": total,
                              "recorded": sum(counts.values()), "statuses": dict(counts),
                              "active": [item[1]["run_id"] for item in active.values()],
                              "state": state, "updated_utc": utc_now(), "budget_seconds_used": round(used(), 3)})

    update("running")
    try:
        while pending or active:
            for slot in range(manifest["workers"]):
                if slot in active or not pending:
                    continue
                if used() + timeout > manifest["batch_budget_seconds"]:
                    break
                if slot not in pool:
                    pool[slot] = start_worker()
                process, pipe = pool[slot]
                case, setting, folder = pending.popleft()
                attempt = folder / f"attempt-{len(list(folder.glob('attempt-*'))) + 1:03d}"
                attempt.mkdir(parents=True)
                write_json(attempt / "invocation.json", {**setting, "started_utc": utc_now(),
                           "timeout_seconds": timeout, "pid": process.pid, "manifest_id": manifest_id})
                active[slot] = (case, setting, attempt, time.monotonic())
                pipe.send((case, setting, attempt))
            if not active:
                update("budget_exhausted")
                return
            remaining = min(timeout - (time.monotonic() - item[3]) for item in active.values())
            ready = wait([pool[slot][1] for slot in active], timeout=max(0, min(10, remaining)))
            for slot, (case, setting, attempt, begin) in list(active.items()):
                process, pipe = pool[slot]
                if pipe in ready:
                    try:
                        row = pipe.recv()
                    except (EOFError, OSError) as exc:
                        row = {"status": "error", "error": f"worker exit {process.exitcode}: {exc}",
                               "makespan": None}
                        stop_worker(*pool.pop(slot))
                elif time.monotonic() - begin >= timeout:
                    stop_worker(*pool.pop(slot))
                    row = {"status": "timeout", "error": f"run exceeded {timeout}s", "makespan": None}
                else:
                    continue
                row.update(setting)
                row.update(manifest_id=manifest_id, attempt=int(attempt.name[8:]),
                           finished_utc=utc_now(), worker_seconds=time.monotonic() - begin)
                write_json(attempt / "record.json", row)
                counts[row["status"]] += 1
                del active[slot]
                if row["status"] == "invalid":
                    update("invalid_schedule")
                    raise RuntimeError(f"Invalid schedule at {attempt}")
            update("running")
        update("finished")
    except KeyboardInterrupt:
        update("interrupted")
        raise
    finally:
        for process, pipe in pool.values():
            stop_worker(process, pipe)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(required=True)
    create = actions.add_parser("freeze")
    create.add_argument("manifest", type=Path)
    create.add_argument("--widths", nargs="+", type=int, required=True)
    create.add_argument("--seeds", type=int, required=True)
    create.add_argument("--workers", type=int, required=True)
    create.add_argument("--timeout", type=int, required=True)
    create.add_argument("--budget", type=int, default=28800)
    create.set_defaults(handler=freeze)
    batch = actions.add_parser("execute")
    batch.add_argument("manifest", type=Path)
    batch.add_argument("--retry-failed", action="store_true")
    batch.set_defaults(handler=execute)
    args = parser.parse_args()
    args.handler(args)


if __name__ == "__main__":
    main()
