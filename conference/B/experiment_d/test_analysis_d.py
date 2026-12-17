"""Synthetic unit tests for analysis_d. No scheduling or production I/O."""
from itertools import product
from random import Random

import pytest

import analysis_d as a


def values(*args):
    return dict(zip(a.POLICIES, args or [100]*10, strict=True))


def test_design_and_signs():
    assert len(a.PAIRS) == 14
    for factor, pairs in a.FACTORS.items():
        for p, q in pairs:
            assert q.replace(factor, "") == p.replace("O", "")
    t = values(100, 99, 90, 80, 96, 72, 84, 94, 97, 89)
    v = a.interaction(t)
    assert v["P0"] == 1 and v["P1"] == -5 and v["P1_minus_P0"] == -6
    assert v["priority_transition"] == "reversed"
    assert (v["B1"], v["B0"], v["B_noC"]) == (10, 6, -8)
    assert v["B1_minus_B0"] == 4 == -v["I_KL1"]
    assert v["B1_minus_B_noC"] == 18 == -v["I_KC1"]
    assert v["relative_K_C_L"] == 12
    assert v["remove_L"] == "shrunk" and v["remove_C"] == "reversed"
    r = a.contrast({}, t, "KCL", "CKL")
    assert r["delta_steps"] == -5 and r["delta_pct"] == -500/89
    assert r["arrow_delta_steps"] == 5 and r["arrow_delta_pct"] == 500/94
    assert a.contrast({}, t, "CL", "KCL")["delta_steps"] == -v["B1"]


def test_interactions_independent_orthogonal_check():
    rng = Random(44)
    for _ in range(45):
        t = {k: rng.randint(1, 1500) for k in a.POLICIES}
        r = a.interaction(t)
        for factor in "KCL":
            assert r["G_"+factor] == sum(t[p]*(-1 if factor in p else 1) for p in a.D1)/4
        for ab, fixed in (("KL", "C"), ("KC", "L"), ("CL", "K")):
            for state in (0, 1):
                assert r["I_"+ab+str(state)] == sum(
                    t[p]*(1 if sum(ch in p for ch in ab) == 1 else -1)
                    for p in a.D1 if (fixed in p) == state)
        assert r["I_KCL"] == sum(t[p]*(-1 if len(p.replace("O", "")) % 2 else 1) for p in a.D1)


def test_absent_values_are_not_ties():
    t = values()
    t["L"] = None
    v = a.interaction(t)
    assert v["valid_H4"] and not v["valid_H4_six"]
    assert v["B1_minus_B0"] == v["P1_minus_P0"] == 0
    assert v["B1_minus_B_noC"] is v["G_K"] is v["I_KCL"] is None
    assert a.contrast({}, t, "L", "KL")["outcome"] is None
    assert a.interaction(dict(t, CK=None))["priority_transition"] is None
    assert sum(x["count"] for x in a.joint_signs({}, [0], {0:t}, "L", "KL", "CL")) == 0


@pytest.mark.parametrize("gap,category", [(12, "expanded"), (10, "maintained"), (1, "shrunk"),
                                          (0, "tie"), (-8, "reversed")])
def test_h4_conditional_selection(gap, category):
    t = dict(values(), KCL=110, KC=100+gap, KL=100+gap)
    effects = {0: a.interaction(t), 1: a.interaction(values())}
    for r in a.transition_table({}, [0, 1], effects):
        assert r["valid"] == 2 and r["CL_wins"] == r[category] == 1
        assert r[category+"_rate"] == 1


def test_h6_zero_is_a_real_step_and_change_rate_is_not_impact():
    rows = {}
    # First divergence step ID-set equality and final time equality are separate.
    for i, (first, exec_at, tie, drops) in enumerate([
            (0, 1, True, 2), (0, 1, False, 4), (0, 0, True, 5),
            (0, 0, False, 6), (0, None, True, 3), (None, None, True, 0)]):
        rows[i] = a.contrast({"pair_id": i}, dict(values(), K=100 if tie else 90), "O", "K",
                             {"t_drop": first, "t_exec":exec_at, "t_resource":exec_at},
                             {"drops": drops, "opportunities": drops, "changed": int(drops > 0)})
    r = a.trace_summary({}, list(rows), rows)
    assert r["valid_traces"] == 6 and r["split"] == 5 and r["first_exec_same_rate"] == 3/5
    assert r["final_tie_rate"] == 3/5 and r["both_same"] == 2 and r["both_different"] == 1
    assert r["same_execution_tie"] == 1 and r["immediate_non_tie"] == 1
    assert r["pooled_change_rate"] == 5/20 and r["n_change_rate"] == 5
    assert r["pooled_change_rate"] != r["mean_change_rate"]
    assert a.trace_summary({}, [5], rows)["first_exec_same_rate"] is None
    with pytest.raises(ValueError, match="before selection"):
        a.contrast({"pair_id":0}, values(), "O", "K", {"t_drop":1, "t_exec":0})


def test_balanced_by_circuit_not_conditions():
    meta = {i: {"family":"qaoa", "width":32, "instance":str(i//2)} for i in range(5)}
    g = {"layout":"*", "family":"qaoa", "width":32, "stratum":"all"}
    r = a.summary(g, list(meta), meta, "x", dict(enumerate([1, -1, 2, 4, -20])))
    assert r["mean_delta_steps"] == 1.5 and r["balanced_circuits"] == 2
    assert r["condition_mean_steps"] == -2.8 and r["valid"] == 5 and r["circuits"] == 3


def fixture(root, count=1):
    """Generate synthetic times with a fully controlled trace cohort."""
    runs, divergence, opp, progress = [], [], [], []
    for f, width, j, layout, s in product(a.FAMILIES, (32, 40), range(count), a.LAYOUTS, a.SUPPLIES):
        seed = (100000 if f == "qaoa" else 200000)+100*width+j
        key = f"{seed}-{layout}-{s}"
        m = dict(pair_id=key, family=f, seed=seed, width=width, instance=f"input-{seed}",
                 supply=s, layout=layout)
        t = values(100, 99, 90, 80, 96, 72, 84, 94, 97, 89) if s == "F1" else values()
        for p in a.POLICIES:
            runs.append(dict(m, policy=p, run_id=key+p, makespan=t[p], status="complete"))
            if s == "F2":
                progress.append(dict(pair_id=key, policy=p, c_varies=int((seed, layout) in a.FIRST_C), valid=1))
        for p, q in a.PAIRS:
            r = dict(pair_id=key, baseline=p, variant=q)
            x = 0 if t[p] != t[q] else None
            divergence.append(dict(r, t_drop=x, t_exec=x, t_resource=x, drop_index=x))
            opp.append(dict(r, drops=10, opportunities=3, changed=int(x is not None)))
    for name, rows in (("runs", runs), ("divergence", divergence), ("opportunities", opp),
                       ("f2_progress", progress)):
        a.write(root/(name+".csv"), rows)


def test_end_to_end_tables(tmp_path):
    fixture(tmp_path)
    report, stats, joint, _ = a.tables(tmp_path, strict=False)
    assert report["all_ten_valid"] == 16 and report["valid_traces"] == 16*14
    assert report["F2_checked_conditions"] == 8 and not report["F2_effect_violations"]
    s = [r for r in stats if r["family"] == r["width"] == r["layout"] == "*"
         and r["supply"] == "F1" and r["metric"] == "L_to_KL"]
    assert s[0]["mean_delta_steps"] == 8 and s[0]["mean_delta_pct"] == 10
    assert sum(r["count"] for r in joint if r["family"] == r["width"] == r["layout"] == "*"
               and r["anchor"]=="L" and r["supply"]=="F1") == 8
    assert sum(int(r["n_fastest"]) for r in a.read(tmp_path/"makespans.csv")) == 88
    assert {r["difference"] for r in a.read(tmp_path/"h3a_matched.csv")} == {"1.0"}
    with pytest.raises(ValueError, match="all 320"):
        a.tables(tmp_path)
    runs = a.read(tmp_path/"runs.csv")
    with pytest.raises(ValueError, match="Duplicate"):
        a.inputs(runs+runs[:1], False)


def test_reference_alignment_and_trace_ids(tmp_path):
    root = tmp_path / "D"
    root.mkdir()
    (tmp_path / "B").mkdir()
    fixture(root)
    div = a.read(root / "divergence.csv")
    refs = []
    for row in div:
        pair = row["pair_id"]
        row.update(baseline_run=pair+row["baseline"], variant_run=pair+row["variant"])
        if row["baseline"] == "CL" and row["variant"] == "KCL":
            left, right = (84, 94) if pair.endswith("F1") else (100, 100)
            refs.append(dict(pair_id=pair, congestion_steps=left, criticality_steps=right,
                             delta_steps=left-right))
    a.write(root / "divergence.csv", div)
    source = root.parent / "B" / "summary.csv"
    a.write(source, refs)
    assert a.tables(root, strict=False)[0]["B_reference_comparisons_checked"] == 16
    refs[0]["delta_steps"] += 1
    a.write(source, refs)
    with pytest.raises(ValueError, match="disagrees with experiment B"):
        a.tables(root, strict=False)
    div[0]["baseline_run"] = "wrong"
    a.write(root / "divergence.csv", div)
    with pytest.raises(ValueError, match="Trace ID mismatch"):
        a.tables(root, strict=False)
