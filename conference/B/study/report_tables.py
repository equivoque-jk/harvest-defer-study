"""Regenerate the benchmark tables embedded in the B research report."""
import argparse
import csv
import json
from collections import defaultdict
from pathlib import Path
from statistics import median


def read_csv(path):
    with path.open(newline="") as source:
        return list(csv.DictReader(source))


def table(headers, rows):
    return "\n".join([
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join(["---"] * len(headers)) + " |",
        *("| " + " | ".join(map(str, row)) + " |" for row in rows),
    ])


def benchmark_section(root):
    rows = read_csv(root / "summary.csv")
    groups = json.loads((root / "summary.json").read_text())["groups"]
    summary = [
        [r["pair_id"], r["congestion_steps"] or r["congestion_status"],
         r["criticality_steps"] or r["criticality_status"], r.get("delta_steps") or "—",
         r.get("first_divergence_step") or "—"]
        for r in rows
    ]
    group_rows = [
        [r["label"], r["valid"], r["improved"], r["equal"], r["worse"], r["choice_changed"],
         r["median_delta_steps"] if r["median_delta_steps"] is not None else "—",
         " ~ ".join(map(str, r["range_delta_steps"])) if r["range_delta_steps"] else "—"]
        for r in groups
    ]
    return "\n\n".join([
        table(["조건", "Congestion", "Criticality", "절대 차이", "최초 분기 시각"], summary),
        table(["집계", "유효 쌍", "개선", "동일", "악화", "선택 분기", "차이 중앙값", "차이 범위"], group_rows),
    ])


def timing_section(root):
    by_pair = defaultdict(list)
    for row in read_csv(root / "timing.csv"):
        if row["congestion_status"] == row["criticality_status"] == "complete":
            by_pair[row["pair_id"]].append((float(row["congestion_ms"]), float(row["criticality_ms"])))
    observations = []
    for pair_id, times in sorted(by_pair.items()):
        con, crit = (median(sample) for sample in zip(*times))
        observations.append([pair_id, len(times), f"{con:.2f}", f"{crit:.2f}", f"{crit - con:+.2f}"])
    return table(["조건", "유효 반복", "Congestion (ms)", "Criticality (ms)", "Criticality − congestion (ms)"],
                 observations)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("batch", type=Path)
    parser.add_argument("report", type=Path)
    args = parser.parse_args()
    report = args.report.read_text()
    for label, content in [("benchmark", benchmark_section(args.batch)), ("timing", timing_section(args.batch))]:
        start, end = f"<!-- {label}:begin -->", f"<!-- {label}:end -->"
        before, middle_end = report.split(start, maxsplit=1)
        _, after = middle_end.split(end, maxsplit=1)
        report = f"{before}{start}\n\n{content}\n\n{end}{after}"
    args.report.write_text(report)


if __name__ == "__main__":
    main()
