"""Archive-only regression tests and hand-constructed states. Never launch a schedule."""
from copy import deepcopy
from itertools import permutations
import json

import pytest

from verify_d import ROOT, D, read_table, load_raw
from verify_f import ONCE, REPEAT, audit_shadow, verify

EXAMPLE = "qaoa-32-s103200-compact-F1-080727c24e91"
SERIAL = "E3t-c3_0004-8d4e373a62ff8e"
LATE = "E3-c3_0010-96973b6948b896"
TIE = "E3-c3_0010-8321d82f1daf0f"
LOSS = "E3-c3_0004-bd5e8b4d71949e"


@pytest.fixture(scope="module")
def archive():
    index, cases = {}, {}
    for folder, manifest in ((D, "manifest.json"), (ROOT/"E", "grid.json")):
        cases.update({c["pair_id"]:c for c in json.loads((folder/manifest).read_text())["cases"]})
        index.update({(r["pair_id"], r["policy"]):r for r in read_table(folder/"runs.csv")})
    return lambda k, p: (load_raw(index[k, p]), cases[k])


@pytest.mark.parametrize("policy", ["CL", "KCL", "CK", "CKL"])
def test_original_policies_and_aliases(archive, policy):
    raw, case = archive(EXAMPLE, policy)
    totals = verify(raw, policy, case)
    assert totals["operations"] == 686 and totals["corrections"] == 0
    if policy == "KCL":
        assert totals["p3"] == 63 and totals["eligible"] == 6


@pytest.mark.parametrize("key,eligible", [(TIE, 1), (SERIAL, 0), (LATE, 1), (LOSS, 1)])
def test_e_contract(archive, key, eligible):
    raw, case = archive(key, "KCL")
    assert verify(raw, "KCL", case)["eligible"] == eligible


def test_order_sensitive_full_tie():
    cells = {0:{1,2}, 1:{1,4}, 2:{2,6}}
    for order in permutations(cells):
        state = {i: cells[i] for i in order}
        record, pick, kept = audit_shadow(state, [4,1,4], 0, REPEAT)
        assert record["first"] == 1
        assert record["second"] == next(i for i in order if i != 1)
        assert record["eligible"] == (order.index(0) < order.index(2))
        assert record["residual"] == [[i,4,1,2] for i in order if i != 1]
        if record["eligible"]:
            assert pick == 0 and kept == {2}
        else:
            assert pick == 1 and kept == {0}


def test_two_events_and_recount():
    cells = {9:{2,3,4}, 2:{2,3}, 3:{4}}
    levels = {9:3,2:1,3:4}
    record, actual, kept = audit_shadow(cells, levels, 0, ONCE)
    assert (actual, kept, record["residual"]) == (9, {3}, [[9,3,1,3],[3,4,1,1]])
    assert record["eligible"] and record["fired"] and record["corrections"] == 1
    record, actual, _ = audit_shadow(cells, levels, 0, ONCE, 1)
    assert actual == 2 and record["reason"] == "already_used" and record["corrections"] == 1
    record, actual, _ = audit_shadow(cells, levels, 0, REPEAT, 1)
    assert actual == 9 and record["corrections"] == 2


@pytest.mark.parametrize("cells", [{0:{1},1:{1}}, {0:{1},1:{1},2:{2}},
                                   {0:{1},1:{1},2:{1}}, {0:{1,2},1:{1,3},2:{2,3}}])
def test_outside_p3(cells):
    record, actual, _ = audit_shadow(cells, [3,4,2], 0, REPEAT)
    assert not (record["p3"] or record["fired"]) and actual == record["first"]


@pytest.mark.parametrize("policy", [ONCE, REPEAT])
def test_archived_f2_equivalence_and_corruption(archive, policy):
    # For this F2 control the first drop is eligible. All later admitted
    # conflicts have only two candidates, so archived CKL is an exact oracle.
    raw, case = archive(LOSS, "CKL")
    assert verify(raw, "CKL", case)["steps"] == 27
    raw["policy"] = policy
    levels = {int(i): v for i,v in raw["criticalities"].items()}
    count = 0
    for d in raw["decisions"]:
        cells = {r["operation"]: set(map(tuple, r["route_cells"])) for r in d["active_routes"]}
        shadow, pick, _ = audit_shadow(cells, levels, d["drop_index"], policy, count)
        assert pick == d["chosen"]
        count = shadow["corrections"]
        d["shadow"] = shadow
    assert count == verify(raw, policy, case)["corrections"] == 1
    for mutate in (
        lambda r: r["decisions"][0]["shadow"].update(eligible=False),
        lambda r: r["decisions"][0]["shadow"]["residual"].clear(),
        lambda r: r["decisions"][0].update(chosen=r["decisions"][0]["criticality"]),
        lambda r: r["decisions"][0].update(common_state_id="wrong"),
        lambda r: r["decisions"][-1]["shadow"].update(used_before=False),
        lambda r: r["decisions"][0]["active_routes"].reverse(),
        lambda r: r["factory"].update(total_consumed=0),
        lambda r: r["admission"][0]["admitted"].reverse(),
        lambda r: r["schedule"][0].update(step=4),
    ):
        corrupt = deepcopy(raw)
        mutate(corrupt)
        with pytest.raises(ValueError):
            verify(corrupt, policy, case)
