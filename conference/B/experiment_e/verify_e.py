"""Reconstruct E's PCB, finite factory and final drop decisions without running a scheduler."""
from collections import Counter
from functools import cache

from harvest.layout.presets import (
    nxm_fixed_magic_count_layout_single_qubits,
    nxm_fixed_magic_count_layout_single_qubits_large_spacing,
)
from verify_d import (ALIASES, POLICIES as ORIGINAL, check, digest,
                      dag_data, route_cells, choices as original_choices)

POLICIES = ORIGINAL + ("N",)


@cache
def geometry(shape, preset, count, side, cooldown, width):
    """Build only the named geometry. No Harvest processor or schedule is used."""
    w, h = shape
    check(w * h >= width > 0 and count in (3, 4) and side == "top"
          and cooldown in (1, 2), "E geometry")
    builder = {"compact": nxm_fixed_magic_count_layout_single_qubits,
               "spaced": nxm_fixed_magic_count_layout_single_qubits_large_spacing}[preset]
    engine = builder(w, h, count, side=side)
    graph, by_patch, pos, _ = engine.build_routing_graph()
    ports = [p for groups in by_patch.values() for p in groups.get("M", ())]
    check(len(ports) == count, "Port count")
    layout = dict(width=engine.W, height=engine.H, area=engine.W * engine.H,
                  mapping=[sorted(engine.patches[f"q_{i}"].cells) for i in range(width)],
                  magic_terminals=ports, magic_port_positions=[pos[p] for p in ports],
                  graph_sha256=digest(list(graph.items())),
                  initial_supply={"cooldown": cooldown, "ready_terminals": ports})
    return digest(layout), {v: frozenset(u for u, _ in adj) for v, adj in graph.items()}


def expected_terminals(op):
    """Infer terminal types from the sparse Pauli term, including both sides of Y."""
    check(op["gate"] == "PauliEvolution" and len(op["pauli"]) == 1, "Expected single Pauli term")
    labels, indices, _ = op["pauli"][0]
    pauli = dict(zip(indices, labels, strict=True))
    check(set(pauli) == set(range(len(op["qubits"]))) and set(labels) <= set("XYZ"), "Pauli support")
    return [(f"q_{q}", kind) for i, q in enumerate(op["qubits"])
            for kind in ("XZ" if pauli[i] == "Y" else pauli[i])]


def choices(candidates):
    """N counts distinct colliding routes, independent of overlap length and multiplicity."""
    picks = original_choices(candidates)
    cells = {r["operation"]: set(map(tuple, r["route_cells"])) for r in candidates}
    peers = {i: sum(i != j and not a.isdisjoint(b) for j, b in cells.items())
             for i, a in cells.items()}
    picks["N"] = max(peers, key=peers.get)
    return picks


def verify_drop(event, active, levels, policy, history, graph):
    state = {k: event[k] for k in ("step", "drop_index", "active_routes", "overfull")}
    cid = digest([history, state])
    check(event["common_state_id"] == cid, "Invalid common_state_id")
    routes = event["active_routes"]
    check([r["operation"] for r in routes] == list(active), "Active order")
    cells = {}
    usage = Counter()
    for route in routes:
        i = route["operation"]
        values = set(map(tuple, route["route_cells"]))
        check(route["terminals"] == active[i]["terminals"] and values <= graph.keys()
              and len(values) == len(route["route_cells"]), "Active route")
        # Rejected paths have vertices but no stored edges. Require that the
        # named terminals are connected through the recorded routing cells.
        permitted = values.union(route["terminals"])
        pending = [route["terminals"][0]]
        seen = set()
        while pending:
            vertex = pending.pop()
            if vertex not in seen:
                seen.add(vertex)
                pending.extend(graph[vertex].intersection(permitted) - seen)
        check(seen == permitted, "Disconnected active route")
        cells[i] = values
        usage.update(values)
    hot = {p: n for p, n in usage.items() if n > 1}
    check(event["overfull"] == [[list(p), hot[p]] for p in sorted(hot)], "Overfull set")
    eligible = {i: len(s.intersection(hot)) for i, s in cells.items() if s.intersection(hot)}
    candidates = event["candidates"]
    check(len(eligible) >= 2 and [c["operation"] for c in candidates] == list(eligible),
          "Conflict candidate order")
    for row in candidates:
        i = row["operation"]
        c, length = eligible[i], len(cells[i])
        check(row["criticality"] == levels[i] and row["conflict_count"] == c and
              row["route_size"] == length and row["terminals"] == active[i]["terminals"] and
              row["route_cells"] == [list(p) for p in sorted(cells[i])] and
              tuple(row["congestion_key"]) == (c, length) and
              tuple(row["criticality_key"]) == (-levels[i], c, length), "Candidate score")
    pick = choices(candidates)
    check(event["congestion"] == pick["CL"] and event["criticality"] == pick["KCL"]
          and event["chosen"] == pick[policy], "Incorrect final drop")
    k = {i for i in eligible if levels[i] == min(levels[j] for j in eligible)}
    c = {i for i in eligible if eligible[i] == max(eligible.values())}
    check((pick["KC"] == pick["CK"]) == (pick["KCL"] == pick["CKL"]) == bool(k & c),
          "K/C priority intersection")
    return digest([history, "drop", [cid, event["chosen"]]]), cells, len(set(eligible.values())) > 1


def verify(raw, policy):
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
    e = raw["e"]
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
                history, cells, varies = verify_drop(event, active, levels, policy, history, graph)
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
    return {"steps": length, "operations": n, "drops": di, "c_varies": varied}
