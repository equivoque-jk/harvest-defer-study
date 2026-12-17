"""Experiment A: audit the original inputs, freeze exact-zero filtering, and run Harvest."""
import argparse
import csv
import gzip
import io
import json
import math
import os
from collections import Counter
from numbers import Real
from pathlib import Path

from qiskit import qpy
from qiskit.circuit.library import PauliEvolutionGate

import experiment
from batch import jobs, provenance, utc_now, verify_manifest, write_json
from expanded_batch import execute, extra_provenance
from experiment import PACKER, describe, digest, file_sha
from harvest.compilation.pauli_block_conversion import convert_to_PCB, create_dag
from verify_replay import check, read

BASE = Path("results/expanded/main")
ROOT = Path(os.environ.get("HARVEST_A_OUTPUT", "results/followup/A"))
BASE_ID = "1f8a9d08a216a76aedbea66a00d8ce94acf31c69b6d94e82f25b66730429f058"
PILOT = {"qft-12", "qaoa-12-s101200", "vqe_su2-12", "qnn-12"}
INPUT_FILES = ("preprocessing.csv", "operation_map.jsonl", "pcb_operations.jsonl.gz",
               "baseline_audit.json", "preserved_sha256.json")
RULE = "single Pauli term, finite real coefficient, finite numeric time exactly equal to zero"


def verified_baseline():
    manifest = read(BASE / "manifest.json")
    check(manifest["manifest_id"] == BASE_ID, "Wrong A0 manifest")
    verify_manifest(manifest)
    check(extra_provenance() == manifest["expansion"], "A0 environment or code changed")
    check(manifest["packer"] == PACKER, "Packer settings changed")
    return manifest


def verify_preservation():
    hashes = read(ROOT / "preserved_sha256.json")
    changed = [f for f, sha in hashes.items() if not Path(f).is_file() or file_sha(Path(f)) != sha]
    check(not changed, f"Protected files changed: {changed[:5]}")
    return len(hashes)


def audit_baseline(manifest):
    with (BASE / "runs.csv").open(newline="") as source:
        rows = {row["run_id"]: row for row in csv.DictReader(source)}
    with (BASE / "summary.csv").open(newline="") as source:
        pairs = {pair["pair_id"]: pair for pair in csv.DictReader(source)}
    check(len(pairs) == len(manifest["cases"]) == 1056 and len(rows) == 2112, "A0 coverage")
    outcome = Counter()
    for case, setting in jobs(manifest):
        row = rows[setting["run_id"]]
        folder = BASE / "runs" / setting["run_id"] / f"attempt-{int(row['attempt']):03d}"
        record = read(folder / "record.json")
        check(record["manifest_id"] == BASE_ID and all(record[k] == v for k, v in setting.items()),
              f"A0 record mismatch at {folder}")
        check(row["status"] == record["status"] == "complete" and record["completed"], "A0 incomplete")
        check(record["num_nodes_total"] == record["num_nodes_completed"] == case["identity"]["operations"],
              "A0 operation count")
        check(row["raw_sha256"] == record["raw_sha256"] == file_sha(folder / "raw.json.gz"),
              f"A0 raw hash mismatch at {folder}")
        for key in ("input_sha256", "dag_sha256", "layout_sha256"):
            check(row[key] == case["identity"][key], f"A0 {key} mismatch")
        pair = pairs[case["pair_id"]]
        check(record["makespan"] == int(row["makespan"]) == int(pair[setting["policy"] + "_steps"]),
              "A0 makespan mismatch")
        if setting["policy"] == "congestion":
            delta = int(pair["congestion_steps"]) - int(pair["criticality_steps"])
            outcome["improved" if delta > 0 else "worse" if delta < 0 else "equal"] += 1
    return {"verified_utc": utc_now(), "manifest_id": BASE_ID, "pairs": len(pairs),
            "completed_and_hash_verified": len(rows), "outcomes": outcome,
            "environment": manifest["environment"], "expansion": manifest["expansion"],
            "protected_files": verify_preservation()}


def remove_identities(pcb):
    """Preserve source occurrence order, returning a null destination for each exact zero."""
    filtered = pcb.copy_empty_like()
    destinations = []
    for index, item in enumerate(pcb.data):
        gate = item.operation
        if not isinstance(gate, PauliEvolutionGate) or not hasattr(gate.operator, "to_sparse_list"):
            raise ValueError(f"Unexpected PCB operation at {index}")
        terms = gate.operator.to_sparse_list()
        if len(terms) != 1 or len(gate.params) != 1:
            raise ValueError(f"Expected a single Pauli term at {index}")
        coeff = complex(terms[0][2])
        angle = gate.params[0]
        if coeff.imag or not math.isfinite(coeff.real):
            raise ValueError(f"Non-real or non-finite coefficient at {index}")
        if not isinstance(angle, Real) or not math.isfinite(angle):
            raise ValueError(f"Unresolved or non-finite time at {index}")
        if angle == 0:
            destinations.append(None)
        else:
            destinations.append(len(filtered.data))
            filtered.append(gate, item.qubits, item.clbits)
    return filtered, destinations


def convert_a1(circuit, *, fix_clifford, verbose):
    pcb = convert_to_PCB(circuit, fix_clifford=fix_clifford, verbose=verbose)
    return remove_identities(pcb)[0]


def compare_occurrences(before, after, mapping):
    check(len(mapping) == len(before), "Source map length")
    last = {}
    next_index = 0
    for op, destination in zip(before, mapping):
        if destination is None:
            check(float(op["parameters"][0]) == 0, "Deleted a nonzero rotation")
            continue
        check(destination == next_index, "Occurrence order changed")
        new = after[destination]
        for field in ("gate", "qubits", "clbits", "parameters", "pauli", "needs_magic"):
            check(op[field] == new[field], f"Modified {field} of op {op['id']}")
        check(float(new["parameters"][0]) != 0, "Retained an exact zero")
        preds = sorted({last[q] for q in new["qubits"] if q in last})
        check(preds == new["predecessors"], "Wire order after filtering")
        last.update(dict.fromkeys(new["qubits"], destination))
        next_index += 1
    check(next_index == len(after), "A1 mapping length")


def scan():
    if any((ROOT / name).exists() for name in ("manifest.json", "pilot/manifest.json")):
        raise FileExistsError("A manifest is frozen. Use execute to resume, or a fresh HARVEST_A_OUTPUT.")
    if not (ROOT / "preserved_sha256.json").exists():
        ROOT.mkdir(exist_ok=False, parents=True)
        protected = [p for p in Path().iterdir() if p.is_file() and not p.name.startswith(".")]
        for name in ("results", "reports", "study", "harvest/src/harvest", "docs", "plans", "inputs"):
            protected.extend(p for p in Path(name).rglob("*") if p.is_file() and
                             "followup" not in p.parts and "__pycache__" not in p.parts
                             and not p.name.startswith("."))
        write_json(ROOT / "preserved_sha256.json", {str(p): file_sha(p) for p in sorted(protected)})
    manifest = verified_baseline()
    audit = audit_baseline(manifest)
    instances = {c["instance"]: c for c in manifest["cases"]}
    check(len(instances) == 264, "Wrong instance count")
    rows = []
    deleted = Counter()
    maps = ROOT / "operation_map.jsonl.tmp"
    export = ROOT / "pcb_operations.jsonl.gz.tmp"
    with maps.open("w") as output, io.TextIOWrapper(gzip.GzipFile(export, "wb", mtime=0)) as operations:
        for name, case in instances.items():
            dag, processor = experiment.prepare(case)
            before, _ = describe(dag, processor)
            metadata = case["identity"]
            check(digest([dag.num_qubits(), before]) == metadata["dag_sha256"], f"A0 DAG: {name}")
            with Path(case["input"]).open("rb") as file:
                qc, = qpy.load(file)
            pcb = convert_to_PCB(qc, fix_clifford=False, verbose=False)
            cleaned, mapping = remove_identities(pcb)
            after, _ = describe(create_dag(cleaned), processor)
            compare_occurrences(before, after, mapping)
            removed = [i for i, j in enumerate(mapping) if j is None]
            a1_hash = digest([qc.num_qubits, after])
            check(bool(removed) == (a1_hash != metadata["dag_sha256"]), "Unexpected DAG change")
            deleted[case["family"]] += len(removed)
            rows.append({"instance": name, "family": case["family"], "width": case["width"],
                         "seed": case["seed"], "input_sha256": metadata["input_sha256"],
                         "a0_operations": len(before), "removed": len(removed), "a1_operations": len(after),
                         "a0_dag_sha256": metadata["dag_sha256"], "a1_dag_sha256": a1_hash,
                         "a1_structural_sha256": digest([[op["qubits"], op["predecessors"], op["pauli"]]
                                                        for op in after])})
            output.write(json.dumps({"instance": name, "source_op_id_to_a1_op_id": mapping,
                                     "removed_source_op_ids": removed}, separators=(",", ":")) + "\n")
            operations.write(json.dumps({"instance": name, "width": qc.num_qubits, "dag_sha256": a1_hash,
                                         "operations": after}, separators=(",", ":")) + "\n")
    maps.replace(ROOT / "operation_map.jsonl")
    export.replace(ROOT / "pcb_operations.jsonl.gz")
    with (ROOT / "preprocessing.csv").open("w", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    audit.update(filter=RULE, instances=len(rows), changed=sum(r["removed"] > 0 for r in rows),
                 removed_by_family=deleted, original_operations=sum(r["a0_operations"] for r in rows),
                 filtered_operations=sum(r["a1_operations"] for r in rows), source_sha256=file_sha(Path(__file__)))
    write_json(ROOT / "baseline_audit.json", audit)
    print(audit["outcomes"], audit["changed"], deleted, audit["original_operations"], audit["filtered_operations"])


def input_fingerprint():
    return {name: file_sha(ROOT / name) for name in INPUT_FILES}


def freeze(args):
    baseline = verified_baseline()
    audit = read(ROOT / "baseline_audit.json")
    check(audit["source_sha256"] == file_sha(Path(__file__)), "Repeat scan with current code")
    with (ROOT / "preprocessing.csv").open() as file:
        inputs = {r["instance"]: r for r in csv.DictReader(file)}
    pilot = args.stage == "pilot"
    folder = ROOT / "pilot" if pilot else ROOT
    folder.mkdir(exist_ok=True)
    path = folder / "manifest.json"
    if path.exists():
        raise FileExistsError(path)
    if not pilot:
        validation = read(ROOT / "pilot/validation.json")
        pilot_manifest = read(ROOT / "pilot/manifest.json")
        verify_manifest(pilot_manifest)
        check(validation["passed"] and validation["manifest_id"] == pilot_manifest["manifest_id"]
              and pilot_manifest["preprocessing"] == input_fingerprint()
              and pilot_manifest["filter_code_sha256"] == file_sha(Path(__file__)),
              "Pilot must validate this exact version of the A1 inputs and code")
    check(min(args.workers, args.timeout, args.budget) > 0 and args.budget >= args.timeout,
          "Invalid worker count or time budget")
    cases = []
    for original in baseline["cases"]:
        if pilot and original["instance"] not in PILOT:
            continue
        row = inputs[original["instance"]]
        check(row["a0_dag_sha256"] == original["identity"]["dag_sha256"], "A0 mismatch")
        identity = {**original["identity"], "dag_sha256": row["a1_dag_sha256"],
                    "operations": int(row["a1_operations"])}
        cases.append({**original, "identity": identity, "removed": int(row["removed"]),
                      "structural_sha256": row["a1_structural_sha256"], "a0_dag_sha256": row["a0_dag_sha256"]})
    check(len(cases) == (16 if pilot else 1056), "Unexpected grid")
    m = {k: baseline[k] for k in ("schema_version", "packer", "policies", "supply", "seeds",
                                  "statistics", "instrumentation", "timing_repetitions", "stop")}
    m.update(stage=f"A1-{args.stage}", cases=cases, frozen_utc=utc_now(), environment=provenance(),
             expansion=extra_provenance(), a0_manifest_id=BASE_ID, preprocessing=input_fingerprint(),
             filter_code_sha256=file_sha(Path(__file__)), pcb={**baseline["pcb"], "filter": RULE},
             workers=1 if pilot else args.workers, timeout_seconds=args.timeout,
             batch_budget_seconds=args.budget, shared_abc_budget_seconds=28800)
    if not pilot:
        m["pilot_validation_sha256"] = file_sha(ROOT / "pilot/validation.json")
    m["manifest_id"] = digest(m)
    write_json(path, m)
    print(m["stage"], m["manifest_id"], len(cases), "pairs")


def run_frozen(args):
    args.manifest = (ROOT / "pilot" if args.stage == "pilot" else ROOT) / "manifest.json"
    m = read(args.manifest)
    check(m["stage"] == f"A1-{args.stage}" and m["a0_manifest_id"] == BASE_ID, "Wrong stage")
    check(m["filter_code_sha256"] == file_sha(Path(__file__)) and m["preprocessing"] == input_fingerprint(),
          "A1 preparation changed")
    execute(args)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(required=True)
    inspect = actions.add_parser("scan")
    inspect.set_defaults(handler=lambda args: scan())
    create = actions.add_parser("freeze")
    create.add_argument("stage", choices=("pilot", "main"))
    create.add_argument("--workers", type=int, default=6)
    create.add_argument("--timeout", type=int, default=480)
    create.add_argument("--budget", type=int, default=14400)
    create.set_defaults(handler=freeze)
    launch = actions.add_parser("execute")
    launch.add_argument("stage", choices=("pilot", "main"))
    launch.add_argument("--retry-failed", action="store_true")
    launch.set_defaults(handler=run_frozen)
    args = parser.parse_args()
    args.handler(args)


if __name__ == "__mp_main__":
    # Only this CLI's spawned workers use A1. The frozen A0 modules stay byte-identical.
    experiment.convert_to_PCB = convert_a1
elif __name__ == "__main__":
    main()
