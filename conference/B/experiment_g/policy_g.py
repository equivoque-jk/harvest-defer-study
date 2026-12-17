"""One replay context per complete schedule. This module never calls the router."""
from contextlib import contextmanager
from contextvars import ContextVar
from copy import deepcopy

_current = ContextVar("harvest_g_replay", default=None)


@contextmanager
def capture(target=None):
    """Keep the baseline intact or change exactly one designated center-surviving P3.

    The caller compares the supplied reference hash with the real Trace history;
    the live intervention is independent of whether diagnostic tracing is enabled.
    """
    spec = deepcopy(target)
    if spec is not None:
        if (type(spec["idx"]) is not int or spec["idx"] < 0 or
                type(spec["step"]) is not int or spec["step"] < 0 or
                len(spec["leaves"]) != 2 or len(set([spec["center"], *spec["leaves"]])) != 3):
            raise ValueError("Malformed G event address")
    data = dict(target=spec, interventions=0, decisions=0, first=[])
    token = _current.set(data)
    try:
        yield data
        if data["interventions"] != int(spec is not None):
            raise ValueError("G intervention count mismatch or target not reached")
    finally:
        _current.reset(token)


def choose(step, drop_index, active, ids, route_data, shadow, corrections, original, policy):
    """Inspect frozen active routes after F's virtual comparison and before any real drop."""
    record = _current.get()
    if record is None:
        return original
    if policy != "KCL-P3" or step is None:
        raise ValueError("G captures require a KCL-P3 time step")
    idx = record["decisions"]
    record["decisions"] += 1
    target = record["target"]
    is_target = target is not None and target["idx"] == idx
    if drop_index:
        if is_target:
            raise ValueError("A G target must be the first drop of its step")
        return original
    if record["first"] and record["first"][-1]["step"] >= step:
        raise ValueError("Duplicate or out of order first drop")
    center = shadow["center"]
    leaves = shadow["leaves"]
    # A P3 initially has exactly two leaves. F keeps A iff its two virtual
    # KCL removals are exactly those leaves. No future schedule is read.
    qualifies = shadow["p3"] and {shadow["first"], shadow["second"]} == set(leaves)
    if is_target:
        if (not qualifies or target["step"] != step or center != target["center"] or
                leaves != list(target["leaves"]) or record["interventions"]):
            raise ValueError("G event address or virtual survivors do not match")
        record["interventions"] += 1
    routes = []
    for op, nodes in active.items():
        source = route_data[ids.index(op)]
        routes.append(dict(operation=op, terminals=list(source["terminal_set"]),
                           route_cells=sorted(nodes),
                           edges=sorted((sorted(edge, key=repr) for edge in source["sol_edges"]), key=repr)))
    record["first"].append(dict(step=step,idx=idx,p3=shadow["p3"],center=center,
                                leaves=list(leaves),qualifies=qualifies,forced=is_target,
                                corrections_before=corrections,routes=routes))
    return center if is_target else original
