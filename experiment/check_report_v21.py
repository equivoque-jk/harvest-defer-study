"""Check every result quoted in docs/technical_report.md against the raw CSV files (plan Phase 5.2).

Ratios are recomputed here from the CSVs, without analyze_v21/analyze_phase4, so a bug there would show up too.
Only the bootstrap intervals are read from analysis_v21.json.
    ../.venv/bin/python check_report_v21.py
"""
from __future__ import annotations

import csv
import json
import math
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent
RES = ROOT / "results_v21"
text = (ROOT.parent / "docs" / "technical_report.md").read_text()
rows = lambda f: list(csv.DictReader((RES / f).open(newline="")))
gm = lambda xs: math.exp(sum(map(math.log, xs)) / len(xs))
main, s1, abl, extra, timing, tie = map(rows, ("main.csv", "s1.csv", "p4_ablation.csv", "p4_pmax_extra.csv", "p4_timing.csv", "tie.csv"))
A = json.loads((RES / "analysis_v21.json").read_text())
FAM = {r["instance"]: (r["family"], r["width"]) for r in main}
CONDS = ["C3", "C6", "C9", "S3", "R1", "R15"]
DESIGN = {"qaoa-32-s103200", "qaoa-40-s104000", "qft-32", "qft-40", "harvest_random-32-s203200", "vqe_su2-32", "qaoa-20-s102000"}
index = lambda rs, v="makespan": {(r["instance"], r["condition"], r["method"]): float(r[v]) for r in rs}
M, C, STV = index(main), index(s1), index(main, "STV_used")

failures, checked = [], 0


def expect(fragment: str, where: str = text) -> None:
    global checked
    checked += 1
    if fragment not in where:
        failures.append(fragment)


def cells(a, b, conds, src=M, keep=lambda i: True, family=None):
    """Equal weight per family x width cell."""
    g = defaultdict(list)
    for i in {k[0] for k in src}:
        if keep(i) and (family is None or FAM[i][0] == family):
            g[FAM[i]] += [src[(i, c, a)] / src[(i, c, b)] for c in conds]
    return gm([gm(v) for v in g.values()])


iv = lambda v: f"[{v[0]:.3f}, {v[1]:.3f}]"
pct = lambda r: f"{100 * (1 - r):.1f}%"
Q = {"RQ1": ("F-M1", ["C3", "C6", "C9"]), "RQ2": ("G-CP", CONDS), "RQ3": ("U-S1", CONDS)}
S3 = ["C3", "C6", "R1"]

# 4.1 and abstract
for q, (other, conds) in Q.items():
    r = cells("U-M1", other, conds)
    held = cells("U-M1", other, conds, keep=lambda i: i not in DESIGN)
    p = A["primary"][q]
    raw = [M[(i, c, "U-M1")] / M[(i, c, other)] for i in FAM for c in conds]
    wtl = f"{sum(x < .98 for x in raw)}/{sum(.98 <= x <= 1.02 for x in raw)}/{sum(x > 1.02 for x in raw)}"
    expect(f"| {q} U-M1/{other} | {r:.3f} | {iv(p['ci_adjusted'])} | {p['verdict']} | {wtl} | {held:.3f} |")
    assert A["primary_held_out"][q]["verdict"] == p["verdict"]
expect(f"완료시간이 {pct(cells('U-M1', 'F-M1', Q['RQ1'][1]))}, 우회 경로를 후보에 넣으면 {pct(cells('U-M1', 'U-S1', CONDS))} 줄었다")
expect(f"greedy보다 {pct(cells('U-M1', 'G-CP', CONDS))} 빨랐지만")
no_cdkm = lambda i: FAM[i][0] != "cdkm_ripple_carry_adder"
expect("CDKM을 빼면 단축률은 " + ", ".join(f"{q} {pct(cells('U-M1', o, cs, keep=no_cdkm))}" for q, (o, cs) in Q.items()))
assert all(len({M[(i, c, m)] for m in ("B0", "B1", "G-CP", "F-M1", "U-S1", "U-M1")}) == 1 for i in FAM if not no_cdkm(i) for c in CONDS)
held_out = lambda i: i not in DESIGN
expect("49개 회로에서도 순서가 같았다({}, {}, {})".format(*(pct(cells("U-M1", "F-M1", [c], keep=held_out)) for c in ("C3", "C6", "C9"))))
three = [cells("U-M1", "G-CP", [c]) for c in ("C3", "S3")]
expect(f"평균 차이가 {pct(min(three))} 이내였다"); expect(f"MILP의 이득이 {pct(three[0])}와 {pct(three[1])}로 작은 것은")
expect("3포트 {}, 6포트 {}, 9포트 {}".format(*(pct(cells("U-M1", "F-M1", [c])) for c in ("C3", "C6", "C9"))))
expect(f"ring($\\mu=1$)에서 {pct(cells('U-M1', 'G-CP', ['R1']))}로 가장 컸고")
expect(f"S3에서는 {pct(cells('U-M1', 'G-CP', ['S3']))}였다")
for f in ("qaoa", "qft"):  # "약 10%"
    assert 0.09 < 1 - cells("U-M1", "G-CP", ["R1"], family=f) < 0.11
expect(f"(B0 대비 {cells('U-S1', 'B0', ['C6']):.3f}, {cells('U-S1', 'B0', ['C9']):.3f})")

# 4.2
OTH = ["B1", "G-CP", "F-M1", "U-S1", "U-M1"]
for c in CONDS + ["**전체**"]:
    cs = CONDS if c.startswith("**") else [c]
    expect(f"| {c} | " + " | ".join(f"{cells(m, 'B0', cs):.3f}" for m in OTH) + " |")
g, u = cells("G-CP", "B0", CONDS), cells("U-M1", "B0", CONDS)
expect(f"로그 비율로 U-M1의 약 {100 * math.log(g) / math.log(u):.0f}%")
expect(f"개선의 약 {100 * math.log(g) / math.log(u):.0f}%는 greedy")
expect(f"원본 HARVEST보다 {pct(g)} 빨라졌고"); expect(f"U-M1의 {pct(u)} 개선"); expect(f"완료시간을 {pct(u)} 줄였다")
expect(f"G-CP가 {cells('G-CP', 'B0', CONDS, STV):.3f}로 U-M1의 {cells('U-M1', 'B0', CONDS, STV):.3f}보다")
assert not any(M[(i, c, "U-M1")] > M[(i, c, "B0")] for i in FAM for c in CONDS) and len(FAM) * 6 == 336

# B1, parallelism, appendix A
expect(f"B1의 개선은 {pct(cells('B1', 'B0', CONDS))}에 그쳤다")
expect(f"(C3 {cells('B1', 'B0', ['C3']):.3f}, S3 {cells('B1', 'B0', ['S3']):.3f})")
depth = {r["instance"]: int(r["num_ops"]) / int(r["CP_max"]) for r in main}
par = {f: sum(v for i, v in depth.items() if FAM[i][0] == f) / sum(FAM[i][0] == f for i in depth) for f in {x[0] for x in FAM.values()}}
others = [v for f, v in par.items() if f not in ("qft", "qaoa")]
expect(f"QFT {par['qft']:.1f}, QAOA {par['qaoa']:.1f}로 나머지 계열({min(others):.1f}~{max(others):.1f})")
def rank(xs):
    order = sorted(xs)
    return [order.index(x) + (order.count(x) - 1) / 2 for x in xs]
names = sorted(FAM)
x, y = rank([depth[i] for i in names]), rank([-M[(i, "R1", "U-M1")] / M[(i, "R1", "G-CP")] for i in names])
mx, my = sum(x) / len(x), sum(y) / len(y)
rho = sum((a - mx) * (b - my) for a, b in zip(x, y)) / math.sqrt(sum((a - mx) ** 2 for a in x) * sum((b - my) ** 2 for b in y))
expect(f"순위 상관은 {rho:.2f}이었다")
for f, n in (("qft", "QFT"), ("qaoa", "QAOA"), ("qnn", "QNN"), ("harvest_random", "Harvest random"), ("vqe_su2", "VQE-SU2"), ("cdkm_ripple_carry_adder", "CDKM")):
    v = [cells("U-M1", "F-M1", Q["RQ1"][1], family=f), cells("U-M1", "G-CP", CONDS, family=f), cells("U-M1", "G-CP", ["R1"], family=f),
         cells("U-M1", "U-S1", CONDS, family=f), cells("G-CP", "B0", CONDS, family=f), cells("U-M1", "B0", CONDS, family=f)]
    expect(f"| {n} | {par[f]:.1f} | " + " | ".join(f"{z:.3f}" for z in v) + " |")

# 4.3
T = index(timing, "total_sec")
grid = sorted({k[:2] for k in T})
for m in ("B0", "G-CP", "F-M1", "U-S1", "U-M1"):
    mean = sum(T[(*k, m)] for k in grid) / len(grid)
    expect(f"| {m} | {mean:.2f} | {gm([T[(*k, m)] / T[(*k, 'G-CP')] for k in grid]):.1f}배 | {gm([T[(*k, m)] / T[(*k, 'B0')] for k in grid]):.1f}배 |")
expect("3포트 {:.0f}배, 6포트 {:.0f}배, ring {:.0f}배".format(*(gm([T[(*k, "U-M1")] / T[(*k, "G-CP")] for k in grid if k[1] == c]) for c in S3)))
expect(f"컴파일 시간은 {gm([T[(*k, 'U-M1')] / T[(*k, 'G-CP')] for k in grid]):.1f}배였다")
um = [r for r in timing if r["method"] == "U-M1"]
share = lambda col: 100 * sum(float(r[col]) for r in um) / sum(float(r["total_sec"]) for r in um)
expect(f"{share('route_gen_sec'):.0f}%가 후보 경로 생성, {share('milp_sec'):.0f}%가 MILP 풀이")

# 4.4 (rows: 2, 3, 4, 6, 12, all)
P, SEC = {}, defaultdict(list)
eight = sorted({r["instance"] for r in abl})
for r in abl + extra:
    o = json.loads(r["options"])
    if set(o) == {"p_max"}:
        P[(r["condition"], r["method"], o["p_max"], r["instance"])] = float(r["makespan"])
        SEC[(r["condition"], r["method"], o["p_max"])].append(float(r["total_sec"]))
for r in main:
    if r["instance"] in eight and r["condition"] in ("C6", "R1") and r["method"] in ("G-CP", "U-M1"):
        P[(r["condition"], r["method"], 4, r["instance"])] = float(r["makespan"])
        SEC[(r["condition"], r["method"], 4)].append(float(r["total_sec"]))
assert len(eight) == 8
pv = lambda c, m, p: gm([P[(c, m, p, i)] / P[(c, "G-CP", 4, i)] for i in eight])
f3 = lambda x: f"{x:.3f}"
for m in ("G-CP", "U-M1"):
    a = [pv("C6", m, p) for p in (2, 3, 4, 6)]
    expect(f"| compact 6포트 | {m} | {f3(a[0])} | {f3(a[1])} | **{f3(a[2])}** | {f3(a[3])} | – | {f3(a[3])} |")
    b = [pv("R1", m, p) for p in (2, 3, 4, 6, 12)]
    last = f3(pv("R1", "G-CP", 100)) if m == "G-CP" else "미측정"
    expect(f"| ring | {m} | {f3(b[0])} | {f3(b[1])} | **{f3(b[2])}** | {f3(b[3])} | {f3(b[4])} | {last} |")
expect(f"제한을 없앤 G-CP({f3(pv('R1', 'G-CP', 100))})는 본 실험 설정의 U-M1({f3(pv('R1', 'U-M1', 4))})")
expect(f"모든 포트를 주면 {pct(pv('C6', 'U-M1', 6) / pv('C6', 'G-CP', 6))}")
expect(f"제한 없는 G-CP보다 다시 {pct(pv('R1', 'U-M1', 12) / pv('R1', 'G-CP', 100))} 빠르다")
sec = lambda *k: sum(SEC[k]) / len(SEC[k])
expect(f"4개일 때 평균 {sec('R1', 'U-M1', 4):.1f}초, 12개일 때 {sec('R1', 'U-M1', 12):.1f}초였다. 제한 없는 G-CP는 {sec('R1', 'G-CP', 100):.1f}초")
b0_ring = [float(r["total_sec"]) for r in main if r["instance"] in eight and r["condition"] == "R1" and r["method"] == "B0"]
expect(f"같은 조건의 B0({sum(b0_ring) / len(b0_ring):.1f}초)")
p6 = gm([P[(c, "U-M1", 6, i)] / P[(c, "U-M1", 4, i)] for c in ("C6", "R1") for i in eight])
k5 = gm([float(r["makespan"]) / M[(r["instance"], r["condition"], "U-M1")] for r in abl if json.loads(r["options"]) == {"k_route_override": 5} and r["condition"] in ("C6", "R1")])
expect(f"6개로 늘린 효과({pct(p6)})가 경로를 3개에서 5개로 늘린 효과({pct(k5)})")
assert all(pv("C6", "U-M1", p) > pv("C6", "G-CP", p) for p in (2, 3))

# 4.5
for q, (other, conds) in Q.items():
    cs = [c for c in conds if c in S3]
    parts = []
    for tag, src in (("W", {k: v for k, v in M.items() if k[0] in {x[0] for x in C}}), ("C", C)):
        r, p = cells("U-M1", other, cs, src), A["s1"]["primary"][tag][q]
        v = f"**{p['verdict']}**" if p["verdict"] == "판단 유보" else p["verdict"]
        parts.append(f"{r:.3f} {iv(p['ci_adjusted'])} {v}")
    expect(f"| {q} | {parts[0]} | {parts[1]} |")
fam = lambda f, other, cs: cells("U-M1", other, cs, C, family=f)
expect(f"QFT와 QAOA에서 G-CP보다 {pct(fam('qft', 'G-CP', S3))}, {pct(fam('qaoa', 'G-CP', S3))} 빠르지만")
expect("CDKM과 VQE-SU2에서는 {}, {} 느리다".format(*(f"{100 * (fam(f, 'G-CP', S3) - 1):.1f}%" for f in ("cdkm_ripple_carry_adder", "vqe_su2"))))
expect("({}, {})".format(*(f3(fam(f, "F-M1", ["C3", "C6"])) for f in ("cdkm_ripple_carry_adder", "vqe_su2"))))
assert A["s1"]["reversals"] == []

# 4.6
def vs_um1(method, options):
    return [float(r["makespan"]) / M[(r["instance"], r["condition"], "U-M1")] for r in abl if r["method"] == method and json.loads(r["options"]) == options]
expect(f"실행 수만 최대화 | {gm(vs_um1('U-S0', {'k_route_override': 3})):.3f} |")
cp = vs_um1("U-S2", {"k_route_override": 3})
expect(f"CP 합을 우선 | {gm(cp):.3f} |"); assert len(cp) == 24 and all(.98 <= x <= 1.02 for x in cp)
gs = gm(vs_um1("U-M1", {"selector": "greedy"}))
expect(f"greedy로 선택 | {gs:.3f} |"); expect(f"greedy로 고르면 {100 * (gs - 1):.1f}% 느렸다")
k1 = gm([M[(i, c, "U-S1")] / M[(i, c, "U-M1")] for i in eight for c in S3])
expect(f"| {k1:.3f} / {gm(vs_um1('U-M1', {'k_route_override': 2})):.3f} / {gm(vs_um1('U-M1', {'k_route_override': 5})):.3f} |")

# 4.7, limitations, completeness
for case, other, label in (("max_win_vs_gcp", "G-CP", "G-CP 대비 최대 단축"), ("max_loss_vs_gcp", "G-CP", "G-CP 대비 최대 악화"), ("max_win_vs_fm1", "F-M1", "F-M1 대비 최대 단축")):
    c = json.loads((RES / f"case_{case}.json").read_text())
    key = (c["instance"], c["condition"])
    expect(f"| {label} | `{key[0]}` | {key[1]} | {M[(*key, 'U-M1')]:.0f} | {M[(*key, other)]:.0f} |")
    if case == "max_loss_vs_gcp":
        skipped = {m: sum(not s["ran_top_cp"] for s in c["traces"][m]["steps"]) for m in ("U-M1", "G-CP")}
        assert skipped == {"U-M1": 2, "G-CP": 0}
rng = defaultdict(list)
for r in tie:
    rng[(r["method"], r["condition"], r["instance"])].append(float(r["makespan"]))
w = [100 * (max(v) / min(v) - 1) for v in rng.values()]
expect(f"{len(w)}개 조건 중 {sum(x > 2 for x in w)}개에서 변동이 2%를 넘었고 최대 {max(w):.2f}%")
expect(f"{len(main) + len(s1):,}회 모두 완주"); assert all(r["status"] == "ok" and r["solver_timeout"] == "False" for r in main + s1)
assert all(M[(i, "R1", "F-M1")] == M[(i, "R1", "U-M1")] for i in FAM)
for img in re.findall(r"\]\((figures/[^)]+)\)", text):
    checked += 1
    if not (ROOT.parent / "docs" / img).exists():
        failures.append(img)

print(f"checked {checked} statements, mismatches {len(failures)}")
for f in failures:
    print("  NOT FOUND:", f)
sys.exit(bool(failures))
