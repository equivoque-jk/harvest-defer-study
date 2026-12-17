"""Regenerate B's tables, decision log, case evidence and figures from raw runs."""
import argparse
import csv
import json
from collections import Counter
from pathlib import Path
from statistics import median
from itertools import zip_longest

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

POLICIES = ("congestion", "criticality")
COLORS = {"congestion": "#24698f", "criticality": "#b05531", "equal": "#a9b4bf",
          "improved": "#197453", "worse": "#a33737"}


def load(path):
    return json.loads(path.read_text())


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n")


def write_csv(path, rows, fields=None):
    fieldnames = fields or list(dict.fromkeys(key for row in rows for key in row))
    with path.open("w", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def first_divergence(con, crit):
    for left, right in zip_longest(con["decisions"], crit["decisions"]):
        if left is None or right is None or left["common_state_id"] != right["common_state_id"]:
            raise ValueError("The pre-divergence decision histories differ")
        if left["chosen"] != right["chosen"]:
            if left["chosen"] != left["congestion"] or right["chosen"] != left["criticality"]:
                raise ValueError("Observed choices disagree with the common-state keys")
            return left
    if con["schedule"] != crit["schedule"]:
        raise ValueError("Schedules differ before any observed policy divergence")
    return None


def pair_rows(manifest, runs):
    rows = []
    evidence = {}
    diagnostics = {(r["pair_id"], r["policy"]): r for r in runs if r["instrumentation"] == "diagnostic"}
    for case in manifest["cases"]:
        pair_id = case["pair_id"]
        con, crit = (diagnostics.get((pair_id, policy), {}) for policy in POLICIES)
        row = {
            "pair_id": pair_id, "family": case["family"], "size": case["size"],
            "layout": case["layout"], "supply": "limited" if case["cooldown"] else "unlimited",
            "congestion_status": con.get("status", "missing"), "criticality_status": crit.get("status", "missing"),
            "congestion_steps": con.get("makespan"), "criticality_steps": crit.get("makespan"),
        }
        complete = row["congestion_status"] == row["criticality_status"] == "complete"
        if complete and con["identity"] != crit["identity"]:
            raise ValueError(f"Paired configuration differs in {pair_id}")
        if complete and (not con["makespan"] or not crit["makespan"]):
            row["exclusion"] = "empty_schedule"
        elif complete:
            delta = con["makespan"] - crit["makespan"]
            divergence = first_divergence(con, crit)
            row.update({
                "delta_steps": delta,
                "delta_pct": 100 * delta / con["makespan"],
                "outcome": "improved" if delta > 0 else "worse" if delta < 0 else "equal",
                "first_divergence_step": divergence["step"] if divergence else None,
                "decision_changed": divergence is not None,
            })
            evidence[pair_id] = (con, crit, divergence)
        for policy, run in zip(POLICIES, (con, crit)):
            for field in ("defers", "drop_steps", "discordant_choices", "candidate_level_varies",
                          "reroutes", "supply_admission_blocks", "scheduler_idle_admissions"):
                row[f"{policy}_{field}"] = run.get(field)
        rows.append(row)
    return rows, evidence


def grouped(rows):
    axes = {"all": {"all"}, **{
        key: sorted({row[key] for row in rows}) for key in ("family", "size", "layout", "supply")
    }}
    groups = []
    for axis, labels in axes.items():
        for label in labels:
            members = [row for row in rows if axis == "all" or row[axis] == label]
            valid = [row for row in members if "outcome" in row]
            counts = Counter(row["outcome"] for row in valid)
            percents = [row["delta_pct"] for row in valid if row["delta_pct"] is not None]
            differences = [row["delta_steps"] for row in valid]
            groups.append({
                "axis": axis, "label": label, "planned": len(members), "valid": len(valid),
                "invalid_or_missing": len(members) - len(valid),
                "improved": counts["improved"], "equal": counts["equal"], "worse": counts["worse"],
                "choice_changed": sum(row["decision_changed"] for row in valid),
                "median_delta_steps": median(differences) if differences else None,
                "range_delta_steps": [min(differences), max(differences)] if differences else None,
                "median_delta_pct": median(percents) if percents else None,
                "range_delta_pct": [min(percents), max(percents)] if percents else None,
            })
    return groups


def first_case_evidence(con, crit, state):
    if state is None:
        return None
    step = state["step"]
    return {
        "step": step, "drop_index": state["drop_index"], "common_state_id": state["common_state_id"],
        "candidates": state["candidates"], "overfull": state["overfull"],
        "policy_choice": {policy: state[policy] for policy in POLICIES},
        "same_step_admission": next(row for row in con["admission"] if row["step"] == step),
        "operations": con["operations"], "criticalities": con["criticalities"],
        "decisions_in_divergence_step": {run["policy"]: [r for r in run["decisions"] if r["step"] == step]
                            for run in (con, crit)},
        "steps_by_operation": {run["policy"]: {r["operation"]: r["step"] for r in run["schedule"]}
                               for run in (con, crit)},
    }


def selected_cases(pairs, evidence):
    chosen = {}
    for outcome, ordering in [("improved", -1), ("worse", 1), ("equal", 1)]:
        eligible = [row for row in pairs if row.get("outcome") == outcome and row.get("decision_changed")]
        if eligible:
            selection = min(eligible, key=lambda row: (ordering * row["delta_steps"], row["pair_id"]))
            pair_id = selection["pair_id"]
            chosen[outcome] = {"pair": selection, "trace": first_case_evidence(*evidence[pair_id])}
        else:
            chosen[outcome] = None
    return chosen


def timing_rows(runs, pairs):
    diagnostic = {row["pair_id"]: row for row in pairs}
    observed = {(row["pair_id"], row["policy"], row["repetition"]): row
                for row in runs if row["instrumentation"] == "timing"}
    rows = []
    for pair, repetition in sorted({(case, rep) for case, _, rep in observed}):
        con, crit = (observed.get((pair, policy, repetition), {}) for policy in POLICIES)
        for policy, run in zip(POLICIES, (con, crit)):
            reference = diagnostic[pair]
            if (run.get("status") == reference[f"{policy}_status"] == "complete"
                    and run["makespan"] != reference[f"{policy}_steps"]):
                raise ValueError(f"Timing and diagnostic makespan differ in {pair}/{policy}")
        rows.append({
            "pair_id": pair, "repetition": repetition,
            "congestion_status": con.get("status", "missing"), "criticality_status": crit.get("status", "missing"),
            "congestion_ms": 1000 * con["compiler_seconds"] if "compiler_seconds" in con else None,
            "criticality_ms": 1000 * crit["compiler_seconds"] if "compiler_seconds" in crit else None,
        })
    return rows


def save_figure(fig, figure_dir, name):
    fig.savefig(figure_dir / f"{name}.png", dpi=180, bbox_inches="tight", facecolor="white")
    fig.savefig(figure_dir / f"{name}.pdf", bbox_inches="tight", facecolor="white")
    plt.close(fig)


def plot_pairs(pairs, figure_dir):
    pairs = [row for row in pairs if "outcome" in row]
    fig, ax = plt.subplots(figsize=(8.5, max(3, 0.34 * len(pairs) + 1.45)))
    for i, row in enumerate(pairs):
        x, y = row["congestion_steps"], row["criticality_steps"]
        ax.plot([x, y], [i - 0.09, i + 0.09], color="#8294a1", zorder=1)
    for offset, policy, marker in [(-0.09, "congestion", "o"), (0.09, "criticality", "D")]:
        ax.scatter([row[f"{policy}_steps"] for row in pairs],
                   [i + offset for i in range(len(pairs))], label=policy.capitalize(),
                   color=COLORS[policy], marker=marker, s=28, zorder=2)
    ax.set_yticks(range(len(pairs)), [row["pair_id"] for row in pairs])
    ax.invert_yaxis()
    ax.set_xlabel("Logical makespan (timesteps)")
    ax.set_title("Harvest makespan on each fixed benchmark condition", loc="left", pad=12)
    ax.grid(axis="x", alpha=0.24)
    ax.spines[["top", "right"]].set_visible(False)
    ax.legend(frameon=False)
    save_figure(fig, figure_dir, "makespan")


def plot_distribution(groups, figure_dir):
    shown = [row for row in groups if row["axis"] in ("all", "family", "layout", "supply")]
    fig, ax = plt.subplots(figsize=(7.2, 3.6))
    starts = [0] * len(shown)
    for outcome in ["improved", "equal", "worse"]:
        values = [row[outcome] for row in shown]
        bars = ax.barh(range(len(shown)), values, left=starts, label=outcome.capitalize(),
                       color=COLORS[outcome], height=0.62)
        ax.bar_label(bars, labels=[str(value) if value else "" for value in values],
                     label_type="center", color="black" if outcome == "equal" else "white")
        starts = [start + value for start, value in zip(starts, values)]
    ax.set_yticks(range(len(shown)), [row["label"].replace("all", "All") for row in shown])
    ax.invert_yaxis()
    ax.set_xlabel("Valid paired benchmark conditions")
    ax.set_title("Makespan changes with criticality-first defer", loc="left", pad=12)
    ax.spines[["top", "right", "left"]].set_visible(False)
    ax.legend(frameon=False, loc="lower right")
    save_figure(fig, figure_dir, "distribution")


def plot_diagnostic(path, figure_dir):
    con, crit = (load(path / f"E1-long-short-{policy}.json") for policy in POLICIES)
    state = first_divergence(con, crit)
    fig, (ax, timeline) = plt.subplots(1, 2, figsize=(9.6, 3.8), width_ratios=(1, 1.45))
    layout = con["identity"]["layout_details"]
    ax.set_xlim(-0.5, layout["width"] - 0.5)
    ax.set_ylim(layout["height"] - 0.5, -0.5)
    ax.set_aspect("equal")
    ax.set_xticks(range(layout["width"]))
    ax.set_yticks(range(layout["height"]))
    ax.grid(color="#dde2e5")
    for i, cells in enumerate(layout["mapping"]):
        x, y = cells[0]
        ax.text(x, y, f"q{i}", ha="center", va="center", fontsize=8, color="#233544")
    for item, color, marker in zip(state["candidates"], ["#226b91", "#b05531"], ["o", "D"]):
        x, y = zip(*item["route_cells"])
        ax.scatter(x, y, color=color, marker=marker, s=38,
                   label=f"Op {item['operation']} (bottom level {item['criticality']})")
    conflict_x, conflict_y = zip(*(cell for cell, _ in state["overfull"]))
    ax.scatter(conflict_x, conflict_y, marker="s", facecolors="none", edgecolors="black",
               linewidths=1.2, s=140, label="Overfull cell")
    ax.set_title("Routing cells at the first drop", loc="left", fontsize=11)
    ax.legend(frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.10), fontsize=8)
    for index, (policy, run) in enumerate(zip(POLICIES, (con, crit))):
        for row in run["schedule"]:
            timeline.barh(index, 0.86, left=row["step"], color=COLORS[policy], height=0.42)
            timeline.text(row["step"] + 0.43, index, str(row["operation"]),
                          ha="center", va="center", color="white")
    timeline.set_yticks([0, 1], ["Congestion", "Criticality"])
    timeline.set_xticks(range(max(con["makespan"], crit["makespan"])))
    timeline.set_xlabel("Logical timestep (labels in bars are operation IDs)")
    timeline.set_title(f"Makespan {con['makespan']} vs. {crit['makespan']} steps",
                       loc="left", fontsize=11)
    timeline.invert_yaxis()
    timeline.spines[["top", "right", "left"]].set_visible(False)
    fig.tight_layout(w_pad=2)
    save_figure(fig, figure_dir, "diagnostic")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("batch", type=Path)
    parser.add_argument("--figures", type=Path)
    parser.add_argument("--diagnostics", type=Path, default=Path("results/diagnostic_design"))
    args = parser.parse_args()
    manifest = load(args.batch / "manifest.json")
    runs = [load(path) for path in sorted((args.batch / "runs").glob("*/result.json"))]
    scalar_rows = []
    for run in runs:
        scalar_rows.append({k: v for k, v in run.items() if isinstance(v, (str, int, float, type(None)))})
    write_csv(args.batch / "runs.csv", scalar_rows)
    failure_fields = ["run_id", "pair_id", "policy", "instrumentation", "status",
                      "error", "attempt", "manifest_id", "makespan"]
    failed = [{key: row.get(key) for key in failure_fields}
              for row in scalar_rows if row["status"] != "complete"]
    write_csv(args.batch / "failures.csv", failed, failure_fields)
    pairs, evidence = pair_rows(manifest, runs)
    groups = grouped(pairs)
    write_csv(args.batch / "summary.csv", pairs)
    write_csv(args.batch / "grouped.csv", groups)
    write_csv(args.batch / "timing.csv", timing_rows(runs, pairs))
    write_json(args.batch / "case_evidence.json", selected_cases(pairs, evidence))
    status = Counter(f"{r['instrumentation']}/{r['policy']}/{r['status']}" for r in runs)
    write_json(args.batch / "summary.json", {"groups": groups, "run_status": status})
    with (args.batch / "decisions.jsonl").open("w") as file:
        for run in runs:
            for event in run.get("decisions", []):
                file.write(json.dumps({"run_id": run["run_id"], "pair_id": run["pair_id"],
                                       "policy": run["policy"], **event}, sort_keys=True) + "\n")
    if args.figures:
        args.figures.mkdir(parents=True, exist_ok=True)
        plot_pairs(pairs, args.figures)
        plot_distribution(groups, args.figures)
        plot_diagnostic(args.diagnostics, args.figures)
    print(f"{args.batch}: {groups[0]}, {dict(status)}")


if __name__ == "__main__":
    main()
