"""Experiment D v2 §§5–6. Analyse immutable raw records, never reroute.

Run in conference/B: .venv/bin/python -B experiment_d/trace_d.py
Each trace/<pair_id>.jsonl.gz contains a run record followed by step records,
per policy. The run record links to the original gzip. Zero-based schedule
and decision indices in step records address that raw file's full route data.
"""
import argparse
import csv
import gzip
import hashlib
import json
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from itertools import zip_longest
from pathlib import Path

POLICIES = ("O", "K", "C", "L", "KC", "KL", "CL", "KCL", "CK", "CKL")
D1 = {
    ("O", "K"): "K", ("C", "KC"): "K", ("L", "KL"): "K", ("CL", "KCL"): "K",
    ("O", "C"): "C", ("K", "KC"): "C", ("L", "CL"): "C", ("KL", "KCL"): "C",
    ("O", "L"): "L", ("K", "KL"): "L", ("C", "CL"): "L", ("KC", "KCL"): "L",
}
D2 = (("KC", "CK"), ("KCL", "CKL"))
COMPARISONS = (*D1, *D2)
META = ("pair_id", "instance", "family", "width", "seed", "layout", "supply")
ROOT = Path("results/followup/D")
RARE = {  # F2 seed / layout -> first step and O / C / L picks (plan §6.2)
    ("103210", "compact"): (2, 2, 5, 5),
    ("203204", "compact"): (16, 23, 23, 29), ("203204", "spaced"): (16, 23, 23, 29),
    ("203207", "compact"): (8, 11, 13, 13), ("203207", "spaced"): (8, 11, 13, 13),
}
F1_COUNTS = {("L", "CL"): 132, ("KL", "KCL"): 102, ("KCL", "CKL"): 139}
F2_COUNTS = {("O", "C"): 3, ("K", "KC"): 0, ("L", "CL"): 2, ("KL", "KCL"): 0,
             ("KC", "CK"): 3, ("KCL", "CKL"): 3}


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def compact_json(v):
    return json.dumps(v, separators=(",", ":"), allow_nan=False)


def read_raw(row):
    data = Path(row["raw_file"]).read_bytes()
    check(hashlib.sha256(data).hexdigest() == row["raw_sha256"], "raw digest")
    raw = json.loads(gzip.decompress(data))
    check(raw["status"] == "complete" and raw["pair_id"] == row["pair_id"]
          and raw["run_id"] == row["run_id"] and raw["makespan"] == int(row["makespan"]),
          "raw provenance and makespan")
    return raw


def write_csv(path, rows):
    if not rows:
        return
    columns = list(dict.fromkeys(k for row in rows for k in row))
    temp = path.with_suffix(".csv.tmp")
    with temp.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)
    temp.replace(path)


def pick_all(candidates):
    """Select the first maximizer, never use operation ID as an extra key."""
    ids = [c["operation"] for c in candidates]
    k = [-c["criticality"] for c in candidates]
    c = [v["conflict_count"] for v in candidates]
    l = [v["route_size"] for v in candidates]
    levels = {"K": k, "C": c, "L": l}
    picks = {"O": ids[0]}
    for policy in POLICIES[1:]:
        scores = list(zip(*(levels[a] for a in policy)))
        picks[policy] = ids[scores.index(max(scores))]
    independent_max = (max(k), max(c))
    disjoint = independent_max not in zip(k, c)
    for a, b in D2:
        check((picks[a] != picks[b]) == disjoint, "K/C intersection test")
    return picks


def opportunity(candidates, comparison):
    """D1 tests the new key only among the tied leaders of its prefix."""
    if comparison in D2:
        k = min(x["criticality"] for x in candidates)
        c = max(x["conflict_count"] for x in candidates)
        return not any(x["criticality"] == k and x["conflict_count"] == c for x in candidates)
    key = D1[comparison]
    prefix = comparison[1].split(key)[0]
    rows = [dict(K=-x["criticality"], C=x["conflict_count"], L=x["route_size"])
            for x in candidates]
    for field in prefix:
        top = max(x[field] for x in rows)
        rows = [x for x in rows if x[field] == top]
    return len({x[key] for x in rows}) > 1


def candidate_details(event):
    paths = {x["operation"]: set(map(tuple, x["route_cells"])) for x in event["active_routes"]}
    details = []
    for x in event["candidates"]:
        op = x["operation"]
        peers = [j for j, cells in paths.items() if j != op and not cells.isdisjoint(paths[op])]
        check(peers, "candidate has no overlapping path")
        details.append(dict(operation=op, K=x["criticality"], C=x["conflict_count"],
                            L=x["route_size"], peers=peers, peer_count=len(peers)))
    return details


def resource_key(row):
    """Canonical undirected resource use, with port identity kept explicit."""
    def node(x):
        return tuple(x) if isinstance(x, list) else x
    return (row["terminals"][0], frozenset(row["terminals"]),
            frozenset(map(node, row["nodes"])),
            frozenset(frozenset(map(node, edge)) for edge in row["edges"]))


@dataclass
class Event:
    step: int
    index: int
    state: str
    signature: str
    picks: dict
    choices: tuple
    variable_c: bool


@dataclass
class Trace:
    policy: str
    raw_id: str
    events: list
    resources: list
    history: list
    finish: dict
    successors: list
    progress: dict
    summary: dict


def score_all(raw, policy):
    events, by_step = [], defaultdict(list)
    lengths, longest, last, count = Counter(), Counter(), {}, Counter()
    applicable = [key for key in COMPARISONS if key[0] == policy]
    for n, event in enumerate(raw["decisions"]):
        t, i, op = event["step"], event["drop_index"], event["chosen"]
        check(i == len(by_step[t]) and (not events or events[-1].step <= t), "drop order")
        candidates = event["candidates"]
        picks = pick_all(candidates)
        check(picks[policy] == op and event["congestion"] == picks["CL"]
              and event["criticality"] == picks["KCL"], f"step {t} drop {i}: chosen ID")
        choices = tuple(b for a, b in applicable if opportunity(candidates, (a, b)))
        check(all(picks[b] == op or b in choices for _, b in applicable), "missing opportunity")
        # Additional D diagnostics do not belong in the B state signature.
        details = candidate_details(event)
        signature = json.dumps([event["active_routes"], event["overfull"], details],
                               sort_keys=True, separators=(",", ":"))
        events.append(Event(t, i, event["common_state_id"], signature, picks, choices,
                            len({x["C"] for x in details}) > 1))
        by_step[t].append(dict(decision_index=n, drop_index=i, common_state_id=event["common_state_id"],
                               candidates=details, chosen=op, picks=picks, opportunity_for=choices))
        lengths[op] = lengths[op] + 1 if last.get(op) == t-1 else 1
        longest[op] = max(lengths[op], longest[op])
        last[op] = t
        count[op] += 1
    check(len(events) == raw["defers"] == sum(x["stats"]["dropped"] for x in raw["packing"])
          and len(by_step) == raw["drop_steps"], "full decision count")
    return events, by_step, count, longest


def trace_run(raw, policy, row, emit):
    """Keep small comparison views and stream derived information for every step."""
    events, by_step, count, longest = score_all(raw, policy)
    n, size = len(raw["operations"]), raw["makespan"]
    successors = [[] for _ in range(n)]
    for op in raw["operations"]:
        for parent in op["predecessors"]:
            successors[parent].append(op["id"])
    finish = {x["operation"]: x["step"] for x in raw["schedule"]}
    check(len(finish) == n == len(raw["schedule"]) and max(finish.values()) + 1 == size
          and len(raw["admission"]) == size, "execution coverage")
    emit(dict(kind="run", policy=policy, run_id=row["run_id"], raw_file=row["raw_file"],
              raw_sha256=row["raw_sha256"], makespan=size,
              operation_fields=["id", "completion_step", "defers", "longest_streak", "successors"],
              operations=[[i, finish[i], count[i], longest[i], successors[i]] for i in range(n)]))
    schedule, history, resources = defaultdict(list), [], []
    for j, x in enumerate(raw["schedule"]):
        schedule[x["step"]].append((j, x))
    packing = {x["step"]: x for x in raw["packing"]}
    supply = raw["identity"]["supply"]["cooldown"]
    ports = raw["identity"]["layout_details"]["magic_terminals"]
    available_at = dict.fromkeys(ports, 0)
    violations = []
    def audit(ok, t, reason):
        if not ok:
            violations.append((t, reason))
    audit(supply in (1, 2) and len(available_at) == 3 and row["supply"] == f"F{supply}"
          and raw["identity"]["layout_details"]["initial_supply"] ==
          dict(cooldown=supply, ready_terminals=ports), 0, "initial_supply")
    audit(all(x["needs_magic"] for x in raw["operations"])
          and raw["factory"]["total_consumed"] == n, 0, "one_state")
    first = events[0].step if events else None
    remaining, previous, waits = n, 0, 0
    for t, admission in enumerate(raw["admission"]):
        ready, admitted, available = (admission[k] for k in ("ready", "admitted", "ready_terminals"))
        pack = packing.get(t, {})
        routes = pack.get("routes", [])
        stats = pack.get("stats", {})
        reservations = [[r["operation"], r["terminals"][0]] for r in routes]
        done = schedule.get(t, [])
        used = [x["terminals"][0] for _, x in done]
        executed = [x["operation"] for _, x in done]
        drops = by_step.get(t, [])
        wait = bool(ready) and not available and not done
        waits += wait
        current = len(done)
        check(admission["step"] == t and len(drops) == stats.get("dropped", 0), "step coverage")
        audit(available == [p for p in ports if available_at[p] <= t], t, "port_identity")
        audit(admitted == ready[:len(available)], t, "admission")
        audit(len(set(used)) == current and set(used) <= set(available), t, "consumption")
        audit(len({p for _, p in reservations}) == len(routes)
              and all(p in available for _, p in reservations), t, "reservation")
        audit(not (remaining and available and not current), t, "progress")
        if supply == 2:
            audit(len(available) == 3-previous, t, "port_count")
            if first is not None and t >= first:
                audit(1 <= current <= 2, t, "completion_after_drop")
                audit(t == first or 1 <= len(available) <= 2, t, "available_after_drop")
        occupied = set()
        for _, x in done:
            cells = {tuple(v) for v in x["nodes"] if isinstance(v, list)}
            audit(occupied.isdisjoint(cells), t, "committed_capacity")
            occupied.update(cells)
        active = set(admitted)
        for d in drops:
            ix = d["decision_index"]
            before = {v["operation"] for v in raw["decisions"][ix]["active_routes"]}
            audit(before <= active and d["chosen"] in before, t, "new_candidate")
            if supply == 2 and ix:
                audit(len(before) <= 2, t, "active_after_drop")
                audit(not events[ix].variable_c, t, "C_after_first")
            active = before - {d["chosen"]}
        audit(set(executed) <= active, t, "commit_after_drop")
        resources.append({x["operation"]: resource_key(x) for _, x in done})
        reserve_at = tuple(available_at.values())
        history.append((ready, admitted, available, reserve_at, reservations))
        remaining -= current
        emit(dict(kind="step", policy=policy, step=t, ready=ready, admitted=admitted,
                  available=available, next_ready_at=reserve_at, reserved=reservations,
                  consumed=used, executed=executed, schedule_indices=[j for j, _ in done],
                  completed=current, remaining=remaining, supply_wait=wait,
                  reroutes=stats.get("reroutes", 0), decisions=drops))
        for port in used:
            available_at[port] = t + supply
        previous = current
    check(waits == raw["factory"]["total_wait_cycles"], "supply wait count")
    c_ids = [j for j, event in enumerate(events) if event.variable_c]
    progress = dict(steps=size, drops=len(events), first_drop=first, c_varies=int(bool(c_ids)),
                    c_variable_events=len(c_ids), first_c_event=c_ids[0] if c_ids else None,
                    c_after_first=sum(j != 0 for j in c_ids), violations=len(violations),
                    first_violation=violations[0][0] if violations else None,
                    reasons=compact_json(violations), valid=int(not violations))
    summary = dict(makespan=size, operations=n, drops=sum(r["stats"]["dropped"] for r in raw["packing"]),
                   stored_decisions=len(raw["decisions"]),
                   drop_steps=raw["drop_steps"], wait_steps=waits, max_defers=max(count.values(), default=0),
                   longest_streak=max(longest.values(), default=0), mean_completed=n/size,
                   c_variable_events=len(c_ids), valid=int(not violations))
    for key in ("C", "L"):
        if key in policy:
            other = policy.replace(key, "") or "O"
            summary["changed_without_"+key] = sum(x.picks[other] != x.picks[policy] for x in events)
    return Trace(policy, row["run_id"], events, resources, history, finish, successors, progress, summary)


def ratio(n, d):
    return n / d if d else None


def compare(left, right, meta):
    """Cross-check both counterfactual replays against the common prefix."""
    a, b = left.policy, right.policy
    head = dict(meta, baseline=a, variant=b)
    n = len(left.events)
    op = sum(b in event.choices for event in left.events)
    changes = [j for j, event in enumerate(left.events) if event.picks[a] != event.picks[b]]
    back = [j for j, event in enumerate(right.events) if event.picks[a] != event.picks[b]]
    first = changes[0] if changes else None
    check((back[0] if back else None) == first, "first shadow disagreement differs")
    changed = len(changes)
    check(changed <= op <= n and ((a, b) not in D2 or changed == op), "opportunity denominators")
    rates = dict(head, drops=n, opportunities=op, changed=changed,
                 opportunity_rate=ratio(op, n), change_rate=ratio(changed, n),
                 change_per_opportunity=ratio(changed, op), reverse_drops=len(right.events),
                 reverse_changed=len(back))
    if first is None:
        check(n == len(right.events), "decisions disappeared without a disagreement")
    for j in range(first+1 if first is not None else n):
        p, q = left.events[j], right.events[j]
        check((p.step, p.index, p.state, p.signature, p.picks) ==
              (q.step, q.index, q.state, q.signature, q.picks), f"inconsistent common prefix at drop {j}")
    split = left.events[first] if first is not None else None
    d = split.step if split else None
    until = d + 1 if split else None
    check(left.history[:until] == right.history[:until], "admission/port history before first choice")
    t_exec = t_resource = t_same = None
    for t, (p, q) in enumerate(zip_longest(left.resources, right.resources, fillvalue={})):
        if p != q:
            if t_resource is None:
                t_resource = t
            if p.keys() == q.keys():
                if t_same is None:
                    t_same = t
            elif t_exec is None:
                t_exec = t
    check(t_resource is None or (d is not None and d <= t_resource), "pre-defer resource difference")
    tied = len(left.resources) == len(right.resources)
    check(tied or t_exec is not None, "different time with identical commits")
    group = ("no_choice" if not split else "same_execution" if t_exec is None else
             "immediate" if t_exec == d else "delayed")
    row = dict(head, t_drop=d, t_exec=t_exec, t_resource=t_resource, t_resource_same=t_same,
               drop_index=split.index if split else None, first_state_id=split.state if split else None,
               split_type=group, first_exec_same=int(t_exec != d) if split else None,
               final_tie=int(tied), baseline_run=left.raw_id, variant_run=right.raw_id,
               baseline_steps=len(left.resources), variant_steps=len(right.resources),
               decision_index=first, baseline_defer=None, variant_defer=None,
               baseline_commits=None, variant_commits=None, first_count_same=None,
               operation_timing=None)
    if split:
        x, y = split.picks[a], split.picks[b]
        p, q = sorted(left.resources[d]), sorted(right.resources[d])
        check(x != y, "first difference")
        related = sorted({x, y, *left.successors[x], *left.successors[y]})
        timing = [[i, left.finish[i], right.finish[i]] for i in related]
        row.update(baseline_defer=x, variant_defer=y, baseline_commits=compact_json(p),
                   variant_commits=compact_json(q), first_count_same=int(len(p) == len(q)),
                   operation_timing=compact_json(timing))
    return rates, row


def predicted_f2(seed_layout):
    step, o, c, l = RARE[seed_layout]
    picks = {policy: o if policy == "O" or policy.startswith("K")
             else c if policy.startswith("C") else l for policy in POLICIES}
    return step, picks


def state_checks(meta, traces):
    """The five frozen B states are independent of the new time outcomes."""
    key = meta["seed"], meta["layout"]
    if meta["supply"] != "F2" or key not in RARE:
        return []
    step, expected = predicted_f2(key)
    checks = []
    for policy, op in expected.items():
        refs = [traces[p].events[0] for p in ("CL", "KCL")]
        ref = refs[0]
        actual = ref.picks[policy]
        passed = actual == op and all(
            (e.step, e.index, e.signature, e.state, e.picks[policy]) ==
            (step, 0, ref.signature, ref.state, op) for e in refs)
        # Main D executions must visit the same first state, including rare ties.
        for p, tr in traces.items():
            e = tr.events[0]
            passed &= (e.step, e.index, e.signature, e.state, e.picks[p]) == (
                step, 0, ref.signature, ref.state, expected[p])
        checks.append(dict(meta, check="stored_state", policy=policy, step=step, expected=op,
                           observed=actual, passed=int(passed), state_id=ref.state))
    return checks


def analyse_pair(job):
    folder, rows = job
    meta = {k: rows[0][k] for k in META}
    traces = {}
    report = defaultdict(list)
    trace_file = folder / "trace" / (meta["pair_id"] + ".jsonl.gz")
    temp = trace_file.with_suffix(".tmp")
    with temp.open("wb") as file, gzip.GzipFile(filename="", mode="wb", compresslevel=2,
                                                fileobj=file, mtime=0) as stream:
        def emit(record):
            stream.write((compact_json(record)+"\n").encode())
        for row in rows:
            policy = row["policy"]
            check(all(row[k] == v for k, v in meta.items()), "inconsistent comparison metadata")
            check(policy in POLICIES and policy not in traces, "unexpected or duplicate policy")
            tr = trace_run(read_raw(row), policy, row, emit)
            traces[policy] = tr
            ident = dict(meta, policy=policy, run_id=row["run_id"])
            report["trace_runs"].append(dict(ident, **tr.summary, trace_file=str(trace_file)))
            if row["supply"] == "F2":
                report["f2_progress"].append(dict(ident, **tr.progress))
    temp.replace(trace_file)
    if "CL" in traces and "KCL" in traces:
        report["regression_checks"].extend(state_checks(meta, traces))
    for a, b in COMPARISONS:
        if a not in traces or b not in traces:
            continue
        try:
            opp, div = compare(traces[a], traces[b], meta)
        except ValueError as exc:
            raise ValueError(f"{meta['pair_id']} {a}/{b}: {exc}") from exc
        report["opportunities"].append(opp)
        report["divergence"].append(div)
    return dict(report)


def aggregate_checks(tables):
    results = tables["regression_checks"]
    div = tables["divergence"]
    relevant = {(r["pair_id"], r["baseline"], r["variant"]): r for r in tables["opportunities"]}
    progress = tables["f2_progress"]
    original = [x for x in tables["trace_runs"] if x["policy"] in ("CL", "KCL")]
    f2 = [x for x in original if x["supply"] == "F2"]
    qaoa = [x for x in f2 if x["family"] == "qaoa"]
    check(len(relevant) == len(div), "inconsistent opportunity and comparison totals")
    for name, expected, observed in (
        ("stored_state_count", 50, len(results)),
        ("run_count", 3200, len(tables["trace_runs"])),
        ("F2_count", 1600, len(progress)),
        ("F2_C_variable_runs", 50, sum(x["c_varies"] for x in progress)),
        ("F2_count_after_first", 0, sum(x["c_after_first"] for x in progress)),
        ("F2_invalid_progress", 0, sum(not x["valid"] for x in progress)),
        ("F2_reference_steps", 128422, sum(x["makespan"] for x in f2)),
        ("F2_reference_drops", 17445, sum(x["drops"] for x in f2)),
        ("F2_QAOA_reference_drops", 15452, sum(x["drops"] for x in qaoa)),
        ("F2_QAOA_reference_changes_without_C", 0, sum(x["changed_without_C"] for x in qaoa)),
        ("invalid_runs", 0, sum(not x["valid"] for x in tables["trace_runs"])),
        ("valid_comparisons", 4480, len(div)),
    ):
        results.append(dict(check=name, expected=expected, observed=observed,
                            passed=int(expected == observed)))
    for supply, totals in (("F1", (22186, 4037, 12293)), ("F2", (7412, 2, 5857))):
        ref = [x for x in original if x["supply"] == supply and x["policy"] == "CL"]
        for field, expected in zip(("drops", "changed_without_C", "changed_without_L"), totals):
            observed = sum(x[field] for x in ref)
            results.append(dict(check="reference_CL_"+field, supply=supply,
                                expected=expected, observed=observed, passed=int(expected == observed)))
    invalid = {x["pair_id"] for x in progress if not x["valid"]}
    for supply, counts in (("F1", F1_COUNTS), ("F2", F2_COUNTS)):
        for (a, b), expected in counts.items():
            entries = [r for r in div if (r["supply"], r["baseline"], r["variant"]) == (supply, a, b)]
            actual_ids = sorted(r["pair_id"] for r in entries if r["t_drop"] is not None)
            predicted = []
            for r in entries:
                if supply == "F1":
                    # Reference is CL/KCL. The original B path is on the right for H3a.
                    counts_row = relevant[r["pair_id"], a, b]
                    differs = counts_row["changed" if a == "KCL" else "reverse_changed"] > 0
                else:
                    key = r["seed"], r["layout"]
                    picks = predicted_f2(key)[1] if key in RARE else {}
                    differs = picks.get(a) != picks.get(b)
                if differs:
                    predicted.append(r["pair_id"])
            applicable = len(entries) == 160 and (supply != "F2" or not invalid)
            results.append(dict(check="first_choice_count", supply=supply, baseline=a, variant=b,
                expected=expected, observed=len(actual_ids), conditions=len(entries),
                predicted_ids=compact_json(sorted(predicted)), observed_ids=compact_json(actual_ids),
                applicable=int(applicable),
                passed=int(applicable and len(actual_ids) == expected and sorted(predicted) == actual_ids)))
    for seed, layout, supply, a, b, t in [
        ("103200", "compact", "F1", "CL", "KCL", 11),
        ("103200", "compact", "F1", "L", "CL", 12),
        ("103200", "compact", "F1", "KL", "KCL", 32),
        ("203204", "compact", "F2", "CL", "KCL", 19),
        ("203204", "spaced", "F2", "CL", "KCL", 41),
    ]:
        values = [r["t_drop"] for r in div if
                  (r["seed"], r["layout"], r["supply"], r["baseline"], r["variant"]) ==
                  (seed, layout, supply, a, b)]
        results.append(dict(check="first_choice_step", seed=seed, layout=layout, supply=supply,
                            baseline=a, variant=b, expected=t, observed=values[0] if values else None,
                            passed=int(values == [t])))


def selected_cases(rows):
    for supply in ("F1", "F2"):
        selected = [r for r in rows if r["seed"] == "103200" and r["layout"] == "compact"
                    and r["supply"] == supply]
        yield "qaoa_103200_compact_"+supply, selected
    for family in ("qaoa", "harvest_random"):
        for variant in ("KL", "CL"):
            for sign, name in ((1, "gain"), (-1, "loss")):
                def rank(r):
                    return sign * (r["baseline_steps"]-r["variant_steps"])
                candidates = [r for r in rows if (r["family"], r["baseline"], r["variant"]) ==
                              (family, "L", variant) and rank(r) > 0]
                candidates.sort(key=lambda r: (-rank(r), r["instance"], r["layout"], r["supply"]))
                yield f"{family}_L_{variant}_{name}", candidates[:1]


def case_details(div, left, right):
    if div["t_drop"] is None:
        return dict(comparison=div, first_choice=None)
    j, t = div["decision_index"], div["t_drop"]
    first = left["decisions"][j]
    other = right["decisions"][j]
    def detail(raw):
        completed = [x for x in raw["schedule"] if x["step"] == t]
        return dict(run_id=raw["run_id"], chosen=raw["decisions"][j]["chosen"],
                    commit_count=len(completed), commits=completed)
    affected = {first["chosen"], other["chosen"]}
    timeline = []
    times = [{x["operation"]: x["step"] for x in raw["schedule"]} for raw in (left, right)]
    for x in left["operations"]:
        op = x["id"]
        if op in affected or affected.intersection(x["predecessors"]):
            affected.add(op)
            timeline.append(dict(operation=op, predecessors=x["predecessors"],
                                 baseline_step=times[0][op], variant_step=times[1][op]))
    return dict(comparison=div, first_choice=first, picks=pick_all(first["candidates"]),
                baseline=detail(left), variant=detail(right), downstream_completion=timeline)


def write_cases(folder, comparisons, runs):
    dest = folder / "cases"
    dest.mkdir(exist_ok=True)
    index = []
    for name, entries in selected_cases(comparisons):
        if not entries:
            index.append(dict(case=name, observed=0))
            continue
        raw = {}
        details = []
        for r in entries:
            for run_id in (r["baseline_run"], r["variant_run"]):
                if run_id not in raw:
                    raw[run_id] = read_raw(runs[run_id])
            details.append(case_details(r, raw[r["baseline_run"]], raw[r["variant_run"]]))
            index.append(dict(case=name, observed=1, file=f"cases/{name}.json", **r))
        payload = dict(case=name, comparisons=details, sources={
            k: dict(raw_file=runs[k]["raw_file"], raw_sha256=runs[k]["raw_sha256"]) for k in raw})
        (dest / (name+".json")).write_text(json.dumps(payload, indent=1)+"\n")
    write_csv(dest / "index.csv", index)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--workers", type=int, default=3)
    args = parser.parse_args()
    folder = args.root
    (folder / "trace").mkdir(exist_ok=True)
    grouped = defaultdict(list)
    runs = {}
    with (folder / "runs.csv").open(newline="") as file:
        for row in csv.DictReader(file):
            if row["status"] != "complete":
                continue
            check(row["run_id"] not in runs, "duplicate complete run ID")
            runs[row["run_id"]] = row
            grouped[row["pair_id"]].append(row)
    jobs = [(folder, grouped[k]) for k in sorted(grouped)]
    tables = defaultdict(list)
    with ProcessPoolExecutor(args.workers) as pool:
        for i, result in enumerate(pool.map(analyse_pair, jobs), 1):
            for name, records in result.items():
                tables[name].extend(records)
            if i % 20 == 0:
                print(f"Trace analysis {i}/{len(jobs)}", flush=True)
    aggregate_checks(tables)
    for name, records in tables.items():
        write_csv(folder / f"{name}.csv", records)
    write_cases(folder, tables["divergence"], runs)
    failures = [x["check"] for x in tables["regression_checks"] if not x["passed"]]
    print({name: len(records) for name, records in tables.items()})
    check(not failures, f"Review regression_checks.csv and f2_progress.csv: {failures}")


if __name__ == "__main__":
    main()
