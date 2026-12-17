import csv
import json
import sys

import analyze
from report_tables import benchmark_section


def test_failed_diagnostic_with_successful_timing(tmp_path, monkeypatch):
    case = {"pair_id": "pair", "family": "qft", "size": "small",
            "layout": "compact", "cooldown": None}
    (tmp_path / "manifest.json").write_text(json.dumps({"cases": [case]}))
    for mode in ("diagnostic", "timing"):
        for policy in analyze.POLICIES:
            run_id = f"{mode}-{policy}"
            folder = tmp_path / "runs" / run_id
            folder.mkdir(parents=True)
            timed_out = mode == "diagnostic" and policy == "criticality"
            record = {
                **case, "run_id": run_id, "instrumentation": mode, "policy": policy,
                "repetition": 0, "attempt": 1, "process_elapsed_seconds": 1,
                "status": "timeout" if timed_out else "complete",
                "makespan": None if timed_out else 4,
            }
            (folder / "result.json").write_text(json.dumps(record))

    monkeypatch.setattr(sys, "argv", ["analyze.py", str(tmp_path)])
    analyze.main()
    with (tmp_path / "failures.csv").open() as file:
        failure, = csv.DictReader(file)
    assert failure["status"] == "timeout" and failure["makespan"] == ""
    assert failure["policy"] == "criticality"
    group = json.loads((tmp_path / "summary.json").read_text())["groups"][0]
    assert group["valid"] == 0 and group["invalid_or_missing"] == 1
    assert group["median_delta_steps"] is None
    assert "timeout" in benchmark_section(tmp_path)


def test_empty_schedules_are_excluded_from_makespan_comparison():
    case = {"pair_id": "empty", "family": "fixture", "size": "empty",
            "layout": "compact", "cooldown": None}
    runs = [{**case, "policy": policy, "instrumentation": "diagnostic", "identity": {},
             "status": "complete", "makespan": 0} for policy in analyze.POLICIES]
    rows, _ = analyze.pair_rows({"cases": [case]}, runs)
    assert rows[0]["exclusion"] == "empty_schedule"
    assert analyze.grouped(rows)[0]["equal"] == 0
