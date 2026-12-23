"""Report figures for v2.1, drawn only from results_v21/. Output: ../docs/figures/*.png

    ../.venv/bin/python make_figures_v21.py
"""
from __future__ import annotations

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from run_phase4 import CIRCUITS8  # noqa: E402

ROOT = Path(__file__).resolve().parent
RES, FIG = ROOT / "results_v21", ROOT.parent / "docs" / "figures"
INK, INK2, GRID, BLUE, ORANGE = "#191919", "#666666", "#e3e3e3", "#257de0", "#f47230"
FAMILY = {"qft": "QFT", "qaoa": "QAOA", "qnn": "QNN", "harvest_random": "Harvest random",
          "cdkm_ripple_carry_adder": "CDKM", "vqe_su2": "VQE-SU2"}
plt.rcParams.update({
    "font.family": ["Apple SD Gothic Neo", "AppleGothic"], "axes.unicode_minus": False, "font.size": 10,
    "text.color": INK, "axes.labelcolor": INK2, "xtick.color": INK2, "ytick.color": INK2, "axes.edgecolor": GRID,
    "axes.spines.top": False, "axes.spines.right": False, "axes.titlelocation": "left", "axes.titlesize": 11,
    "axes.titleweight": "bold", "savefig.dpi": 200, "savefig.bbox": "tight", "figure.facecolor": "white",
})


HALO = {"facecolor": "white", "edgecolor": "none", "pad": 1.0}  # keeps labels readable over gridlines


def gm(x) -> float:
    return float(np.exp(np.log(np.asarray(x, dtype=float)).mean()))


def save(fig, name: str) -> None:
    FIG.mkdir(exist_ok=True)
    fig.savefig(FIG / name)
    plt.close(fig)
    print(name)


def fig_primary(a) -> None:
    """Reduction in completion time by port condition, one panel per question."""
    conds = [("C3", "3"), ("C6", "6"), ("C9", "9"), ("R1", "테두리\n(32~56)")]
    titles = {"RQ1": "RQ1 전체 연산 고려\nU-M1 대 F-M1", "RQ2": "RQ2 최적화의 효과\nU-M1 대 G-CP", "RQ3": "RQ3 우회 경로\nU-M1 대 U-S1"}
    fig, axes = plt.subplots(1, 3, figsize=(9, 3.2), sharey=True)
    for ax, (q, title) in zip(axes, titles.items()):
        ax.axhline(0, color=INK2, lw=1)
        for x, (c, _) in enumerate(conds):
            if q == "RQ1" and c == "R1":  # identical by construction, not a measured zero effect
                y, err = 0.0, None
            else:
                v = a["by_condition"][q][c]
                y = 100 * (1 - v["gm"])
                err = [[y - 100 * (1 - v["ci95"][1])], [100 * (1 - v["ci95"][0]) - y]]
            ax.errorbar(x, y, yerr=err, fmt="o", ms=8, color=BLUE, elinewidth=2, mfc="white" if err is None else BLUE, mew=2)
            ax.annotate("동일" if err is None else f"{y:.1f}%", (x, y), xytext=(0, 10), textcoords="offset points", bbox=HALO, ha="center", color=INK)
        ax.set_title(title)
        ax.set_xticks(range(4), [t for _, t in conds])
        ax.set_xlim(-0.5, 3.5)
        ax.set_ylim(-1.5, 19)
        ax.grid(axis="y", color=GRID, lw=1)
        ax.set_axisbelow(True)
        ax.tick_params(length=0)
        ax.set_xlabel("Port 수")
    axes[0].set_ylabel("총 timestep 감소율 (%)")
    save(fig, "fig1_primary_by_ports.png")


def fig_tradeoff(p) -> None:
    fig, ax = plt.subplots(figsize=(6, 3.8))
    names = {"B0": ("원본 HARVEST", "right"), "B1": ("최종 단계 최적화", "left"), "G-CP": ("greedy", "left"),
             "F-M1": ("선별 후 최적화", "right"), "U-S1": ("단일 경로", "left"), "U-M1": ("통합 최적화", "right")}
    for m, v in p["timing_single_process"].items():
        x, y = v["time_vs_b0_gm"], v["makespan_vs_b0_gm"]
        name, side = names[m]
        ax.plot(x, y, "o", ms=9, color=BLUE)
        ax.annotate(name, (x, y), xytext=(10 if side == "left" else -10, -4), textcoords="offset points", bbox=HALO, ha=side, color=INK)
    ax.set_xscale("log")
    ax.set_xticks([0.5, 1, 2, 5], ["0.5배", "1배", "2배", "5배"])
    ax.minorticks_off()
    ax.set_xlim(0.33, 8)
    ax.set_ylim(0.82, 1.02)
    ax.grid(color=GRID, lw=1)
    ax.set_axisbelow(True)
    ax.tick_params(length=0)
    ax.set_xlabel("Compile time (원본 대비, 로그 축)")
    ax.set_ylabel("총 timestep 수 (원본 = 1)")
    ax.set_title("왼쪽 아래일수록 우수")
    save(fig, "fig2_time_tradeoff.png")


def pmax_table() -> pd.DataFrame:
    m = pd.read_csv(RES / "main.csv")
    m = m[m.instance.isin(CIRCUITS8) & m.condition.isin(["C6", "R1"]) & m.method.isin(["G-CP", "U-M1"])].assign(P=4)
    extra = pd.concat([pd.read_csv(RES / f) for f in ("p4_ablation.csv", "p4_pmax_extra.csv")])
    extra["P"] = extra.options.map(lambda o: json.loads(o).get("p_max"))
    d = pd.concat([m, extra[extra.P.notna()]])
    d["P"] = d.P.astype(int)
    w = d.pivot(index=["condition", "instance"], columns=["method", "P"], values="makespan")
    rows = []
    for (meth, p) in w.columns:
        for c in ("C6", "R1"):
            r = (w[(meth, p)] / w[("G-CP", 4)]).xs(c, level="condition")
            if r.notna().all():
                rows.append({"condition": c, "method": meth, "P": p, "vs_gcp_p4": gm(r)})
    return pd.DataFrame(rows).sort_values(["condition", "method", "P"])


def fig_pmax(t: pd.DataFrame) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(9, 3.4), sharey=True, gridspec_kw={"width_ratios": [4, 6]})
    for ax, c, ticks, title in (
        (axes[0], "C6", [2, 3, 4, 6], "상단 6-port"), (axes[1], "R1", [2, 3, 4, 6, 12, 100], "테두리 port (40~56개)"),
    ):
        pos = {p: i for i, p in enumerate(ticks)}
        ax.axvline(pos[4], color=INK2, lw=1.5, ls=(0, (6, 4)))
        ax.annotate("본 실험 설정", (pos[4], 1.17), xytext=(5, 0), textcoords="offset points", bbox=HALO, color=INK2, va="top")
        for meth, name, color in (("U-M1", "통합 최적화", BLUE), ("G-CP", "greedy", ORANGE)):
            s = t[(t.condition == c) & (t.method == meth)]
            xs = [pos[p] for p in s.P]
            ax.plot(xs, s.vs_gcp_p4, "-o", color=color, lw=2, ms=8, mec="white", mew=1.5, label=name)
            ax.annotate(f"{name} {s.vs_gcp_p4.iloc[-1]:.3f}", (xs[-1], s.vs_gcp_p4.iloc[-1]), xytext=(9, -3), textcoords="offset points", bbox=HALO, color=INK)
        ax.set_xticks(range(len(ticks)), ["전부" if (p == 100 or (c == "C6" and p == 6)) else str(p) for p in ticks])
        ax.set_xlim(-0.3, len(ticks) - 0.1)
        ax.set_ylim(0.83, 1.18)
        ax.set_title(title)
        ax.grid(axis="y", color=GRID, lw=1)
        ax.set_axisbelow(True)
        ax.tick_params(length=0)
        ax.set_xlabel("연산당 후보 port 수")
    axes[0].set_ylabel("총 timestep 수 (후보 4개인 greedy = 1)")
    axes[0].legend(frameon=False, loc="lower left")
    save(fig, "fig3_pmax_sensitivity.png")


def fig_dag(a) -> None:
    s = a["s1"]["by_family"]
    order = sorted(FAMILY, key=lambda f: s["C"]["RQ2"][f]["gm"], reverse=True)
    fig, ax = plt.subplots(figsize=(6.6, 3.4))
    ax.axvline(1, color=INK2, lw=1)
    for y, f in enumerate(order):
        w, c = s["W"]["RQ2"][f]["gm"], s["C"]["RQ2"][f]["gm"]
        ax.plot([w, c], [y, y], color=GRID, lw=3, zorder=1)
        ax.plot(w, y, "o", ms=9, mfc="white", mec=INK2, mew=2, label="Wire-DAG" if y == 0 else None)
        ax.plot(c, y, "o", ms=9, color=INK, label="Anti-commutation DAG" if y == 0 else None)
        ax.annotate(f"{c:.3f}", (c, y), xytext=(10 if c >= w else -10, -4), textcoords="offset points", bbox=HALO, ha="left" if c >= w else "right", color=INK)
    ax.set_yticks(range(len(order)), [FAMILY[f] for f in order])
    ax.set_xlim(0.84, 1.14)
    ax.set_ylim(-0.6, 5.6)
    ax.grid(axis="x", color=GRID, lw=1)
    ax.set_axisbelow(True)
    ax.tick_params(length=0)
    ax.set_xlabel("통합 최적화 / greedy 총 timestep 비율 (1보다 작으면 통합 최적화가 우수)")
    ax.legend(frameon=False, loc="upper center", bbox_to_anchor=(0.5, 1.16), ncol=2)
    save(fig, "fig4_dag_by_family.png")


def main() -> None:
    a = json.loads((RES / "analysis_v21.json").read_text())
    p = json.loads((RES / "analysis_phase4.json").read_text())
    t = pmax_table()
    t.to_csv(RES / "pmax_sensitivity.csv", index=False)
    fig_primary(a)
    fig_tradeoff(p)
    fig_pmax(t)
    fig_dag(a)


if __name__ == "__main__":
    main()
