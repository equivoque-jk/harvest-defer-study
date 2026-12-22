"""Check the numbers in report/report.md against the raw CSVs. Run after check_report_v21.py."""
import csv
import json
import math
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent
RES, DOC = ROOT / "results_v21", ROOT.parent / "report"
text = (DOC / "report.md").read_text()
rows = lambda f: list(csv.DictReader((RES / f).open(newline="")))
gm = lambda x: math.exp(sum(map(math.log, x)) / len(x))
main, s1 = rows("main.csv"), rows("s1.csv")
key = lambda r: (r["instance"], r["condition"], r["method"])
M, C = ({key(r): int(r["makespan"]) for r in x} for x in (main, s1))
FAM = {r["instance"]: (r["family"], r["width"]) for r in main}
ALL = ["C3", "C6", "C9", "S3", "R1", "R15"]
bad, n = [], 0


def expect(s):
    global n
    n += 1
    if s not in text:
        bad.append(s)


def cut(a, b, conds, src=M, fam=None):
    """Percent fewer steps for a than b, equal weight per family x size."""
    g = defaultdict(list)
    for i in {k[0] for k in src}:
        if fam in (None, FAM[i][0]):
            g[FAM[i]] += [src[(i, c, a)] / src[(i, c, b)] for c in conds]
    return 100 * (1 - gm([gm(v) for v in g.values()]))


one = lambda x: f"{x:.1f}"
g, u = cut("G-CP", "B0", ALL), cut("U-M1", "B0", ALL)
expect(f"총 timestep이 평균 {one(g)}% 감소하였다."); expect(f"감소율은 {one(u)}%로 높아진다"); expect(f"감소율 {one(u)}%가 모두 최적화")
three = ["C3", "C6", "C9"]
expect(f"총 timestep이 **평균 {one(cut('U-M1', 'F-M1', three))}%** 적었다")
by = {c: cut("U-M1", "F-M1", [c]) for c in three}
assert max(by, key=by.get) == "C6"; expect(f"상단 6-port에서 {one(by['C6'])}%로 가장 컸다")
expect(f"**최종 단계만 최적화한 경우의 감소율은 {one(cut('B1', 'B0', ALL))}%에**")
expect(f"총 timestep이 **평균 {one(cut('U-M1', 'U-S1', ALL))}%** 감소하였다")
expect(f"greedy보다 총 timestep이 **평균 {one(cut('U-M1', 'G-CP', ALL))}%** 적었으나")
gain = {c: cut("U-M1", "G-CP", [c]) for c in ALL}
assert max(gain, key=gain.get) == "R1"; expect(f"**테두리 layout에서 {one(gain['R1'])}%로** 가장 컸다")
expect(f"상단 3-port에서는 {one(gain['C3'])}%, data qubit의 간격을 넓힌 layout에서는 {one(gain['S3'])}%로")
assert all(9 < cut("U-M1", "G-CP", ["R1"], fam=f) < 11 for f in ("qaoa", "qft"))
assert 78 < 100 * math.log(1 - g / 100) / math.log(1 - u / 100) < 84  # "약 80%"

T = {key(r): float(r["total_sec"]) for r in rows("p4_timing.csv")}
mean = lambda m: sum(v for k, v in T.items() if k[2] == m) / 12
expect(f"| 원본 HARVEST | {mean('B0'):.1f}초 |"); expect(f"**{mean('G-CP'):.1f}초** | {one(g)}% |"); expect(f"| {mean('U-M1'):.1f}초 | {one(u)}% |")
ratio = [T[(*k[:2], "U-M1")] / v for k, v in T.items() if k[2] == "G-CP"]
assert round(min(ratio)) == 5 and round(max(ratio), -1) == 60 and 12 <= gm(ratio) < 13
um = [r for r in rows("p4_timing.csv") if r["method"] == "U-M1"]
expect(f"compile time 중 {100 * sum(float(r['route_gen_sec']) for r in um) / sum(float(r['total_sec']) for r in um):.0f}%가 후보 경로의 생성")

P = {(r["condition"], r["method"], int(r["P"])): float(r["vs_gcp_p4"]) for r in rows("pmax_sensitivity.csv")}
expect(f"greedy보다 {100 * (1 - P[('C6', 'U-M1', 6)] / P[('C6', 'G-CP', 6)]):.1f}% 빨랐다")
assert round(100 * P[("R1", "G-CP", 100)]) == round(100 * P[("R1", "U-M1", 4)]) == 93 and P[("R1", "U-M1", 12)] < P[("R1", "G-CP", 100)]
assert all(P[("C6", "U-M1", p)] > P[("C6", "G-CP", p)] for p in (2, 3))
s = lambda f: cut("U-M1", "G-CP", ["C3", "C6", "R1"], C, f)
assert min(s("qft"), s("qaoa")) > 10 and round(-s("cdkm_ripple_carry_adder")) == 8 and round(-s("vqe_su2")) == 10

for name, conds in (("상단 3-port", ["C3"]), ("상단 6-port", ["C6"]), ("상단 9-port", ["C9"]), ("상단 3-port (넓은 간격)", ["S3"]), ("테두리 port", ["R1"]), ("테두리 port (느린 공급)", ["R15"])):
    expect(f"| {name} | " + " | ".join(one(cut(m, "B0", conds)) for m in ("B1", "G-CP", "F-M1", "U-S1", "U-M1")) + " |")
expect("| **평균** | " + " | ".join(f"**{one(cut(m, 'B0', ALL))}**" for m in ("B1", "G-CP", "F-M1", "U-S1", "U-M1")) + " |")

ex = json.loads((RES / "team_example.json").read_text())
i, c = ex["instance"], ex["condition"]
assert ex["steps"] == {m: M[(i, c, m)] for m in ("B0", "G-CP", "U-M1")} and FAM[i][1] == "12"
r, h, q = ex["successors"], ex["picked"]["B0"], ex["picked"]["G-CP"]
assert len(r) == 7 and h == [0, 1, 2] and q == [0, 3, 6] and [r[x] for x in q] == [7, 7, 7] and r[2] == 3
expect(f"각각 {ex['steps']['B0']} timestep과 {ex['steps']['G-CP']} timestep")
expect(f"총 {len(main):,}회")
Q = "qaoa-40-s104000"
R40 = {(r["condition"], r["method"]): r for r in main if r["instance"] == Q}
use = lambda c, m: f"{100 * float(R40[(c, m)]['port_utilization_active']):.0f}%"
for name, c in (("상단 3개", "C3"), ("상단 6개", "C6"), ("상단 9개", "C9"), ("테두리 56개", "R1")):
    b = R40[(c, "B0")]
    ports, ops, low = int(b["magic_ports_total"]), int(b["num_magic_ops"]), int(b["L_supply"])
    assert low == -(-ops // ports) and str(ports) in name  # supply bound is N/M rounded up
    expect(f"| {name} | {low} | " + " | ".join(str(M[(Q, c, m)]) for m in ("B0", "G-CP", "U-M1")) + f" | {use(c, 'B0')} / {use(c, 'U-M1')} |")
expect(f"연산 {ops:,}개로 이루어진 40-qubit QAOA")
low3 = int(R40[("C3", "B0")]["L_supply"])
expect(f"lower bound보다 {M[(Q, 'C3', 'B0')] - low3} timestep이 더 걸린 반면, 통합 최적화는 lower bound와 {M[(Q, 'C3', 'U-M1')] - low3} timestep 차이")
expect(f"반올림한 값({100 * float(R40[('C3', 'U-M1')]['port_utilization_active']):.1f}%)")
tie = defaultdict(list)
for r in rows("tie.csv"):
    tie[key(r)].append(int(r["makespan"]))
w = [100 * (max(v) / min(v) - 1) for v in tie.values()]
expect(f"최대 {max(w):.1f}%까지"); assert sum(x <= 2 for x in w) > len(w) / 2; assert len(FAM) == 56
for img in re.findall(r"\]\((figures/[^)]+)\)", text):
    n += 1
    if not (DOC / img).exists():
        bad.append(img)
# 1.4 and appendix C: prior study (rule ceiling recomputed here from the prior CSV; port use read from prior_link.json)
PRIOR = ROOT.parent / "prior_study"
L = {"compact": "C3", "spaced": "S3"}
D = [r for r in csv.DictReader((PRIOR / "D_rule_makespans.csv").open(newline="")) if r["supply"] == "F1"]
shared = [r for r in D if (r["instance"], L[r["layout"]], "B0") in M]
rules = "O K C L KC KL CL KCL CK CKL".split()
best = lambda r: min(int(r[p]) for p in rules)
greedy = lambda r: M[(r["instance"], L[r["layout"]], "G-CP")]


def fewer(data, f):
    g = defaultdict(list)
    for r in data:
        g[(r["family"], r["width"])].append(f(r) / int(r["CL"]))
    return 100 * (1 - gm([gm(v) for v in g.values()]))


assert len(shared) == 40 and len({r["instance"] for r in shared}) == 20 and all(greedy(r) < best(r) for r in shared)
for name, f in (("QAOA", "qaoa"), ("Harvest random", "harvest_random")):
    x = [r for r in shared if r["family"] == f]
    expect(f"| {name} | {fewer(x, best):.1f}% | {fewer(x, greedy):.1f}% |")
expect(f"| **전체** | **{fewer(shared, best):.1f}%** | **{fewer(shared, greedy):.1f}%** |")
expect(f"같은 공급 조건 {len(D)}개 전체에서도 최선의 규칙을 고른 감소율은 {fewer(D, best):.1f}%")
J = json.loads((RES / "prior_link.json").read_text())
pu, pg = J["port_use_3_ports"]["all_56|B0"], J["port_use_3_ports"]["all_56|G-CP"]
expect(f"전체 timestep의 {pu['crowded_steps_pct']:.0f}%에서"); expect(f"그중 {pu['crowded_with_unused_port_pct']:.0f}%에서는 port가")
expect(f"greedy에서는 이 비율이 {pg['crowded_with_unused_port_pct']:.0f}%로")
s = J["supply_interval"]
assert s["F3"] == s["F5"] == {"conditions": 528, "ties": 527}
expect("528개 조건 중 527개에서 같았다"); expect(f"{528 - s['F1']['ties']}개에서 차이가 나타났다")
o = [r for r in csv.DictReader((PRIOR / "C_layout_pairs.csv").open(newline="")) if r["supply"] == "F1"]
expect(f"{len(o)}개 조건 중 {sum(float(r['D_O']) * float(r['D_T']) < 0 for r in o)}개에서 우세한")
q = [int(r["KCL"]) - int(r["CL"]) for r in D if r["family"] == "qaoa"]
expect(f"원본보다 평균 {sum(q) / len(q):.0f} timestep 느렸으나")
assert J["continuity"] == {"conditions": 112, "mismatches": 0}; expect("공통된 112개 조건")

print(f"checked {n} statements, mismatches {len(bad)}", *bad, sep="\n  ")
sys.exit(bool(bad))
