"""Post-score graphics for G2c. No fitting, selection or outcome joins."""
import csv
import json
import math
import os
from pathlib import Path
from tempfile import gettempdir

os.environ.setdefault("MPLCONFIGDIR", str(Path(gettempdir()) / "harvest_g2c_mpl"))
os.environ.setdefault("XDG_CACHE_HOME", str(Path(gettempdir()) / "harvest_g2c_cache"))
import matplotlib as mpl
mpl.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.font_manager import FontProperties
from matplotlib.patches import Rectangle
from matplotlib.ticker import MaxNLocator

ROOT = Path("results/followup/G2c")
TAUS = ("0", "0.25", "0.5", "1", "2", "inf")
TAGS = ("D", "NEW")
FONT = FontProperties(fname="/System/Library/Fonts/AppleSDGothicNeo.ttc")
INK, MUTED, RULE = "#163044", "#476276", "#D3E0E7"
BLUE, TEAL, RUST, PALE = "#315CA1", "#007669", "#B44719", "#FFF2E6"


def read(root, tag, table):
    with (root / tag / (table + ".csv")).open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def fmt(x, n=4):
    return (f"{x:+.{n}f}" if abs(x) >= .5 * 10**-n else f"{0:.{n}f}").replace("-", "−")


def text(ax, x, y, s, size=12, c=INK, ha="left", number=False):
    props = {"fontfamily": "DejaVu Sans"} if number else {"fontproperties": FONT}
    ax.text(x, y, s, fontsize=size, color=c, ha=ha, va="center", **props)


def page(title, subtitle, label):
    f = plt.figure(figsize=(14, 8), facecolor="white")
    a = f.add_axes([0, 0, 1, 1])
    a.set(xlim=(0, 100), ylim=(0, 100))
    a.axis("off")
    text(a, 3.65, 93.7, title, 23)
    text(a, 3.7, 87.5, subtitle, 13, MUTED)
    text(a, 96.3, 94, label, 11, TEAL, "right", True)
    a.plot([3.7, 96.3], [83.3]*2, color=RULE)
    return f, a


def finish(f, output):
    f.savefig(output, dpi=150, metadata={"Software": "G2c"})
    plt.close(f)


def threshold(data, selected, output):
    f, a = page("중심 보호 기준을 높이면 완주 시간은 어떻게 달라지는가?",
                "보호율은 회로와 배치에 같은 가중치를 준 값이다. 단축량이 양수이면 고정 BC보다 빠르다.",
                "G2c    /    01")
    for x, c, marker, s in [(4.15, BLUE, "s", "D  ·  회로 단위 교차검증"),
                             (25, TEAL, "o", "F NEW  ·  고정 예측과 회로 재표집 95% 구간")]:
        a.scatter(x, 79, s=58, color=c, marker=marker)
        text(a, x+1.35, 79, s, 12.2, c)
    text(a, 96, 79, "강조한 행은 D에서 선택한 기준", 12.2, RUST, "right")
    for x, s in [(8.3, "임계값 (step)"), (24.1, "중심 A 보호율"), (38.7, "비율"),
                 (59.5, "고정 BC 대비 추가 단축 (step)"), (79.9, "평균"), (90.8, "F NEW 95% 구간")]:
        text(a, x, 72.5, s, 12.1, MUTED, "center")
    records = [r for tag in TAGS for r in data[tag].values()]
    pmax = max(.05, math.ceil(20 * max(float(r["p"]) for r in records))/20)
    values = [float(r[k]) for r in records for k in
              ("delta_BC", "delta_BC_lo", "delta_BC_hi") if r.get(k)]
    ticks = MaxNLocator(nbins=5, steps=[1, 2, 2.5, 5, 10]).tick_values(
        min(-.01, min(values)), max(.01, max(values)))
    def xp(x):
        return 15 + 18 * x / pmax
    def xd(x):
        return 44.5 + 30 * (x-ticks[0]) / (ticks[-1]-ticks[0])
    for j, t in enumerate(TAUS):
        y = 64.4-8.7*j
        color = PALE if t == selected else ("#F4F8FA" if j % 2 else "white")
        a.add_patch(Rectangle((3.4, y-4.32), 93.2, 8.64, fc=color, ec="none", zorder=0))
        if t == selected:
            a.add_patch(Rectangle((3.4, y-4.32), .32, 8.64, fc=RUST, ec="none"))
        text(a, 8.3, y, "∞" if t == "inf" else t, 15, RUST if t == selected else INK,
             "center", True)
        for tag, offset, c, marker in [("D", 1.85, BLUE, "s"), ("NEW", -1.85, TEAL, "o")]:
            r = data[tag][t]
            p, delta = float(r["p"]), float(r["delta_BC"])
            yy = y + offset
            a.plot([xp(0), xp(p)], [yy]*2, color=c, lw=5.4, solid_capstyle="butt")
            a.scatter(xp(p), yy, color=c, s=23, marker=marker, zorder=4)
            a.scatter(xd(delta), yy, color=c, s=69, marker=marker,
                      edgecolors="white", linewidth=.9, zorder=4)
            text(a, 38.5, yy, f"{100*p:.2f}%", 10.5, c, "center", True)
            text(a, 79.9, yy, fmt(delta), 10.8, c, "center", True)
            if tag == "NEW":
                lo, hi = float(r["delta_BC_lo"]), float(r["delta_BC_hi"])
                a.plot([xd(lo), xd(hi)], [yy]*2, c=c, lw=2.3, marker="|", markersize=8)
                text(a, 90.8, yy, f"[{fmt(lo)}, {fmt(hi)}]", 9.7, c, "center", True)
    for pos, label in [(xp(x), f"{x:.0%}") for x in (0, pmax)] + [
            (xd(x), "0" if abs(x) < 1e-9 else fmt(x, 3).rstrip("0")) for x in ticks]:
        a.plot([pos]*2, [16.6, 68.7], color=MUTED if label == "0" else RULE,
               lw=1.25 if label == "0" else .9, zorder=1)
        text(a, pos, 13.5, label, 10, MUTED, "center", True)
    text(a, 3.7, 6.3,
         "임계값 0은 MSNR의 기존 선택 기준이고 ∞는 항상 BC를 고른다.  "
         "F NEW의 구간은 모형과 임계값을 고정하고 회로를 10,000회 재표집해 구했다.", 12, MUTED)
    finish(f, output)


def rank(data, fixed, selected, output):
    f, a = page("보호율을 맞추면 예측 순위는 얼마나 유용한가?",
                "각 회로·배치에서 같은 비율로 A를 보호한다. 세로축은 고정 BC 대비 추가 단축량이며 단위는 logical step이다.",
                "G2c    /    02")
    specs = (("oracle", BLUE, "^", "--", "실제 결과로 정한 상한"),
             ("random", MUTED, "s", ":", "무작위 선택"),
             ("delta_BC", TEAL, "o", "-", "MSNR 예측 순위"))
    for x, (_, c, marker, ls, title) in zip((4, 28, 47), specs):
        a.plot([x, x+3.6], [78.7]*2, color=c, lw=2, ls=ls)
        a.scatter(x+1.8, 78.7, color=c, marker=marker, s=57, zorder=4)
        text(a, x+4.6, 78.7, title, 12, c)
    a.scatter(71.7, 78.7, marker="D", s=97, facecolors="none", edgecolors=RUST, linewidth=2)
    text(a, 73.5, 78.7, "D에서 고른 임계값의 실제 선택", 12, RUST)
    points = {tag: (100*float(fixed[tag][selected]["p"]),
                    float(fixed[tag][selected]["delta_BC"])) for tag in TAGS}
    values = [float(row[key]) for tag in TAGS for row in data[tag]
              if float(row["q"]) <= .25 for key, *_ in specs] + [y for x, y in points.values()]
    top = max(.01, max(values))
    bot = min(-.01, min(values))
    pad = .09 * (top - bot)
    xmax = max(25, *(x for x, y in points.values()))
    for tag, left, title in [("D", .083, "D  ·  회로 단위 교차검증"),
                             ("NEW", .566, "F NEW  ·  고정 예측")]:
        ax = f.add_axes((left, .29, .394, .377))
        rows = [r for r in data[tag] if float(r["q"]) <= .25]
        x = [100*float(r["q"]) for r in rows]
        ax.set(xlim=(-1.3, xmax+1.3), ylim=(bot-pad, top+pad))
        ax.set_xticks(x, labels=[f"{z:g}%" for z in x])
        ax.yaxis.set_major_locator(MaxNLocator(nbins=6))
        ax.tick_params(labelsize=10, length=0, pad=7, colors=MUTED)
        ax.spines[:].set_visible(False)
        ax.grid(axis="y", linewidth=.8, color=RULE)
        ax.axhline(0, color=MUTED, lw=1.1)
        for key, c, marker, ls, _ in specs:
            ax.plot(x, [float(r[key]) for r in rows], lw=2.1, ls=ls, color=c,
                    marker=marker, ms=6, zorder=3)
        actual, effect = points[tag]
        ax.scatter(actual, effect, marker="D", s=163, facecolors="none",
                   edgecolors=RUST, linewidths=2.1, zorder=6)
        mid = left*100 + 19.7
        text(a, mid, 71.5, title, 14, INK, "center")
        text(a, mid, 20.1, "임계값 정책", 12, RUST, "right")
        text(a, mid+1, 20.1, f"{actual:.2f}%   /   {fmt(effect)}", 11.6, RUST, "left", True)
        endpoint, = (r for r in data[tag] if float(r["q"]) == 1.)
        text(a, mid, 15.3, "100% 보호 시 세 방식 공통", 11.7, MUTED, "right")
        text(a, mid+1, 15.3, fmt(float(endpoint["delta_BC"])), 11.6, MUTED, "left", True)
    a.plot([3.7, 96.3], [11.3]*2, color=RULE)
    text(a, 3.7, 6.5,
         "상한은 조건별로 같은 보호율을 적용할 때만 유효하다. 다이아몬드는 조건별 보호율이 달라질 수 있는 임계값 정책의 평균을 나타낸다.",
         12, MUTED)
    finish(f, output)


def render(root):
    selected = str(json.loads((root / "D/selection.json").read_text())["tau"])
    fixed = {tag: {r["tau"]: r for r in read(root, tag, "threshold")} for tag in TAGS}
    by_rate = {tag: sorted(read(root, tag, "rank"), key=lambda r: float(r["q"])) for tag in TAGS}
    out = root / "figures"
    out.mkdir(exist_ok=True)
    threshold(fixed, selected, out / "threshold.png")
    rank(by_rate, fixed, selected, out / "rank.png")


if __name__ == "__main__":
    render(ROOT)
