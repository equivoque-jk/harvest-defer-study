"""Figures for the expanded study, derived only from paired outcomes."""
import argparse
import csv
from collections import defaultdict
from pathlib import Path
from statistics import mean

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import FuncFormatter
import numpy as np

from analyze import COLORS, save_figure

FAMILIES = {"qft": "QFT", "qaoa": "QAOA", "harvest_random": "Harvest random",
            "cdkm_ripple_carry_adder": "CDKM adder", "vqe_su2": "VQE-SU2", "qnn": "QNN"}
OUTCOMES = ["improved", "equal", "worse"]
SUPPLIES = ["unlimited", "limited"]
TITLES = ["Unlimited supply", "Cooldown of 5 steps"]


def load_csv(path):
    with path.open() as file:
        return list(csv.DictReader(file))


def makespans(rows, directory):
    fig, axes = plt.subplots(1, 2, figsize=(10.7, 5.6), sharex=True, sharey=True)
    bounds = [int(r[f"{p}_steps"]) for r in rows for p in ("congestion", "criticality")]
    lo, hi = min(bounds) * 0.85, max(bounds) * 1.15
    for ax, supply, title in zip(axes, SUPPLIES, TITLES):
        subset = [r for r in rows if r["supply"] == supply]
        ax.plot([lo, hi], [lo, hi], ls="--", color="#3d4752", linewidth=1, zorder=1)
        for outcome, marker in [("equal", "o"), ("improved", "v"), ("worse", "^")]:
            selected = [r for r in subset if r["outcome"] == outcome]
            ax.scatter([int(r["congestion_steps"]) for r in selected],
                       [int(r["criticality_steps"]) for r in selected],
                       color=COLORS[outcome], s=22, alpha=0.65, linewidths=0,
                       marker=marker, label=f"{outcome.capitalize()} ({len(selected)})")
        ax.set(xscale="log", yscale="log", xlim=(lo, hi), ylim=(lo, hi))
        for axis in (ax.xaxis, ax.yaxis):
            axis.set_major_formatter(FuncFormatter(lambda x, _: f"{x:g}"))
        ax.set_box_aspect(1)
        ax.grid(alpha=.18)
        ax.set_title(title, loc="left", fontweight="bold")
        ax.set_xlabel("Congestion makespan (steps)")
        ax.legend(loc="upper left", frameon=False, fontsize=9)
    axes[0].set_ylabel("Criticality makespan (steps)")
    fig.tight_layout()
    save_figure(fig, directory, "makespan")


def distribution(rows, directory):
    fig, axes = plt.subplots(1, 2, figsize=(11.2, 4.6), sharey=True)
    for ax, supply, title in zip(axes, SUPPLIES, TITLES):
        for pos, family in enumerate(FAMILIES):
            group = [r for r in rows if r["family"] == family and r["supply"] == supply]
            left = 0
            for outcome in OUTCOMES:
                n = sum(r["outcome"] == outcome for r in group)
                fraction = n / len(group) if group else 0
                ax.barh(pos, fraction, height=.56, left=left, color=COLORS[outcome],
                        label=outcome.capitalize() if pos == 0 else None)
                if fraction >= .10:
                    label = f"{fraction:.1%}" if fraction != 1 else "100%"
                    ax.text(left + fraction/2, pos, label, ha="center", va="center",
                            color="#203042" if outcome == "equal" else "white", fontsize=9)
                left += fraction
            ax.text(1.03, pos, f"n={len(group)}", va="center", fontsize=9, color="#435064")
        ax.set_xlim(0, 1.18)
        ax.set_xticks([0,.25,.5,.75,1], ["0%", "25%", "50%", "75%", "100%"])
        ax.set_yticks(range(len(FAMILIES)), list(FAMILIES.values()))
        ax.set_title(title, loc="left", fontweight="bold")
        ax.spines[:].set_visible(False)
        ax.tick_params(length=0, pad=6)
    axes[0].invert_yaxis()
    fig.legend(*axes[0].get_legend_handles_labels(), loc="lower center", ncol=3, frameon=False)
    fig.tight_layout(rect=(0,.09,1,1))
    save_figure(fig, directory, "distribution")


def heatmap(rows, directory):
    widths = sorted({int(row["width"]) for row in rows})
    grouped = defaultdict(list)
    for row in rows:
        grouped[row["family"], int(row["width"]), row["supply"]].append(float(row["delta_pct"]))
    matrices = []
    for supply in SUPPLIES:
        matrices.append(np.array([[mean(grouped[f, w, supply]) if grouped[f, w, supply] else np.nan
                                   for w in widths] for f in FAMILIES]))
    scale = max(1, np.nanmax(np.abs(matrices)))
    fig, axes = plt.subplots(1, 2, figsize=(11.6, 4.7), layout="constrained")
    for ax, matrix, title in zip(axes, matrices, TITLES):
        im = ax.imshow(matrix, cmap="RdBu", vmin=-scale, vmax=scale, aspect="auto")
        for (i, j), value in np.ndenumerate(matrix):
            label = "—" if np.isnan(value) else f"{value:+.2f}" if abs(value) >= .005 else "0.00"
            ax.text(j, i, label, va="center", ha="center", fontsize=9,
                    color="white" if abs(value) > scale * .58 else "#192837")
        ax.set_xticks(range(len(widths)), widths)
        ax.set_yticks(range(len(FAMILIES)), list(FAMILIES.values()) if ax is axes[0] else [])
        ax.set_xlabel("Qubits")
        ax.set_title(title, loc="left", fontweight="bold")
        ax.spines[:].set_visible(False)
        ax.tick_params(length=0, pad=6)
    fig.colorbar(im, ax=axes, shrink=.88, label="Mean relative improvement (%)")
    save_figure(fig, directory, "family_width")


def seed_spread(root, directory):
    rows = load_csv(root / "by_instance_family_width.csv")
    widths = sorted({int(row["width"]) for row in rows})
    fig, axes = plt.subplots(1, 2, figsize=(10.6, 4.2), sharey=True)
    for family, ax in zip(("qaoa", "harvest_random"), axes):
        ax.axhline(0, color="#77818a", linestyle="--", linewidth=1)
        for j, width in enumerate(widths):
            data = sorted(float(row["mean_delta_pct"]) for row in rows
                          if row["family"] == family and int(row["width"]) == width and row["valid"] == "4")
            if not data:
                continue
            # Fixed offsets show overlapping values without changing the measurement axis.
            x = j + np.random.default_rng(width).permutation(np.linspace(-.19, .19, len(data)))
            ax.scatter(x, data, color="#185b85", s=18, alpha=.72)
            ax.plot([j-.25, j+.25], [np.median(data)] * 2, color="#ce6c29", lw=2.6)
        ax.set_title(FAMILIES[family], loc="left", fontweight="bold")
        ax.set_xticks(range(len(widths)), widths)
        ax.set_xlabel("Qubits")
        ax.grid(axis="y", alpha=.17)
        ax.spines[["top","right"]].set_visible(False)
    axes[0].set_ylabel("Mean improvement per input (%)")
    fig.tight_layout()
    save_figure(fig, directory, "seed_spread")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("batch", type=Path)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    args.directory.mkdir(parents=True, exist_ok=True)
    rows = [r for r in load_csv(args.batch / "summary.csv") if r["outcome"] in OUTCOMES]
    if rows:
        makespans(rows, args.directory)
        distribution(rows, args.directory)
        heatmap(rows, args.directory)
        seed_spread(args.batch, args.directory)


if __name__ == "__main__":
    main()
