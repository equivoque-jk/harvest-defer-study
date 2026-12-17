"""Compare independent Harvest executions, then audit the saved diagnostic traces."""
import argparse
import csv
import json
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median


MEASUREMENTS = {"compiler_seconds", "criticality_seconds", "peak_rss_bytes",
                "process_elapsed_seconds", "finished_utc", "attempt"}


def read(path):
    return json.loads(path.read_text())


def check(condition, message):
    if not condition:
        raise ValueError(message)


def compare_records(original, replay, label):
    changed = [key for key in (original.keys() | replay.keys()) - MEASUREMENTS
               if key not in original or key not in replay or original[key] != replay[key]]
    check(not changed, f"{label}: different fields {changed}")


def verify_drops(events, packing, levels, policy):
    """Rebuild active sets and lexicographic keys from the post-reroute cells."""
    for step, decisions in events.items():
        routes = packing[step]["routes"]
        order = sorted(routes, key=lambda route: len(route["terminals"]))
        pending = {event["chosen"] for event in decisions}
        active = [r for r in order if r["success"] or r["operation"] in pending]
        check(len(decisions) == packing[step]["stats"]["dropped"], f"step {step}: drop count")
        for index, event in enumerate(decisions):
            cells = {r["operation"]: set(map(tuple, r["route_cells"])) for r in event["active_routes"]}
            check(event["drop_index"] == index and list(cells) == [r["operation"] for r in active],
                  f"step {step}, drop {index}: active order")
            usage = Counter(cell for route in cells.values() for cell in route)
            overfull = {cell: count for cell, count in usage.items() if count > 1}
            check(overfull == {tuple(cell): n for cell, n in event["overfull"]}, "overfull set")
            keys = {}
            for op, route in cells.items():
                conflicts = len(route.intersection(overfull))
                if conflicts:
                    keys[op] = (conflicts, len(route))
            candidates = event["candidates"]
            check([r["operation"] for r in candidates] == list(keys), "candidate order")
            for row in candidates:
                op = row["operation"]
                check((row["conflict_count"], row["route_size"]) == keys[op]
                      and row["criticality"] == levels[op]
                      and tuple(row["congestion_key"]) == keys[op]
                      and tuple(row["criticality_key"]) == (-levels[op], *keys[op]), "drop key")
            check(event["congestion"] == max(keys, key=keys.get), "congestion choice")
            check(event["criticality"] == max(keys, key=lambda op: (-levels[op], *keys[op])),
                  "criticality choice")
            check(event["chosen"] == event[policy], "committed choice")
            active = [r for r in active if r["operation"] != event["chosen"]]
        check(all(r["success"] for r in active), "dropped route still active")


def verify_trace(record, policy):
    # These QPY fixtures contain only Pauli rotations after PCB conversion.
    # Recover wire-order dependencies without using Qiskit's DAG methods.
    ops = record["operations"]
    last, levels = {}, {}
    for i, op in enumerate(ops):
        predecessors = {last[q] for q in op["qubits"] if q in last}
        check(i == op["id"] and op["needs_magic"] and not op["clbits"], "PCB occurrence")
        check(predecessors == set(op["predecessors"]), f"op {i}: wire predecessors")
        last.update(dict.fromkeys(op["qubits"], i))
    for op in reversed(ops):
        i = op["id"]
        levels.setdefault(i, 1)
        for predecessor in op["predecessors"]:
            levels[predecessor] = max(levels.get(predecessor, 0), levels[i] + 1)
    check(levels == {int(k): v for k, v in record["criticalities"].items()}, "bottom levels")
    completed = set()
    supply = record["identity"]["supply"]["cooldown"]
    terminals = record["identity"]["layout_details"]["magic_terminals"]
    available_at = dict.fromkeys(terminals, 0)
    schedule, events = defaultdict(list), defaultdict(list)
    for row in record["schedule"]:
        schedule[row["step"]].append(row)
    for row in record["decisions"]:
        events[row["step"]].append(row)
    packing = {row["step"]: row for row in record["packing"]}
    for step, admission in enumerate(record["admission"]):
        ready = [op["id"] for op in ops if op["id"] not in completed
                 and completed.issuperset(op["predecessors"])]
        available = [t for t in terminals if available_at[t] <= step] if supply else None
        admitted = ready[:len(available)] if supply else ready
        check(admission == {"step": step, "ready": ready, "admitted": admitted,
                            "ready_terminals": available}, f"step {step}: admission")
        routes = packing.get(step, {}).get("routes", [])
        check([r["operation"] for r in routes if r["success"]] ==
              [r["operation"] for r in schedule[step]], f"step {step}: packing")
        occupied = set()
        for row in schedule[step]:
            i = row["operation"]
            check(i in admitted and i not in completed, f"op {i}: invalid commit")
            check({int(t.split(":")[1][2:]) for t in row["terminals"][1:]} == set(ops[i]["qubits"]),
                  f"op {i}: data terminal mapping")
            magic = row["terminals"][0]
            check(magic in available_at and available_at[magic] <= step, f"op {i}: supply")
            available_at[magic] = step + (supply or 0)
            cells = {tuple(cell) for cell in row["nodes"] if isinstance(cell, list)}
            check(occupied.isdisjoint(cells), f"step {step}: committed cell collision")
            occupied.update(cells)
            completed.add(i)
    check(len(completed) == len(ops) == len(record["schedule"]), "operation coverage")
    last_commit = max(row["step"] for row in record["schedule"])
    check(len(record["admission"]) == record["makespan"] == last_commit + 1, "makespan")
    check(sum(r["stats"]["dropped"] for r in packing.values()) == len(record["decisions"]), "drop total")
    verify_drops(events, packing, levels, policy)


def compare_batch(reference, replay):
    manifest = read(reference / "manifest.json")
    check(manifest == read(replay / "manifest.json"), f"{replay}: manifest")
    progress = read(replay / "progress.json")
    expected = len(manifest["cases"]) * 2 * (1 + manifest["timing_repetitions"])
    check(progress["state"] == "finished" and progress["recorded"] == expected, "incomplete batch")
    paths = sorted((reference / "runs").glob("*/result.json"))
    check(len(paths) == len(list((replay / "runs").glob("*/result.json"))) == expected, "run count")
    counts = Counter()
    for path in paths:
        original = read(path)
        fresh = read(replay / "runs" / path.parent.name / "result.json")
        check(original["finished_utc"] != fresh["finished_utc"], f"{path}: reused result")
        compare_records(original, fresh, path)
        check(fresh["status"] == "complete", f"{path}: {fresh['status']}")
        counts[fresh["instrumentation"]] += 1
        if fresh["instrumentation"] == "diagnostic":
            verify_trace(fresh, fresh["policy"])
            counts["verified_decisions"] += len(fresh["decisions"])
            counts["verified_operations"] += len(fresh["operations"])
    for filename in ("summary.csv", "grouped.csv", "decisions.jsonl"):
        check((reference / filename).read_bytes() == (replay / filename).read_bytes(), filename)
    original_cases = read(reference / "case_evidence.json")
    # The original pilot used an earlier field name for this same list of events.
    for case in original_cases.values():
        if case and "later_decisions" in case["trace"]:
            trace = case["trace"]
            trace["decisions_in_divergence_step"] = trace.pop("later_decisions")
    check(original_cases == read(replay / "case_evidence.json"), "case evidence")
    return dict(counts)


def timing_medians(folder):
    samples = defaultdict(list)
    with (folder / "timing.csv").open() as file:
        for row in csv.DictReader(file):
            if row["congestion_status"] == row["criticality_status"] == "complete":
                samples[row["pair_id"]].append((float(row["congestion_ms"]), float(row["criticality_ms"])))
    return {pair: [median(column) for column in zip(*values)] for pair, values in samples.items()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("replay", type=Path)
    args = parser.parse_args()
    root = args.replay
    reference = Path("results")
    baseline = (reference / "baseline/original.json").read_bytes()
    for name in ("original.json", "congestion.json"):
        check((root / "baseline" / name).read_bytes() == baseline, name)
    summary = {"baseline_conditions": len(json.loads(baseline)), "diagnostic_examples": 0}
    for folder, pattern in (("diagnostic_design", "E1-*.json"), ("diagnostic_tradeoff", "*.json")):
        for path in (reference / folder).glob(pattern):
            if path.name == "selection.json":
                continue
            fresh = read(root / path)
            compare_records(read(path), fresh, path)
            verify_trace(fresh, path.stem.split("-")[-1])
            summary["diagnostic_examples"] += 1
    for batch in ("pilot", "main"):
        summary[batch] = compare_batch(reference / batch, root / batch)
    first, second = timing_medians(reference / "main"), timing_medians(root / "main")
    summary["timing_ms"] = {
        pair: {"original": {"congestion": con, "criticality": crit},
               "replay": {"congestion": second[pair][0], "criticality": second[pair][1]}}
        for pair, (con, crit) in first.items()
    }
    (root / "comparison.json").write_text(json.dumps(summary, indent=2) + "\n")
    print({key: value for key, value in summary.items() if key != "timing_ms"})


if __name__ == "__main__":
    main()
