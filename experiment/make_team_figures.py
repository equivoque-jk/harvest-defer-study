"""Figures for the team-facing report (plain names instead of code names). Data: results_v21/ and one traced step.

    PYTHONHASHSEED=0 ../.venv/bin/python make_team_figures.py   -> ../report/figures/*.png
"""
from __future__ import annotations

import json

import matplotlib.pyplot as plt
import pandas as pd
from matplotlib.patches import FancyBboxPatch

import make_figures_v21 as base
from make_figures_v21 import BLUE, FAMILY, GRID, HALO, INK, INK2, ORANGE, RES
from run_phase4 import trace
from run_v21 import CIRCUITS, load_dag, make_processor

base.FIG = base.ROOT.parent / "report" / "figures"
base.FIG.mkdir(parents=True, exist_ok=True)
EXAMPLE = "harvest_random-12-s201202"
A = json.loads((RES / "analysis_v21.json").read_text())


def example() -> dict:
    """First step of a real 12-qubit circuit with 3 ports: who waits, and who each method picks."""
    dep = load_dag(EXAMPLE, "W")
    ready = [i for i in range(dep.num_ops) if not dep.preds[i]]
    runs = {m: trace(EXAMPLE, "C3", m) for m in ("B0", "G-CP", "U-M1")}
    return {
        # length of the longest dependency chain after each op, not counting the op itself (= CP - 1)
        "successors": [dep.cp[i] - 1 for i in ready],
        "routes": [o["cells"] for o in runs["B0"]["steps"][0]["ops"]],
        "picked": {m: [ready.index(o["op"]) for o in r["steps"][0]["ops"]] for m, r in runs.items()},
        "steps": {m: r["makespan"] for m, r in runs.items()},
    }


def fig_layout(ex: dict) -> None:
    """The two extremes of port supply on the same 12-qubit grid; left panel shows HARVEST's real first step."""
    fig, axes = plt.subplots(1, 2, figsize=(9.4, 4.3))
    for ax, c, title in ((axes[0], "C3", "(a) 상단 3-port"), (axes[1], "R1", "(b) 테두리 port (32개)")):
        eng = make_processor(c, CIRCUITS[EXAMPLE]["width"])[0].eng
        shades = (ORANGE, "#b5470f", "#f9b48f")  # one shade per operation so touching routes stay distinct
        routes = {tuple(n): s for r, s in zip(ex["routes"], shades) for n in r} if c == "C3" else {}
        kind = {cell: name for name, p in eng.patches.items() for cell in p.cells}
        for x in range(eng.W):
            for y in range(eng.H):
                name = kind.get((x, y), "")
                fc = "#8a8a8a" if name.startswith("q_") else BLUE if name else routes.get((x, y), "#f1f1f1")
                ax.add_patch(FancyBboxPatch((x + 0.05, y + 0.05), 0.9, 0.9, boxstyle="round,pad=0,rounding_size=0.08", lw=0, fc=fc))
        ax.set_xlim(0, eng.W)
        ax.set_ylim(eng.H, 0)
        ax.set_aspect("equal")
        ax.axis("off")
        ax.set_title(title)
    keys = [(BLUE, "Magic state port"), ("#8a8a8a", "Data qubit"), (ORANGE, "한 timestep에 사용한 경로"), ("#f1f1f1", "빈 routing 영역")]
    fig.legend([plt.Rectangle((0, 0), 1, 1, fc=k) for k, _ in keys], [n for _, n in keys], ncol=4, frameon=False, loc="lower center", bbox_to_anchor=(0.5, -0.03))
    base.save(fig, "1_layout.png")


def fig_example(ex: dict) -> None:
    fig, axes = plt.subplots(2, 1, figsize=(8.2, 4.1))
    for ax, m, title in (
        (axes[0], "B0", f"(a) 원본 HARVEST: 회로 순서대로 3개 선택 (총 {ex['steps']['B0']} timestep)"),
        (axes[1], "G-CP", f"(b) greedy: 후속 연산이 많은 순서로 3개 선택 (총 {ex['steps']['G-CP']} timestep)"),
    ):
        for x, n in enumerate(ex["successors"]):
            on = x in ex["picked"][m]
            ax.add_patch(FancyBboxPatch((x + 0.06, 0), 0.88, 1, boxstyle="round,pad=0,rounding_size=0.08", lw=0, fc=BLUE if on else "#ececec"))
            ax.text(x + 0.5, 0.5, str(n), ha="center", va="center", fontsize=20, color="white" if on else INK2, weight="bold")
            ax.text(x + 0.5, -0.12, f"연산 {x + 1}", ha="center", va="top", color=INK2)
        ax.set_xlim(0, len(ex["successors"]))
        ax.set_ylim(-0.4, 1.05)
        ax.axis("off")
        ax.set_title(title)
    fig.subplots_adjust(hspace=0.42)
    base.save(fig, "2_example.png")


def fig_overall() -> None:
    v = A["makespan_vs_b0"]["all"]
    rows = [("통합 최적화", "U-M1"), ("greedy", "G-CP"), ("선별 후 최적화", "F-M1"), ("최종 단계 최적화", "B1"), ("통합 최적화 (단일 경로)", "U-S1")]
    fig, ax = plt.subplots(figsize=(7.4, 2.7))
    for y, (_, m) in enumerate(reversed(rows)):
        r = 100 * (1 - v[m])
        ax.barh(y, r, height=0.55, color=BLUE)
        ax.text(r + 0.15, y, f"{r:.1f}%", va="center", color=INK)
    ax.set_yticks(range(len(rows)), [n for n, _ in reversed(rows)], color=INK)
    ax.set_xlim(0, 12)
    ax.set_xticks([])
    ax.spines["bottom"].set_visible(False)
    ax.tick_params(length=0)
    base.save(fig, "3_overall.png")


def fig_by_ports() -> None:
    conds = [("C3", "3"), ("C6", "6"), ("C9", "9"), ("R1", "테두리\n(32~56)")]
    titles = {"RQ1": "(a) 전체 대기 연산 고려", "RQ3": "(b) 우회 경로 허용", "RQ2": "(c) greedy 대비 최적화"}
    fig, axes = plt.subplots(1, 3, figsize=(9.4, 3), sharey=True)
    for ax, (q, title) in zip(axes, titles.items()):
        for x, (c, _) in enumerate(conds):
            r = 0.0 if (q, c) == ("RQ1", "R1") else 100 * (1 - A["by_condition"][q][c]["gm"])
            ax.bar(x, r, width=0.5, color=BLUE)
            ax.text(x, r + 0.35, f"{r:.1f}%" if r else "차이 없음", ha="center", color=INK)
        ax.set_title(title)
        ax.set_xticks(range(4), [t for _, t in conds])
        ax.set_ylim(0, 18)
        ax.set_yticks([])
        ax.spines["left"].set_visible(False)
        ax.tick_params(length=0)
        ax.set_xlabel("Port 수")
    base.save(fig, "4_by_ports.png")


def fig_candidates() -> None:
    t = pd.read_csv(RES / "pmax_sensitivity.csv")
    fig, axes = plt.subplots(1, 2, figsize=(9.4, 3.5), sharey=True, gridspec_kw={"width_ratios": [4, 6]})
    for ax, c, ticks, title in ((axes[0], "C6", [2, 3, 4, 6], "(a) 상단 6-port"), (axes[1], "R1", [2, 3, 4, 6, 12, 100], "(b) 테두리 port")):
        pos = {p: i for i, p in enumerate(ticks)}
        ax.axvline(pos[4], color=INK2, lw=1.5, ls=(0, (6, 4)))
        ax.annotate("본 실험 설정", (pos[4], 117), xytext=(6, 0), textcoords="offset points", color=INK2, va="top", bbox=HALO)
        for m, name, color in (("U-M1", "통합 최적화", BLUE), ("G-CP", "greedy", ORANGE)):
            s = t[(t.condition == c) & (t.method == m)]
            xs, ys = [pos[p] for p in s.P], 100 * s.vs_gcp_p4
            ax.plot(xs, ys, "-o", color=color, lw=2, ms=8, mec="white", mew=1.5, label=name)
            ax.annotate(f"{ys.iloc[-1]:.0f}", (xs[-1], ys.iloc[-1]), xytext=(9, -4), textcoords="offset points", color=INK, bbox=HALO)
        ax.set_xticks(range(len(ticks)), ["전부" if p == 100 or (c == "C6" and p == 6) else str(p) for p in ticks])
        ax.set_xlim(-0.3, len(ticks) - 0.5)
        ax.set_ylim(83, 118)
        ax.set_title(title)
        ax.grid(axis="y", color=GRID, lw=1)
        ax.set_axisbelow(True)
        ax.tick_params(length=0)
        ax.set_xlabel("연산당 후보 port 수")
    axes[0].set_ylabel("총 timestep 수\n(본 실험의 greedy = 100)")
    axes[1].legend(frameon=False, loc="lower left")
    base.save(fig, "5_candidates.png")


def fig_input_order() -> None:
    s = A["s1"]["by_family"]
    pct = lambda tag, f: 100 * (s[tag]["RQ2"][f]["gm"] - 1)
    order = sorted(FAMILY, key=lambda f: pct("C", f), reverse=True)
    fig, ax = plt.subplots(figsize=(7.4, 3.5))
    ax.axvline(0, color=INK2, lw=1)
    for y, f in enumerate(order):
        w, c = pct("W", f), pct("C", f)
        ax.plot([w, c], [y, y], color=GRID, lw=3, zorder=1)
        ax.plot(w, y, "o", ms=9, mfc="white", mec=INK2, mew=2, label="회로 순서 유지" if y == 0 else None)
        ax.plot(c, y, "o", ms=9, color=INK, label="commute하는 연산의 순서 제약 제거" if y == 0 else None)
        ax.annotate(f"{c:+.0f}%", (c, y), xytext=(10 if c >= w else -10, -4), textcoords="offset points", ha="left" if c >= w else "right", color=INK, bbox=HALO)
    ax.set_yticks(range(len(order)), [FAMILY[f] for f in order], color=INK)
    ax.set_xlim(-16, 14)
    ax.set_xticks([-10, -5, 0, 5, 10], ["-10%", "-5%", "0", "+5%", "+10%"])
    ax.set_ylim(-0.6, 5.6)
    ax.tick_params(length=0)
    ax.set_xlabel("greedy 대비 통합 최적화의 총 timestep 수 변화 (음수: 통합 최적화가 우수)")
    ax.legend(frameon=False, loc="upper center", bbox_to_anchor=(0.45, 1.17), ncol=2)
    base.save(fig, "6_input_order.png")


if __name__ == "__main__":
    ex = example()
    print(ex)
    (RES / "team_example.json").write_text(json.dumps({"instance": EXAMPLE, "condition": "C3", **ex}) + "\n")
    fig_layout(ex)
    fig_example(ex)
    fig_overall()
    fig_by_ports()
    fig_candidates()
    fig_input_order()
