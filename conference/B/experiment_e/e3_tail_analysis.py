"""Analyse the frozen 19-operation E3t controls. No schedule is constructed.

Invoke from conference/B. Classification uses actual eligibility, pre-drop
overlaps, and commits at every step, never the gap or the final length.
The two matched arms are the prespecified PCB-order cohort, one per head and
target. Report all other cohorts separately, including near misses.
"""
from __future__ import annotations

import csv
from collections import Counter, defaultdict
from hashlib import sha256
import gzip
import itertools
import json
from pathlib import Path
from statistics import mean

ROOT = Path("results/followup/E")
DEST = ROOT / "e3_tail"
MODES = ("parallel", "serial")
TIERS = ("exact", "pcb", "ordered", "near")
PAIRS = {"P0": ("KC", "CK"), "P1": ("KCL", "CKL")}
POLICIES = tuple(itertools.chain.from_iterable(PAIRS.values()))
LENGTHS = ((7, 6), (9, 5), (11, 4))
FIELDS = ("pair_id", "template", "layout", "proposal", "tier", "mode", "a", "m", "center")


def check(test, detail):
    if not test:
        raise ValueError(detail)


def read(path):
    return json.loads(path.read_text())


def rows(path):
    with path.open(newline="") as f:
        return list(csv.DictReader(f))


def digest(data):
    return sha256(json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def table(path, records, fields=None):
    tmp = path.with_suffix(".csv.tmp")
    with tmp.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields or list(dict.fromkeys(k for r in records for k in r)))
        writer.writeheader()
        for record in records:
            writer.writerow({k: json.dumps(v, separators=(",", ":")) if isinstance(v, (list, tuple, dict)) else v
                             for k, v in record.items()})
    tmp.replace(path)


def roles(case):
    order = list("BC")
    order.insert(case["center"], "A")
    return dict(zip(order, case["roles"], strict=True))


def expected(a, m, mode):
    h = m if mode == "parallel" else 2*m-1
    return max(a, 1+h), max(a+1, h)


def freeze(grid):
    """Validate template and proposal ownership before reading outcomes."""
    check(digest({k: v for k, v in grid.items() if k != "grid_id"}) == grid["grid_id"], "Grid digest")
    check(set(grid["policies"]["E3t"]) == set(POLICIES), "Policy set")
    reference = {}
    for loc in ("tail_screen/exact.json", "e0/pcb.json", "tail_screen/ordered.json", "tail_screen/near.json"):
        path = ROOT / loc
        check(sha256(path.read_bytes()).hexdigest() == grid["sources"][str(path)], loc)
        for r in read(path):
            reference.setdefault((r["id"], r["proposal"]), r)
    eligible = {r["pair_id"] for r in rows(ROOT/"e0/eligibility.csv")
                if r["block"] == "E3t" and r["selected"] == "1" and r["status"] == "matched"}
    cases = [c for c in grid["cases"] if c["block"] == "E3t"]
    check({c["pair_id"] for c in cases} == eligible and len(eligible) == len(cases) == 120, "E3t grid")
    count = Counter()
    for c in cases:
        key = (c["template"], c["proposal"])
        ref = reference[key]
        check((ref["target"], ref["match"], ref["tails"]) == (c["mode"], c["tier"], c["tails"]),
              f"Screen metadata {key}")
        check(c["initial"]["signature"] == c["expected_signature"] and c["initial"]["center"] == c["center"]
              and c["supply"] == "F1" and c["ports"] == 3 and c["counts"] == [1]*3,
              f"Head state {key}")
        sizes = {s: len(ids) for s, ids in roles(c).items()}
        check(sizes == dict(A=c["a"], B=c["m"], C=c["m"]) and c["a"]+2*c["m"] == 19
              and sorted(sum(c["roles"], [])) == list(range(19)), f"Lengths {key}")
        count[key, c["a"], c["m"]] += 1
    check(count == Counter((k, a, m) for k in reference for a, m in LENGTHS), "Incomplete proposals")
    # Deterministic subset for optional cross-checks. Reuse only pre-outcome
    # geometry, including probes for orders that were not used in a real run.
    patterns = {}
    for folder in sorted((ROOT/"tail_screen").glob("template_*")):
        with gzip.open(folder/"proposals.jsonl.gz") as f:
            for line in f:
                r = json.loads(line)
                k = (r["id"], r["proposal"])
                if k in reference:
                    check(k not in patterns and r["tails"] == reference[k]["tails"], f"Tail proposal {k}")
                    patterns[k] = {o: obs for o, (_, obs) in r["observations"].items()}
    check(set(reference) == set(patterns), "Missing pre-screen records")
    return cases, patterns


def labels_for_ids(case, data):
    """Recover occurrence-to-role map and verify disjoint, unit-cost chains."""
    result = {}
    ops = data["operations"]
    for i, (s, chain) in enumerate(roles(case).items()):
        for j, op_id in enumerate(chain):
            op = ops[op_id]
            wires = case["heads" if j == 0 else "tails"][i]
            check(op["id"] == op_id and sorted(op["qubits"]) == wires and op["needs_magic"]
                  and op["predecessors"] == chain[max(0, j-1):j]
                  and int(data["criticalities"][str(op_id)]) == len(chain)-j, f"Chain mismatch {op_id}")
            result[op_id] = s if j == 0 else s.lower()
    return result


def pairs_of_routes(active, labels):
    result = []
    for i, j in itertools.combinations(active, 2):
        if not active[i].isdisjoint(active[j]):
            result.append("".join(sorted((labels[i], labels[j]))))
    return sorted(result)


def assess_step(t, ready, commits, overlaps, dropped, priority, mode, a, m):
    """The model is stated in service counts, independent of which leaf wins a tie."""
    violations = []
    start_A = int(priority == "C")
    start_leaves = 1-start_A
    if t == 0:
        required = ["AB", "AC"]
        if sorted(dropped) != (["B", "C"] if priority == "K" else ["A"]):
            violations.append("initial_drop")
    elif mode == "serial" and {"b", "c"} <= set(ready):
        required = ["bc"]
    else:
        required = []
    if overlaps != required:
        if not t:
            violations.append("initial_P3")
        else:
            if any("a" in edge.lower() for edge in overlaps):
                violations.append("center_collision")
            if "bc" in required and "bc" not in overlaps:
                violations.append("leaves_not_serial")
            if "bc" in overlaps and "bc" not in required:
                violations.append("unexpected_leaf_collision")
            if any(set(edge.lower()) == {"b", "c"} and edge != "bc" for edge in overlaps):
                violations.append("leaf_head_collision")
            if not violations:
                violations.append("other_collision")
    # Every eligible step must advance A after its prescribed start.
    actual = set(commits)
    on_A = "A" if t == start_A else "a" if start_A < t < start_A+a else ""
    if actual.intersection({"A", "a"}) != set(on_A):
        violations.append("center_service")
    if actual.intersection({"B", "C"}) != ({"B", "C"} if t == start_leaves else set()):
        violations.append("leaf_head_service")
    leaves = actual.intersection({"b", "c"})
    if mode == "parallel":
        target = 2 if start_leaves < t < start_leaves+m else 0
    else:
        target = 1 if start_leaves < t <= start_leaves+2*(m-1) else 0
    if len(leaves) != target:
        violations.append("leaf_tail_service")
    return required, violations


def analyse_run(case, rec, patterns):
    p = rec["policy"]
    k = case["pair_id"]
    buf = Path(rec["raw_file"]).read_bytes()
    check(sha256(buf).hexdigest() == rec["raw_sha256"], f"Raw digest {k} {p}")
    raw = json.loads(gzip.decompress(buf))
    check(raw["policy"] == p and raw["pair_id"] == k and raw["identity"] == case["identity"]
          and raw["status"] == "complete" and int(rec["makespan"]) == raw["makespan"], f"Raw identity {k}")
    labels = labels_for_ids(case, raw)
    chains = roles(case)
    ports = case["identity"]["layout_details"]["magic_terminals"]
    committed, drops = defaultdict(list), defaultdict(list)
    for d in raw["decisions"]:
        drops[d["step"]].append(d)
    for c in raw["schedule"]:
        committed[c["step"]].append(c)
    check(len(raw["packing"]) == len(raw["admission"]) == raw["makespan"], "Missing F1 step")
    packed = {row["step"]: row for row in raw["packing"]}
    a, m, target = case["a"], case["m"], case["mode"]
    index = {x: 0 for x in chains}
    steps = []
    when = defaultdict(list)
    first_sig = None
    for t, adm in enumerate(raw["admission"]):
        expected_ids = sorted(chain[index[x]] for x, chain in chains.items() if index[x] < len(chain))
        ids = adm["admitted"]
        order = "".join(labels[i] for i in ids)
        outcomes = committed[t]
        done = [r["operation"] for r in outcomes]
        blocked = [r["chosen"] for r in drops[t]]
        service = "".join(labels[i] for i in done)
        removed = [labels[i] for i in blocked]
        common = []
        if (adm["step"] != t or adm["ready"] != expected_ids or ids != expected_ids or
                adm["ready_terminals"] != ports):
            common.append("eligibility")
        reservation = packed[t]["routes"]
        reserved = [r["terminals"][0] for r in reservation]
        if ([r["operation"] for r in reservation] != ids or len(reserved) != len(set(reserved))
                or not set(reserved) <= set(ports)):
            common.append("reservation")
        retained = {r["operation"]: {tuple(q) for q in r["nodes"] if isinstance(q, list)}
                    for r in outcomes}
        if drops[t]:
            first = drops[t][0]["active_routes"]
            active = {r["operation"]: set(map(tuple, r["route_cells"])) for r in first}
            if not t:
                canonical = {ids[0]: i for i, ids in enumerate(case["roles"])}
                first_sig = digest([(canonical[r["operation"]], r["terminals"], r["route_cells"])
                                    for r in first])
            remaining = active.copy()
            for j, d in enumerate(drops[t]):
                check(d["drop_index"] == j and remaining == {
                    r["operation"]: set(map(tuple, r["route_cells"])) for r in d["active_routes"]},
                    f"Active route changed without reroute {k} t={t}")
                del remaining[d["chosen"]]
            check(remaining == retained, f"Committed route mismatch {k} t={t}")
        else:
            active = retained
        if list(active) != ids or not done or len(set(done)) != len(done):
            common.append("route_or_progress")
        if not t and first_sig != case["expected_signature"]:
            common.append("head_signature")
        overlap = pairs_of_routes(active, labels)
        if len(order) > 1 and t and order in patterns and patterns[order] != overlap:
            common.append("probe_mismatch")
        by_mode = {}
        for mode in MODES:
            desired, failures = assess_step(t, order, service, overlap, removed, p[0], mode, a, m)
            by_mode[mode] = desired, common+failures
        for op in done:
            role = labels[op].upper()
            check(index[role] < len(chains[role]) and chains[role][index[role]] == op, "Commit order")
            when[role].append(t)
            index[role] += 1
        steps.append(dict(pair_id=k, policy=p, target=target, step=t, expected_ready=expected_ids,
                          admitted=ids, order=order, ports=reserved, edges=overlap,
                          required_edges=by_mode[target][0], committed=done, service=service,
                          deferred=blocked, drops=removed, issues=by_mode[target][1],
                          parallel_issues=by_mode["parallel"][1], serial_issues=by_mode["serial"][1],
                          probe_available=int(order in patterns)))
    check(len(raw["schedule"]) == sum(index.values()) == 19 and raw["schedule"][-1]["step"] == len(steps)-1,
          f"Incomplete chain {k} {p}")
    matched = [mode for mode in MODES if not any(row[mode+"_issues"] for row in steps)]
    check(len(matched) <= 1, "Both profiles matched")
    observed = matched[0] if matched else "other"
    strict = int(observed == target)
    failed = [r for r in steps if r["issues"]]
    K, C = expected(a, m, target)
    predicted = K if p[0] == "K" else C
    result = {field: case[field] for field in FIELDS}
    result.update(policy=p, raw_file=rec["raw_file"], raw_sha256=rec["raw_sha256"],
                  first_signature=first_sig, observed=observed, strict=strict,
                  makespan=len(steps), predicted=predicted, time_matches=int(predicted == len(steps)),
                  first_departure=failed[0]["step"] if failed else None,
                  first_issues=failed[0]["issues"] if failed else [],
                  issue_steps=len(failed), n_drops=len(raw["decisions"]),
                  tail_drops=sum(len(row["drops"]) for row in steps[1:]),
                  service_steps=dict(when), issues=sorted({z for row in failed for z in row["issues"]}))
    if strict:
        check(predicted == len(steps), "Premise passed, timing formula failed")
    return result, steps


def contrasts(cases, results):
    out = []
    for case in cases:
        base = {key: case[key] for key in FIELDS}
        k = case["pair_id"]
        for metric, (kpol, cpol) in PAIRS.items():
            left, right = results[k, kpol], results[k, cpol]
            expected_k, expected_c = expected(case["a"], case["m"], case["mode"])
            k_time, c_time = left["makespan"], right["makespan"]
            observed = left["observed"] if left["observed"] == right["observed"] else "mixed"
            strict = int(left["strict"] and right["strict"])
            p, predicted = c_time-k_time, expected_c-expected_k
            out.append(dict(base, metric=metric, K_policy=kpol, C_policy=cpol,
                            T_K=k_time, T_C=c_time, P=p,
                            predicted_K=expected_k, predicted_C=expected_c, predicted_P=predicted,
                            strict=strict, observed=observed, observed_K=left["observed"],
                            observed_C=right["observed"], both_times_match=int(
                                left["time_matches"] and right["time_matches"]),
                            gap_matches=int(p == predicted), first_failure_K=left["first_departure"],
                            first_failure_C=right["first_departure"],
                            K_issues=left["issues"], C_issues=right["issues"]))
    return out


def aggregate(pairs):
    """Retain the denominator before checking achieved profile."""
    groups = defaultdict(list)
    for r in pairs:
        for a, m in ((r["a"], r["m"]), ("*", "*")):
            for layout in (r["layout"], "*"):
                groups[(r["tier"], r["mode"], r["metric"], layout, a, m)].append(r)
    out = []
    for (tier, mode, metric, layout, a, m), group in groups.items():
        strict = [r for r in group if r["strict"]]
        miss = [r for r in group if not r["strict"]]
        summary = dict(tier=tier, mode=mode, metric=metric, layout=layout, a=a, m=m,
                       conditions=len(group), templates=len({r["template"] for r in group}),
                       configurations=len({(r["template"], r["proposal"]) for r in group}),
                       strict=len(strict), strict_templates=len({r["template"] for r in strict}),
                       departures=len(miss), time_match_despite_departure=sum(r["both_times_match"] for r in miss),
                       gap_match_despite_departure=sum(r["gap_matches"] for r in miss),
                       first_departure_id=miss[0]["pair_id"] if miss else None)
        for prefix, subset in (("all", group), ("strict", strict)):
            summary.update({prefix+"_K_wins": sum(r["P"] > 0 for r in subset),
                            prefix+"_ties": sum(r["P"] == 0 for r in subset),
                            prefix+"_C_wins": sum(r["P"] < 0 for r in subset),
                            prefix+"_mean_P": mean(r["P"] for r in subset) if subset else None,
                            prefix+"_time_matches": sum(r["both_times_match"] for r in subset)})
        for profile in ("parallel", "serial", "other", "mixed"):
            summary["observed_"+profile] = sum(r["observed"] == profile for r in group)
        out.append(summary)
    return out


def matched_pairs(pairs):
    """Match the same frozen head across arms. No choosing by observed profile."""
    index = defaultdict(dict)
    for r in pairs:
        if r["tier"] != "pcb":
            continue
        k = r["template"], r["a"], r["m"], r["metric"]
        check(r["mode"] not in index[k], "Duplicate PCB-order target")
        index[k][r["mode"]] = r
    out = []
    for (template, a, m, metric), arms in sorted(index.items()):
        if len(arms) != 2:
            continue
        p, s = arms["parallel"], arms["serial"]
        check(p["layout"] == s["layout"] and p["center"] == s["center"]
              and p["proposal"] != s["proposal"], "Mismatched physical geometry")
        out.append(dict(template=template, layout=p["layout"], a=a, m=m, metric=metric,
                        parallel_id=p["pair_id"], serial_id=s["pair_id"],
                        parallel_proposal=p["proposal"], serial_proposal=s["proposal"],
                        parallel_strict=p["strict"], serial_strict=s["strict"],
                        both_strict=int(p["strict"] and s["strict"]),
                        parallel_K=p["T_K"], parallel_C=p["T_C"], parallel_P=p["P"],
                        serial_K=s["T_K"], serial_C=s["T_C"], serial_P=s["P"],
                        difference_P=s["P"]-p["P"], strict_reversal=int(s["P"]*p["P"] < 0),
                        predicted_parallel_P=p["predicted_P"], predicted_serial_P=s["predicted_P"]))
    return out


def figure(rows_):
    """Every cell shows both priority contrasts. No interpolation across lengths."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Rectangle

    keys = sorted({r["template"] for r in rows_})
    entry = {(r["template"], r["a"], r["metric"]): r for r in rows_}
    ink, muted, teal, rust = "#142F43", "#526775", "#067263", "#a54727"
    plt.rcParams.update({"font.family": "DejaVu Sans", "pdf.fonttype": 42,
                         "font.size": 11, "text.color": ink, "axes.labelcolor": ink})
    fig = plt.figure(figsize=(12.6, 6.75), facecolor="white")
    fig.text(.049, .917, "How contention between the two leaves changes the winner", weight="bold", size=20)
    fig.text(.05, .86, "Same initial P3 and 19 PCB operations in both arms. Each cell shows P0 / P1 in logical steps.",
             color=muted, size=11.7)
    ax = fig.add_axes([.05, .185, .90, .615])
    ax.set(xlim=(-1.5, 6.06), ylim=(-.58, len(keys)+1.7))
    ax.axis("off")
    for j, (target, label) in enumerate((("parallel", "Independent leaf tails"),
                                       ("serial", "Contending leaf tails"))):
        offset = j*3.08
        ax.text(offset+1.47, len(keys)+1.1, label, ha="center", weight="bold", size=13.2)
        for col, (a, m) in enumerate(LENGTHS):
            x = offset+col
            ax.text(x+.48, len(keys)+.36, f"({a}, {m}, {m})", ha="center", color=muted, size=11.5)
            for row, template in enumerate(keys):
                y = len(keys)-row-1
                data = [entry[template, a, metric] for metric in PAIRS]
                values = [z[target+"_P"] for z in data]
                ok = all(z[target+"_strict"] for z in data)
                fg = teal if min(values) > 0 else rust if max(values) < 0 else muted
                ax.add_patch(Rectangle((x, y-.23), .955, .925, linewidth=0, fc=fg, alpha=.14))
                label_cell = "  /  ".join(f"{v:+d}" if v else "0" for v in values)
                ax.text(x+.478, y+.235, label_cell+("" if ok else " *"), ha="center", va="center",
                        color=fg, size=13.5, weight="bold")
                if j == col == 0:
                    ax.text(-1.49, y+.245, template, ha="left", va="center", size=11.5)
    ax.text(-1.49, len(keys)+.36, "Head template", ha="left", color=muted, size=11.5)
    fig.text(.05, .145, "Positive values favor K first. Negative values favor C first. P0 omits L and P1 retains L.",
             size=11.3, color=ink)
    suffix = " An asterisk marks a departure from the target profile." if not all(
        r["both_strict"] for r in rows_) else " Both arms met the per-step checks throughout."
    fig.text(.05, .093, "PCB-order screening only. Head labels c and s indicate compact and spaced layouts."+suffix,
             size=10.3, color=muted)
    fig.savefig(DEST/"matched.png", dpi=170)
    fig.savefig(DEST/"matched.pdf", metadata={"CreationDate":None})
    plt.close(fig)


def main():
    grid = read(ROOT/"grid.json")
    cases, patterns = freeze(grid)
    subset = [r for r in rows(ROOT/"runs.csv") if r["block"] == "E3t"]
    index = {(r["pair_id"], r["policy"]): r for r in subset}
    planned = {(c["pair_id"], p) for c in cases for p in POLICIES}
    check(len(index) == len(subset) and set(index) == planned, "Incomplete E3t index")
    check(all(r["status"] == "complete" for r in subset), "Resolve incomplete runs before E3t analysis")
    runs = {}
    steps = []
    for c in cases:
        for p in POLICIES:
            k = c["pair_id"], p
            check(all(index[k][s] == c[s] for s in ("template", "layout", "mode", "supply")), k)
            runs[k], path = analyse_run(c, index[k], patterns[c["template"], c["proposal"]])
            steps.extend(path)
    pairs = contrasts(cases, runs)
    matched = matched_pairs(pairs)
    check(len(matched) == 30, "Expected 5 PCB-order heads × 3 assignments × 2 priority contrasts")
    group_rows = aggregate(pairs)
    case_table = []
    for c in cases:
        k = c["pair_id"]
        question = [runs[k, p] for p in POLICIES]
        case_table.append(dict({f:c[f] for f in FIELDS}, heads=c["heads"], tails=c["tails"],
                               all_strict=int(all(r["strict"] for r in question)),
                               all_times_match=int(all(r["time_matches"] for r in question)),
                               **{p:runs[k, p]["makespan"] for p in POLICIES},
                               **{p+"_observed":runs[k, p]["observed"] for p in POLICIES},
                               **{m:runs[k, cp]["makespan"]-runs[k, kp]["makespan"]
                                  for m, (kp, cp) in PAIRS.items()}))
    tiers = {}
    for tier, mode in itertools.product(TIERS, MODES):
        planned_cases = [r for r in case_table if (r["tier"], r["mode"]) == (tier, mode)]
        sample = [r for r in runs.values() if (r["tier"], r["mode"]) == (tier, mode)]
        comb = defaultdict(list)
        for r in planned_cases:
            comb[r["template"], r["proposal"]].append(r)
        tiers[tier+"_"+mode] = dict(
            configurations=len(comb), heads=len({key[0] for key in comb}),
            configurations_all_lengths_strict=sum(all(x["all_strict"] for x in block) for block in comb.values()),
            cases=len(planned_cases), all_four_strict=sum(x["all_strict"] for x in planned_cases),
            runs=len(sample), strict_runs=sum(x["strict"] for x in sample),
            departures_matching_time=sum(x["time_matches"] for x in sample if not x["strict"]))
    summary = dict(grid_id=grid["grid_id"], runs_index_sha256=sha256((ROOT/"runs.csv").read_bytes()).hexdigest(),
                   analysis_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),
                   runs=len(runs), cases=len(cases), heads=len({c["template"] for c in cases}),
                   configurations=len(patterns), priority_comparisons=len(pairs),
                   steps=len(steps), strict_runs=sum(r["strict"] for r in runs.values()),
                   all_four_strict=sum(c["all_strict"] for c in case_table),
                   departure_runs_matching_time=sum(r["time_matches"] for r in runs.values() if not r["strict"]),
                   departure_cases_matching_all_times=sum(x["all_times_match"] for x in case_table
                                                           if not x["all_strict"]),
                   failed_steps=sum(bool(r["issues"]) for r in steps),
                   strict_comparisons=sum(r["strict"] for r in pairs),
                   departure_comparisons_matching_both=sum(r["both_times_match"] for r in pairs if not r["strict"]),
                   profile_breakdown=tiers,
                   departure_reasons_by_run=Counter(tag for r in runs.values() for tag in r["issues"]),
                   matched_templates=sorted({r["template"] for r in matched}),
                   matched_comparisons=len(matched), matched_both_strict=sum(r["both_strict"] for r in matched),
                   matched_reversals=sum(r["strict_reversal"] for r in matched),
                   notes=["A case is one template, tail proposal and length assignment, with four policy runs.",
                          "Strict requires the target at every step, including the active collision graph and progress.",
                          "The two matched arms use the same PCB-order head, supply and lengths but different tail supports.",
                          "Two priority comparisons of one case are repeated measurements. Do not count them as independent circuits."])
    DEST.mkdir(exist_ok=True)
    for name, items in (("runs", list(runs.values())), ("steps", steps), ("cases", case_table),
                        ("comparisons", pairs), ("by_group", group_rows), ("matched", matched)):
        table(DEST/(name+".csv"), items)
    table(DEST/"departures.csv", [r for r in steps if r["issues"]], list(steps[0]))
    figure(matched)
    (DEST/"summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2)+"\n")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
