"""E1 and E1s. Read only the frozen grid and complete main traces. Run from conference/B."""
from collections import defaultdict, Counter
import csv
import gzip
import hashlib
import itertools
import json
from pathlib import Path
from statistics import mean, median
import os

ROOT = Path("results/followup/E")
OUT = ROOT / "e1"
POL = ("O", "K", "L", "KL")
COMPARISONS = (("O", "K"), ("L", "KL"))
R = (1, 2, 4, 8, -1)
SLACK = (0, 1, 2, 4)


def check(cond, reason):
    if not cond:
        raise ValueError(reason)


def sha(blob):
    return hashlib.sha256(blob).hexdigest()


def digest(v):
    return sha(json.dumps(v, sort_keys=True, separators=(",", ":"), allow_nan=False).encode())


def csvout(name, rows):
    tmp = OUT / (name + ".tmp")
    with tmp.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(dict.fromkeys(k for r in rows for k in r)))
        w.writeheader()
        for row in rows:
            w.writerow({k: json.dumps(v, separators=(",", ":")) if isinstance(v, (tuple, list, dict)) else v
                        for k, v in row.items()})
    tmp.replace(OUT / name)


def metadata(c):
    a, b = c["lengths"][:2]
    init = c["initial"]
    check(a+b == 32 and a-b == c["gap"], "Unmatched A/B lengths")
    return dict(pair_id=c["pair_id"], block=c["block"], template=c["template"], layout=c["layout"],
                repeat=c["repeat"], mode=c["mode"], gap=a-b, abs_gap=abs(a-b), A=a, B=b,
                slack=c.get("slack"), spectator=c.get("spectator"), head_L=init["L"],
                head_L_tie=int(init["L"][0] == init["L"][1]), head_order=init["order"],
                first_O_L_differ=int(init["order"][0] != init["initial_L"]))


def load(row, c):
    data = Path(row["raw_file"]).read_bytes()
    check(sha(data) == row["raw_sha256"], "Raw SHA " + row["raw_file"])
    raw = json.loads(gzip.decompress(data))
    check(raw["pair_id"] == row["pair_id"] == c["pair_id"] and
          raw["policy"] == row["policy"] and raw["completed"] and
          raw["status"] == row["status"] == "complete" and
          int(row["makespan"]) == raw["makespan"] and raw["identity"] == c["identity"],
          f"Trace identity {c['pair_id']}")
    return raw


def longest(steps):
    return max((len(list(g)) for _, g in itertools.groupby(enumerate(steps), lambda v: v[1]-v[0])), default=0)


def analyze(raw, c, m, row):
    """Normalize each occurrence by chain and depth to compare different QPY IDs."""
    p = row["policy"]
    lengths = c["lengths"]
    source = c["roles"]
    spectator = c["block"] == "E1s"
    check(list(map(len, source)) == lengths and len(source) == 2 + spectator, "Role shape")
    tag = {op: (i, j) for i, role in enumerate(source) for j, op in enumerate(role)}
    own = {op: label[0] for op, label in tag.items()}
    check(set(tag) == set(range(sum(lengths))) and len(raw["operations"]) == sum(lengths), "Role IDs")
    for op, (i, j) in tag.items():
        info = raw["operations"][op]
        w = c["heads"][i] if j < c["counts"][i] else c["tails"][i]
        check(sorted(info["qubits"]) == w and info["predecessors"] == source[i][max(0,j-1):j]
              and raw["criticalities"][str(op)] == lengths[i]-j, "Chain occurrence")
    check(len(raw["decisions"]) == raw["defers"] > 0, "Drop count")
    first = raw["decisions"][0]
    sig = [(own[v["operation"]],v["terminals"],v["route_cells"])
           for v in first["active_routes"] if own[v["operation"]] < 2]
    check(first["step"] == first["drop_index"] == 0 and
          digest(sig) == c["expected_signature"] == c["initial"]["signature"] and
          [own[v["operation"]] for v in first["candidates"]] == m["head_order"], "Initial routes")
    expected = m["head_order"][0] if p in ("O","K") else c["initial"]["initial_L"]
    if p in ("K","KL") and m["gap"]:
        expected = int(m["gap"] > 0)
    check(own[first["chosen"]] == expected, "Initial priority")
    finish = {v["operation"]: v["step"] for v in raw["schedule"]}
    clock = [[finish[o] for o in seq] for seq in source]
    check(len(finish) == len(raw["schedule"]) == len(tag) and
          all(seq == sorted(set(seq)) for seq in clock), "Chain ordering")
    a, b = clock[:2]
    check(min(a[0],b[0]) == 0 < max(a[0],b[0]) and clock[expected][0] > 0, "Competing heads")
    check(not spectator or clock[2][0] == 0, "Spectator must run immediately")
    total = max(finish.values())+1
    check(total == raw["makespan"] == len(raw["admission"]), "Completion time")
    until = max(a[-1],b[-1])+1
    pair_steps = set(a) | set(b)
    # Preconditions depend only on actual per-step progress, before checking predicted times.
    free = all(times == list(range(i == expected, (i == expected) + len(times)))
               for i, times in enumerate((a,b)))
    serial = set(a).isdisjoint(b) and pair_steps == set(range(until))
    check(not (free and serial), "Contradictory progress")
    model = "parallel" if free else "serial" if serial else "mixed"
    predicted = max(m["A"] + (expected == 0), m["B"] + (expected == 1)) if free else 32 if serial else None
    if predicted is not None:
        check(predicted == until, "A/B theory")
    # Distinguish repeated A–B conflicts, repeated supports and repeated rejection of one ID.
    ab, same_heads, spectator_hot, by_id, drops = [], [], [], defaultdict(list), []
    roles_drop = Counter()
    trajectory, ab_drops, ab_active = [], [], []
    for d in raw["decisions"]:
        t = d["step"]
        active = {own[v["operation"]]: v for v in d["active_routes"]}
        cells = {i: set(map(tuple,v["route_cells"])) for i,v in active.items()}
        i = own[d["chosen"]]
        by_id[d["chosen"]].append(t)
        roles_drop[i] += 1
        if d["drop_index"] == 0:
            if cells.get(0,set()) & cells.get(1,set()):
                ab.append(t)
                if all(tag[active[k]["operation"]][1] < c["counts"][k] for k in (0,1)):
                    same_heads.append(t)
            if cells.get(2,set()) & (cells.get(0,set()) | cells.get(1,set())):
                spectator_hot.append(t)
        if i < 2:
            ab_drops.append((t,tag[d["chosen"]]))
            ab_active.append((t,[(tag[v["operation"]],v["terminals"],v["route_cells"])
                                  for v in d["active_routes"] if own[v["operation"]] < 2]))
        trajectory.append((t,d["drop_index"],d["common_state_id"],d["chosen"]))
        drops.append((t,i))
    check(ab and ab[0] == 0, "Missing competition")
    if not spectator:
        # Once one chain has finished, single commits no longer imply contention.
        overlap = set(a) & set(b)
        check(ab == [v[0] for v in drops] == [t for t in range(min(a[-1], b[-1])+1) if t not in overlap]
              and total + len(overlap) == 32, "F1 two-chain step balance")
    ready = [(q["step"],[tag[i] for i in q["ready"] if own[i] < 2]) for q in raw["admission"]
             if q["step"] < until]
    check(all(q["ready"] == q["admitted"] for q in raw["admission"]), "F1 admission")
    reservations = [(q["step"],[(tag[x["operation"]], x["terminals"]) for x in q["routes"]
                                if own[x["operation"]] < 2]) for q in raw["packing"] if q["step"] < until]
    resources = [(x["step"], tag[x["operation"]],x["terminals"],x["nodes"],x["edges"])
                 for x in raw["schedule"] if own[x["operation"]] < 2]
    first_long = None if not m["gap"] else int(expected == int(m["gap"] > 0))
    shortest = min(m["A"],m["B"])
    record = dict(m, policy=p, makespan=total, ab_time=until, starts_long=first_long,
                  first_executed="AB"[1-expected], first_drop="AB"[expected], first_id=first["chosen"],
                  first_state=first["common_state_id"], first_completed_steps=[s[0] for s in clock],
                  last_completed_steps=[s[-1] for s in clock], completion_by_role=clock,
                  model=model, predicted_ab=predicted, both_steps=len(set(a)&set(b)),
                  unused_overlap=shortest-len(set(a)&set(b)), ab_conflicts=len(ab),
                  ab_extra=len(ab)-1, ab_longest=longest(ab), ab_steps=ab,
                  same_head_extra=len(same_heads)-1, spectator_conflict_steps=spectator_hot,
                  defers=raw["defers"], deferred_by_role=[roles_drop[i] for i in range(len(source))],
                  longest_same_id=max(map(longest,by_id.values())), drops_by_role=drops,
                  ab_ready_hash=digest(ready), ab_reservations_hash=digest(reservations),
                  ab_drops_hash=digest(ab_drops), ab_active_hash=digest(ab_active),
                  ab_routes_hash=digest(resources), raw_file=row["raw_file"], raw_sha256=row["raw_sha256"])
    return record, trajectory


def compare(x, y, m, events):
    left, right = x["policy"], y["policy"]
    split = None
    for a,b in itertools.zip_longest(events[left],events[right]):
        check(a and b and a[:3] == b[:3], "Different history before first decision split")
        if a[3] != b[3]:
            split = a[:2]
            break
    delta = x["makespan"] - y["makespan"]
    if split is None:
        check(not delta and x["completion_by_role"] == y["completion_by_role"]
              and x["ab_routes_hash"] == y["ab_routes_hash"], "No divergence")
    if not m["gap"] and (left,right) in COMPARISONS:
        check(not split or split[0] > 0, "Equal lengths must agree initially")
    regime = x["model"] if x["model"] == y["model"] else "different"
    theory = None
    if m["block"] == "E1" and regime in ("parallel","serial"):
        theory = x["predicted_ab"]-y["predicted_ab"]
        check(theory == delta, "Paired theory")
        if regime == "parallel":
            check(theory == (0 if not m["gap"] else y["starts_long"]-x["starts_long"]), "One step")
    return dict(m, contrast=left+"_to_"+right, baseline=left, variant=right,
                T_base=x["makespan"], T_variant=y["makespan"], gain=delta, gain_pct=100*delta/x["makespan"],
                first_changed=int(x["first_id"]!=y["first_id"]), t_drop=split[0] if split else None,
                drop_index=split[1] if split else None, ever_changed=int(bool(split)),
                starts_long_base=x["starts_long"], starts_long_variant=y["starts_long"],
                model_base=x["model"], model_variant=y["model"], joint=regime, theory_gain=theory,
                extra_base=x["ab_extra"], extra_variant=y["ab_extra"],
                long_wait_base=x["longest_same_id"], long_wait_variant=y["longest_same_id"])


def spectator_effect(row, base):
    check(row["first_state"] and row["template"] == base["template"] and
          row["head_L"] == base["head_L"] and row["first_drop"] == base["first_drop"], "Matched baseline")
    a,b,s = row["completion_by_role"]
    unchanged = [a,b] == base["completion_by_role"]
    free = s == list(range(18+row["slack"]))
    no_conflict = not row["spectator_conflict_steps"]
    same = {k:row["ab_"+k+"_hash"] == base["ab_"+k+"_hash"]
            for k in ("ready","reservations","drops","active","routes")}
    strict = unchanged and free and no_conflict and all(same.values())
    predicted = max(base["makespan"],len(s))
    if strict:
        check(predicted == row["makespan"], "Independent spectator prediction")
    return dict(pair_id=row["pair_id"], parent=base["pair_id"], template=row["template"],
                layout=row["layout"], policy=row["policy"], gap=row["gap"], slack=row["slack"],
                spectator=row["spectator"], spectator_length=len(s), ab_unchanged=int(unchanged),
                uninterrupted=int(free), no_conflict=int(no_conflict),
                **{f"same_{k}":int(v) for k,v in same.items()}, strict=int(strict),
                same_steps_and_free=int(unchanged and free), T_without=base["makespan"],
                T_with=row["makespan"], T_AB=row["ab_time"], T_s=s[-1]+1, max_control=predicted,
                interaction_residual=row["makespan"]-predicted, ab_change=row["ab_time"]-base["makespan"],
                spectator_delay=s[-1]+1-len(s), conflict_steps=row["spectator_conflict_steps"])


def aggregate(keys, vals):
    gains = [r["gain"] for r in vals]
    return dict(keys, conditions=len(vals), templates=len({r["template"] for r in vals}),
                win=sum(g>0 for g in gains), tie=gains.count(0), loss=sum(g<0 for g in gains),
                mean_gain=mean(gains), median_gain=median(gains),
                min_gain=min(gains), max_gain=max(gains), mean_pct=mean(r["gain_pct"] for r in vals),
                initial_difference=sum(r["first_changed"] for r in vals),
                ever_difference=sum(r["ever_changed"] for r in vals),
                both_parallel=sum(r["joint"]=="parallel" for r in vals),
                both_serial=sum(r["joint"]=="serial" for r in vals),
                mean_extra_base=mean(r["extra_base"] for r in vals),
                mean_extra_variant=mean(r["extra_variant"] for r in vals))


def group(data, axes):
    buckets = defaultdict(list)
    for r in data:
        for axis in axes:
            k = ("contrast",) + axis
            buckets[tuple((j,r[j]) for j in k)].append(r)
    return [(dict(k),vals) for k,vals in buckets.items()]


def matched_roles(rows):
    paired = defaultdict(dict)
    for r in rows:
        if r["gap"]:
            paired[r["template"],r["contrast"],r["abs_gap"],r["repeat"],r["slack"]][r["gap"]>0] = r
    output = []
    for (template,compare,gap,repeat,slack),pair in paired.items():
        a,b = pair[True],pair[False]
        check(a["head_L"] == b["head_L"] and a["head_order"] == b["head_order"] and
              a["spectator"] == b["spectator"] and a["starts_long_base"] + b["starts_long_base"] == 1
              and a["starts_long_variant"] == b["starts_long_variant"] == 1, "Role swap")
        output.append(dict(template=template, contrast=compare, block=a["block"], layout=a["layout"],
                           abs_gap=gap, repeat=repeat, slack=slack,
                           positive_pair=a["pair_id"], negative_pair=b["pair_id"],
                           baseline_starts_long_on="positive" if a["starts_long_base"] else "negative",
                           positive_gain=a["gain"], negative_gain=b["gain"],
                           mean_gain=(a["gain"]+b["gain"])/2,
                           strict_reversal=int(a["gain"]*b["gain"] < 0),
                           same_sign=int(a["gain"]*b["gain"]>0)))
    return output


def plot(data):
    os.environ.setdefault("MPLCONFIGDIR","/tmp/harvest_e_mpl")
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.ticker import MaxNLocator
    import numpy as np
    fig,axs = plt.subplots(1,2,figsize=(12.4,5.4))
    navy,teal,orange,light = "#183043","#086F6B","#AC4C36","#DCE6E9"
    fig.subplots_adjust(left=.068,right=.978,bottom=.22,top=.73,wspace=.22)
    fig.text(.035,.902,"How repeated conflicts change the value of protecting the longer chain",
             fontsize=16, weight="bold",color=navy)
    fig.text(.035,.834,"12 two-chain layouts × 9 signed length gaps per setting. Both chains together contain 32 operations.",
             fontsize=11, color="#455F70")
    for ax in axs:
        ax.spines[["left","top","right"]].set_visible(False)
        ax.spines["bottom"].set_color(light)
        ax.tick_params(length=0, pad=6, labelcolor=navy)
        ax.set_xticks(range(5), ["1","2","4","8","Full"])
        ax.set_xlabel("Operations retaining the head support", labelpad=9, color=navy)
        ax.set_axisbelow(True)
        ax.yaxis.grid(color=light, lw=.75)
    for j,(title,key,unit) in enumerate((("Mean time saved","mean_gain","Logical steps"),
                                         ("Additional A–B conflicts","mean_extra_variant","Steps after the first conflict"))):
        ax = axs[j]
        ax.set_title(title, loc="left",fontsize=12,weight="bold",color=navy,pad=12)
        ax.set_ylabel(unit,color=navy)
        for i,(base,variant) in enumerate(COMPARISONS):
            vals=[data[base,r][key] for r in R]
            label=f"{base} → {variant}" if not j else variant
            ax.bar(np.arange(5)+(i-.5)*.38,vals,width=.345,color=(teal,orange)[i],label=label)
        ax.axhline(0,lw=.9,color="#8299A3")
        ax.yaxis.set_major_locator(MaxNLocator(nbins=6, integer=bool(j)))
        ax.legend(frameon=False,loc="upper left",ncol=2,fontsize=10)
        lo,hi=ax.get_ylim()
        ax.set_ylim(lo,hi+(hi-lo)*.18)
    fig.text(.035,.041,"A positive saving favors K. The conflict count uses each K or KL schedule and excludes steps after one chain finishes.",
             fontsize=9.4,color="#455F70")
    fig.savefig(OUT/"profile.png",dpi=185,facecolor="white")
    plt.close(fig)


def main():
    OUT.mkdir(exist_ok=True)
    grid = json.loads((ROOT/"grid.json").read_text())
    check(grid["grid_id"] == digest({k:v for k,v in grid.items() if k!="grid_id"}), "Grid SHA")
    cases = {c["pair_id"]:c for c in grid["cases"] if c["block"] in ("E1","E1s")}
    with (ROOT/"runs.csv").open(newline="") as f:
        rows = [r for r in csv.DictReader(f) if r["pair_id"] in cases]
    jobs = {(r["pair_id"],r["policy"]):r for r in rows}
    check(len(rows) == len(jobs) == len(cases)*4 and
          set(jobs) == set(itertools.product(cases,POL)), "E1 and E1s coverage")
    runs, primary, sensitivity, controls, lookup = [], [], [], [], {}
    for pid,c in sorted(cases.items(),key=lambda item:item[1]["block"]):
        m = metadata(c)
        results, paths, effect = {}, {}, {}
        for p in POL:
            row = jobs[pid,p]
            raw = load(row,c)
            record,paths[p] = analyze(raw,c,m,row)
            runs.append(record)
            results[p] = record
            if c["block"] == "E1":
                lookup[c["template"],c["gap"],c["repeat"],p] = record
            else:
                base = lookup[c["template"],c["gap"],1,p]
                effect[p] = spectator_effect(record,base)
                controls.append(effect[p])
        paired = []
        for left,right in COMPARISONS:
            pair = compare(results[left],results[right],m,paths)
            if effect:
                u,v = effect[left],effect[right]
                strict = int(u["strict"] and v["strict"])
                control = u["max_control"] - v["max_control"]
                if strict:
                    check(pair["gain"] == control, "Strict spectator contrast")
                bare = u["T_without"] - v["T_without"]
                pair.update(strict=strict, strict_base=u["strict"], strict_variant=v["strict"],
                            without_gain=bare, max_control_gain=control,
                            masked=int(bare != 0 and pair["gain"] == 0),
                            induced=int(bare == 0 and pair["gain"] != 0),
                            changed_effect=int(bare != pair["gain"]),
                            residual_gain=pair["gain"]-control)
            paired.append(pair)
            primary.append(pair)
        ol = compare(results["O"],results["L"],m,paths)
        kk = compare(results["K"],results["KL"],m,paths)
        check(ol["first_changed"] == m["first_O_L_differ"], "Stable L tie")
        sensitivity.append(dict(m, O_minus_L=ol["gain"], K_minus_KL=kk["gain"],
                                O_L_ever=ol["ever_changed"], K_KL_ever=kk["ever_changed"],
                                K_gain_vs_O=paired[0]["gain"], KL_gain_vs_L=paired[1]["gain"],
                                interaction=paired[1]["gain"]-paired[0]["gain"],
                                opposite=int(paired[1]["gain"]*paired[0]["gain"] < 0)))
    main_rows = [r for r in primary if r["block"]=="E1"]
    slack_rows = [r for r in primary if r["block"]=="E1s"]
    swaps = matched_roles(primary)
    by_group = [aggregate(keys,group_rows) for keys,group_rows in group(main_rows,(
        (),("layout",),("repeat",),("gap",),("abs_gap",),("repeat","abs_gap"),("repeat","gap"),
        ("head_L_tie",),("first_O_L_differ",),("joint",),("joint","first_changed"),
        ("repeat","joint"),("repeat","layout"),("template",)))]
    control_groups = []
    for keys,part in group(slack_rows,((),("slack",),("slack","strict"),("strict",),("layout",),("gap",))):
        info = aggregate(keys,part)
        info.update(strict_pairs=sum(x["strict"] for x in part),
                    without_nonzero=sum(x["without_gain"]!=0 for x in part),
                    mean_without=mean(x["without_gain"] for x in part),
                    mean_max_control=mean(x["max_control_gain"] for x in part),
                    **{k:sum(x[k] for x in part) for k in ("masked","induced","changed_effect")})
        control_groups.append(info)
    for name, contents in (("executions",runs),("contrasts",primary),("matched_roles",swaps),
                           ("sensitivity",sensitivity),("spectators",controls),("e1_groups",by_group),
                           ("spectator_groups",control_groups)):
        csvout(name+".csv",contents)
    proof = dict(passed=True, grid_id=grid["grid_id"], source_sha256=sha(Path(__file__).read_bytes()),
                 runs_sha256=sha((ROOT/"runs.csv").read_bytes()), checked_raw=len(runs),
                 conditions=dict(Counter(c["block"] for c in cases.values())),
                 unique_templates=len({c["template"] for c in cases.values()}),
                 primary_contrasts=len(primary), matched_role_pairs=len(swaps),
                 AB_runs_by_progress=dict(Counter(x["model"] for x in runs if x["block"]=="E1")),
                 controls=len(controls), strict_controls=sum(r["strict"] for r in controls),
                 strict_pairs=sum(r["strict"] for r in slack_rows),
                 uninterrupted_AB_unchanged=sum(r["same_steps_and_free"] for r in controls),
                 no_spectator_conflict=sum(r["no_conflict"] for r in controls),
                 equal_time_without_strict=sum(not r["strict"] and not r["interaction_residual"] for r in controls))
    check(proof["conditions"] == {"E1":540,"E1s":96} and len(primary) == 1272 and len(swaps) == 576,
          "Unexpected E1 coverage")
    plotted={}
    for keys,part in group(main_rows,(("repeat",),)):
        plotted[part[0]["baseline"],keys["repeat"]]=aggregate(keys,part)
    plot(plotted)
    (OUT/"validation.json").write_text(json.dumps(proof,indent=2,sort_keys=True)+"\n")
    print(json.dumps(proof,indent=2))


if __name__ == "__main__":
    main()
