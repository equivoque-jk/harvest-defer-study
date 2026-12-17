"""Recreate the expanded study's paired, stratified and instance-level report tables."""
import argparse
import csv
import json
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean, median

from report_tables import read_csv, table

NAMES = {
    "qft": "QFT", "qaoa": "QAOA", "harvest_random": "Harvest random",
    "cdkm_ripple_carry_adder": "CDKM 가산기", "vqe_su2": "VQE-SU2", "qnn": "QNN",
    "limited": "제한 공급", "unlimited": "무제한 공급", "compact": "Compact", "spaced": "Spaced",
}


def signed(value):
    if value is None:
        return "—"
    if 0 < abs(value) < .01:
        return f"{value:+.4f}%"
    return f"{value:+.2f}%" if value else "0.00%"


def supply_bound(root, rows):
    cases = {case["pair_id"]: case for case in json.loads((root / "manifest.json").read_text())["cases"]}
    slack = []
    for row in rows:
        case = cases[row["pair_id"]]
        if not case["cooldown"] or not row.get("outcome"):
            continue
        # Every PCB operation in this grid consumes one state. All ports start ready.
        ports = len(case["identity"]["layout_details"]["magic_terminals"])
        earliest = 1 + case["cooldown"] * ((int(row["operations"]) - 1) // ports)
        item = {"pair_id": row["pair_id"], "operations": row["operations"], "lower_bound": earliest}
        for policy in ("congestion", "criticality"):
            distance = int(row[f"{policy}_steps"]) - earliest
            if distance < 0:
                raise ValueError(f"Schedule below supply lower bound: {row['pair_id']}")
            item[policy] = distance
        slack.append(item)
    with (root / "supply_slack.csv").open("w", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=["pair_id", "operations", "lower_bound", "congestion", "criticality"])
        writer.writeheader()
        writer.writerows(slack)
    values = []
    for policy in ("congestion", "criticality"):
        counts = Counter(row[policy] for row in slack)
        values.append([policy.capitalize(), len(slack), counts[0], counts[1], counts[2],
                       sum(n for k, n in counts.items() if k > 2)])
    return table(["정책", "유효 쌍", "하한 도달", "+1 step", "+2 step", "+3 step 이상"], values)


def group_table(groups, axis):
    values = []
    for row in groups:
        name = NAMES.get(row.get(axis), str(row.get(axis)))
        values.append([name, row["distinct_inputs"], f"{row['valid']}/{row['planned']}",
                       row["improved"], row["equal"], row["worse"], row["different_choice"],
                       signed(row["mean_delta_pct"]), signed(row["median_delta_pct"]),
                       f"{signed(row['min_delta_pct'])} ~ {signed(row['max_delta_pct'])}"])
    return table(["조건", "회로 수", "유효 쌍/계획", "개선", "동일", "악화", "선택 분기", "평균", "중앙값", "범위"],
                 values)


def seed_statistics(root, rows):
    by_input = defaultdict(list)
    for row in rows:
        if row.get("outcome") and row["seed"]:
            by_input[row["family"], int(row["width"]), row["instance"]].append(row)
    groups = defaultdict(list)
    for (family, width, name), group in by_input.items():
        if len(group) != 4:
            continue
        values = [float(r["delta_pct"]) for r in group]
        groups[family, width].append((mean(values), min(values) < 0 < max(values)))
    summary = []
    for (family, width), results in sorted(groups.items()):
        scores, reversals = zip(*results)
        summary.append({"family": family, "width": width, "instances": len(scores),
                        "positive": sum(v > 0 for v in scores), "zero": sum(v == 0 for v in scores),
                        "negative": sum(v < 0 for v in scores), "mixed": sum(reversals),
                        "mean": mean(scores), "median": median(scores), "minimum": min(scores), "maximum": max(scores)})
    if not summary:
        return "네 조건을 모두 완주한 무작위 회로가 없다."
    with (root / "seed_variation.csv").open("w", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(summary[0]))
        writer.writeheader()
        writer.writerows(summary)
    return table(["계열", "큐비트", "회로 수", "평균 양수", "평균 0", "평균 음수", "조건별 부호 역전",
                  "중앙값", "회로별 범위"],
                 [[NAMES[r["family"]], r["width"], r["instances"], r["positive"], r["zero"],
                   r["negative"], r["mixed"], signed(r["median"]),
                   f"{signed(r['minimum'])} ~ {signed(r['maximum'])}"] for r in summary])


def comparison_table(summary):
    def pct(n):
        return f"{n:.2f}%"

    columns = ["분모와 가중 방식", "개선 비중", "동일 비중", "악화 비중", "평균 개선율"]
    overall = summary["all"]
    rows = [["유효 쌍 균등", *[pct(100 * overall[k] / overall["valid"]) for k in ("improved", "equal", "worse")],
             signed(overall["mean_delta_pct"])]]
    for name, block in [("계열·규모 균등", summary["equal_family_width"]),
                        ("무제한 공급 · 계열·규모 균등", summary["equal_family_width_by_supply"]["unlimited"]),
                        ("제한 공급 · 계열·규모 균등", summary["equal_family_width_by_supply"]["limited"])]:
        rows.append([name, *[pct(block[k]) if block[k] is not None else "—"
                             for k in ("improved_pct", "equal_pct", "worse_pct")], signed(block["mean_delta_pct"])])
    return table(columns, rows)


def opportunities(rows):
    names = {"no_drop": "Final drop 없음", "same_choice": "Drop 대상이 항상 같음",
             "different_choice": "Drop 대상이 한 번 이상 다름"}
    values = []
    for supply in ("unlimited", "limited"):
        for key, name in names.items():
            counts = Counter(r["outcome"] for r in rows if r.get("opportunity") == key and r["supply"] == supply)
            values.append([NAMES[supply], name, sum(counts.values()), counts["improved"], counts["equal"], counts["worse"]])
    return table(["공급", "최종 선택", "유효 쌍", "개선", "동일", "악화"], values)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("batch", type=Path)
    parser.add_argument("report", type=Path)
    args = parser.parse_args()
    summary = json.loads((args.batch / "summary.json").read_text())
    rows = read_csv(args.batch / "summary.csv")
    blocks = {"weights": comparison_table(summary), "seeds": seed_statistics(args.batch, rows),
              "supply_bound": supply_bound(args.batch, rows),
              "opportunities": opportunities(rows)}
    for axis in ("family", "width", "layout", "supply"):
        blocks[axis] = group_table(summary[axis], axis)
    text = args.report.read_text()
    for label, content in blocks.items():
        start, end = f"<!-- {label}:begin -->", f"<!-- {label}:end -->"
        before, rest = text.split(start, 1)
        _, after = rest.split(end, 1)
        text = f"{before}{start}\n\n{content}\n\n{end}{after}"
    args.report.write_text(text)


if __name__ == "__main__":
    main()
