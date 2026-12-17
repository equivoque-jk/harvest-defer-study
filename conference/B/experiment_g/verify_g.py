"""Independent physical audit of one G schedule.

Run-level pairing and signed target provenance are checked by the caller.
This module reconstructs eligibility from each physical first-drop state,
without calling the implementation of either policy. An override is never
interpreted as one of F's leaf restorations.
"""
from collections import Counter

from verify_d import check, dag_data, digest, route_cells, point
from verify_e import geometry, expected_terminals, verify_drop
from verify_f import REPEAT, audit_shadow, audit_event


def same_route(pre, commit):
    """Compare complete physical routes, including undirected edges."""
    def edges(row):
        return {frozenset((point(x), point(y))) for x, y in row["edges"]}
    check(pre["terminals"] == commit["terminals"] and
          {point(x) for x in commit["nodes"]} ==
          set(pre["terminals"]) | set(map(tuple, pre["route_cells"])) and
          edges(pre) == edges(commit), "Committed route differs from pre-drop snapshot")


def inspect_state(event, diag, levels, history, graph, committed, target, idx, corrections):
    """Check routes, counterfactual F action and G decision before applying any drop."""
    check(event["drop_index"] == 0 and event["step"] == diag["step"] and idx == diag["idx"],
          "First-drop address mismatch")
    check(digest([history, {k:event[k] for k in ("step","drop_index","active_routes","overfull")}])
          == event["common_state_id"], "Pre-state hash mismatch")
    saved = diag["routes"]
    check(len(saved) == len(event["active_routes"]), "Missing pre-drop routes")
    cells = {}
    for pre, old in zip(saved, event["active_routes"], strict=True):
        op = pre["operation"]
        check(all(pre[k] == old[k] for k in ("operation", "terminals", "route_cells")),
              "Pre-drop geometry mismatch")
        nodes = pre["route_cells"] + pre["terminals"]
        check(all(point(x) in graph for x in nodes), "Unknown pre-drop vertex")
        used = route_cells(dict(nodes=nodes, terminals=pre["terminals"], edges=pre["edges"]), graph)
        check(used == set(map(tuple, old["route_cells"])) and op not in cells, "Pre-drop route cells")
        cells[op] = used
        if op in committed:
            same_route(pre, committed[op])
    virtual, first, survivors = audit_shadow(cells, levels, 0, REPEAT, corrections)
    center = virtual["center"]
    qualifies = virtual["p3"] and survivors == {center} and not virtual["fired"]
    # When a qualifying state is reached, KCL drops both leaves; it neither
    # drops the center first nor makes the particular one-leaf error F fixes.
    if qualifies:
        check(len(cells) == 3 and set((first, virtual["second"])) == set(virtual["leaves"])
              and levels[center] >= max(levels[x] for x in virtual["leaves"]),
              "Invalid KCL center protection")
    selected = target is not None and idx == target["idx"]
    check(diag["p3"] == virtual["p3"] and diag["center"] == center
          and diag["leaves"] == virtual["leaves"] and diag["qualifies"] == qualifies
          and diag["corrections_before"] == corrections, "Incorrect recorded G state")
    check(diag["forced"] == selected, "Unrequested or omitted override")
    if selected:
        check(qualifies and target["step"] == event["step"] and target["state"] == event["common_state_id"]
              and target["center"] == center and target["leaves"] == virtual["leaves"], "Wrong G target")
        check(event.get("shadow") == virtual and not virtual["eligible"] and not virtual["fired"]
              and virtual["used_before"] == virtual["used_after"] and virtual["corrections"] == corrections,
              "G changed F correction state")
        check(event["criticality"] == first and event["chosen"] == center and
              set(committed) == set(virtual["leaves"]), "Invalid BC commitment")
    elif qualifies:
        check(set(committed) == {center}, "Unforced target must protect A")
    return qualifies, selected


def verify(raw, case, target):
    """Audit a complete JSON-decoded trace and return integer totals."""
    policy = REPEAT
    check(raw["policy"] == policy, "G must follow repeated F outside the override")
    g = raw["g"]
    check(g["target"] == target, "Target header mismatch")
    if target is not None:
        check(all(type(target.get(k)) is int and target[k] >= 0 for k in ("step","idx","center"))
              and len(target["leaves"]) == len(set(target["leaves"])) == 2
              and target["center"] not in target["leaves"]
              and target["event_id"] and target.get("pair_id", raw["pair_id"]) == raw["pair_id"],
              "Bad target identity")
        if "source_run_id" in target:
            check(target["event_id"] == digest([raw["pair_id"], target["source_run_id"],
                                                target["step"], target["idx"], target["state"]]),
                  "Event digest mismatch")
    records = g["first"]
    # Extend the verified F schedule loop with a pre-drop edge check and a
    # separate physical validation at a single designated decision.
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
    counters = Counter(p3=0, eligible=0, corrections=0, targets=0, interventions=0, routes_checked=0)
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
        reserved, committed, occupied, commits = set(), {}, set(), {}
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
            commits[i] = row
            next_ready[port] = t + d
        prev = len(committed)
        check(prev > 0, f"No progress with available ports at step {t}")
        count = stats["dropped"]
        if count:
            check(drop_steps < len(records) and di < len(drops), "First-drop evidence missing")
            diag = records[drop_steps]
            qualifies, forced = inspect_state(drops[di], diag, levels, history, graph, commits,
                                              target, di, counters["corrections"])
            counters["targets"] += int(qualifies)
            counters["interventions"] += int(forced)
            counters["routes_checked"] += len(diag["routes"])
            if qualifies:
                check(count == (1 if forced else 2), "Wrong number of real drops at G event")
            drop_steps += 1
            events = drops[di:di + count]
            removed = {e["chosen"] for e in events}
            check(len(removed) == count and removed.isdisjoint(committed), "Drop count")
            active = {r["operation"]: r for r in sorted(routes, key=lambda x: len(x["terminals"]))
                      if r["success"] or r["operation"] in removed}
            previous = None
            for index, event in enumerate(events):
                check(event["step"] == t and event["drop_index"] == index, "Drop order")
                if forced:
                    # The center uniquely maximizes overlap count on a P3.
                    # CL therefore verifies the actual forced first choice.
                    check(index == 0, "Extra real drop after G")
                    history, cells, varies = verify_drop(event, active, levels, "CL", history, graph)
                    shadow = event["shadow"]
                else:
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
    check(len(records) == drop_steps and g["decisions"] == di, "G diagnostics coverage")
    check(g["interventions"] == counters["interventions"] == int(target is not None),
          "Override count or target not reached")
    want = counters["eligible"]
    check(counters["corrections"] == want, "Correction count")
    check(d != 2 or counters["p3"] <= 1, "F2 increased opportunities after first drop")
    return dict(counters, steps=length, operations=n, drops=di, c_varies=varied)
