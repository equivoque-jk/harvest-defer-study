"""F schedule audit. Uses the D/E checkers and never imports the production P3 rule.

KCL is replayed to completion on each first-drop state. Eligibility is
established from non-maximality of that fixed-route packing; only then do
we infer whether the actual decision can be changed.
"""
from collections import Counter

from verify_d import ALIASES, check, dag_data, digest, route_cells
from verify_e import (POLICIES as BASELINES, geometry, expected_terminals,
                      verify_drop as verify_physical_drop)

ONCE = "KCL-P3-1"
REPEAT = "KCL-P3"
NEW = (ONCE, REPEAT)
POLICIES = BASELINES + NEW


def audit_shadow(cells, levels, index, policy, corrections=0):
    """Return the expected F shadow, actual choice, and virtual survivors.

    Input insertion order is the independently checked stable terminal order.
    Recount all saturated cells after *each* simulated removal.
    """
    check(2 <= len(cells) <= 3, "Unexpected number of active routes")
    conflict = {i: {j for j in cells if i != j and not x.isdisjoint(cells[j])}
                for i, x in cells.items()}
    p3 = index == 0 and sorted(map(len, conflict.values())) == [1, 1, 2]
    center = next((i for i in conflict if len(conflict[i]) == 2), None) if p3 else None
    leaves = [i for i in cells if i != center] if p3 else []
    survivors = dict(cells)
    removed = []
    residual = []
    while True:
        usage = Counter(site for sites in survivors.values() for site in sites)
        scores = {i: [-levels[i], sum(usage[site] > 1 for site in coords), len(coords)]
                  for i, coords in survivors.items()}
        tied = [i for i, score in scores.items() if score[1]]
        if not tied:
            break
        if p3 and len(removed) == 1:
            residual = [[i, levels[i], *scores[i][1:]] for i in tied]
        chosen = max(tied, key=scores.get)
        removed.append(chosen)
        del survivors[chosen]
    check(removed and survivors, "A drop must resolve an actual conflict")
    first = removed[0]
    second = removed[1] if p3 and len(removed) == 2 else None
    # This is a set-inclusion test, independent of the scheduler's trigger.
    extras = {v for v in removed if conflict[v].isdisjoint(survivors)}
    eligible = bool(extras)
    check(eligible == (p3 and first != center and second == center), "Maximality test failed")
    if eligible:
        check(extras == {first} and len(survivors) == 1 and
              set(survivors) | extras == set(leaves), "Extra path must be the removed leaf")
    if p3:
        low, high = sorted(levels[j] for j in leaves)
        if levels[center] <= low:
            check(first == center and not eligible, "Minimum center should be deferred")
        elif levels[center] < high:
            check(eligible, "Strict intermediate center must permit correction")
        elif levels[center] > high:
            check(set(survivors) == {center}, "Longest center should be retained")
        else:
            check(len(residual) == 2 and residual[0][1:3] == residual[1][1:3],
                  "Second drop tied in K and C")
            check(second == max(residual, key=lambda r: r[3])[0], "L and stable tie order")
    fired = eligible and (policy == REPEAT or (policy == ONCE and corrections == 0))
    after = corrections + int(fired)
    reason = ("applied" if fired else "ineligible" if not eligible else
              "already_used" if policy == ONCE else "disabled")
    shadow = dict(p3=p3, center=center, leaves=leaves, first=first, second=second,
                  residual=residual, eligible=eligible, fired=fired, used_before=corrections > 0,
                  used_after=after > 0, corrections=after, reason=reason)
    return shadow, center if fired else first, set(survivors)


def audit_event(event, active, levels, policy, history, graph, corrections, committed):
    """The physical replay sees actual choices only; no virtual drops enter its hash."""
    cells = {r["operation"]: set(map(tuple, r["route_cells"])) for r in event["active_routes"]}
    check(list(cells) == list(active), "Incorrect active route order")
    shadow, choice, survivors = audit_shadow(cells, levels, event["drop_index"], policy, corrections)
    baseline = policy
    if policy in NEW:
        check(event.get("shadow") == shadow, f"Shadow mismatch at {event['step']}/{event['drop_index']}: "
              f"{event.get('shadow')} vs {shadow}")
        check(event["chosen"] == choice and event["criticality"] == shadow["first"], "Wrong F decision")
        # On a valid P3, CL uniquely drops the centre because its two overlaps
        # are disjoint and nonempty. This also checks the real chosen ID.
        baseline = "CL" if shadow["fired"] else "KCL"
        if shadow["fired"]:
            check(set(committed) == set(shadow["leaves"]) and survivors < set(committed)
                  and len(committed) == len(survivors)+1, "Lost old commit or did not add one")
        else:
            check(set(committed) == survivors, "Ineligible or spent rule changed KCL packing")
    else:
        check("shadow" not in event, "Unexpected virtual record on a baseline")
    verified, physical, varies = verify_physical_drop(event, active, levels, baseline, history, graph)
    check(physical == cells, "Cell discrepancy")
    return verified, physical, varies, shadow


# Extend the E physical verification loop for archived and new F input cases.
def verify(raw, policy, case):
    """Check a complete JSON-loaded diagnostic, independently of the executing policy code."""
    policy = ALIASES.get(policy, policy)
    check(policy in POLICIES and ALIASES.get(raw["policy"], raw["policy"]) == policy, "Policy")
    ident, ops, length = raw["identity"], raw["operations"], raw["makespan"]
    n = len(ops)
    check(raw["status"] == "complete" and raw["completed"] and n > 0 and
          n == len(raw["schedule"]) == raw["num_nodes_total"] == raw["num_nodes_completed"]
          == ident["operations"] and length == len(raw["admission"]) == raw["total_elapsed_steps"],
          "Completion")
    layout = ident["layout_details"]
    e = case
    check(e.get("pair_id", raw["pair_id"]) == raw["pair_id"] and ident == e.get("identity", ident),
          "Case-to-trace mismatch")
    check(e["ports"] == 3, "F requires three ports")
    counters = Counter(p3=0, eligible=0, corrections=0)
    width = len(layout["mapping"])
    layout_hash, graph = geometry(tuple(e["shape"]), e["layout"], e["ports"],
                                  e["side"], e["cooldown"], width)
    check(digest(layout) == ident["layout_sha256"] == layout_hash, "Layout")
    expected = [expected_terminals(op) for op in ops]
    check(digest([width, ops]) == ident["dag_sha256"], "DAG identity")
    need, children, levels = dag_data(ops, width)
    check({int(k): v for k, v in raw["criticalities"].items()} == dict(enumerate(levels)) and
          raw["dependency_depth"] == max(levels), "DAG criticalities")
    d, factory = ident["supply"]["cooldown"], raw["factory"]
    ports = layout["magic_terminals"]
    check(d == e["cooldown"] and len(set(ports)) == len(ports) == factory["num_terminals"] == e["ports"] and
          layout["initial_supply"] == {"ready_terminals": ports, "cooldown": d} and
          not factory["unlimited"] and factory["preparation_cycles"] == d, "Factory setup")
    ready = {i for i, v in enumerate(need) if not v}
    next_ready = dict.fromkeys(ports, 0)
    history = digest(raw["pair_id"])
    drops = raw["decisions"]
    pi = si = di = waits = prev = blocked = reroutes = drop_steps = varied = 0
    for t, adm in enumerate(raw["admission"]):
        available = [p for p in ports if next_ready[p] <= t]
        admitted = sorted(ready)[:len(available)]
        check(ready and adm == dict(step=t, ready=sorted(ready), admitted=admitted,
                                    ready_terminals=available), f"Admission {t}")
        check(d == 1 or len(available) == len(ports) - prev, f"F2 port recurrence {t}")
        if d == 2 and len(ports) == 3 and di:
            check(1 <= len(available) <= 2, f"F2 post-drop supply {t}")
        history = digest([history, "admission", adm])
        blocked += len(ready) - len(admitted)
        if not admitted:
            waits += 1
            prev = 0
            continue
        pack = raw["packing"][pi]
        pi += 1
        routes, stats = pack["routes"], pack["stats"]
        check(pack["step"] == t and [r["operation"] for r in routes] == admitted and
              stats["final_conflict_score"] == 0, f"Packing {t}")
        reroutes += stats["reroutes"]
        reserved, committed, occupied = set(), {}, set()
        for route in routes:
            i, terms = route["operation"], route["terminals"]
            port = terms[0]
            check(port in available and port not in reserved and all(u in graph for u in terms)
                  and [(s.split(":")[1], s.split(":")[-1]) for s in terms[1:]] == expected[i],
                  f"Port reservation {t}")
            reserved.add(port)
            if not route["success"]:
                continue
            row = raw["schedule"][si]
            si += 1
            check(row["step"] == t and row["operation"] == i and row["terminals"] == terms,
                  f"Commit order {t}")
            cells = route_cells(row, graph)
            check(occupied.isdisjoint(cells), f"Cell capacity {t}")
            occupied.update(cells)
            committed[i] = cells
            next_ready[port] = t + d
        prev = len(committed)
        check(prev > 0, f"No progress with available ports at step {t}")
        count = stats["dropped"]
        if count:
            drop_steps += 1
            events = drops[di:di + count]
            removed = {e["chosen"] for e in events}
            check(len(removed) == count and removed.isdisjoint(committed), "Drop count")
            active = {r["operation"]: r for r in sorted(routes, key=lambda x: len(x["terminals"]))
                      if r["success"] or r["operation"] in removed}
            previous = None
            for index, event in enumerate(events):
                check(event["step"] == t and event["drop_index"] == index, "Drop order")
                history, cells, varies, shadow = audit_event(
                    event, active, levels, policy, history, graph, counters["corrections"], committed)
                counters["p3"] += int(shadow["p3"])
                counters["eligible"] += int(shadow["eligible"])
                counters["corrections"] = shadow["corrections"]
                check(previous is None or previous == cells, "Post-drop route mutation")
                if d == 2 and len(ports) == 3 and di:
                    check(len(active) <= 2 and not varies, "F2 after first drop")
                varied += varies
                del active[event["chosen"]], cells[event["chosen"]]
                previous = cells
                di += 1
            check(previous == committed, f"Retained routes {t}")
        history = digest([history, "packing", pack])
        for i in committed:
            ready.remove(i)
            for z in children[i]:
                need[z] -= 1
                if need[z] == 0:
                    ready.add(z)
    check(not ready and si == n == factory["total_consumed"] and pi == len(raw["packing"]) and
          raw["schedule"][-1]["step"] == length - 1 == factory["current_time"] - 1 and
          waits == factory["total_wait_cycles"] == raw["scheduler_idle_admissions"] and
          raw["supply_admission_blocks"] == blocked and raw["reroutes"] == reroutes, "Totals")
    check(di == len(drops) == raw["defers"] and drop_steps == raw["drop_steps"] and
          di - len({x["chosen"] for x in drops}) == raw["deferred_repeats"] and
          sum(e["congestion"] != e["criticality"] for e in drops) == raw["discordant_choices"] and
          sum(len({v["criticality"] for v in e["candidates"]}) > 1 for e in drops)
          == raw["candidate_level_varies"] and
          max((len(e["overfull"]) for e in drops), default=0) == raw["max_overfull_cells"],
          "Drop totals")
    want = min(1, counters["eligible"]) if policy == ONCE else counters["eligible"] if policy == REPEAT else 0
    check(counters["corrections"] == want, "Correction count")
    check(d != 2 or counters["p3"] <= 1, "F2 increased opportunities after first drop")
    return dict(counters, steps=length, operations=n, drops=di, c_varies=varied)
