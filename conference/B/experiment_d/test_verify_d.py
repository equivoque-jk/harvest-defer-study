"""Read only original B controls. No use of any new schedule or scheduler."""
from copy import deepcopy
import pytest
from verify_d import B, ALIASES, POLICIES, choices, load_raw, read_table, selected_cases, verify


@pytest.fixture(scope="module")
def controls():
    return {(r["seed"], r["layout"], ALIASES[r["policy"]]): r
            for r in read_table(B / "runs.csv")
            if r["supply"] == "F2" and r["seed"] in {"103210", "203204", "203207"}}


@pytest.mark.parametrize("seed,layout,first,expected,split", [
    ("103210", "compact", 2, (2, 5, 5), 2),
    ("203204", "compact", 16, (23, 23, 29), 19),
    ("203204", "spaced", 16, (23, 23, 29), 41),
    ("203207", "compact", 8, (11, 13, 13), 8),
    ("203207", "spaced", 8, (11, 13, 13), 8),
])
def test_first_drop(controls, seed, layout, first, expected, split):
    events = []
    for policy in ("CL", "KCL"):
        raw = load_raw(controls[seed, layout, policy])
        assert verify(raw, policy)["c_varies"] == 1
        e = raw["decisions"][0]
        assert (e["step"], e["drop_index"]) == (first, 0)
        events.append({k: v for k, v in e.items() if k != "chosen"})
        assert next(x["step"] for x in raw["decisions"] if x["congestion"] != x["criticality"]) == split
    assert events[0] == events[1]
    a, b, c = expected
    picks = choices(events[0]["candidates"])
    assert [picks[p] for p in POLICIES] == [a, a, b, c, a, a, b, a, b, b]


def test_seed_grid():
    assert selected_cases(True).items() <= selected_cases(False).items()


def test_detect_corrupt_trace(controls):
    base = load_raw(controls["103210", "compact", "CL"])
    for mutate in (
        lambda d: d["decisions"].pop(),
        lambda d: d["decisions"][0]["candidates"].reverse(),
        lambda d: d["decisions"][0].update(common_state_id="invalid"),
        lambda d: d["decisions"][0].update(chosen=2),
        lambda d: d["schedule"][-1]["edges"].pop(),
        lambda d: d["admission"][0].update(ready_terminals=[]),
        lambda d: d["criticalities"].update({"0": 9999}),
    ):
        raw = deepcopy(base)
        mutate(raw)
        with pytest.raises(ValueError):
            verify(raw, "CL")
