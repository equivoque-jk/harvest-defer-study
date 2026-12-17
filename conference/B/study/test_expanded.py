import json

import pytest

from analyze_expanded import equal_cell_weights, stats
from batch import jobs
from expanded_batch import ROOT, execute_locked, previous_result


def test_balanced_weights_ignore_replicating_cells_and_exclude_failed_conditions():
    rows = [
        {"family": "a", "width": 12, "instance": "a1", "outcome": "improved", "delta_pct": 10},
        {"family": "a", "width": 12, "instance": "a2", "outcome": "improved", "delta_pct": 10},
        {"family": "b", "width": 12, "instance": "b1", "outcome": "worse", "delta_pct": -10},
        {"family": "b", "width": 12, "instance": "b1", "criticality_status": "timeout"},
    ]
    balanced = equal_cell_weights(rows)
    assert balanced["mean_delta_pct"] == 0
    assert balanced["improved_pct"] == balanced["worse_pct"] == 50
    assert stats(rows[-1:])["excluded"] == 1


def test_real_workers_recover_interruption_and_reuse_completed_runs(tmp_path):
    source = json.loads((ROOT / "main/manifest.json").read_text())
    manifest = {**source, "manifest_id": "isolated-smoke", "cases": source["cases"][:1],
                "workers": 1, "timeout_seconds": 60, "batch_budget_seconds": 180}
    settings = [s for _, s in jobs(manifest)]
    first = tmp_path / "runs" / settings[0]["run_id"]
    (first / "attempt-001").mkdir(parents=True)
    execute_locked(tmp_path, manifest, False)
    assert json.loads((first / "attempt-001/record.json").read_text())["status"] == "interrupted"
    progress = json.loads((tmp_path / "progress.json").read_text())
    assert progress["state"] == "finished" and progress["statuses"] == {"complete": 2}
    files = list(tmp_path.glob("runs/*/attempt-*/record.json"))
    assert len(files) == 3
    before = {file: file.read_bytes() for file in files}
    execute_locked(tmp_path, manifest, False)
    assert before == {file: file.read_bytes() for file in tmp_path.glob("runs/*/attempt-*/record.json")}
    with pytest.raises(ValueError, match="Stale checkpoint"):
        previous_result(first, settings[0], "different-manifest")
    (first / "attempt-002/raw.json.gz").write_bytes(b"damaged")
    with pytest.raises(ValueError, match="Damaged checkpoint"):
        previous_result(first, settings[0], manifest["manifest_id"])


def test_run_timeout_does_not_create_a_short_makespan(tmp_path):
    manifest = json.loads((ROOT / "main/manifest.json").read_text())
    manifest.update(manifest_id="timeout-smoke", cases=manifest["cases"][:1],
                    workers=1, timeout_seconds=0.02, batch_budget_seconds=60)
    execute_locked(tmp_path, manifest, False)
    records = [json.loads(p.read_text()) for p in tmp_path.glob("runs/*/attempt-*/record.json")]
    assert len(records) == 2
    assert all(row["status"] == "timeout" and row["makespan"] is None for row in records)
