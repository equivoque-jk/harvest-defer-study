"""Tables and figures of the follow-up. Reads results/ and ../experiment/results_v21/main.csv, writes results/summary.json,
results/lower_bound.csv and figures/.

    PYTHONHASHSEED=0 PYTHONPATH=../harvest/src ../.venv/bin/python analyze_followup.py
"""
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

import run_followup as U  # noqa: E402
from lower_bound import lower_bound, positions  # noqa: E402

HERE = Path(__file__).resolve().parent
RES, FIG = HERE / "results", HERE / "figures"
LAYOUTS = ["C3", "S3", "C6", "C9", "R1", "R15"]
FAMILIES = ["qaoa", "qft", "harvest_random", "qnn", "vqe_su2", "cdkm_ripple_carry_adder"]
KEY = ["instance", "condition"]
INK, INK2, GRID, BLUE, ORANGE = "#191919", "#666666", "#e3e3e3", "#257de0", "#f47230"


def ratio(d, a, b):
    """Geometric mean with equal weight for every family x width x layout cell."""
    return float(np.exp(np.log(d[a] / d[b]).groupby([d.family, d.width, d.condition]).mean().mean()))


def interval(d, a, b, draws=10000):
    """95% bootstrap over circuits. Families with one circuit per width resample their widths."""
    rng = np.random.default_rng(20261221)
    x = np.log(d[a] / d[b]).groupby([d.family, d.width, d.instance]).mean().reset_index(name="v")
    seeded = x[x.family.isin(["qaoa", "harvest_random"])]
    groups = [(g.v.to_numpy(), 1) for _, g in seeded.groupby(["family", "width"])]
    groups += [(g.v.to_numpy(), len(g)) for _, g in x.drop(seeded.index).groupby("family")]
    total = sum(n * v[rng.integers(0, len(v), (draws, len(v)))].mean(axis=1) for v, n in groups)
    return [round(float(q), 4) for q in np.exp(np.percentile(total / sum(n for _, n in groups), [2.5, 97.5]))]


def load():
    wide, new, combined, d1 = (pd.read_csv(RES / f"{n}.csv") for n in ("wide", "new", "combined", "d1"))
    main = pd.read_csv(HERE.parent / "experiment/results_v21/main.csv")
    known = main.pivot(index=KEY, columns="method", values="makespan")
    known["wide"] = wide.set_index(KEY).makespan
    known["wide"] = known["wide"].fillna(known["U-M1"])  # C3, S3 and R15 use the main experiment's candidates
    fresh = new.pivot(index=KEY, columns="method", values="makespan").rename(columns={"U-M1-wide": "wide"})
    out = {}
    for name, d in (("known", known), ("new", fresh)):
        d = d.join(combined.set_index(KEY).makespan.rename("combined"))
        d = d.join(d1.pivot(index=KEY, columns="method", values="makespan")).reset_index()
        d["family"], d["width"] = zip(*[(U.R.CIRCUITS[i]["family"], U.R.CIRCUITS[i]["width"]) for i in d.instance])
        out[name] = d
    assert len(out["known"]) == 336 and len(out["new"]) == 240
    return out


def add_bound(d):
    pos = {}
    for i in d.instance.unique():
        U.R.INPUT_DIR = HERE / "circuits" if i in U.NEW else U.MAIN_INPUTS
        pos[i] = positions(U.R.load_dag(i, "W"))
    ports = {(c, w): len(U.R.make_processor(c, w)[0].magic_terminals) for c in LAYOUTS for w in d.width.unique()}
    d["bound"] = [lower_bound(*pos[r.instance], ports[r.condition, r.width], U.R.CONDITIONS[r.condition][2]) for r in d.itertuples()]
    for m in [c for c in d if c in ("B0", "B1", "F-M1", "G-CP", "U-S1", "U-M1", "wide", "D1", "D1+56", "combined")]:
        assert (d[m].isna() | (d[m] >= d.bound)).all(), m


def summarize(data):
    out = {}
    for name, d in data.items():
        methods = [m for m in ("G-CP", "U-M1", "wide", "D1", "D1+56", "combined") if m in d]
        s = out[name] = {"conditions": len(d), "reduction_pct": {}, "above_bound_pct": {}, "at_bound": {}, "longer_than_original": {}}
        for m in ["B0"] + methods:
            e = d.dropna(subset=[m])
            pick = {"all": e} | {c: e[e.condition == c] for c in LAYOUTS} | {f: e[e.family == f] for f in FAMILIES}
            if m != "B0":
                s["reduction_pct"][m] = {k: round(100 * (1 - ratio(v, m, "B0")), 2) for k, v in pick.items()}
                s["longer_than_original"][m] = int((e[m] > e.B0).sum())
            s["above_bound_pct"][m] = {k: round(100 * (ratio(v, m, "bound") - 1), 2) for k, v in pick.items()}
            s["at_bound"][m] = int((e[m] == e.bound).sum())
        s["comparisons"] = {}
        for a, b in (("combined", "D1"), ("combined", "wide"), ("combined", "G-CP"), ("combined", "D1+56"), ("wide", "G-CP"), ("D1", "G-CP")):
            e = d.dropna(subset=[a, b])
            s["comparisons"][f"{a} / {b}"] = {"ratio": round(ratio(e, a, b), 4), "ci95": interval(e, a, b),
                                              "fewer_equal_more": [int((e[a] < e[b]).sum()), int((e[a] == e[b]).sum()), int((e[a] > e[b]).sum())]}
    k = data["known"]
    out["known"]["bound_by_family_and_layout"] = {f: {c: round(100 * (ratio(k[(k.family == f) & (k.condition == c)], "combined", "bound") - 1), 1)
                                                     for c in LAYOUTS} for f in FAMILIES}
    settings = pd.read_csv(RES / "settings.csv").merge(k[KEY + ["family", "width", "B0"]], on=KEY)
    out["settings_reduction_pct"] = {m: round(100 * (1 - ratio(g, "makespan", "B0")), 2) for m, g in settings.groupby("setting")}
    t = pd.read_csv(RES / "timing.csv").pivot_table(index=KEY, columns="method", values="total_sec")
    out["compile_time"] = {m: {"mean_sec": round(float(t[m].mean()), 2), "vs_original": round(float(np.exp(np.log(t[m] / t.B0).mean())), 2)} for m in t}
    return out


def figures(s):
    plt.rcParams.update({"font.family": ["Apple SD Gothic Neo", "AppleGothic"], "axes.unicode_minus": False, "font.size": 11, "text.color": INK,
                         "axes.labelcolor": INK2, "xtick.color": INK, "ytick.color": INK2, "axes.edgecolor": GRID, "axes.spines.top": False,
                         "axes.spines.right": False, "savefig.dpi": 200, "savefig.bbox": "tight", "figure.facecolor": "white"})
    FIG.mkdir(exist_ok=True)
    rows = [("Greedy", "G-CP", BLUE), ("통합 최적화 (후보 port 확대)", "wide", BLUE), ("D1", "D1", ORANGE), ("결합안", "combined", INK)]
    fig, axes = plt.subplots(1, 2, figsize=(9.6, 2.9), sharey=True, gridspec_kw={"width_ratios": [1.5, 1], "wspace": 0.08})
    red = [s["new"]["reduction_pct"][m]["all"] for _, m, _ in rows]
    sec = [s["compile_time"][{"wide": "U-M1-wide"}.get(m, m)]["vs_original"] if m != "D1" else s["d1_time"] for _, m, _ in rows]
    for ax, values, text, title in ((axes[0], red, "{:.1f}%", "총 timestep 감소율 (새 회로)"), (axes[1], sec, "{:.2f}배", "Compile time (원본 대비)")):
        ax.barh(range(4), values, color=[c for *_, c in rows], height=0.56)
        for y, v in enumerate(values):
            ax.annotate(text.format(v), (v, y), xytext=(6, 0), textcoords="offset points", va="center")
        ax.set_title(title, loc="left", fontsize=11, weight="bold")
        ax.set_xticks([])
        ax.spines["bottom"].set_visible(False)
        ax.set_xlim(0, max(values) * 1.22)
    axes[0].set_yticks(range(4), [n for n, *_ in rows])
    axes[0].tick_params(length=0)
    axes[1].tick_params(length=0)
    axes[0].invert_yaxis()
    fig.savefig(FIG / "1_combined.png")
    plt.close(fig)

    names = ["상단\n3-port", "상단 3-port\n(넓은 간격)", "상단\n6-port", "상단\n9-port", "테두리", "테두리\n(느린 공급)"]
    fig, ax = plt.subplots(figsize=(9.6, 3.9))
    ax.grid(axis="y", color=GRID, lw=0.8)
    ax.set_axisbelow(True)
    for k, (m, label, color) in enumerate((("B0", "원본 HARVEST", "#b9bec4"), ("G-CP", "Greedy", BLUE), ("combined", "결합안", INK))):
        v = [s["known"]["above_bound_pct"][m][c] for c in LAYOUTS]
        x = np.arange(6) + (k - 1) * 0.27
        ax.bar(x, v, 0.25, color=color, label=label)
        for a, b in zip(x, v):
            ax.annotate(f"{b:.1f}", (a, b), xytext=(0, 3), textcoords="offset points", ha="center", fontsize=9)
    ax.set_xticks(range(6), names)
    ax.tick_params(length=0)
    ax.set_ylabel("하한보다 많은 timestep (%)")
    ax.legend(frameon=False, loc="upper left")
    fig.savefig(FIG / "2_lower_bound.png")
    plt.close(fig)


if __name__ == "__main__":
    data = load()
    for d in data.values():
        add_bound(d)
    summary = summarize(data)
    summary["d1_time"] = json.loads((RES / "d1_timing.json").read_text())["vs_original"]
    (RES / "summary.json").write_text(json.dumps(summary, indent=1, ensure_ascii=False) + "\n")
    columns = KEY + ["bound", "B0", "G-CP", "wide", "D1", "combined"]
    pd.concat([d[columns] for d in data.values()]).astype({c: int for c in columns[2:]}).to_csv(RES / "lower_bound.csv", index=False, lineterminator="\n")
    figures(summary)
    for name in data:
        print(name, {m: v["all"] for m, v in summary[name]["reduction_pct"].items()}, "at bound", summary[name]["at_bound"])
    print(summary["compile_time"])
