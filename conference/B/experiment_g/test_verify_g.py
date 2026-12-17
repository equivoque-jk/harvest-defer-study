"""G verifier regression tests from F records only. No router or scheduler.

F stored the vertices but not the edges of deferred paths. For those paths
only, the tests supply a synthetic connectivity witness on the induced graph.
All committed edges and the whole dynamics are from the archived traces.
"""
from copy import deepcopy
from collections import defaultdict
from pathlib import Path
import json
import pytest

from verify_d import digest, load_raw, read_table
from verify_e import geometry
from verify_f import audit_shadow, REPEAT
from verify_g import verify


F = Path("results/followup/F")
Q = "qaoa-32-s103200-compact-F1-080727c24e91"
E2 = "E3-c3_0004-49f4c3b32ea3d5"
ET = "E3t-c3_0004-8d4e373a62ff8e"
LATE = "E3-c3_0010-d3d91b35e6e713"


@pytest.fixture(scope="module")
def archive():
    cases = {r["pair_id"]:r for r in json.loads((F/"prior_grid.json").read_text())["cases"]}
    index = {(r["pair_id"],r["policy"]):r for r in read_table(F/"runs.csv")}
    return cases, index


def witness(route, graph):
    allowed = set(route["terminals"]) | set(map(tuple, route["route_cells"]))
    start = route["terminals"][0]
    todo, seen, edges = [start], {start}, []
    while todo:
        node = todo.pop()
        for v in sorted((graph[node] & allowed) - seen, key=repr):
            edges.append([node,v])
            seen.add(v)
            todo.append(v)
    assert seen == allowed
    return json.loads(json.dumps(edges))


def mock_diagnostic(archive, name, force):
    cases, index = archive
    c = cases[name]
    _, graph = geometry(tuple(c["shape"]), c["layout"], 3, "top", c["cooldown"], c["width"])
    # In the two controlled alternatives CKL generates the designated BC
    # action and every later decision agrees with unmodified repeated F.
    raw = load_raw(index[name,"CKL" if force else REPEAT])
    raw["policy"] = REPEAT
    actual = defaultdict(dict)
    for op in raw["schedule"]:
        actual[op["step"]][op["operation"]] = op
    levels = {int(i):v for i,v in raw["criticalities"].items()}
    first, corrections, address = [], 0, None
    for idx, event in enumerate(raw["decisions"]):
        t = event["step"]
        coords = {r["operation"]:set(map(tuple,r["route_cells"])) for r in event["active_routes"]}
        shadow, pick, _ = audit_shadow(coords, levels, event["drop_index"], REPEAT, corrections)
        if "shadow" in event:
            assert shadow == event["shadow"]
        else:
            event["shadow"] = shadow
        forced = bool(force and idx == 0)
        if forced:
            address = dict(step=t, idx=idx, center=shadow["center"], leaves=shadow["leaves"],
                           state=event["common_state_id"], pair_id=name, source_run_id=index[name,REPEAT]["run_id"])
            address["event_id"] = digest([name,address["source_run_id"],t,idx,address["state"]])
        else:
            assert event["chosen"] == pick
        if event["drop_index"] == 0:
            routes = []
            for r in event["active_routes"]:
                op = r["operation"]
                edges = actual[t][op]["edges"] if op in actual[t] else witness(r, graph)
                routes.append(dict(r, edges=deepcopy(edges)))
            qualifies = shadow["p3"] and {shadow["center"]} == set(actual[t])
            first.append(dict(step=t, idx=idx, p3=shadow["p3"], center=shadow["center"],
                              leaves=shadow["leaves"], qualifies=forced or qualifies,
                              forced=forced, corrections_before=corrections, routes=routes))
        corrections = shadow["corrections"]
    raw["g"] = dict(first=first, decisions=len(raw["decisions"]),
                    interventions=int(force), target=deepcopy(address))
    return raw, c, address


@pytest.mark.parametrize("key", [Q, LATE, E2, ET])
def test_full_baseline(archive, key):
    obj, c, target = mock_diagnostic(archive, key, False)
    stats = verify(obj, c, target)
    seen = [r["step"] for r in obj["g"]["first"] if r["qualifies"]]
    assert stats["targets"] == len(seen) and stats["interventions"] == 0
    if key == Q:
        assert seen[:2] == [11,21] and stats["corrections"] > 0
    if key == LATE:
        assert seen[0] == 5


@pytest.mark.parametrize("key", [E2, ET])
def test_bc_oracle(archive, key):
    obj, c, target = mock_diagnostic(archive, key, True)
    result = verify(obj, c, target)
    assert result["interventions"] == 1 and result["corrections"] == 0
    assert result["steps"] == obj["makespan"] and target["idx"] == 0
    assert obj["decisions"][0]["chosen"] == target["center"]
    assert {o["operation"] for o in obj["schedule"] if o["step"] == 0} == set(target["leaves"])


def test_bad_override(archive):
    obj, c, target = mock_diagnostic(archive, ET, True)
    for mutate in (
        lambda z: z["g"].update(interventions=2),
        lambda z: z["g"]["first"][0].update(forced=False),
        lambda z: z["g"]["first"][1].update(forced=True),
        lambda z: z["g"]["first"].pop(),
        lambda z: z["g"]["first"][0].update(qualifies=False),
        lambda z: z["g"]["first"][0]["routes"][0]["edges"].clear(),
        lambda z: z["g"]["first"][0]["routes"][0].update(terminals=[]),
        lambda z: z["decisions"][0]["shadow"].update(fired=True),
        lambda z: z["decisions"][0]["shadow"].update(used_after=True,corrections=1),
        lambda z: z["decisions"][0].update(chosen=target["leaves"][0]),
        lambda z: z["decisions"][0].update(common_state_id="invalid"),
        lambda z: z["admission"][1].update(admitted=[]),
        lambda z: z["factory"].update(total_consumed=0),
    ):
        broken = deepcopy(obj)
        mutate(broken)
        with pytest.raises(ValueError):
            verify(broken, c, target)
    broken = deepcopy(obj)
    wrong = dict(target,state="other")
    wrong["event_id"] = digest([target["pair_id"],target["source_run_id"],0,0,"other"])
    broken["g"]["target"] = wrong
    with pytest.raises(ValueError,match="Wrong G target"):
        verify(broken,c,wrong)


def test_no_proposal_from_f_correction(archive):
    obj,c,_ = mock_diagnostic(archive, Q, False)
    r = next(d for d in obj["g"]["first"] if d["step"] == 12)
    assert r["p3"] and not r["qualifies"]
    r["qualifies"] = True
    with pytest.raises(ValueError, match="Incorrect recorded G state"):
        verify(obj,c,None)
