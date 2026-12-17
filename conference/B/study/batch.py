"""Freeze a study manifest and run isolated, resumable paired jobs."""
import argparse
import fcntl
import importlib.metadata
import json
import os
import platform
import subprocess
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from experiment import PACKER, POLICIES, digest, file_sha, run

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = Path(__file__).resolve()


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def write_json(path, data):
    temp = path.with_suffix(path.suffix + ".tmp")
    with temp.open("w") as file:
        json.dump(data, file, sort_keys=True, indent=2)
        file.write("\n")
        file.flush()
        os.fsync(file.fileno())
    temp.replace(path)


def provenance():
    source_files = sorted(Path("harvest/src/harvest").rglob("*.py")) + [
        Path("study") / name for name in ("batch.py", "baseline.py", "experiment.py", "make_inputs.py")
    ]
    versions = {d.metadata["Name"]: d.version for d in importlib.metadata.distributions()}
    return {
        "harvest_commit": subprocess.check_output(["git", "-C", "harvest", "rev-parse", "HEAD"], text=True).strip(),
        "code_sha256": digest({str(path): file_sha(path) for path in source_files}),
        "lock_sha256": file_sha(Path("requirements.lock")),
        "python": platform.python_version(),
        "os": platform.platform(),
        "packages": versions,
        "pythonhashseed": os.environ.get("PYTHONHASHSEED"),
    }


def freeze(args):
    cases = json.loads(args.cases.read_text())
    if args.timing < 0 or args.timeout <= 0 or args.budget <= 0 or not cases:
        raise ValueError("Invalid run budget or empty case list")
    if len({case["pair_id"] for case in cases}) != len(cases):
        raise ValueError("Duplicate pair IDs")
    environment = provenance()
    if environment["pythonhashseed"] != "0":
        raise ValueError("Set PYTHONHASHSEED=0 before freezing the manifest")
    manifest = {
        "schema_version": 1,
        "stage": args.stage,
        "frozen_utc": utc_now(),
        "environment": environment,
        "packer": PACKER,
        "pcb": {"fix_clifford": False},
        "cases": cases,
        "seeds": {
            "hash": 0,
            "router": None,
            "qaoa_graph": 10, "transpiler": 17,
            "benchmark_parameters": "MQT Bench parameter RNG seed 10; replay uses serialized QPY",
        },
        "timeout_seconds": args.timeout,
        "batch_budget_seconds": args.budget,
        "workers": 1,
        "timing_repetitions": args.timing,
        "timing_scope": "QPY load, PCB conversion, DAG/layout/factory preparation and Harvest scheduling",
    }
    manifest["manifest_id"] = digest(manifest)
    args.manifest.parent.mkdir(parents=True, exist_ok=True)
    with args.manifest.open("x") as file:
        json.dump(manifest, file, indent=2, sort_keys=True)
        file.write("\n")
    print(f"Frozen {len(cases)} pairs in {args.manifest} ({manifest['manifest_id'][:12]})")


def jobs(manifest):
    cases = manifest["cases"]
    for instrumentation, repetitions in [
        ("diagnostic", 1), ("timing", manifest["timing_repetitions"]),
    ]:
        for repetition in range(repetitions):
            for index, case in enumerate(cases):
                order = POLICIES if (index + repetition) % 2 == 0 else POLICIES[::-1]
                for policy in order:
                    setting = {
                        "pair_id": case["pair_id"], "policy": policy,
                        "instrumentation": instrumentation, "repetition": repetition,
                    }
                    setting["run_id"] = digest([manifest["manifest_id"], setting])[:24]
                    yield case, setting


def child(args):
    manifest = json.loads(args.manifest.read_text())
    case, setting = next((c, s) for c, s in jobs(manifest) if s["run_id"] == args.run_id)
    try:
        record = run(case, setting["policy"], setting["instrumentation"])
    except Exception as error:
        import traceback
        traceback.print_exc()
        record = {"status": "error", "makespan": None, "error": str(error)}
    write_json(args.output, record)


def verify_manifest(manifest):
    manifest_id = manifest["manifest_id"]
    if manifest_id != digest({key: value for key, value in manifest.items() if key != "manifest_id"}):
        raise ValueError("Manifest changed after freeze")
    if manifest["environment"] != provenance():
        raise ValueError("Code or environment changed after freeze")
    for case in manifest["cases"]:
        if file_sha(Path(case["input"])) != case["identity"]["input_sha256"]:
            raise ValueError(f"Input hash changed: {case['input']}")


def execute(args):
    manifest = json.loads(args.manifest.read_text())
    verify_manifest(manifest)
    args.output.mkdir(parents=True, exist_ok=True)
    with (args.output / "batch.lock").open("a") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        execute_locked(args, manifest)


def execute_locked(args, manifest):
    all_jobs = list(jobs(manifest))
    run_root = args.output / "runs"
    run_root.mkdir(exist_ok=True)
    progress_path = args.output / "progress.json"
    manifest_copy = args.output / "manifest.json"
    if manifest_copy.exists():
        if json.loads(manifest_copy.read_text()) != manifest:
            raise ValueError("Output directory already belongs to a different manifest")
    else:
        write_json(manifest_copy, manifest)

    started = time.monotonic()
    previous_seconds = 0.0
    if progress_path.exists():
        previous_seconds = json.loads(progress_path.read_text())["budget_seconds_used"]
    status = Checkpoints(run_root, all_jobs)

    def progress(state):
        counts = status.counts()
        write_json(progress_path, {
            "state": state, "manifest_id": manifest["manifest_id"], "updated_utc": utc_now(),
            "planned": len(all_jobs), "recorded": sum(counts.values()), "statuses": counts,
            "budget_seconds_used": round(previous_seconds + time.monotonic() - started, 3),
        })

    progress("running")
    for case, setting in all_jobs:
        if status.skip(setting, args.retry_failed):
            continue
        remaining = manifest["batch_budget_seconds"] - (previous_seconds + time.monotonic() - started)
        if remaining < manifest["timeout_seconds"]:
            progress("budget_exhausted")
            return
        folder = run_root / setting["run_id"]
        folder.mkdir(exist_ok=True)
        attempts = sorted(folder.glob("attempt-*"))
        attempt_number = len(attempts) + 1
        attempt = folder / f"attempt-{attempt_number:03d}"
        attempt.mkdir()
        for previous in attempts:
            if not (previous / "record.json").exists():
                write_json(previous / "record.json", {"status": "interrupted", "makespan": None})
        child_result = attempt / "worker.json"
        command = [sys.executable, str(SCRIPT), "worker", str(manifest_copy.resolve()),
                   setting["run_id"], str(child_result.resolve())]
        write_json(attempt / "invocation.json", {
            "command": command, "cwd": str(ROOT), "started_utc": utc_now(),
            "timeout_seconds": manifest["timeout_seconds"],
        })
        begin = time.monotonic()
        with (attempt / "run.log").open("w") as log:
            try:
                completed = subprocess.run(command, stdout=log, stderr=subprocess.STDOUT,
                                           cwd=ROOT, timeout=manifest["timeout_seconds"], check=False)
                if completed.returncode == 0 and child_result.exists():
                    record = json.loads(child_result.read_text())
                else:
                    record = {"status": "error", "makespan": None,
                              "error": f"Worker exited {completed.returncode} or did not write a record"}
            except subprocess.TimeoutExpired:
                record = {"status": "timeout", "makespan": None,
                          "error": f"Exceeded {manifest['timeout_seconds']} seconds"}
        record.update({
            **setting, "family": case["family"], "size": case["size"], "layout": case["layout"],
            "cooldown": case["cooldown"], "attempt": attempt_number,
            "manifest_id": manifest["manifest_id"], "finished_utc": utc_now(),
            "process_elapsed_seconds": time.monotonic() - begin,
        })
        write_json(attempt / "record.json", record)
        child_result.unlink(missing_ok=True)
        write_json(folder / "result.json", record)
        status.records[setting["run_id"]] = record
        progress("running")
        print(setting["pair_id"], setting["instrumentation"], setting["policy"],
              record["status"], record["makespan"], flush=True)
        if record["status"] == "invalid":
            progress("invalid_schedule")
            return
    progress("finished")


class Checkpoints:
    """Read checkpoints once, then maintain the batch's progress counts."""
    def __init__(self, root, all_jobs):
        self.records = {}
        for _, setting in all_jobs:
            key = setting["run_id"]
            folder = root / key
            path = folder / "result.json"
            attempts = sorted(folder.glob("attempt-*/record.json"))
            if attempts and (not path.exists() or attempts[-1].stat().st_mtime > path.stat().st_mtime):
                record = json.loads(attempts[-1].read_text())
                if record.get("run_id") == key:
                    write_json(path, record)
            if path.exists():
                self.records[key] = json.loads(path.read_text())

    def counts(self):
        return dict(Counter(record["status"] for record in self.records.values()))

    def skip(self, setting, retry_failed):
        record = self.records.get(setting["run_id"])
        return record is not None and (record["status"] == "complete" or not retry_failed)


def main():
    os.chdir(ROOT)
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(required=True)
    generate = actions.add_parser("freeze")
    generate.add_argument("stage")
    generate.add_argument("cases", type=Path)
    generate.add_argument("manifest", type=Path)
    generate.add_argument("--timeout", type=int, default=90)
    generate.add_argument("--budget", type=int, default=8 * 3600)
    generate.add_argument("--timing", type=int, default=0)
    generate.set_defaults(handler=freeze)
    batch = actions.add_parser("execute")
    batch.add_argument("manifest", type=Path)
    batch.add_argument("output", type=Path)
    batch.add_argument("--retry-failed", action="store_true")
    batch.set_defaults(handler=execute)
    worker = actions.add_parser("worker")
    worker.add_argument("manifest", type=Path)
    worker.add_argument("run_id")
    worker.add_argument("output", type=Path)
    worker.set_defaults(handler=child)
    args = parser.parse_args()
    args.handler(args)


if __name__ == "__main__":
    main()
