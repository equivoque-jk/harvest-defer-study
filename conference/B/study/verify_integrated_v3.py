"""Recalculate the final review metrics from the CSVs and step records in a review ZIP.

Run from conference/B:
  .venv/bin/python -B study/verify_integrated_v3.py --zip path/to/review.zip
The default output is reports/B_expanded_v3_checks.csv. Only that file is generated.
"""
import argparse
import csv
import gzip
import io
import json
import math
import os
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from statistics import mean
from tempfile import NamedTemporaryFile
from zipfile import ZipFile


BASE = Path(__file__).resolve().parents[1]
ROOTS = {"initial": "results/main", "A0": "results/expanded/main", "A1": "results/followup/A",
         "B": "results/followup/B", "C": "results/followup/C"}
POLICIES = ("congestion", "criticality")
MODES = ("F1", "F2", "F3", "F5", "U")
C_MODES = ("U", "F1", "F5")
FIELDS = ("metric", "selection", "value", "unit", "observations", "numerator", "denominator", "source", "definition")
SOURCES = {key: path + "/runs.csv" for key, path in ROOTS.items()}


def require(condition, description):
    if not condition:
        raise ValueError(description)


def csv_rows(archive, path):
    with archive.open(path) as member, io.TextIOWrapper(member, encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


@dataclass
class Pair:
    congestion: dict
    criticality: dict

    def length(self, policy):
        return int(getattr(self, policy)["makespan"])

    @property
    def gap(self):
        return self.length("congestion") - self.length("criticality")

    @property
    def rate(self):
        return 100 * self.gap / self.length("congestion")


def pair_runs(run_rows):
    groups = defaultdict(dict)
    for row in run_rows:
        require(row["status"] == "complete" and row["completed"] == "True", "Incomplete run")
        require(row["num_nodes_total"] == row["num_nodes_completed"] and
                row["makespan"] == row["total_elapsed_steps"], "Run coverage or timing discrepancy")
        group = groups[row["pair_id"]]
        require(row["policy"] not in group, "Duplicate policy in pair")
        group[row["policy"]] = row
    pairs = {}
    for key, group in groups.items():
        require(set(group) == set(POLICIES), "Missing policy in pair")
        pair = Pair(**group)
        for field in ("manifest_id", "input_sha256", "dag_sha256", "layout_sha256", "levels_sha256"):
            require(pair.congestion.get(field) == pair.criticality.get(field), "Pair metadata differs: " + field)
        pairs[key] = pair
    return pairs


class Checks:
    def __init__(self):
        self.rows = []

    def add(self, metric, selection, value, unit, n, source, definition, num="", den=""):
        if isinstance(value, float):
            value = format(value, ".12g")
        self.rows.append(dict(zip(FIELDS, (metric, selection, value, unit, n, num, den, source, definition))))

    def count(self, metric, selection, count, population, source, definition, unit="조건"):
        self.add(metric, selection, count, unit, population, source, definition, count, population)

    def percent(self, metric, selection, count, population, source, definition):
        value = 100 * count / population if population else ""
        self.add(metric, selection, value, "%", population, source, definition, count, population)

    def describe(self, key, selection, pairs):
        source = SOURCES[key]
        n = len(pairs)
        self.add("pairs", selection, n, "조건", n, source, "두 정책이 모두 완료된 조건 수")
        for label, comparator in (("criticality_win", lambda d: d > 0), ("tie", lambda d: d == 0),
                                  ("congestion_win", lambda d: d < 0)):
            self.count(label, selection, sum(comparator(p.gap) for p in pairs), n, source, "D의 부호별 조건 수")
        self.add("mean_D", selection, mean(p.gap for p in pairs), "step", n, source, "조건별 D의 단순 평균")
        self.add("mean_abs_D", selection, mean(abs(p.gap) for p in pairs), "step", n, source, "조건별 |D|의 평균")
        self.add("mean_R", selection, mean(p.rate for p in pairs), "%", n, source, "조건별 100D/L_congestion의 평균")
        total_gap = sum(p.gap for p in pairs)
        total_base = sum(p.length("congestion") for p in pairs)
        self.add("pooled_R", selection, 100 * total_gap / total_base, "%", n, source,
                 "100 × D 총합 / L_congestion 총합", total_gap, total_base)
        inputs = defaultdict(list)
        for pair in pairs:
            r = pair.congestion
            instance = r.get("instance") or r["pair_id"].split("-")[0:2]
            inputs[r["family"], r.get("width", r.get("size", "")), str(instance)].append(pair.rate)
        cells = defaultdict(list)
        for (family, width, _), values in inputs.items():
            cells[family, width].append(mean(values))
        self.add("balanced_R", selection, mean(mean(v) for v in cells.values()), "%", len(cells), source,
                 "각 입력의 조건별 평균 → 각 계열·폭의 입력별 평균 → 계열·폭 균등 평균")


def check_lineage(archive, data, checks):
    ids = {stage: {r["run_id"]: r for r in rs} for stage, rs in data.items()}
    fresh = set()
    for stage, records in data.items():
        require(len(ids[stage]) == len(records), "Duplicate run ID within stage")
        new = {r["run_id"] for r in records if r.get("source", stage) == stage}
        require(fresh.isdisjoint(new), "Fresh run ID counted twice")
        fresh.update(new)
        checks.add("fresh_runs", stage, len(new), "실행", len(records), SOURCES[stage],
                   "diagnostic run 중 해당 단계에서 생성한 고유 ID")
        for row in records:
            src = row.get("source", stage)
            if src != stage:
                prior = ids[src][row["run_id"]]
                require(all(prior[k] == row[k] for k in ("pair_id", "manifest_id", "raw_sha256", "makespan",
                                                          "input_sha256", "dag_sha256", "layout_sha256")),
                        "Reused run disagrees with source stage")
        for source, number in sorted(Counter(r["source"] for r in records if r.get("source", stage) != stage).items()):
            checks.add("reused_runs", f"{stage}/{source}", number, "실행", len(records), SOURCES[stage],
                       "원본 manifest·raw 해시·makespan·입력 해시가 일치한 재사용 실행")
    require(fresh == {r["run_id"] for r in csv_rows(archive, "RAW_INDEX.csv")}, "Diagnostic run index disagrees")
    checks.add("unique_diagnostic_runs", "initial+A0+A1+B+C", len(fresh), "실행", len(fresh), "RAW_INDEX.csv",
               "중복 연결·timing·pilot·정사각형 대조 제외")


def preprocessing(archive, before, after, checks):
    require(before.keys() == after.keys(), "A pairing differs from A0")
    occpath = ROOTS["A1"] + "/rotation_occurrences.csv.gz"
    counts = Counter()
    with gzip.open(archive.open(occpath), "rt", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            t, coefficient = float(r["time"]), float(r["coefficient"])
            theta = t * coefficient
            nearest = round(theta / (math.pi / 4))
            kind = "zero" if t == 0 else "nonidentity_clifford" if (
                theta == nearest * (math.pi / 4) and nearest % 4) else "other"
            require((t == 0) == (r["a1_op_id"] == ""), "Exact-zero filter disagrees")
            counts[kind] += 1
    for k, v in sorted(counts.items()):
        checks.count("rotation_count", k, v, counts.total(), occpath, "저장된 시간과 Pauli 계수에서 분류", "연산")
    changed, unchanged = [], []
    for key, a in after.items():
        b = before[key]
        for policy in POLICIES:
            old, new = getattr(b, policy), getattr(a, policy)
            require(new["a0_run_id"] == old["run_id"] and new["a0_raw_sha256"] == old["raw_sha256"]
                    and old["layout_sha256"] == new["layout_sha256"], "A0 pointer or physical layout differs")
        (changed if a.congestion["dag_sha256"] != b.congestion["dag_sha256"] else unchanged).append(key)
    checks.describe("A0", "A0/changed", [before[k] for k in changed])
    checks.describe("A1", "A1/changed", [after[k] for k in changed])
    both_sources = SOURCES["A0"] + " + " + SOURCES["A1"]
    checks.add("changed_circuits", "A0→A1", len({after[k].congestion["instance"] for k in changed}), "회로",
               len(changed), both_sources, "DAG 해시가 변경된 고유 입력")
    checks.count("unchanged_pairs", "A0→A1", len(unchanged), len(after), both_sources, "두 단계의 DAG 해시 일치")
    checks.count("strict_reversal", "A0→A1", sum(before[k].gap * after[k].gap < 0 for k in after), len(after),
                 both_sources, "D_A0 × D_A1 < 0")
    checks.count("outcome_change", "A0→A1", sum((before[k].gap > 0, before[k].gap < 0) !=
                 (after[k].gap > 0, after[k].gap < 0) for k in after), len(after), both_sources,
                 "승·동률·패 분류 변화")
    for policy in POLICIES:
        savings = [before[k].length(policy) - after[k].length(policy) for k in changed]
        require(all(before[k].length(policy) == after[k].length(policy) for k in unchanged), "Control makespan")
        checks.add("mean_steps_saved", "A1/changed/" + policy, mean(savings), "step", len(changed), both_sources, "A0−A1 평균")
        checks.add("mean_saving_pct", "A1/changed/" + policy, mean(100 * v/before[k].length(policy)
                   for k, v in zip(changed, savings)), "%", len(changed), both_sources, "100(A0−A1)/A0 평균")
    checks.add("mean_gap_change", "A0→A1/changed", mean(after[k].gap-before[k].gap for k in changed),
               "step", len(changed), both_sources, "변경된 조건에서 D_A1−D_A0 평균")


def supply_pairs(pairs, checks):
    src = SOURCES["B"]
    grids = defaultdict(dict)
    for pair in pairs.values():
        r = pair.congestion
        unit = r["instance"], r["layout"]
        require(unit not in grids[r["supply"]], "Duplicate B condition")
        grids[r["supply"]][unit] = pair
    require(set(grids) == set(MODES), "Supply modes")
    for mode, grid in grids.items():
        require(grid.keys() == grids["F1"].keys(), "Incomplete B grid")
        checks.describe("B", f"B/{mode}", list(grid.values()))
    f1 = list(grids["F1"].values())
    checks.describe("B", "B/F1/QAOA 제외", [p for p in f1 if p.congestion["family"] != "qaoa"])
    for mode in ("F1", "F2", "U"):
        for fam in ("qaoa", "harvest_random"):
            checks.describe("B", f"B/{mode}/{fam}", [p for p in grids[mode].values() if p.congestion["family"] == fam])
    f2 = list(grids["F2"].values())
    for label, part in (("criticality_win", [p for p in f2 if p.gap > 0]),
                        ("congestion_win", [p for p in f2 if p.gap < 0])):
        checks.add("sum_D", "B/F2/"+label, sum(p.gap for p in part), "step", len(part), src, "집단별 D의 부호 있는 합")
        checks.add("mean_baseline_length", "B/F2/"+label, mean(p.length("congestion") for p in part),
                   "step", len(part), src, "집단별 L_congestion 평균")
    for t, u in (("F1", "F2"), ("U", "F1")):
        reverse = [key for key, p in grids[t].items() if p.gap*grids[u][key].gap < 0]
        checks.count("reversal_conditions", "B/"+t+"↔"+u, len(reverse), len(grids[t]), src, "동일 입력·preset에서 D 부호 반전")
        checks.count("circuits_with_reversal", "B/"+t+"↔"+u, len({k[0] for k in reverse}),
                     len({k[0] for k in grids[t]}), src, "두 preset 중 하나 이상에서 역전", "회로")
    differences = [p.length(pol)-grids["F1"][key].length(pol) for key, p in grids["U"].items() for pol in POLICIES]
    for name, count in (("U_longer", sum(v > 0 for v in differences)), ("U_equal", differences.count(0)),
                        ("U_shorter", sum(v < 0 for v in differences))):
        checks.count(name, "B/U vs F1", count, len(differences), src, "같은 입력·preset·정책의 U 소요 시간 − F1 소요 시간 부호", "실행")
    cdkm = [p for p in pairs.values() if p.congestion["family"] == "cdkm_ripple_carry_adder"]
    serial = sum(p.gap == 0 and all(int(r["defers"]) == 0 and r["operations"] == r["dependency_depth"]
                     for r in (p.congestion, p.criticality)) for p in cdkm)
    checks.count("serial_no_drop_tie", "B/CDKM", serial, len(cdkm), src, "N=의존 깊이, 양 정책 drop 0건, 동률")
    for mode in ("F1", "F2", "F3", "F5"):
        d = int(mode[1:])
        qualified = []
        for pair in grids[mode].values():
            n = int(pair.congestion["num_nodes_total"])
            q, r = divmod(n-1, 3)
            for row in (pair.congestion, pair.criticality):
                require(int(row["consumed"]) == n and row["progress_violations"] == "0"
                        and 1+d*q <= int(row["makespan"]) <= 1+max(d,3)*q+r, "Finite supply bound violation")
            qualified.append((r, pair))
        checks.count("qualified_finite_runs", "B/"+mode, 2*len(qualified), 2*len(grids[mode]), src,
                     "양 정책 실제 소비 수=연산 수, 진행 위반=0, L이 일반 상·하한 범위", "실행")
        if d >= 3:
            for flag in (True, False):
                subset = [p for r,p in qualified if (r == 0) == flag]
                checks.count("ties", "B/"+mode+("/r=0" if flag else "/r>0"), sum(x.gap == 0 for x in subset),
                             len(subset), src, "r=0이면 동률 강제, r>0은 관측된 동률")
    return grids


def supply_steps(archive, run_rows, checks):
    path = ROOTS["B"] + "/step_metrics.jsonl.gz"
    by_id = {r["run_id"]:r for r in run_rows}
    steps = Counter()
    consumed = Counter()
    next_free = {}
    max_admitted, max_completed = Counter(), Counter()
    schedules = defaultdict(list)
    progress_violations = 0
    max_target = {r["run_id"] for r in run_rows if r["family"] == "qaoa" and r["width"] in ("32","40") and r["supply"] == "F1"}
    with gzip.open(archive.open(path), "rt", encoding="utf-8") as f:
        for line in f:
            x = json.loads(line)
            rid, t = x["run_id"], x["step"]
            mode = by_id[rid]["supply"]
            require(t == steps[rid], "Step sequence")
            require(x["remaining"] == int(by_id[rid]["operations"])-consumed[rid], "Remaining operations")
            require(len(x["executed"]) == len(x["ports"]) == x["executed_count"], "Execution count")
            if mode != "U":
                if t == 0:
                    next_free[rid] = dict.fromkeys(x["available_ports"], 0)
                    require(len(next_free[rid]) == 3, "Initial terminal count")
                clocks = next_free[rid]
                available = {port for port, time in clocks.items() if time <= t}
                require(available == set(x["available_ports"]) and
                        x["admitted"] == x["ready"][:len(available)], "Finite admission or cooldown")
                require(len(set(x["ports"])) == x["executed_count"] and set(x["ports"]) <= available, "Double consumption")
                progress_violations += bool(x["remaining"] and available and not x["executed"])
                for port in x["ports"]:
                    clocks[port] = t + int(mode[1:])
            else:
                require(x["ready"] == x["admitted"] and x["available_ports"] is None, "Unlimited admission")
            max_admitted[mode] = max(max_admitted[mode], len(x["admitted"]))
            max_completed[mode] = max(max_completed[mode], len(x["executed"]))
            if rid in max_target:
                schedules[rid].append(frozenset(x["executed"]))
            steps[rid] += 1
            consumed[rid] += x["executed_count"]
    require(set(steps) == set(by_id) and all(steps[k] == int(r["makespan"]) and consumed[k] == int(r["operations"])
                for k, r in by_id.items()), "Run/step reconciliation")
    require(progress_violations == 0, "Finite run violates progress hypothesis")
    checks.add("audited_steps", "B/all", steps.total(), "step", len(steps), path,
               "각 run의 makespan과 step 행 수, 소비·완료 수를 대조")
    checks.add("progress_violations", "B/finite", progress_violations, "step", len(next_free), path,
               "작업이 남고 가용 포트가 있는데 실제 실행 없는 step 수. observations는 유한 공급 실행 수")
    for mode in MODES:
        n = sum(steps[k] for k,r in by_id.items() if r["supply"] == mode)
        checks.add("max_admitted", "B/"+mode, max_admitted[mode], "연산/step", n, path, "step당 admission 통과 수의 관측 최댓값")
        checks.add("max_completed", "B/"+mode, max_completed[mode], "연산/step", n, path, "step당 실제 완료 수의 관측 최댓값")
    grouped = defaultdict(dict)
    for rid, schedule in schedules.items():
        r = by_id[rid]
        grouped[r["instance"],r["layout"]][r["policy"]] = schedule
    first_counts = Counter()
    for pair in grouped.values():
        a,b = pair["congestion"],pair["criticality"]
        differ = next(((u,v) for u,v in zip(a,b) if u != v), None)
        require(differ is not None, "Large QAOA F1 lacks an execution-set split")
        u,v = differ
        first_counts[(len(u) > len(v))-(len(u) < len(v))] += 1
    for sign, label in ((1,"more"),(0,"same"),(-1,"less")):
        checks.count("congestion_first_exec_count_"+label, "B/F1/QAOA/32,40/O",
                     first_counts[sign], len(grouped), path+" + "+SOURCES["B"],
                     "최초 실제 실행 집합이 다른 step에서 congestion의 완료 수와 criticality의 완료 수 비교")


def oriented_pairs(pairs, checks):
    src = SOURCES["C"]
    units = defaultdict(dict)
    for p in pairs.values():
        r = p.congestion
        unit = (r["instance"],r["layout"],r["supply"])
        require(r["orientation"] not in units[unit], "Duplicate orientation")
        units[unit][r["orientation"]] = p
    for directions in units.values():
        require(set(directions) == {"O","T"}, "Missing orientation")
        o,t = directions["O"].congestion,directions["T"].congestion
        require(all(o[k] == t[k] for k in ("dag_sha256","input_sha256","levels_sha256")) and
                o["graph_sha256"] != t["graph_sha256"] and
                o["shape"].split("x") == list(reversed(t["shape"].split("x"))), "C geometry or DAG")
    strict_sets = {}
    for mode in C_MODES:
        data = [v for (i,l,s),v in units.items() if s == mode]
        reversed_units = set()
        for family in ("all","qft","qaoa"):
            subset = [v for v in data if family == "all" or v["O"].congestion["family"] == family]
            sel = "C/"+mode+"/"+family
            classifications = Counter()
            per_input = defaultdict(int)
            delta2 = 0
            for v in subset:
                a,b = v['O'].gap,v['T'].gap
                kind = ("strict" if a*b < 0 else "retained" if a*b > 0 else
                        "emerged" if not a and b else "disappeared" if a and not b else "both_tied")
                classifications[kind] += 1
                r = v["O"].congestion
                per_input[r["instance"]] += kind == "strict"
                if kind == "strict":
                    reversed_units.add((r["instance"],r["layout"]))
                    delta2 += min(abs(a),abs(b)) >= 2
            total = len(subset)
            rev = classifications["strict"]
            for kind in ("strict","retained","emerged","disappeared","both_tied"):
                checks.count("transition_"+kind,sel,classifications[kind],total,src,"원래·전치의 두 D 부호로 구분한 방향 전이")
            checks.percent("strict_reversal_pct_all",sel,rev,total,src,"전체 유효 입력·배치 단위의 역전율")
            checks.percent("strict_reversal_pct_non_tie",sel,rev,rev+classifications["retained"],src,
                           "양쪽 비동률을 분모로 사용. 분모 0은 비율 빈칸")
            checks.count("circuits_with_reversal",sel,sum(x > 0 for x in per_input.values()),len(per_input),src,
                         "두 preset 중 하나 이상에서 역전한 고유 회로", "회로")
            checks.count("circuits_with_two_reversals",sel,sum(x == 2 for x in per_input.values()),len(per_input),
                         src,"두 preset 모두에서 역전한 고유 회로", "회로")
            checks.count("strict_and_min_abs_D_ge_2",sel,delta2,rev,src,
                         "사후 크기 감도. 엄격 역전 가운데 O·T의 |D|가 모두 2 step 이상")
            for direction in ("O","T"):
                if family == "all":
                    checks.describe("C", sel+"/"+direction, [v[direction] for v in subset])
        strict_sets[mode] = reversed_units
        if mode == "F5":
            for v in data:
                n = int(v["O"].congestion["operations"])
                r = (n-1)%3
                for side in ("O","T"):
                    p = v[side]
                    require(all(row["progress_violations"] == "0" and row["bound_applicable"] == "True"
                                and int(row["consumed"]) == n for row in (p.congestion,p.criticality)) and
                            abs(p.gap) <= r, "C F5 bound discrepancy")
            for flag in (True,False):
                group = [v for v in data if ((int(v["O"].congestion["operations"])-1)%3 == 0) == flag]
                checks.count("both_directions_tie","C/F5/"+("r=0" if flag else "r>0"),
                             sum(v["O"].gap == v["T"].gap == 0 for v in group),len(group),src,
                             "4실행 모두 유효한 방향 단위. r=(N−1) mod 3")
    checks.count("U_and_F1_orientation_reversal","C/all",len(strict_sets["U"] & strict_sets["F1"]),
                 len(units)//3,src,"같은 입력·preset에서 U와 F1 모두 방향 전치 시 역전")
    large = [v for (i,l,s), v in units.items() if s=="F1" and v["O"].congestion["family"]=="qaoa"
             and v["O"].congestion["width"] in ("32","40")]
    checks.count("congestion_wins_both_directions","C/F1/QAOA/32,40",sum(v["O"].gap<0 and v["T"].gap<0
                 for v in large),len(large),src,"동일 논리 입력·preset에서 O와 T 모두 congestion 우세")
    checks.add("unique_circuits","C/F1/QAOA/32,40",len({v["O"].congestion["input_sha256"] for v in large}),
               "회로",len(large),src,"동일 회로 두 preset의 입력 QPY SHA-256 중복 제거")


def build(archive):
    runs = {label: [r for r in csv_rows(archive,path) if r["instrumentation"] == "diagnostic"]
            for label,path in SOURCES.items()}
    paired = {stage:pair_runs(data) for stage,data in runs.items()}
    checks = Checks()
    check_lineage(archive,runs,checks)
    for stage in ("initial","A0","A1"):
        checks.describe(stage,stage,list(paired[stage].values()))
    preprocessing(archive,paired["A0"],paired["A1"],checks)
    supply_pairs(paired["B"],checks)
    supply_steps(archive,runs["B"],checks)
    oriented_pairs(paired["C"],checks)
    keys = {(r["metric"],r["selection"]) for r in checks.rows}
    require(len(keys) == len(checks.rows), "Duplicate evidence key")
    return checks.rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--zip",type=Path, default=BASE/"chat_review_2026-12-12"/"Harvest_최종_Chat_Review_v3.zip")
    parser.add_argument("--output",type=Path, default=BASE/"reports"/"B_expanded_v3_checks.csv")
    args = parser.parse_args()
    with ZipFile(args.zip) as archive:
        results = build(archive)
    with NamedTemporaryFile(mode="w",encoding="utf-8",newline="",dir=args.output.parent, delete=False) as f:
        temp = Path(f.name)
        try:
            writer = csv.DictWriter(f,fieldnames=FIELDS,lineterminator="\n")
            writer.writeheader()
            writer.writerows(results)
            f.flush()
            os.fsync(f.fileno())
        except BaseException:
            temp.unlink(missing_ok=True)
            raise
    try:
        temp.replace(args.output)
    finally:
        temp.unlink(missing_ok=True)
    print(f"{len(results)} verified rows: {args.output}")


if __name__=="__main__":
    main()


