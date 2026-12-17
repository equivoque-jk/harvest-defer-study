"""Paired analysis of D, v2 sections 3–5. No scheduling, no mutation of traces.

Run from conference/B after runs.csv and (optionally) the trace tables exist.
Each row in contrasts.csv has a trace direction, plus an explicit time reference
and alternative. In D2 the trace follows K first but P measures the benefit
of switching FROM C first TO K first. All _rate columns are fractions.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import csv
from itertools import product
import json
from pathlib import Path
from statistics import mean, median

OUT = Path("results/followup/D")
FACTORS = {
    "K": (("O", "K"), ("C", "KC"), ("L", "KL"), ("CL", "KCL")),
    "C": (("O", "C"), ("K", "KC"), ("L", "CL"), ("KL", "KCL")),
    "L": (("O", "L"), ("K", "KL"), ("C", "CL"), ("KC", "KCL")),
}
D1 = ("O", "K", "C", "L", "KC", "KL", "CL", "KCL")
POLICIES = D1 + ("CK", "CKL")
D2 = (("KC", "CK"), ("KCL", "CKL"))
PAIRS = {pair: factor for factor, pairs in FACTORS.items() for pair in pairs}
PAIRS.update(dict.fromkeys(D2, "priority"))
META = ("pair_id", "instance", "family", "width", "seed", "layout", "supply")
SIGNS = ("improved", "equal", "worse")
LAYOUTS = ("compact", "spaced")
SUPPLIES = ("F1", "F2")
FAMILIES = ("qaoa", "harvest_random")
SPLITS = ("no_choice", "immediate", "delayed", "same_execution")
TRANSITIONS = ("expanded", "maintained", "shrunk", "tie", "reversed")
# Pre-registered F2 states in plan section 6.2, not fitted on any makespans.
FIRST_C = {(103210, "compact")} | set(product((203204, 203207), LAYOUTS))


def require(ok, message):
    if not ok:
        raise ValueError(message)


def read(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def write(path, rows):
    if not rows:
        return
    tmp = path.with_suffix(".csv.tmp")
    with tmp.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(dict.fromkeys(k for row in rows for k in row)))
        writer.writeheader()
        writer.writerows(rows)
    tmp.replace(path)


def optional_int(value):
    return None if value in ("", None, "None", "NA") else int(value)


def ratio(n, d):
    return n / d if d else None


def average(seq):
    values = [v for v in seq if v is not None]
    return mean(values) if values else None


def sign(x):
    return None if x is None else "improved" if x > 0 else "worse" if x < 0 else "equal"


def comparison(p, q):
    return f"{p}_to_{q}" if (p, q) not in D2 else f"P{D2.index((p,q))}"


def inputs(rows, strict):
    """Count each intended run at most once. Failures never receive a time."""
    times, meta, seen, run_ids = {}, {}, set(), set()
    missing = Counter()
    for row in rows:
        key, policy = row["pair_id"], row["policy"]
        require(key and policy in POLICIES, f"Unexpected policy or empty ID: {key} {policy}")
        require((key, policy) not in seen, f"Duplicate policy record: {key} {policy}")
        seen.add((key, policy))
        m = {k: row[k] for k in META}
        m.update(width=int(m["width"]), seed=int(m["seed"]))
        require(m["supply"] in SUPPLIES and m["layout"] in LAYOUTS
                and m["family"] in FAMILIES, f"Unknown group: {m}")
        require(meta.setdefault(key, m) == m, f"Inconsistent input: {key}")
        t = times.setdefault(key, dict.fromkeys(POLICIES))
        if row["status"] == "complete":
            require(row["run_id"] and row["run_id"] not in run_ids, f"Repeated run ID: {key}")
            run_ids.add(row["run_id"])
            t[policy] = int(row["makespan"])
            require(t[policy] > 0, f"Invalid makespan: {key} {policy}")
        else:
            missing[row["status"]] += 1
    require(meta, "No input conditions")
    keys = [(m["family"], m["width"], m["seed"], m["layout"], m["supply"]) for m in meta.values()]
    require(len(set(keys)) == len(keys), "Repeated condition under another pair ID")
    instances = {(m["family"], m["width"], m["seed"], m["instance"]) for m in meta.values()}
    require(len(instances) == len({i[:3] for i in instances}) == len({i[3] for i in instances}),
            "Circuit and instance ID must map one to one")
    if strict:
        expected = {(f, w, base + 100*w + i, layout, s)
                    for f, base in zip(FAMILIES, (100000, 200000))
                    for w, i, layout, s in product((32, 40), range(20), LAYOUTS, SUPPLIES)}
        require(set(keys) == expected, "Expected all 320 planned condition IDs, including failures")
    missing["absent"] = len(times) * len(POLICIES) - len(seen)
    return meta, times, missing


def interaction(t):
    """The support of every contrast is checked independently."""
    def delta(a, b):
        return None if t[a] is None or t[b] is None else t[a]-t[b]

    def diff(a, b):
        return None if a is None or b is None else a-b

    available = {p for p, v in t.items() if v is not None}
    full = available.issuperset(D1)
    rec = {"valid_D1": int(full)}
    for term, pairs in FACTORS.items():
        rec[f"G_{term}"] = sum(delta(p, q) for p, q in pairs) / 4 if full else None
    # I_AB(i) = gain of A with B present minus gain of A with B absent.
    def name(letters):
        return "".join(x for x in "KCL" if x in letters) or "O"

    for ab, held in (("KC", "L"), ("KL", "C"), ("CL", "K")):
        a, b = ab
        for index, z in enumerate(("", held)):
            rec[f"I_{ab}{index}"] = diff(
                delta(name(b+z), name(a+b+z)), delta(name(z), name(a+z)))
    rec["I_KCL"] = diff(rec["I_KC1"], rec["I_KC0"])
    for v in ("KL", "CL"):
        require(rec["I_KCL"] == diff(rec[f"I_{v}1"], rec[f"I_{v}0"]), "Triple identity")
    # Matched comparisons keep the reference policy in their denominator.
    rec["relative_K_C_L"] = diff(delta("L", "KL"), delta("L", "CL"))
    rec["relative_K_C_O"] = diff(delta("O", "K"), delta("O", "C"))
    p0, p1 = delta("CK", "KC"), delta("CKL", "KCL")
    rec.update(P0=p0, P1=p1, P1_minus_P0=diff(p1, p0), priority_transition=None)
    if p0 is not None and p1 is not None:
        rec["priority_transition"] = ("both_tie" if p0 == p1 == 0 else
                                      "one_tie" if not p0 or not p1 else
                                      "reversed" if p0*p1 < 0 else "same_direction")
    b1, b0 = delta("KCL", "CL"), delta("KC", "C")
    four = available.issuperset(("C", "CL", "KC", "KCL"))
    six = four and available.issuperset(("KL", "L"))
    absent = delta("KL", "L") if six else None
    rec.update(valid_H4=int(four), valid_H4_six=int(six), B1=b1, B0=b0,
               B_noC=absent, B1_minus_B0=diff(b1, b0), B1_minus_B_noC=diff(b1, absent),
               B1_six=b1 if six else None, B0_six=b0 if six else None)
    if four:
        require(b1-b0 == -rec["I_KL1"] == delta("C", "CL") - delta("KC", "KCL"),
                "Inconsistent H4 sign")
    if six:
        require(b1-absent == -rec["I_KC1"], "Inconsistent C removal")
    for key, other in (("remove_L", b0), ("remove_C", absent)):
        rec[key] = None
        if b1 is not None and b1 > 0 and other is not None:
            rec[key] = ("expanded" if other > b1 else "maintained" if other == b1 else
                        "shrunk" if other > 0 else "tie" if other == 0 else "reversed")
    return rec


def trace_index(path, keys):
    if not path.exists():
        return {}
    lookup = {}
    for row in read(path):
        id_ = row["pair_id"], row["baseline"], row["variant"]
        require(id_[0] in keys and id_[1:] in PAIRS, f"Unexpected comparison in {path}: {id_}")
        require(id_ not in lookup, f"Duplicate comparison in {path}: {id_}")
        lookup[id_] = row
    return lookup


def contrast(m, t, p, q, div=None, opp=None):
    ref, alt = (q, p) if (p, q) in D2 else (p, q)
    valid = t[ref] is not None and t[alt] is not None
    delta = t[ref]-t[alt] if valid else None
    r = dict(m, stage="D2" if (p, q) in D2 else "D1", factor=PAIRS[p, q],
             metric=comparison(p, q), baseline=p, variant=q, valid=int(valid),
             time_reference=ref, time_alternative=alt, reference_steps=t[ref],
             alternative_steps=t[alt], delta_steps=delta, outcome=sign(delta),
             delta_pct=100*delta/t[ref] if valid else None,
             arrow_delta_steps=t[p]-t[q] if valid else None,
             arrow_delta_pct=100*(t[p]-t[q])/t[p] if valid else None,
             trace_valid=0, split_type=None, first_exec_same=None,
             final_tie=int(delta == 0) if valid else None, change_rate=None)
    if not valid:
        return r
    if div is not None:
        for field, expected in (("baseline_steps", t[p]), ("variant_steps", t[q]),
                                ("final_tie", int(delta == 0))):
            if field in div:
                require(int(div[field]) == expected, f"Trace and makespan disagree: {field} {div}")
        for field in ("t_drop", "t_exec", "t_resource", "t_resource_same", "drop_index"):
            r[field] = optional_int(div.get(field))
        d, e = r["t_drop"], r["t_exec"]
        for field in ("t_exec", "t_resource", "t_resource_same"):
            require(r[field] is None or (d is not None and 0 <= d <= r[field]),
                    f"Schedule difference before selection: {m['pair_id']} {p} {q}")
        require(e is not None or delta == 0, f"Different makespan, same schedule: {m['pair_id']}")
        split = ("no_choice" if d is None else "same_execution" if e is None else
                 "immediate" if e == d else "delayed")
        require(div.get("split_type", split) == split, f"Wrong split type {div}")
        r.update(trace_valid=1, split_type=split, first_state_id=div.get("first_state_id"),
                 first_exec_same=int(e != d) if d is not None else None)
    if opp is not None:
        n, opportunity, changed = [int(opp[x]) for x in ("drops", "opportunities", "changed")]
        require(0 <= changed <= opportunity <= n, f"Bad opportunity counts {opp}")
        if div is not None:
            require((r["t_drop"] is not None) == (changed > 0),
                    f"Shadow decision and actual first split disagree: {m['pair_id']} {p} {q}")
        r.update(drops=n, opportunities=opportunity, changed=changed,
                 opportunity_rate=ratio(opportunity, n), change_rate=ratio(changed, n),
                 change_per_opportunity=ratio(changed, opportunity))
    return r


def grouped(meta):
    """Always separate supplies. Keep the two F2 historical strata in addition."""
    groups = defaultdict(list)
    for key, m in meta.items():
        for family, width, layout in product(("*", m["family"]), ("*", m["width"]),
                                             ("*", m["layout"])):
            groups[(m["supply"], family, width, layout, "all")].append(key)
        if m["supply"] == "F2":
            label = "first_C" if (m["seed"], m["layout"]) in FIRST_C else "no_C"
            groups[("F2", "*", "*", "*", label)].append(key)
    for (supply, family, width, layout, stratum), keys in groups.items():
        yield {"supply": supply, "family": family, "width": width, "layout": layout,
               "stratum": stratum}, keys


def balanced(g, keys, meta, values):
    """Average both layouts within input, inputs within width, then widths/families."""
    by_input = defaultdict(list)
    for i in keys:
        m = meta[i]
        by_input[m["family"], m["width"], m["instance"]].append(values[i])
    cells = defaultdict(list)
    for (family, width, _), v in by_input.items():
        if len(v) == (2 if g["layout"] == "*" else 1):
            cells[family, width].append(mean(v))
    n = sum(map(len, cells.values()))
    if not cells:
        return None, n
    # No claim to a balanced two-width mean if an entire target cell is lost.
    if g["stratum"] == "all":
        target = set(product(FAMILIES if g["family"] == "*" else [g["family"]],
                             (32, 40) if g["width"] == "*" else [g["width"]]))
        if set(cells) != target:
            return None, n
    return mean(mean(v) for v in cells.values()), n


def summary(g, keys, meta, metric, values, percents=None):
    good = [i for i in keys if values[i] is not None]
    n = len(good)
    v = [values[i] for i in good]
    bmean, bcount = balanced(g, good, meta, values)
    counts = Counter(map(sign, v))
    row = dict(g, metric=metric, planned=len(keys), valid=n, invalid=len(keys)-n,
               circuits=len({meta[i]["instance"] for i in good}), balanced_circuits=bcount,
               mean_delta_steps=bmean, condition_mean_steps=average(v),
               median_delta_steps=median(v) if n else None,
               mean_abs_delta_steps=average(map(abs, v)), min_delta_steps=min(v, default=None),
               max_delta_steps=max(v, default=None), sum_delta_steps=sum(v) if n else None,
               mean_delta_pct=None, condition_mean_pct=None)
    if percents is not None:
        row["mean_delta_pct"] = balanced(g, good, meta, percents)[0]
        row["condition_mean_pct"] = average(percents[i] for i in good)
    for s in SIGNS:
        row[s] = counts[s]
        row[s+"_rate"] = ratio(counts[s], n)
    row.update(positive_one=sum(x == 1 for x in v), negative_one=sum(x == -1 for x in v),
               positive_ge2=sum(x >= 2 for x in v), negative_ge2=sum(x <= -2 for x in v))
    return row


def joint_signs(g, keys, times, anchor, k, c):
    sample = [(sign(times[i][anchor]-times[i][k]), sign(times[i][anchor]-times[i][c]))
              for i in keys if all(times[i][p] is not None for p in (anchor, k, c))]
    counts = Counter(sample)
    return [dict(g, anchor=anchor, K_outcome=x, C_outcome=y, valid=len(sample),
                 count=counts[x, y], rate=ratio(counts[x, y], len(sample)))
            for x, y in product(SIGNS, repeat=2)]


def transition_table(g, keys, effects):
    rows = []
    for removal, flag in (("remove_L", "valid_H4"), ("remove_C", "valid_H4_six")):
        eligible = [i for i in keys if effects[i][flag]]
        selected = [i for i in eligible if effects[i]["B1"] > 0]
        counts = Counter(effects[i][removal] for i in selected)
        require(sum(counts[t] for t in TRANSITIONS) == len(selected), "H4 partition failed")
        rows.append(dict(g, removal=removal, valid=len(eligible), CL_wins=len(selected),
                         **{t: counts[t] for t in TRANSITIONS},
                         **{t+"_rate": ratio(counts[t], len(selected)) for t in TRANSITIONS}))
    return rows


def trace_summary(g, keys, rows):
    """Trace denominators are per comparison. The two H6 events can overlap."""
    observed = [rows[i] for i in keys if rows[i]["trace_valid"]]
    split = [r for r in observed if r["t_drop"] is not None]
    n = len(split)
    cells = Counter((r["first_exec_same"], r["final_tie"]) for r in split)
    same = sum(r["first_exec_same"] for r in split)
    tied = sum(r["final_tie"] for r in split)
    r = dict(g, metric=rows[keys[0]]["metric"], valid_traces=len(observed),
             valid_times=sum(rows[i]["valid"] for i in keys), split=n,
             split_rate=ratio(n, len(observed)), first_exec_same=same,
             first_exec_same_rate=ratio(same, n), final_tie_given_split=tied,
             final_tie_rate=ratio(tied, n), both_same=cells[1, 1],
             same_set_diff_time=cells[1, 0], diff_set_tie=cells[0, 1],
             both_different=cells[0, 0])
    for s in SPLITS:
        f = [x for x in observed if x["split_type"] == s]
        r[s] = len(f)
        r[s+"_tie"] = sum(x["final_tie"] for x in f)
        r[s+"_non_tie"] = len(f) - r[s+"_tie"]
    require(sum(r[s] for s in SPLITS) == len(observed), "H6 split partition")
    scored = [rows[i] for i in keys if "drops" in rows[i]]
    r["scored_conditions"] = len(scored)
    for name in ("drops", "opportunities", "changed"):
        r[name] = sum(x[name] for x in scored)
    for field, num, den in (("opportunity_rate", "opportunities", "drops"),
                            ("change_rate", "changed", "drops"),
                            ("change_per_opportunity", "changed", "opportunities")):
        r["pooled_"+field] = ratio(r[num], r[den])
        r["mean_"+field] = average(x[field] for x in scored)
        r["n_"+field] = sum(x[field] is not None for x in scored)
    return r


def supply_matches(meta, pairs):
    """H3a pairs exactly the same input and placement across F1 and F2."""
    index = {(m["instance"], m["layout"], m["supply"]): i for i, m in meta.items()}
    result = []
    for g, keys in grouped(meta):
        if g["supply"] != "F1":
            continue
        for pq in (("L", "CL"), ("KL", "KCL")):
            same = []
            for i in keys:
                other = index.get((meta[i]["instance"], meta[i]["layout"], "F2"))
                if other is not None and all(pairs[pq][j]["trace_valid"] for j in (i, other)):
                    same.append(tuple(int(pairs[pq][j]["t_drop"] is not None) for j in (i, other)))
            c = Counter(same)
            n = len(same)
            result.append(dict(g, supply="F1_vs_F2", metric=comparison(*pq), matched=n,
                               F1_split=c[1, 0]+c[1, 1], F2_split=c[0, 1]+c[1, 1],
                               F1_only=c[1, 0], F2_only=c[0, 1], both=c[1, 1], neither=c[0, 0],
                               F1_rate=ratio(c[1, 0]+c[1, 1], n),
                               F2_rate=ratio(c[0, 1]+c[1, 1], n),
                               difference=ratio(c[1, 0]-c[0, 1], n)))
    return result


EXTRAS = ("G_K", "G_C", "G_L", "relative_K_C_L", "relative_K_C_O",
          "I_KC0", "I_KC1", "I_KL0", "I_KL1", "I_CL0", "I_CL1", "I_KCL",
          "P1_minus_P0", "B1", "B0", "B_noC", "B1_six", "B0_six",
          "B1_minus_B0", "B1_minus_B_noC")
QUESTIONS = {
    "H1": ("L_to_KL", "G_K", "CL_to_KCL"),
    "H2": ("G_L", "O_to_L", "K_to_KL", "C_to_CL", "KC_to_KCL"),
    "H3b": ("L_to_CL", "G_C", "O_to_C", "K_to_KC", "KL_to_KCL"),
    "H4": ("B1_minus_B0", "B1_minus_B_noC"),
    "H5": ("P0", "P1", "P1_minus_P0"),
}


def checks_f2(meta, effects, pairs, progress):
    """Never infer a missing time from the lemma. Check it against measured results."""
    rows = []
    pre = defaultdict(dict)
    for r in progress:
        if r["policy"] in POLICIES:
            require(r["policy"] not in pre[r["pair_id"]], "Duplicate F2 progress entry")
            pre[r["pair_id"]][r["policy"]] = r
    for i, m in meta.items():
        if m["supply"] != "F2":
            continue
        expected = (m["seed"], m["layout"]) in FIRST_C
        ps = pre.get(i, {})
        checked = (len(ps) == len(POLICIES) and
                   all(r["valid"] in ("1", "True", "true") for r in ps.values()))
        if checked:
            obs = {int(r["c_varies"]) for r in ps.values()}
        else:
            obs = set()
        c = effects[i]
        measure = all(c[k] is not None for k in ("G_C", "P0", "P1"))
        zero = all(c[k] == 0 for k in ("G_C", "P0", "P1")) if measure else None
        same_branches = None
        if all(pairs[pq][i]["trace_valid"] for pq in D2):
            left, right = [pairs[pq][i] for pq in D2]
            same_branches = (left["t_drop"], left["drop_index"]) == (right["t_drop"], right["drop_index"])
        log = []
        if checked:
            if obs != {int(expected)}:
                log.append("unexpected_C_opportunity")
            if obs == {0} and zero is False:
                log.append("nonzero_C_or_priority")
            if same_branches is False:
                log.append("D2_splits_not_matched")
        rows.append(dict(m, historical_first_C=int(expected), checked=int(checked),
                         observed_c_varies=next(iter(obs)) if len(obs) == 1 else None,
                         G_C=c["G_C"], P0=c["P0"], P1=c["P1"],
                         zero_C_and_priority=zero, D2_same_first_split=same_branches,
                         violations="|".join(log)))
    return rows


def tables(root, strict=True):
    runs = read(root / "runs.csv")
    meta, times, failed = inputs(runs, strict)
    run_id = {(r["pair_id"], r["policy"]):r["run_id"] for r in runs if r["status"]=="complete"}
    div = trace_index(root / "divergence.csv", meta)
    opp = trace_index(root / "opportunities.csv", meta)
    for (key, p, q), event in div.items():
        for col, policy in (("baseline_run", p), ("variant_run", q)):
            if col in event:
                require(event[col] == run_id.get((key, policy)), f"Trace ID mismatch: {key} {policy}")
    keys = sorted(meta, key=lambda i: tuple(meta[i][k] for k in ("supply", "family", "width", "seed", "layout")))
    meta = {i: meta[i] for i in keys}
    effects = {i: dict(meta[i], **interaction(times[i])) for i in keys}
    pairs = {(p, q): {i: contrast(meta[i], times[i], p, q, div.get((i, p, q)), opp.get((i, p, q)))
                      for i in keys} for p, q in PAIRS}
    source = root.parent / "B" / "summary.csv"
    aligned = 0
    if source.is_file():
        originals = {r["pair_id"]: r for r in read(source) if r["pair_id"] in meta}
        for key, contrast_row in pairs["CL", "KCL"].items():
            if not contrast_row["valid"]:
                continue
            require(key in originals, f"Missing B reference: {key}")
            b = originals[key]
            require((int(b["congestion_steps"]), int(b["criticality_steps"]), int(b["delta_steps"])) ==
                    (times[key]["CL"], times[key]["KCL"], contrast_row["delta_steps"]),
                    f"CL → KCL disagrees with experiment B: {key}")
            aligned += 1
    wide, comparisons = [], []
    for i in keys:
        t = times[i]
        ranked = all(v is not None for v in t.values())
        best = min(t.values()) if ranked else None
        winners = [p for p, x in t.items() if x == best] if ranked else []
        wide.append(dict(meta[i], **t, valid_policies=sum(v is not None for v in t.values()),
                         fastest_steps=best, fastest="|".join(winners), n_fastest=len(winners) if ranked else None))
        for pq in PAIRS:
            r = pairs[pq][i]
            if pq in D2:
                require(r["delta_steps"] == effects[i][r["metric"]], "D2 sign mismatch")
            comparisons.append(r)
    stats, joint, trans, order, traces, answers = [], [], [], [], [], []
    values = {comparison(*pq): {i: rows[i]["delta_steps"] for i in keys}
              for pq, rows in pairs.items()}
    pct = {comparison(*pq): {i: rows[i]["delta_pct"] for i in keys}
           for pq, rows in pairs.items()}
    values.update({name: {i: effects[i][name] for i in keys} for name in EXTRAS})
    for g, subset in grouped(meta):
        group = {name: summary(g, subset, meta, name, val, pct.get(name))
                 for name, val in values.items()}
        stats.extend(group.values())
        for question, metrics in QUESTIONS.items():
            for metric in metrics:
                if question == "H1" and g["family"] != "harvest_random":
                    continue
                if question in ("H2", "H4") and g["family"] != "qaoa":
                    continue
                r = group[metric]
                answers.append(dict(r, question=question, mean_sign=sign(r["mean_delta_steps"]),
                                    frequency_sign=sign(r["improved"]-r["worse"]) if r["valid"] else None))
        joint.extend(joint_signs(g, subset, times, "L", "KL", "CL"))
        joint.extend(joint_signs(g, subset, times, "O", "K", "C"))
        trans.extend(transition_table(g, subset, effects))
        count = Counter(effects[i]["priority_transition"] for i in subset)
        order.append(dict(g, valid=len(subset)-count[None],
                          **{cat: count[cat] for cat in ("same_direction", "one_tie", "both_tie", "reversed")}))
        traces.extend(trace_summary(g, subset, rows) for rows in pairs.values())
    progress = root / "f2_progress.csv"
    f2 = checks_f2(meta, effects, pairs, read(progress) if progress.exists() else [])
    for filename, data in (
        ("makespans", wide), ("contrasts", comparisons), ("interactions", list(effects.values())),
        ("by_group", stats), ("hypotheses", answers), ("joint_signs", joint),
        ("h3a_matched", supply_matches(meta, pairs)), ("h4_transitions", trans),
        ("h5_priority", order), ("h6_cross", traces), ("f2_effect_checks", f2),
    ):
        write(root / (filename+".csv"), data)
    report = {
        "conditions": len(wide), "circuits": len({r["instance"] for r in wide}),
        "all_ten_valid": sum(r["valid_policies"] == 10 for r in wide),
        "incomplete_runs": dict(failed), "comparisons": len(comparisons),
        "valid_D1_comparisons": sum(r["valid"] for r in comparisons if r["stage"] == "D1"),
        "valid_D2_comparisons": sum(r["valid"] for r in comparisons if r["stage"] == "D2"),
        "valid_traces": sum(r["trace_valid"] for r in comparisons),
        "B_reference_comparisons_checked": aligned,
        "scored_comparisons": sum("drops" in r for r in comparisons),
        "F2_checked_conditions": sum(r["checked"] for r in f2),
        "F2_effect_violations": [r["pair_id"] for r in f2 if r["violations"]],
        "notes": [
            "D1 delta is baseline minus variant. D2 P is CK minus KC or CKL minus KCL.",
            "D2 trace starts with K priority. Its arrow delta has the opposite sign to P.",
            "A positive B1 or B0 favors CL or C. B_noC uses the common six-policy cohort.",
            "G is a mean of four conditional step effects. I indexes the unused factor by 0 or 1.",
            "Groups marked * pool dimensions only within a supply. Width means use both layouts of each circuit.",
            "Condition means, medians, ranges and counts use individual valid rows. All rates are fractions.",
            "The F2 historical strata refer to plan section 6.2. Use condition_mean_steps for these unbalanced strata.",
            "H3a and H6 require actual trace data. A blank rate indicates a zero denominator.",
        ],
    }
    (root / "analysis_summary.json").write_text(json.dumps(report, indent=2)+"\n", encoding="utf8")
    return report, stats, joint, comparisons


def figures(root, stats, joint, comparisons):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.colors import LinearSegmentedColormap
    from matplotlib.lines import Line2D
    import numpy as np

    out = root / "figures"
    out.mkdir(exist_ok=True)
    ink, muted, teal, red = "#183549", "#536f81", "#087868", "#b34e2f"
    grid = "#dae5eb"
    plt.rcParams.update({"font.family": "DejaVu Sans", "pdf.fonttype": 42, "font.size": 11,
                         "text.color": ink, "axes.labelcolor": ink, "axes.titlecolor": ink,
                         "xtick.color": muted, "ytick.color": muted})
    names = {"qaoa": "QAOA", "harvest_random": "Harvest random"}
    panels = list(product(SUPPLIES, FAMILIES))
    index = {(r["supply"], r["family"], r["width"], r["metric"]): r
             for r in stats if r["layout"] == "*" and r["stratum"] == "all"}

    def save(fig, name):
        fig.savefig(out / f"{name}.png", dpi=155, facecolor="white")
        fig.savefig(out / f"{name}.pdf", facecolor="white", metadata={"CreationDate": None})
        plt.close(fig)

    def heading(fig, title, note):
        fig.text(.046, .94, title, weight="bold", size=19, va="top")
        fig.text(.046, .865, note, size=11, color=muted, va="top")

    def blank(ax):
        for spine in ax.spines.values():
            spine.set_visible(False)
        ax.tick_params(length=0)

    # Annotated integer counts retain ties and the exact paired denominator.
    colors = LinearSegmentedColormap.from_list("counts", ["#f0f5f7", teal])
    for anchor in ("L", "O"):
        cells = {(r["supply"], r["family"], r["K_outcome"], r["C_outcome"]): r
                 for r in joint if r["layout"] == r["width"] == "*" and
                 r["anchor"] == anchor and r["stratum"] == "all"}
        fig, axes = plt.subplots(1, 4, figsize=(13.4, 5.45))
        fig.subplots_adjust(left=.099, right=.97, top=.72, bottom=.20, wspace=.28)
        heading(fig, f"Adding K or C to the same reference policy ({anchor})",
                "Cells count paired conditions. Rows show the effect of K and columns show the effect of C.")
        for k, ((s, f), ax) in enumerate(zip(panels, axes)):
            if (s, f, *SIGNS[:2]) not in cells:
                ax.axis("off")
                continue
            n = cells[s, f, *SIGNS[:2]]["valid"]
            arr = np.array([[cells[s, f, x, y]["count"] for y in SIGNS] for x in SIGNS])
            ax.imshow(arr, cmap=colors, vmin=0, vmax=max(n, 1))
            for x, y in product(range(3), repeat=2):
                ax.text(y, x, str(arr[x, y]), color="white" if arr[x, y] > .52*n else ink,
                        ha="center", va="center", weight="bold", fontsize=16)
            ax.set_xticks(range(3), ["Gain", "Tie", "Loss"])
            ax.set_yticks(range(3), ["Gain", "Tie", "Loss"] if k == 0 else [""]*3)
            ax.set_title(f"{s}   {names[f]}", fontsize=12, pad=12, weight="bold")
            ax.set_xlabel(f"n = {n}", fontsize=10, color=muted, labelpad=7)
            ax.set_xticks([.5, 1.5], minor=True)
            ax.set_yticks([.5, 1.5], minor=True)
            ax.tick_params(which="minor", length=0)
            ax.grid(which="minor", color="white", linewidth=2)
            blank(ax)
        fig.text(.046, .072, "A gain means a shorter logical makespan. Counts include both placements before averaging.",
                 size=10, color=muted)
        save(fig, f"joint_{anchor}")

    # Coefficients are step differences. Show the direction and label each cell.
    families = [(s, f, w) for s, f in panels for w in (32, 40) if (s, f, w, "P0") in index]
    metrics = ("L_to_KL", "L_to_CL", "G_K", "G_C", "G_L", "P0", "P1", "B1_minus_B0")
    labels = ["L → KL", "L → CL", "Mean K", "Mean C", "Mean L", "P0", "P1", "B1 − B0"]
    if families:
        fig, ax = plt.subplots(figsize=(13.4, 7.2))
        fig.subplots_adjust(left=.226, right=.964, top=.735, bottom=.20)
        heading(fig, "Mean steps saved by each policy change",
                "Each input contributes the average of its two layouts. Width and supply are shown separately.")
        vals = np.array([[index[s, f, w, x]["mean_delta_steps"] for x in metrics]
                         for s, f, w in families], dtype=float)
        for row, col in np.ndindex(vals.shape):
            v = vals[row, col]
            color = muted if not np.isfinite(v) or v == 0 else teal if v > 0 else red
            ax.add_patch(plt.Rectangle((col-.49, row-.48), .98, .96, color=color,
                                       alpha=.05 if not np.isfinite(v) else .055+.16*min(1, abs(v)/5)))
            ax.text(col, row, "—" if not np.isfinite(v) else f"{v:+.3f}" if v else "0",
                    ha="center", va="center", color=color, weight="bold", fontsize=10.8)
        ax.set(xlim=(-.5, len(metrics)-.5), ylim=(len(families)-.5, -.5))
        ax.set_yticks(range(len(families)), [f"{s}   {names[f]}   {w}q" for s, f, w in families])
        ax.set_xticks(range(len(labels)), labels)
        ax.xaxis.tick_top()
        for y in range(1, len(families)):
            if families[y][0] != families[y-1][0]:
                ax.axhline(y-.5, color=ink, linewidth=1.1)
        blank(ax)
        fig.text(.046, .104, "Positive P favors K priority. Positive B1 − B0 means adding L shifts the time gap toward CL.",
                 size=10.4, color=muted)
        fig.text(.046, .063, "Mean K, C and L average four contexts per input. Values are logical steps, rounded to three decimals.",
                 size=10.4, color=muted)
        save(fig, "effects")

    # Keep a separate chart per supply. Scatter panels cover all fourteen
    # comparisons, including zero-change runs with at least one drop.
    lookup = defaultdict(list)
    for r in comparisons:
        if r["change_rate"] is not None:
            lookup[r["supply"], r["family"], r["metric"]].append(r)
    for s in SUPPLIES:
        if not any(k[0] == s for k in lookup):
            continue
        fig, axes = plt.subplots(4, 4, figsize=(14.6, 11.4))
        fig.subplots_adjust(left=.086, right=.963, top=.829, bottom=.115, hspace=.62, wspace=.275)
        fig.text(.05, .953, f"{s}    Different defer choices and the absolute time gap", size=19, weight="bold")
        fig.text(.05, .908, "Each point is one input and placement. The vertical scale varies by panel. Overlapping points are retained.",
                 size=11, color=muted)
        for ax, pq in zip(axes.flat, PAIRS):
            label = comparison(*pq)
            for f, marker, c in zip(FAMILIES, ("o", "x"), (teal, red)):
                data = lookup[s, f, label]
                ax.scatter([100*r["change_rate"] for r in data], [abs(r["delta_steps"]) for r in data],
                           marker=marker, s=22, color=c, alpha=.59, linewidths=1.1)
            ax.set_xlim(-3, 103)
            ax.set_xticks([0, 25, 50, 75, 100])
            ax.set_ylim(bottom=-.06*max(1, ax.get_ylim()[1]), top=max(1, ax.get_ylim()[1]))
            ax.yaxis.set_major_locator(matplotlib.ticker.MaxNLocator(nbins=4, integer=True))
            ax.tick_params(labelsize=8.8)
            ax.set_title(f"{pq[0]} → {pq[1]}", loc="left", fontsize=11.3, weight="bold")
            ax.set_axisbelow(True)
            ax.grid(True, linewidth=.6, color=grid)
            blank(ax)
        for ax in axes.flat[14:]:
            ax.axis("off")
        handles = [Line2D([0], [0], marker=m, linestyle="none", color=c, label=names[f], markersize=8)
                   for f, m, c in zip(FAMILIES, ("o", "x"), (teal, red))]
        fig.legend(handles=handles, loc="lower left", bbox_to_anchor=(.566, .183), frameon=False, fontsize=12)
        fig.text(.579, .14, "Conditions without drops have no defined rate.", size=10, color=muted)
        fig.text(.51, .048, "Different IDs on the first policy's trace (% of all drops)", ha="center", fontsize=11)
        fig.text(.028, .475, "Absolute makespan gap (steps)", va="center", rotation="vertical")
        save(fig, "choice_vs_time_"+s)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=OUT)
    parser.add_argument("--no-figures", action="store_true")
    opt = parser.parse_args()
    report, stats, joint, comparisons = tables(opt.root)
    if not opt.no_figures:
        figures(opt.root, stats, joint, comparisons)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
