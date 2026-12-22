"""Checks analyze_v21 on synthetic data with known answers (no real results are read)."""
import json

import numpy as np
import pandas as pd
import pytest

import analyze_v21 as A
from run_v21 import build_batch, CIRCUITS, task_key


def fake(batch, factor, seed_noise=0.0):
    """makespan = 1000 * factor(method, family, condition, dag) * exp(noise that varies by circuit)."""
    rng = np.random.default_rng(1)
    noise = {i: rng.normal(0, seed_noise) for i in CIRCUITS}
    rows = []
    for t in build_batch(batch):
        e = CIRCUITS[t["instance"]]
        f = factor(t["method"], e["family"], t["condition"], t["dag"])
        ms = 1000 * f * (np.exp(noise[t["instance"]]) if t["method"] == "U-M1" else 1.0)
        rows.append(dict(
            dag=t["dag"], instance=t["instance"], family=e["family"], width=e["width"], condition=t["condition"],
            method=t["method"], status="ok", key=task_key(t), code_hash="h", makespan=ms, L_LB=500, STV_used=ms * 2,
            Vol_active=ms * 3, total_sec=1.0, solver_timeout=False, fallback_count=0, over_run_cap=False,
        ))
    return pd.DataFrame(rows)


BASE = {"B0": 1.0, "B1": 0.98, "G-CP": 0.85, "F-M1": 0.90, "U-S1": 1.10, "U-M1": 0.80}


def test_known_ratios_intervals_and_verdicts():
    r = A.analyze(fake("main", lambda m, f, c, d: BASE[m]), fake("s1", lambda m, f, c, d: BASE[m]), "h")
    for q, want in (("RQ1", 0.80 / 0.90), ("RQ2", 0.80 / 0.85), ("RQ3", 0.80 / 1.10)):
        p = r["primary"][q]
        assert p["gm"] == pytest.approx(want) and p["ci_adjusted"] == pytest.approx([want, want])
        assert p["verdict"] == "개선" and p["circuits"] == 56 and p["cells"] == 24
        assert r["primary_held_out"][q]["circuits"] == 49
    assert r["primary"]["RQ1"]["faster"] == 56 * 3 and r["primary"]["RQ2"]["faster"] == 56 * 6
    assert r["held_out_dropped_cells"] == ["qft-32", "qft-40", "vqe_su2-32"]
    assert r["slack_recovery_pct"]["C3"]["U-M1"] == pytest.approx(40.0)
    assert r["s1"]["reversals"] == [] and r["integrity"]["main"]["code_matches_freeze"]
    json.dumps(r); A.to_markdown(r)


def test_cells_not_circuits_get_equal_weight():
    f = lambda m, fam, c, d: 0.5 if (m == "U-M1" and fam == "qft") else 1.0
    p = A.analyze(fake("main", f), None)["primary"]["RQ2"]
    assert p["gm"] == pytest.approx(0.5 ** (1 / 6))  # QFT is 4 of 24 cells
    assert p["gm_simple"] == pytest.approx(0.5 ** (4 / 56))  # but only 4 of 56 circuits


def test_bootstrap_moves_only_with_seeded_families():
    pc = A.log_ratios(fake("main", lambda m, f, c, d: BASE[m], seed_noise=0.1), "U-M1", "G-CP", A.CONDS)
    assert np.ptp(A.bootstrap(pc)) > 0.01
    assert np.ptp(A.bootstrap(pc[~pc.family.isin(["qaoa", "harvest_random"])])) == pytest.approx(0)
    seeded = pc[pc.family.isin(["qaoa", "harvest_random"])]
    se = np.sqrt((seeded.groupby(["family", "width"]).lr.var(ddof=0) / 5).sum()) / 8
    assert np.log(A.bootstrap(seeded)).std() == pytest.approx(se, rel=0.03)  # matches the analytic bootstrap SE


def test_verdict_boundaries():
    assert A.verdict(0.90, 0.98) == "개선" and A.verdict(1.02, 1.05) == "악화"
    assert A.verdict(0.99, 1.01) == "실질적으로 같음"
    assert A.verdict(0.95, 0.995) == "판단 유보" and A.verdict(0.98, 1.02) == "판단 유보"


def test_s1_detects_reversal_and_missing_runs_are_rejected():
    flip = lambda m, f, c, d: 0.95 if (m == "U-M1" and d == "C") else BASE[m]
    r = A.analyze(fake("main", flip), fake("s1", flip), "h")
    assert {"U-M1"} <= {x for p in r["s1"]["reversals"] for x in p["pair"].split("/")}
    broken = fake("main", lambda m, f, c, d: BASE[m]).iloc[1:]
    with pytest.raises(ValueError):
        A.analyze(broken, None)
