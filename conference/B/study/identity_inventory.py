"""Audit A0 rotations against the frozen A1 occurrence map without scheduling."""
import csv
import gzip
import hashlib
import io
import json
import math
from collections import Counter, defaultdict
from pathlib import Path

from batch import jobs, verify_manifest, write_json
from experiment import digest, file_sha
from identity_batch import BASE, BASE_ID, ROOT, compare_occurrences, input_fingerprint
from verify_replay import check, read

COUNTS = ("a0_operations", "zero", "nonidentity_clifford", "other",
          "global_phase_nonzero", "a1_operations")
KEYS = ("instance", "family", "width", "seed")
DETAIL = (*KEYS, "source_op_id", "a1_op_id", "rotation_type", "global_phase_nonzero",
          "time", "coefficient", "theta", "k_pi_over_4", "pauli", "pauli_indices", "qubits")


def classify(op):
    """Equality is exact on stored floats. The zero test uses time alone."""
    check(op["gate"] == "PauliEvolution" and len(op["parameters"]) == len(op["pauli"]) == 1,
          "Expected a single Pauli evolution")
    label, indices, (a, imag) = op["pauli"][0]
    check(label and len(label) == len(indices) and set(label) <= set("XYZ"),
          "Empty or unsupported sparse Pauli")
    check(a and imag == 0 and math.isfinite(a), "Invalid Pauli coefficient")
    t = float(op["parameters"][0])
    theta = a * t
    check(math.isfinite(t) and math.isfinite(theta), "Nonfinite time or effective angle")
    if t == 0:
        return "zero", 0, theta, 0
    check(theta != 0, "Nonzero angle underflow")
    k = round(theta / (math.pi / 4))
    if theta != k * (math.pi / 4):
        return "other", 0, theta, None
    if k % 4 == 0:
        return "other", 1, theta, k
    return "nonidentity_clifford", 0, theta, k


def original(row, case, setting):
    folder = BASE / "runs" / setting["run_id"] / f"attempt-{int(row['attempt']):03d}"
    record = read(folder / "record.json")
    compressed = (folder / "raw.json.gz").read_bytes()
    check(hashlib.sha256(compressed).hexdigest() == row["raw_sha256"] == record["raw_sha256"],
          f"A0 checksum mismatch at {folder}")
    check(record["manifest_id"] == row["manifest_id"] == BASE_ID, "A0 provenance")
    raw = json.loads(gzip.decompress(compressed))
    check(all(raw[k] == record[k] == v for k, v in setting.items()), "A0 run identity")
    check(raw["status"] == record["status"] == row["status"] == "complete"
          and raw["completed"] and record["completed"], "Incomplete A0 run")
    ops = raw["operations"]
    check(raw["identity"] == case["identity"] and len(ops) == case["identity"]["operations"]
          and digest([case["width"], ops]) == case["identity"]["dag_sha256"], "A0 PCB identity")
    return ops


def inventory(pre, entry, pcb, row, case, setting, case1, writer):
    name = pre["instance"]
    check(name == entry["instance"] == pcb["instance"] == row["instance"] == case["instance"]
          == case1["instance"] and all(pre[k] == row[k] for k in KEYS), "Input key mismatch")
    check(case["identity"]["input_sha256"] == pre["input_sha256"] == case1["identity"]["input_sha256"]
          and case["identity"]["dag_sha256"] == pre["a0_dag_sha256"] == case1["a0_dag_sha256"],
          f"Input hashes: {name}")
    before = original(row, case, setting)
    after = pcb["operations"]
    check(int(pre["width"]) == pcb["width"] == case["width"] == case1["width"]
          and digest([pcb["width"], after]) == pcb["dag_sha256"] == pre["a1_dag_sha256"]
          == case1["identity"]["dag_sha256"], f"A1 PCB identity: {name}")
    mapping = entry["source_op_id_to_a1_op_id"]
    compare_occurrences(before, after, mapping)
    check([i for i, j in enumerate(mapping) if j is None] == entry["removed_source_op_ids"],
          f"Deletion list: {name}")
    counts = dict.fromkeys(COUNTS, 0)
    counts.update(a0_operations=len(before), a1_operations=len(after))
    for i, (op, j) in enumerate(zip(before, mapping, strict=True)):
        kind, phase, theta, k = classify(op)
        check(op["needs_magic"] and op["id"] == i and (kind == "zero") == (j is None)
              and (j is None or after[j]["id"] == j), f"Mapping: {name} occurrence {i}")
        label, indices, (a, _) = op["pauli"][0]
        check(a == 1, f"Unexpected coefficient: {name} occurrence {i}")
        counts[kind] += 1
        counts["global_phase_nonzero"] += phase
        writer.writerow([*(pre[key] for key in KEYS), i, j, kind, phase, op["parameters"][0], a,
                         theta, k, label, json.dumps(indices), json.dumps(op["qubits"])])
    check(len(before) == int(pre["a0_operations"]) == counts["zero"] + len(after)
          and len(after) == int(pre["a1_operations"]) == case1["identity"]["operations"]
          == counts["other"] + counts["nonidentity_clifford"]
          and counts["zero"] == int(pre["removed"]) == case1["removed"], f"Counts: {name}")
    return {**{key: pre[key] for key in KEYS}, **counts, "a0_run_id": row["run_id"],
            "a0_raw_sha256": row["raw_sha256"]}


def save_csv(path, rows):
    with path.open("w", newline="") as f:
        writer = csv.DictWriter(f, list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def main():
    m0, m1 = read(BASE / "manifest.json"), read(ROOT / "manifest.json")
    for m in (m0, m1):
        verify_manifest(m)
    check(m0["manifest_id"] == m1["a0_manifest_id"] == BASE_ID and m1["stage"] == "A1-main"
          and m1["preprocessing"] == input_fingerprint(), "Wrong A0/A1 snapshots")
    selected = {c["instance"]: (c, s) for c, s in jobs(m0)
                if c["layout"] == "compact" and c["cooldown"] == 5
                and s["policy"] == "congestion" and s["instrumentation"] == "diagnostic"}
    target = {c["pair_id"]: c for c in m1["cases"]}
    with (BASE / "runs.csv").open(newline="") as f:
        runs = {r["run_id"]: r for r in csv.DictReader(f)}
    check(len(selected) == 264 and len(target) == 1056 and len(runs) == 2112, "Input coverage")
    totals = Counter()
    families = defaultdict(Counter)
    rows = []
    occurrences = io.BytesIO()
    with ((ROOT / "preprocessing.csv").open(newline="") as table,
          (ROOT / "operation_map.jsonl").open() as maps,
          gzip.open(ROOT / "pcb_operations.jsonl.gz", "rt") as pcbs,
          io.TextIOWrapper(gzip.GzipFile(fileobj=occurrences, mode="wb", mtime=0), newline="") as out):
        writer = csv.writer(out)
        writer.writerow(DETAIL)
        for pre, entry, pcb in zip(csv.DictReader(table), maps, pcbs, strict=True):
            case, setting = selected.pop(pre["instance"])
            row = inventory(pre, json.loads(entry), json.loads(pcb), runs[setting["run_id"]],
                            case, setting, target[case["pair_id"]], writer)
            rows.append(row)
            counts = {k: row[k] for k in COUNTS}
            counts.update(instances=1, changed=int(row["zero"] > 0))
            families[row["family"]].update(counts)
            totals.update(counts)
    check(not selected and len(families) == 6, "Missing circuit or family")
    grouped = [{"family": f, "instances": c["instances"], "changed": c["changed"],
                **{k: c[k] for k in COUNTS}} for f, c in families.items()]
    a = read(ROOT / "baseline_audit.json")
    check(a["original_operations"] == totals["a0_operations"] and a["filtered_operations"]
          == totals["a1_operations"] and a["changed"] == totals["changed"]
          and a["removed_by_family"] == {r["family"]: r["zero"] for r in grouped},
          "Inventory and preprocessing audit disagree")
    q40 = [r["nonidentity_clifford"] for r in rows if r["family"] == "qaoa" and r["width"] == "40"]
    names = ("rotation_inventory.csv", "rotation_by_family.csv", "rotation_occurrences.csv.gz")
    save_csv(ROOT / names[0], rows)
    save_csv(ROOT / names[1], grouped)
    (ROOT / names[2]).write_bytes(occurrences.getvalue())
    checks = {"passed": True, "a0_manifest_id": BASE_ID, "a1_manifest_id": m1["manifest_id"],
              "analysis_sha256": file_sha(Path(__file__)), "totals": dict(totals),
              "family_count": len(grouped), "a0_runs_verified": len(rows),
              "source": "one compact F5 diagnostic congestion trace per input",
              "checks": ["raw SHA-256 and run identity", "A0 and A1 DAG hashes",
                         "order, retained fields, wire predecessors, source ID map",
                         "exact-zero deletions, coefficient 1, needs_magic, counts"],
              "classification": "time == 0 only for removal; theta == k*(pi/4) on stored floats",
              "global_phase_nonzero_is_subset_of_other": True,
              "qaoa_40_clifford_histogram": dict(Counter(q40)),
              "prior_counts_match": [totals[k] for k in COUNTS] == [79488, 864, 12384, 66240, 0, 78624]
                                    and q40 == [160] * 20,
              "output_sha256": {n: file_sha(ROOT / n) for n in names}}
    write_json(ROOT / "inventory_checks.json", checks)
    print(checks["totals"], checks["qaoa_40_clifford_histogram"], checks["prior_counts_match"])


if __name__ == "__main__":
    main()
