"""Independent D trace audit. Reads archived schedules only. Run from conference/B."""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
import csv
from functools import cache
import gzip
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "results/followup"
B, D = ROOT / "B", ROOT / "D"
LAYOUT_SHA = "e4b58567b4f3ec05f28f9f61b0c285f6796b47173ad229c31a700ca4d43baab3"
B_ID = "d660eefc50eaf09426ff56534f2da41a45169f0942e72864deaa48df447df8e8"
ALIASES = {"congestion": "CL", "criticality": "KCL"}
POLICIES = ("O", "K", "C", "L", "KC", "KL", "CL", "KCL", "CK", "CKL")


def check(ok, message):
    if not ok:
        raise ValueError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def digest(value):
    return sha(json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode())


def point(x):
    return tuple(x) if isinstance(x, list) else x


@cache
def graphs():
    """Re-use C's original-orientation graph inventory without invoking the packer."""
    blob = (ROOT / "C/layout_map.json").read_bytes()
    check(sha(blob) == LAYOUT_SHA, "C graph archive changed")
    result = {}
    for layout in json.loads(blob)["layouts"].values():
        if layout["orientation"] != "O":
            continue
        edges = defaultdict(set)
        for x, y, _ in layout["weighted_edges"]:
            u, v = point(x), point(y)
            edges[u].add(v)
            edges[v].add(u)
        result[layout["graph_sha256"]] = (layout, dict(edges))
    return result


def choices(candidates):
    """Stable maximum in supplied order, with explicitly enumerated priorities."""
    scores = [(v["operation"], -v["criticality"], v["conflict_count"], v["route_size"])
              for v in candidates]
    keys = ((), (1,), (2,), (3,), (1, 2), (1, 3), (2, 3), (1, 2, 3), (2, 1), (2, 1, 3))
    return {p: max(scores, key=lambda row: tuple(row[i] for i in key))[0]
            for p, key in zip(POLICIES, keys)}


def dag_data(ops, width):
    children = [[] for _ in ops]
    required, last = [], {}
    for i, op in enumerate(ops):
        wires = op["qubits"]
        preds = sorted({last[q] for q in wires if q in last})
        check(op["id"] == i and op["needs_magic"] and not op["clbits"] and
              wires and all(0 <= q < width for q in wires) and
              preds == op["predecessors"], f"PCB predecessors at operation {i}")
        for p in preds:
            children[p].append(i)
        required.append(len(preds))
        last.update(dict.fromkeys(wires, i))
    levels = [1] * len(ops)
    for i in reversed(range(len(ops))):
        if children[i]:
            levels[i] += max(levels[c] for c in children[i])
    return required, children, levels


def route_cells(row, graph):
    nodes = set(map(point, row["nodes"]))
    check(len(nodes) == len(row["nodes"]) and set(row["terminals"]) <= nodes, "Missing terminal")
    neighbors = {n: [] for n in nodes}
    for x, y in row["edges"]:
        u, v = point(x), point(y)
        check(u in nodes and v in nodes and v in graph[u] and v not in neighbors[u], "Bad edge")
        neighbors[u].append(v)
        neighbors[v].append(u)
    pending = [row["terminals"][0]]
    while pending:
        x = pending.pop()
        if x in neighbors:
            pending.extend(neighbors.pop(x))
    check(not neighbors, "Disconnected route")
    return {n for n in nodes if isinstance(n, tuple)}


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
    check(policy in POLICIES and ALIASES.get(raw["policy"], raw["policy"]) == policy, "Policy")
    ident, ops, length = raw["identity"], raw["operations"], raw["makespan"]
    n = len(ops)
    check(raw["status"] == "complete" and raw["completed"] and n > 0 and
          n == len(raw["schedule"]) == raw["num_nodes_total"] == raw["num_nodes_completed"]
          == ident["operations"] and length == len(raw["admission"]) == raw["total_elapsed_steps"],
          "Completion")
    layout = ident["layout_details"]
    orig, graph = graphs()[layout["graph_sha256"]]
    check(digest(layout) == ident["layout_sha256"] and
          all(orig[k] == val for k, val in layout.items() if k != "initial_supply"), "Layout")
    width = len(layout["mapping"])
    check(digest([width, ops]) == ident["dag_sha256"], "DAG identity")
    need, children, levels = dag_data(ops, width)
    check({int(k): v for k, v in raw["criticalities"].items()} == dict(enumerate(levels)) and
          raw["dependency_depth"] == max(levels), "DAG criticalities")
    d, factory = ident["supply"]["cooldown"], raw["factory"]
    ports = layout["magic_terminals"]
    check(d in (1, 2) and len(set(ports)) == len(ports) == factory["num_terminals"] == 3 and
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
        check(d == 1 or len(available) == 3 - prev, f"F2 port recurrence {t}")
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
                  and {int(s.split(":")[1][2:]) for s in terms[1:]} == set(ops[i]["qubits"]),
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
                if d == 2 and di:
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


def read_table(path):
    with path.open(newline="") as f:
        return list(csv.DictReader(f))


def load_raw(row):
    blob = Path(row["raw_file"]).read_bytes()
    check(sha(blob) == row["raw_sha256"], "Corrupt raw file")
    raw = json.loads(gzip.decompress(blob))
    check(raw["pair_id"] == row["pair_id"] and raw["run_id"] == row["run_id"] and
          raw["status"] == row["status"] == "complete" and raw["makespan"] == int(row["makespan"])
          and ALIASES.get(row["policy"], row["policy"]) == ALIASES.get(raw["policy"], raw["policy"]),
          "Record-to-trace mismatch")
    return raw


def audit_one(job):
    row, identity, reference = job
    try:
        raw = load_raw(row)
        check(raw["identity"] == identity, "Unmatched B condition")
        totals = verify(raw, row["policy"])
        if reference:
            check(row["run_id"] != reference["run_id"], "Pilot run reused as a control")
            earlier = load_raw(reference)
            for k in ("pair_id", "makespan", "identity", "factory", "schedule", "operations",
                      "criticalities", "admission", "packing", "decisions", "dependency_depth",
                      "total_elapsed_steps", "num_nodes_total", "num_nodes_completed"):
                check(earlier[k] == raw[k], f"Control mismatch in {k}")
        return totals
    except Exception as exc:
        raise ValueError(f"{row['pair_id']} {row['policy']} {row['run_id']}: {exc}") from exc


def selected_cases(pilot):
    spec = json.loads((B / "manifest.json").read_text())
    check(spec.pop("manifest_id") == digest(spec) == B_ID, "B manifest")
    expected = {}
    for item in spec["cases"]:
        family, w, d = item["family"], item["width"], item["cooldown"]
        if w not in (32, 40) or d not in (1, 2) or family not in ("qaoa", "harvest_random"):
            continue
        first = (100000 if family == "qaoa" else 200000) + w * 100
        if first <= item["seed"] < first + (1 if pilot else 20):
            expected[item["pair_id"]] = item
    check(len(expected) == (16 if pilot else 320), "Incomplete B grid")
    return expected


def validate(stage, workers=4):
    pilot = stage == "pilot"
    folder = D / "pilot" if pilot else D
    path = folder / "runs.csv"
    runs_hash = sha(path.read_bytes())
    cases = selected_cases(pilot)
    table = read_table(path)
    expected = {(name, p) for name in cases for p in POLICIES}
    check(len(table) == len({r["run_id"] for r in table}) == len(expected)
          and {(r["pair_id"], r["policy"]) for r in table} == expected, "Coverage or duplicate")
    if pilot:
        refs = {(r["pair_id"], ALIASES[r["policy"]]): r for r in read_table(B / "runs.csv")
                if r["pair_id"] in cases}
        check(len(refs) == 32, "Expected 32 original controls")
    else:
        source = D / "pilot"
        proof = json.loads((source / "validation.json").read_text())
        check(proof["passed"] and proof["runs_sha256"] == sha((source / "runs.csv").read_bytes()),
              "Pilot prerequisite")
        refs = {(r["pair_id"], r["policy"]): r for r in read_table(source / "runs.csv")}
        check(len(refs) == 160, "Expected 160 pilot overlaps")
    check(set(refs) <= expected, "Unexpected reference")
    jobs = []
    for r in table:
        c = cases[r["pair_id"]]
        check(all(r[k] == str(c[k]) for k in ("family", "instance", "width", "layout", "seed"))
              and r["supply"] == "F" + str(c["cooldown"]), "Mismatched row labels")
        jobs.append((r, c["identity"], refs.get((r["pair_id"], r["policy"]))))
    totals = Counter()
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for result in pool.map(audit_one, jobs, chunksize=4):
            totals.update(result)
    check(runs_hash == sha(path.read_bytes()), "Input changed during validation")
    proof = dict(stage=stage, passed=True, runs=len(table), valid_pairs=len(cases),
                 conditions=len(cases), policies=len(POLICIES), runs_sha256=runs_hash,
                 exact_reference_matches=len(refs) if pilot else 0,
                 pilot_matches=0 if pilot else len(refs), new_policy_pilot_matches=0 if pilot else 128,
                 graph_inventory_sha256=LAYOUT_SHA, source_sha256=sha(Path(__file__).read_bytes()),
                 totals=dict(totals))
    manifest = folder / "manifest.json"
    if manifest.exists():
        proof["manifest_id"] = json.loads(manifest.read_text()).get("manifest_id")
    path = folder / "validation.json"
    temp = path.with_suffix(".json.tmp")
    temp.write_text(json.dumps(proof, sort_keys=True, indent=2) + "\n")
    temp.replace(path)
    print(json.dumps(proof, sort_keys=True), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", choices=("pilot", "main"), required=True)
    parser.add_argument("--workers", default=4, type=int, choices=(1, 2, 3, 4))
    args = parser.parse_args()
    validate(args.stage, args.workers)
