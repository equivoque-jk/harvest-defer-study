"""Reduce the frozen expansion in pairs, keeping at most two full traces in memory."""
import argparse
import gzip
import json
import time
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean, median

from analyze import first_case_evidence, load, pair_rows, write_csv
from batch import jobs, verify_manifest, write_json
from expanded_batch import extra_provenance
from expanded_inputs import ROOT
from experiment import POLICIES, file_sha
from verify_replay import check

OUTCOMES = ("improved", "equal", "worse")


def read_run(root, case, setting, manifest_id):
    folder = root / "runs" / setting["run_id"]
    attempts = sorted(folder.glob("attempt-*/record.json"))
    row = load(attempts[-1]) if attempts else {**setting, "status": "missing", "makespan": None}
    if attempts:
        check(row["manifest_id"] == manifest_id and all(row[k] == v for k, v in setting.items()),
              f"Stale run {folder}")
    if row["status"] != "complete":
        check(row.get("makespan") is None, f"Unexpected makespan for {folder}")
        return row, row
    raw = attempts[-1].with_name("raw.json.gz")
    check(file_sha(raw) == row["raw_sha256"], f"Raw result hash mismatch: {raw}")
    with gzip.open(raw, "rt") as file:
        result = json.load(file)
    check(result["identity"] == case["identity"], f"Input mismatch: {raw}")
    for key, value in result.items():
        if not isinstance(value, (dict, list)):
            check(row[key] == value, f"Summary mismatch for {key}: {raw}")
    check(result["num_nodes_completed"] == result["num_nodes_total"] == case["identity"]["operations"],
          f"Operation coverage: {raw}")
    return row, result


def reduce_pair(root, case, settings, manifest_id):
    short, detailed = [], []
    for setting in settings:
        row, raw = read_run(root, case, setting, manifest_id)
        short.append({**row, "family": case["family"], "width": case["width"], "seed": case["seed"],
                      "layout": case["layout"], "supply": "limited" if case["cooldown"] else "unlimited",
                      "instance": case["instance"], "input_sha256": case["identity"]["input_sha256"],
                      "dag_sha256": case["identity"]["dag_sha256"],
                      "layout_sha256": case["identity"]["layout_sha256"]})
        detailed.append(raw)
    rows, evidence = pair_rows({"cases": [case]}, detailed)
    pair = rows[0]
    pair.update(instance=case["instance"], width=case["width"], seed=case["seed"],
                operations=case["identity"]["operations"], structural_sha256=case["structural_sha256"])
    if "outcome" in pair:
        con, crit, state = evidence[case["pair_id"]]
        pair["opportunity"] = ("different_choice" if state else
                               "same_choice" if con["defers"] else "no_drop")
        pair["first_state_id"] = state["common_state_id"] if state else None
        pair["dependency_depth"] = con["dependency_depth"]
        check(con["criticalities"] == crit["criticalities"], f"Unequal levels for {case['pair_id']}")
        check(state or pair["delta_steps"] == 0, f"Unexplained divergence for {case['pair_id']}")
    return pair, short


def stats(rows):
    valid = [r for r in rows if r.get("outcome") in OUTCOMES]
    out = Counter(r["outcome"] for r in valid)
    opportunities = Counter(r["opportunity"] for r in valid)
    s = {"planned": len(rows), "valid": len(valid), "excluded": len(rows) - len(valid),
         "distinct_inputs": len({r["instance"] for r in valid}),
         **{outcome: out[outcome] for outcome in OUTCOMES},
         **{key: opportunities[key] for key in ("no_drop", "same_choice", "different_choice")},
         "different_but_equal": sum(r["decision_changed"] and r["outcome"] == "equal" for r in valid)}
    for metric in ("delta_steps", "delta_pct"):
        values = [r[metric] for r in valid]
        for name, fn in (("min", min), ("median", median), ("mean", mean), ("max", max)):
            s[f"{name}_{metric}"] = fn(values) if values else None
    for policy in POLICIES:
        for key in ("defers", "reroutes", "supply_admission_blocks", "scheduler_idle_admissions",
                    "candidate_level_varies", "discordant_choices"):
            field = f"{policy}_{key}"
            s[field] = sum(r[field] for r in valid)
    return s


def grouped_stats(rows, axes):
    buckets = defaultdict(list)
    for row in rows:
        buckets[tuple(row[key] for key in axes)].append(row)
    return [{**dict(zip(axes, key)), **stats(group)} for key, group in sorted(buckets.items())]


def equal_cell_weights(rows):
    # Give each input the mean of its valid conditions; weight family × width cells equally.
    by_input = defaultdict(list)
    for row in rows:
        if row.get("outcome") in OUTCOMES:
            by_input[row["family"], row["width"], row["instance"]].append(row)
    cells = defaultdict(list)
    for (family, width, _), group in by_input.items():
        cells[family, width].append({
            "mean_delta_pct": mean(r["delta_pct"] for r in group),
            **{key + "_pct": 100 * mean(r["outcome"] == key for r in group) for key in OUTCOMES},
        })
    metrics = ["mean_delta_pct", "improved_pct", "equal_pct", "worse_pct"]
    return {"cells": len(cells), **{
        key: mean(mean(record[key] for record in cell) for cell in cells.values()) if cells else None
        for key in metrics
    }}


def selected_evidence(root, pairs, cases, settings, manifest_id):
    selected = {}
    for outcome in OUTCOMES:
        eligible = [r for r in pairs if r.get("outcome") == outcome and r["decision_changed"]]
        if not eligible:
            selected[outcome] = None
            continue
        pair = min(eligible, key=lambda r: (-abs(r["delta_steps"]), r["pair_id"]))
        key = pair["pair_id"]
        case = cases[key]
        records = [read_run(root, case, s, manifest_id)[1] for s in settings[key]]
        _, evidence = pair_rows({"cases": [case]}, records)
        con, crit, state = evidence[key]
        detail = first_case_evidence(con, crit, state)
        detail["timelines"] = {}
        for record in (con, crit):
            policy = record["policy"]
            commits = defaultdict(list)
            for r in record["schedule"]:
                commits[r["step"]].append(r["operation"])
            detail["timelines"][policy] = {
                "run_id": record["run_id"],
                "commits_at_split": commits[state["step"]],
                "first_steps": [commits[t] for t in range(state["step"], min(state["step"]+5, record["makespan"]))],
                "last_steps": [commits[t] for t in range(max(0, record["makespan"]-5), record["makespan"])],
                "final_ops": commits[record["makespan"]-1],
            }
        selected[outcome] = {"pair": pair, "trace": detail}
        with (root / f"decisions_{outcome}.jsonl").open("w") as output:
            for record in (con, crit):
                for event in record["decisions"]:
                    output.write(json.dumps({"pair_id": key, "policy": record["policy"],
                                             "run_id": record["run_id"], **event},
                                            separators=(",", ":")) + "\n")
        del records, evidence, con, crit
    return selected


def summarize_pilot():
    pilot = ROOT / "pilot"
    metadata = load(pilot / "manifest.json")
    rows = []
    for case in metadata["cases"]:
        records = []
        for policy in POLICIES:
            with gzip.open(pilot / f"{case['pair_id']}-{policy}.json.gz", "rt") as source:
                record = json.load(source)
            record.update(instrumentation="diagnostic", policy=policy, pair_id=case["pair_id"])
            records.append(record)
        pairs, _ = pair_rows({"cases": [case]}, records)
        row = pairs[0]
        row.update(instance=case["instance"], width=case["width"],
                   opportunity="different_choice" if row["decision_changed"] else
                   "same_choice" if row["congestion_defers"] else "no_drop")
        rows.append(row)
    write_csv(pilot / "summary.csv", rows)
    write_json(pilot / "summary.json", stats(rows))


def analyze(root, follow=False):
    progress = load(root / "progress.json")
    if not follow:
        check(progress["state"] in ("finished", "budget_exhausted"), "Batch still running or invalid")
    manifest = load(root / "manifest.json")
    verify_manifest(manifest)
    check(manifest["expansion"] == extra_provenance(), "Expansion code or thread settings changed")
    check(progress["manifest_id"] == manifest["manifest_id"], "Progress manifest mismatch")
    cases = {c["pair_id"]: c for c in manifest["cases"]}
    settings = defaultdict(list)
    for case, setting in jobs(manifest):
        settings[case["pair_id"]].append(setting)
    pairs, runs = [], []
    for key, case in cases.items():
        if follow:
            while not all(any((root / "runs" / setting["run_id"]).glob("attempt-*/record.json"))
                          for setting in settings[key]):
                if load(root / "progress.json")["state"] != "running":
                    break
                time.sleep(10)
        pair, summaries = reduce_pair(root, case, settings[key], manifest["manifest_id"])
        pairs.append(pair)
        runs.extend(summaries)
    progress = load(root / "progress.json")
    while follow and progress["state"] == "running":
        time.sleep(2)
        progress = load(root / "progress.json")
    check(progress["state"] in ("finished", "budget_exhausted"), "Incomplete or invalid batch")
    check(len(runs) == progress["planned"] and len(pairs) == len(manifest["cases"]), "Planned denominator")
    check(Counter(r["status"] for r in runs if r["status"] != "missing") == progress["statuses"],
          "Final statuses differ from progress")
    write_csv(root / "runs.csv", runs)
    write_csv(root / "summary.csv", pairs)
    failures = [r for r in runs if r["status"] != "complete"]
    write_csv(root / "failures.csv", failures, None if failures else
              ["pair_id", "run_id", "policy", "status", "error", "makespan"])
    summary = {"all": stats(pairs), "equal_family_width": equal_cell_weights(pairs),
               "statuses": dict(Counter(f"{r['policy']}/{r['status']}" for r in runs)),
               "runtime": {"budget_seconds_used": progress["budget_seconds_used"],
                           "worker_peak_rss_bytes": max((r.get("peak_rss_bytes", 0) for r in runs), default=0)}}
    for axis in ("family", "width", "layout", "supply"):
        summary[axis] = grouped_stats(pairs, [axis])
    for axes in (("family", "width"), ("family", "supply"), ("width", "supply"),
                 ("family", "width", "layout", "supply"), ("instance", "family", "width")):
        write_csv(root / ("by_" + "_".join(axes) + ".csv"), grouped_stats(pairs, axes))
    summary["equal_family_width_by_supply"] = {
        supply: equal_cell_weights([r for r in pairs if r["supply"] == supply])
        for supply in ("unlimited", "limited")
    }
    write_json(root / "summary.json", summary)
    write_json(root / "case_evidence.json", selected_evidence(root, pairs, cases, settings, manifest["manifest_id"]))
    preserved = load(ROOT / "preserved_sha256.json")
    changed = [path for path, sha in preserved.items() if file_sha(Path(path)) != sha]
    check(not changed, f"Original study changed: {changed}")
    write_json(root / "checks.json", {"preserved_files": len(preserved), "run_records": len(runs),
               "distinct_dag_hashes": len({r["dag_sha256"] for r in runs}),
               "distinct_structures": len({p["structural_sha256"] for p in pairs}),
               "valid_pairs": summary["all"]["valid"], "failures_or_missing": len(failures)})
    print(summary["all"], summary["equal_family_width"], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("batch", type=Path)
    parser.add_argument("--follow", action="store_true", help="reduce a fresh batch as each pair completes")
    parser.add_argument("--pilot", action="store_true", help="also rebuild the saved pilot tables")
    args = parser.parse_args()
    if args.pilot:
        summarize_pilot()
    analyze(args.batch, args.follow)
