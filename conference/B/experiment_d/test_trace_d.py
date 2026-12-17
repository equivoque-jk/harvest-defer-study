"""Small archived and synthetic trace tests. Does not invoke Harvest."""
import csv
import gzip
import json
from collections import defaultdict
from pathlib import Path

import pytest

import trace_d as d


@pytest.fixture(scope="module")
def references():
    records = defaultdict(dict)
    with Path("results/followup/B/runs.csv").open(newline="") as stream:
        for row in csv.DictReader(stream):
            key = (row["seed"], row["layout"])
            if (row["supply"] == "F2" and key in d.RARE) or (
                    row["supply"] == "F1" and key == ("103200", "compact")):
                policy = {"congestion": "CL", "criticality": "KCL"}[row["policy"]]
                records[key][policy] = dict(row, policy=policy)
    return records


def test_frozen_f2_first_drop_and_progress(references, tmp_path):
    (tmp_path/"trace").mkdir()
    for key in d.RARE:
        result = d.analyse_pair((tmp_path, list(references[key].values())))
        checked = result["regression_checks"]
        assert len(checked) == 10 and all(x["passed"] for x in checked)
        assert all(x["valid"] and x["first_c_event"] == 0 and x["c_variable_events"] == 1
                   and x["c_after_first"] == 0 for x in result["f2_progress"])
        if key[0] == "203204":
            assert result["divergence"][0]["t_drop"] == (19 if key[1] == "compact" else 41)


def test_whole_trace_is_used(references, tmp_path):
    pair = references["103200", "compact"]
    folder = tmp_path/"trace"
    folder.mkdir()
    result = d.analyse_pair((tmp_path, list(pair.values())))
    assert result["divergence"][0]["t_drop"] == 11
    picks = defaultdict(list)
    with gzip.open(next(folder.glob("*.gz"))) as source:
        for line in source:
            record = json.loads(line)
            picks[record["policy"]].extend((record["step"], drop["picks"])
                                          for drop in record.get("decisions", []))
    for pol, alt, total, step in [("CL", "L", 192, 12), ("KCL", "KL", 256, 32)]:
        assert len(picks[pol]) == total
        assert next(t for t, choices in picks[pol] if choices[pol] != choices[alt]) == step
    assert result["opportunities"][0]["changed"] == 132


def test_drop_opportunity_prefix():
    def cand(op, k, c, size):
        return dict(operation=op, criticality=k, conflict_count=c, route_size=size)
    rows = [cand(22, 10, 1, 13), cand(4, 10, 1, 14), cand(9, 11, 2, 14)]
    assert d.opportunity(rows, ("L", "CL"))
    assert not d.opportunity(rows, ("KL", "KCL"))
    assert d.opportunity(rows, ("K", "KL"))
    assert all(d.opportunity(rows, pair) for pair in d.D2)
    picks = d.pick_all(rows)
    assert picks["O"] == picks["KC"] == 22 and picks["L"] == picks["KCL"] == 4
    assert picks["CK"] == picks["CKL"] == 9
    rows[-1]["criticality"] = 10
    assert not any(d.opportunity(rows, pair) for pair in d.D2)
    assert d.pick_all(rows)["KC"] == 9


def test_resource_key_undirected():
    r = dict(terminals=["p", "q"], nodes=["q", [1, 2], "p"],
             edges=[["q", [1, 2]], [[1, 2], "p"]])
    assert d.resource_key(r) == d.resource_key(dict(r, edges=[e[::-1] for e in reversed(r["edges"])]))
    assert d.resource_key(r) != d.resource_key(dict(r, terminals=["q", "p"]))


def test_zero_step_and_delayed_split():
    first = d.Event(0, 0, "same", "candidates", {"L": 1, "KL": 0}, ("KL",), False)
    left = d.Trace("L", "x", [first], [{}, {0: 1}, {1: 2}], [0, 0, 1], {0: 1, 1: 2}, [[], []], {}, {})
    right = d.Trace("KL", "y", [first], [{}, {1: 2}, {0: 1}], [0, 1, 0], {0: 2, 1: 1}, [[], []], {}, {})
    rates, output = d.compare(left, right, {})
    assert rates["change_rate"] == 1 and output["t_drop"] == 0
    assert output["t_exec"] == output["t_resource"] == 1
    assert output["first_exec_same"] == output["final_tie"] == 1
    assert output["split_type"] == "delayed"
    right.history[0] = 1
    with pytest.raises(ValueError, match="admission"):
        d.compare(left, right, {})


def test_missing_denominator_not_zero():
    left = d.Trace("O", "x", [], [{0: 1}], [0], {0: 0}, [[]], {}, {})
    right = d.Trace("C", "y", [], [{0: 1}], [0], {0: 0}, [[]], {}, {})
    rates, output = d.compare(left, right, {})
    assert rates["drops"] == 0 and rates["change_rate"] is rates["change_per_opportunity"] is None
    assert output["t_drop"] is output["t_exec"] is output["first_exec_same"] is None
    assert output["split_type"] == "no_choice"


def test_policy_order_dependent_outcomes_and_lexical_ties():
    rows = [dict(seed="209999", family="qaoa", supply="F1", baseline="L", variant="CL",
                 instance="seed1", layout=layout, baseline_steps=100, variant_steps=90)
            for layout in ("spaced", "compact")]
    picked = dict(d.selected_cases(rows))
    assert picked["qaoa_L_CL_gain"][0]["layout"] == "compact"
    assert picked["qaoa_L_CL_loss"] == []
