"""E verification tests using archived schedules and hand-specified candidate sets."""
import pytest

from verify_d import B, D, load_raw, read_table
from verify_e import choices, expected_terminals, geometry, verify


@pytest.fixture(scope="module")
def old_cases():
    return {(r["seed"], r["layout"], r["supply"], r["policy"]): r
            for r in read_table(D / "runs.csv") if r["seed"] in ("203200", "103210")}


def old_trace(row):
    raw = load_raw(row)
    raw["e"] = dict(shape=[8, 4], layout=row["layout"], side="top",
                    ports=3, cooldown=int(row["supply"][1:]))
    return raw


@pytest.mark.parametrize("layout", ("compact", "spaced"))
@pytest.mark.parametrize("policy", ("O", "K", "C", "L", "KC", "KL", "CL", "KCL", "CK", "CKL"))
def test_archived_policies(old_cases, layout, policy):
    raw = old_trace(old_cases["203200", layout, "F1", policy])
    result = verify(raw, policy)
    assert result["steps"] == raw["makespan"] and result["drops"] == raw["defers"]


def test_peer_replay(old_cases):
    raw = old_trace(old_cases["203200", "compact", "F2", "O"])
    # With exactly two participating routes each has just one peer.
    assert raw["decisions"] and all(len(d["candidates"]) == 2 for d in raw["decisions"])
    raw["policy"] = "N"
    assert verify(raw, "N")["c_varies"] == 0


def test_first_exception_from_b():
    row = next(r for r in read_table(B / "runs.csv")
               if r["seed"] == "103210" and r["layout"] == "compact" and
               r["supply"] == "F2" and r["policy"] == "congestion")
    raw = old_trace(row)
    assert verify(raw, "CL")["c_varies"] == 1
    assert choices(raw["decisions"][0]["candidates"])["N"] == 5


def candidate(i, coords):
    return dict(operation=i, route_cells=[[x, 1] for x in coords],
                criticality=1, conflict_count=len(coords), route_size=len(coords))


def test_degree_versus_cells():
    # A-B share 4 cells, A-C, B-C and C-D one each. C has three peers.
    table = [candidate(7, [1, 2, 3, 4, 5]), candidate(3, [1, 2, 3, 4, 6]),
             candidate(5, [5, 6, 7]), candidate(2, [7])]
    assert (choices(table)["C"], choices(table)["N"]) == (7, 5)
    assert choices(table[::-1])["C"] == 3
    # Two routes overlap on multiple cells. All three touch the same hot cell.
    same = [candidate(8, [1]), candidate(2, [1, 2]), candidate(4, [1, 2])]
    assert (choices(same)["N"], choices(same)["C"]) == (8, 2)


@pytest.mark.parametrize("shape", [(6, 4), (4, 4), (4, 3), (5, 4), (4, 2)])
@pytest.mark.parametrize("preset", ["compact", "spaced"])
@pytest.mark.parametrize("count", [3, 4])
def test_top_ports(shape, preset, count):
    width = shape[0] * shape[1]
    hash1, g = geometry(shape, preset, count, "top", 1, width)
    hash2, h = geometry(shape, preset, count, "top", 2, width)
    assert g == h and hash1 != hash2
    assert sum(isinstance(k, str) and k.endswith(":M") for k in g) == count


def test_y_terminal():
    terms = expected_terminals({"gate": "PauliEvolution", "qubits": [7, 4],
                                "pauli": [["ZY", [1, 0], [1., 0.]]]})
    assert terms == [("q_7", "X"), ("q_7", "Z"), ("q_4", "Z")]


@pytest.mark.parametrize("corrupt", [
    lambda d: d["decisions"][0].update(common_state_id="bad"),
    lambda d: d["decisions"][0]["candidates"].reverse(),
    lambda d: d["decisions"][0]["candidates"][0].update(conflict_count=0),
    lambda d: d["schedule"][-1]["edges"].pop(),
    lambda d: d["e"].update(ports=4),
    lambda d: d["e"].update(layout="spaced"),
    lambda d: d["admission"][0].update(ready_terminals=[]),
    lambda d: d["operations"][0].update(predecessors=[1]),
])
def test_corrupt(old_cases, corrupt):
    raw = old_trace(old_cases["203200", "compact", "F1", "CL"])
    corrupt(raw)
    with pytest.raises(ValueError):
        verify(raw, "CL")
