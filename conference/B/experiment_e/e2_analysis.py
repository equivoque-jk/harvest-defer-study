"""E2-A / E2-B. Reconstruct congestion scores from the archived routes.

Run from conference/B with .venv/bin/python -B experiment_e/e2_analysis.py.
No execution, scheduler, or geometry-generation code is imported.
"""
import csv
import gzip
import hashlib
import itertools
import json
import os
import statistics
import tempfile
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path("results/followup/E")
OUT = ROOT / "e2"
SHAPES = ("edge", "p3", "triangle", "four")
MODES = ("one", "tail", "repeat")
POLICIES = ("O", "C", "L", "CL", "N")
MAIN = (("O", "C"), ("L", "CL"), ("C", "N"))
COMPARISONS = (*MAIN, ("O", "N"), ("O", "L"), ("C", "CL"), ("CL", "N"))
META = ("pair_id", "template", "block", "topology", "layout", "supply", "mode")


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def compact(v):
    return json.dumps(v, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def table(name, entries):
    fields = list(dict.fromkeys(k for row in entries for k in row))
    with (OUT / name).open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for row in entries:
            w.writerow({k: compact(v) if isinstance(v, (list, dict, tuple)) else v
                        for k, v in row.items()})


def record(name, data):
    (OUT/name).write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False)+"\n",
                          encoding="utf-8")


def read_run(r):
    data = Path(r["raw_file"]).read_bytes()
    require(sha(data) == r["raw_sha256"], f"{r['raw_file']} SHA-256")
    raw = json.loads(gzip.decompress(data))
    require(r["status"] == raw["status"] == "complete" and raw["completed"]
            and raw["policy"] == r["policy"] and raw["pair_id"] == r["pair_id"]
            and raw["run_id"] == r["run_id"]
            and raw["makespan"] == int(r["makespan"]) == 1+max(x["step"] for x in raw["schedule"])
            and len(raw["decisions"]) == raw["defers"] and raw["decisions"]
            and len(raw["operations"]) == len(raw["schedule"]), "complete run and matching identity")
    return raw


def chains(raw, spec, mode):
    """Resolve disjoint chain membership by support, never by the PCB sequence number."""
    by_wire = {q: i for i, wires in enumerate(spec["heads"]) for q in wires}
    n = 1 if mode == "one" else 6
    role, levels, tracks = {}, {}, [[] for _ in spec["heads"]]
    for op in raw["operations"]:
        g = op["id"]
        idx, = {by_wire[q] for q in op["qubits"]}
        track = tracks[idx]
        require(op["predecessors"] == track[-1:], "chain links")
        if mode == "tail" and track:
            require(len(op["qubits"]) == 1, "single-wire tail")
        else:
            require(sorted(op["qubits"]) == spec["heads"][idx], "head support / repeated rotation")
        role[g], levels[g] = idx, n-len(track)
        track.append(g)
    require(all(len(x) == n for x in tracks) and tracks == raw["e"]["roles"] and
            levels == {int(k): v for k, v in raw["criticalities"].items()}, "chain lengths and K")
    return role, levels, tracks


def scores(d, levels):
    """Recompute all five choices with a stable argmax over the current candidates."""
    paths = {x["operation"]: set(map(tuple, x["route_cells"])) for x in d["active_routes"]}
    terms = {x["operation"]: len(x["terminals"]) for x in d["active_routes"]}
    ids = list(paths)
    incidence = Counter(v for s in paths.values() for v in s)
    hot = {v for v, count in incidence.items() if count > 1}
    require({tuple(p): f for p, f in d["overfull"]} == {v: incidence[v] for v in hot}, "overfull")
    c = {i: len(s & hot) for i, s in paths.items()}
    n = {i: sum(j != i and bool(s & z) for j, z in paths.items()) for i, s in paths.items()}
    length = {i: len(s) for i, s in paths.items()}
    eligible = [i for i in ids if c[i]]
    require(eligible == [x["operation"] for x in d["candidates"]] and len(eligible) >= 2
            and list(terms.values()) == sorted(terms.values()),
            "eligible order")
    for x in d["candidates"]:
        op = x["operation"]
        require((x["criticality"], x["conflict_count"], x["route_size"]) ==
                (levels[op], c[op], length[op]), "recorded K C L scores")
    score = {"O": {i: 0 for i in ids}, "C": c, "N": n, "L": length,
             "CL": {i: (c[i], length[i]) for i in ids}}
    maxima = {p: [i for i in eligible if x[i] == max(x[j] for j in eligible)]
              for p, x in score.items()}
    pick = {p: maxima[p][0] for p in POLICIES}
    disjoint = not set(maxima["C"]).intersection(maxima["N"])
    kind = "strict" if disjoint else "tie_split" if pick["C"] != pick["N"] else "agree"
    h = len(set.intersection(*paths.values()))
    overlaps = []
    for i, j in itertools.combinations(ids, 2):
        shared = paths[i] & paths[j]
        exclusive = sum(incidence[u] == 2 for u in shared)
        overlaps.append((i, j, len(shared), exclusive))
        if len(ids) == 3:
            k, = set(ids)-{i, j}
            require(c[i] + c[j] - c[k] == h+2*exclusive and
                    (c[i] + c[j] > c[k]) == bool(shared), "three-route identity")
    topology = {(0, 1, 1): "edge", (1, 1, 2): "p3", (2, 2, 2): "triangle"}.get(
        tuple(sorted(n.values())), "four" if len(ids) == 4 else "pair")
    if topology == "p3":
        center, = [i for i in ids if n[i] == 2]
        require(pick["C"] == pick["N"] == center and
                c[center] == sum(c[i] for i in ids if i != center), "P3 center")
    if topology in ("edge", "pair"):
        require(pick["O"] == pick["N"] == pick["C"] and pick["L"] == pick["CL"], "edge ties")
    if topology == "triangle":
        require(pick["N"] == pick["O"] and all(n[i] == 2 for i in ids), "triangle tie")
    return dict(step=d["step"], drop_index=d["drop_index"], state=d["common_state_id"],
                ids=ids, eligible=eligible, topology=topology, c=c, n=n, L=length,
                k={i: levels[i] for i in ids}, terminals=terms, maxima=maxima, pick=pick,
                chosen=d["chosen"], cn_kind=kind, intersections=overlaps, all_shared=h)


def initial(meta, raw, spec, role, first):
    d = raw["decisions"][0]
    ids = first["ids"]
    order = [role[i] for i in ids]
    require(first["step"] == first["drop_index"] == 0 and sorted(order) == list(range(spec["n"])),
            "first drop on all heads")
    signature = sha(compact([[role[x["operation"]], x["terminals"], x["route_cells"]]
                             for x in d["active_routes"]]).encode())
    require(signature == spec["signature"] and order == spec["order"] and
            spec["layout"] == meta["layout"] and first["topology"] == spec["topology"] == meta["topology"],
            f"{meta['pair_id']} E0 geometry or order mismatch")
    require(raw["factory"]["num_terminals"] == spec["ports"] == len(ids) and
            not raw["factory"]["unlimited"] and raw["factory"]["preparation_cycles"] == 1,
            "finite F1 port count")
    vec = {k: [first[k][i] for i in sorted(ids, key=role.get)]
           for k in ("c", "n", "L", "k", "terminals")}
    require((vec["c"], vec["n"], vec["L"], first["cn_kind"]) ==
            (spec["c"], spec["degree"], spec["L"], spec["cn_kind"]), "E0 score vector")
    require(all(role[first["pick"][p]] == spec["initial_"+p] for p in ("C", "N", "L")), "E0 choice")
    if len(ids) == 4:
        require(first["cn_kind"] == "strict", "four-port maxima not disjoint")
    cand = first["eligible"]
    return dict(signature=signature, order=order, **vec, cn_kind=first["cn_kind"],
                candidate_roles=[role[i] for i in cand],
                max_roles={p: [role[i] for i in first["maxima"][p]] for p in POLICIES},
                pick_roles={p: role[first["pick"][p]] for p in POLICIES},
                L_tie=int(len(first["maxima"]["L"]) > 1),
                C_tie=int(len(first["maxima"]["C"]) > 1),
                N_tie=int(len(first["maxima"]["N"]) > 1),
                terminals_equal=int(len({first["terminals"][i] for i in cand}) == 1),
                triple_shared=first["all_shared"] if len(ids) == 3 else None,
                overlaps=[[role[i], role[j], w, exclusive] for i, j, w, exclusive in first["intersections"]])


def analyse_run(meta, r, raw, spec, stream, checks):
    p = r["policy"]
    role, levels, tracks = chains(raw, spec, meta["mode"])
    length = raw["makespan"]
    commits = [[] for _ in range(length)]
    finish = {}
    for x in raw["schedule"]:
        op = x["operation"]
        require(op not in finish, "duplicate completion")
        finish[op] = x["step"]
        commits[x["step"]].append(op)
    require(set(finish) == set(levels) and all(commits), "missing completion or idle F1 step")
    all_scores = []
    path = {}
    for event in raw["decisions"]:
        d = scores(event, levels)
        require(d["chosen"] == d["pick"][p], "selected ID")
        t = d["step"]
        if d["drop_index"] > 0:
            require(t in path and path[t] == set(d["ids"]), "untracked replacement in final drop")
        path[t] = set(d["ids"])-{d["chosen"]}
        stream.write((compact(dict(pair_id=r["pair_id"], policy=p, **d))+"\n").encode())
        all_scores.append(d)
        checks["drops"] += 1
        if len(d["ids"]) == 3:
            checks["three_route_equations"] += 3
    require(all(set(commits[t]) == active for t, active in path.items()), "post-drop execution")
    first = all_scores[0]
    t0 = initial(meta, raw, spec, role, first)
    drops = [d["chosen"] for d in all_scores if d["step"] == 0]
    c0 = sorted(commits[0])
    require(drops[0] == int(r["first_drop"]) and c0 == sorted(json.loads(r["first_commit"]))
            and r["initial_signature"] == t0["signature"] and len(c0) == int(r["first_count"]),
            "step 0 mismatch against run index")
    if meta["topology"] in ("edge", "triangle"):
        require(len(c0) == (2 if meta["topology"] == "edge" else 1), "first step count")
    elif meta["topology"] == "p3" and p in ("C", "N", "CL"):
        require(len(c0) == 2 and spec["center"] not in [role[x] for x in c0], "P3 both leaves")
    info = dict(meta, policy=p, makespan=length, work=len(finish), throughput=len(finish)/length,
                first_drop=drops[0], dropped_ids=drops, dropped_roles=[role[i] for i in drops],
                executed_ids=c0, executed_roles=sorted(role[i] for i in c0), count=len(c0),
                first_drop_tie=int(len(first["maxima"][p])>1),
                schedule=[sorted(x) for x in commits], finished_by_role=[[finish[i] for i in seq] for seq in tracks],
                head_ids=[seq[0] for seq in tracks], head_K=t0["k"], last_ids=sorted(commits[-1]),
                total_drops=len(all_scores), max_commits=max(map(len, commits)),
                single_steps=sum(len(x)==1 for x in commits), strict_cn=sum(d["cn_kind"]=="strict" for d in all_scores),
                tie_split_cn=sum(d["cn_kind"]=="tie_split" for d in all_scores),
                raw_file=r["raw_file"], raw_sha256=r["raw_sha256"], run_id=raw["run_id"])
    checks["raw_verified"] += 1
    return info, t0, all_scores


def contrast(meta, a, b, paths, results):
    base, alt = results[a], results[b]
    require(base["work"] == alt["work"], "work mismatch")
    first = None
    for x, y in itertools.zip_longest(paths[a], paths[b]):
        require(x and y and x["state"] == y["state"] and x["ids"] == y["ids"] and
                x["pick"] == y["pick"], "common decision prefix")
        if x["chosen"] != y["chosen"]:
            first = x
            break
    sx, sy = base["schedule"], alt["schedule"]
    tx = next((t for t, (x, y) in enumerate(itertools.zip_longest(sx, sy)) if x != y), None)
    delta = base["makespan"] - alt["makespan"]
    require(tx is None or (first and first["step"] <= tx), "pre-choice execution difference")
    require(tx is not None or delta == 0, "identical execution mismatch")
    return dict(meta, baseline=a, variant=b, contrast=f"{a}_to_{b}",
                T_base=base["makespan"], T_variant=alt["makespan"], gain=delta,
                gain_pct=100*delta/base["makespan"],
                throughput_delta=alt["throughput"]-base["throughput"],
                first_drop_base=base["first_drop"], first_drop_variant=alt["first_drop"],
                first_pick_changed=int(base["first_drop"]!=alt["first_drop"]),
                first_ids_changed=int(sx[0]!=sy[0]), first_count_delta=alt["count"]-base["count"],
                t_drop=first["step"] if first else None, t_exec=tx,
                drop_index=first["drop_index"] if first else None,
                first_state_id=first["state"] if first else None,
                first_cn_kind=first["cn_kind"] if first and (a,b)==("C","N") else None,
                initial_tie_base=base["first_drop_tie"], initial_tie_variant=alt["first_drop_tie"])


def aggregate(topology, mode, layout, name, rows):
    gains = [r["gain"] for r in rows]
    require(len(rows) == (12 if layout=="all" else 6) * (3 if mode=="all" else 1), "contrast cells")
    return dict(block=rows[0]["block"], topology=topology, mode=mode, layout=layout, contrast=name,
                conditions=len(rows), unique_geometries=len({x["template"] for x in rows}),
                first_pick_changed=sum(x["first_pick_changed"] for x in rows),
                first_ids_changed=sum(x["first_ids_changed"] for x in rows),
                more_first=sum(x["first_count_delta"] > 0 for x in rows),
                same_first=sum(x["first_count_delta"] == 0 for x in rows),
                fewer_first=sum(x["first_count_delta"] < 0 for x in rows),
                ever_changed=sum(x["t_drop"] is not None for x in rows),
                first_strict=sum(x["first_cn_kind"]=="strict" for x in rows),
                first_tie_split=sum(x["first_cn_kind"]=="tie_split" for x in rows),
                win=sum(y>0 for y in gains), tie=gains.count(0), loss=sum(y<0 for y in gains),
                mean_gain=statistics.mean(gains), median_gain=statistics.median(gains),
                min_gain=min(gains), max_gain=max(gains),
                mean_gain_pct=statistics.mean(x["gain_pct"] for x in rows),
                mean_throughput_delta=statistics.mean(x["throughput_delta"] for x in rows),
                more_first_no_gain=sum(x["first_count_delta"]>0 and x["gain"]<=0 for x in rows),
                same_first_diff_time=sum(x["first_count_delta"]==0 and x["gain"]!=0 for x in rows),
                initial_tie_base=sum(x["initial_tie_base"] for x in rows),
                initial_tie_variant=sum(x["initial_tie_variant"] for x in rows))


def examples(rows, runs, templates):
    """Choose strictly signed extrema separately inside each topology and contrast."""
    by_run = {(r["pair_id"], r["policy"]): r for r in runs}
    picks = []
    for topology in SHAPES:
        for a, b in MAIN:
            selections = [r for r in rows if (r["topology"], r["baseline"], r["variant"]) ==
                          (topology, a, b)]
            for label, match in (
                    ("최대 단축", lambda r: r["gain"] > 0),
                    ("최대 악화", lambda r: r["gain"] < 0),
                    ("첫 완료 수 증가 후 동률", lambda r: r["first_count_delta"]>0 and r["gain"]==0),
                    ("첫 완료 수 동일 후 시간 차이", lambda r: r["first_count_delta"]==0 and r["gain"]!=0)):
                valid = [r for r in selections if match(r)]
                if valid:
                    x = min(valid, key=lambda r: (-abs(r["gain"]), r["template"], MODES.index(r["mode"])))
                    picks.append(dict(basis=label, comparison=x, geometry=templates[x["template"]],
                                      baseline=by_run[x["pair_id"],a], variant=by_run[x["pair_id"],b]))
    return picks


def figure(summary):
    """All modes share their first-step image. Each strip counts 12 geometries."""
    with tempfile.TemporaryDirectory() as tmp:
        os.environ.setdefault("MPLCONFIGDIR", tmp)
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        from matplotlib.patches import Rectangle
        plt.rcParams.update({"font.family":"DejaVu Sans", "pdf.fonttype":42,
                             "text.color":"#18364B", "axes.facecolor":"white"})
        lookup = {(r["topology"], r["mode"], r["contrast"]): r for r in summary
                  if r["layout"]=="all"}
        fig = plt.figure(figsize=(13.2, 8.5))
        ax = fig.add_axes([0, 0, 1, 1])
        ax.set_xlim(0, 1320)
        ax.set_ylim(850, 0)
        ax.axis("off")
        def label(x, y, s, size=11, bold=False, color="#18364B", center=False):
            ax.text(x, y, s, fontsize=size, va="center", ha="center" if center else "left",
                    color=color, fontweight="bold" if bold else "normal")
        colors = ("#086F6B", "#DDE6EA", "#B44A32")
        label(42,42,"First-step parallelism and final completion time",21,True)
        label(42,79,"Each strip counts 12 head geometries. The policy on the right of the arrow is the one being evaluated.",11)
        for x, key, color in zip([42, 283, 424], ("More done / faster", "Equal", "Fewer done / slower"), colors):
            ax.add_patch(Rectangle((x,104),17,17,facecolor=color))
            label(x+26,112,key,10)
        label(41,161,"Initial conflict",11,True)
        label(239,161,"Policy",11,True)
        starts = [345, 598, 838, 1078]
        label(445,152,"Completed in step 0",11,True,center=True)
        label(445,177,"All three modes",10,center=True)
        label(938,145,"Total steps to finish",11,True,center=True)
        for x, name in zip(starts[1:],("Heads only","Single-wire tails","Repeated heads")):
            label(x+100,176,name,10,center=True)
        ax.plot([40,1279],[196,196],lw=1,color="#7895A4")
        ax.plot([571,571],[138,751],lw=0.9,color="#A4BAC2")
        for i, (shape, shape_name) in enumerate(zip(SHAPES, ("One edge", "Path (P3)", "Triangle", "Four routes"))):
            y0 = 222+i*139
            label(42,y0+25,shape_name,12,True)
            label(42,y0+53,"E2-A    3 ports" if i<3 else "E2-B    4 ports",10,color="#4C7185")
            for j, (a, b) in enumerate(MAIN):
                y = y0+j*39
                label(238,y, a+" → "+b, 11,True)
                for x, mode in zip(starts, ("first", *MODES)):
                    key = f"{a}_to_{b}"
                    if mode == "first":
                        fields = ("more_first", "same_first", "fewer_first")
                        values = {tuple(lookup[shape,m,key][k] for k in fields) for m in MODES}
                        require(len(values)==1, "first execution differs across modes")
                        nums, = values
                    else:
                        nums = tuple(lookup[shape,mode,key][k] for k in ("win","tie","loss"))
                    require(sum(nums)==12, "chart denominator")
                    for idx, count in enumerate(nums):
                        if not count:
                            continue
                        w = 200*count/12
                        ax.add_patch(Rectangle((x,y-13),w,26,facecolor=colors[idx],
                                               edgecolor="white",linewidth=0.6))
                        label(x+w/2,y,str(count),9,True,"#18364B" if idx==1 else "white",True)
                        x += w
            ax.plot([40,1279],[y0+113,y0+113],lw=1.0 if i==2 else .65,
                    color="#7895A4" if i in (2,3) else "#D1DEE3")
        label(42,782,"O = original candidate order      C = congested cells      L = route size      CL = C then L      N = conflicting routes",10)
        label(42,813,"F1 supply. Each chain has 1 operation in heads-only mode and 6 in each other mode. The same 12 geometries recur within each row.",9.5,color="#4C7185")
        fig.savefig(OUT/"choices_vs_time.png", dpi=195)
        fig.savefig(OUT/"choices_vs_time.pdf", metadata={"CreationDate":None,"ModDate":None})
        plt.close(fig)


def process(rows, selected, stream):
    inputs = defaultdict(dict)
    for row in rows:
        if row["block"] in ("E2A","E2B"):
            px = row["policy"]
            policies = inputs[row["pair_id"]]
            require(px in POLICIES and px not in policies, "unexpected or duplicate policy")
            policies[px] = row
    require(len(inputs)==144, f"expected 144 E2 inputs, found {len(inputs)}")
    checks, templates, runs, contrasts = Counter(), {}, [], []
    coverage = Counter()
    for pair in sorted(inputs):
        refs = inputs[pair]
        require(set(refs) == set(POLICIES), "incomplete policy set")
        meta = {k: refs["O"][k] for k in META}
        label, topology = meta["template"], meta["topology"]
        require(all(all(r[k] == v for k,v in meta.items()) for r in refs.values()), "metadata")
        require(topology in SHAPES and meta["block"] == ("E2B" if topology == "four" else "E2A")
                and meta["mode"] in MODES and meta["supply"] == "F1", "E2 protocol")
        coverage[label,meta["mode"]] += 1
        spec = selected[label]
        results, paths = {}, {}
        same = None
        for p in POLICIES:
            raw = read_run(refs[p])
            identity = (raw["identity"], raw["operations"], raw["decisions"][0]["common_state_id"])
            if same is None:
                same = identity
            require(identity == same, f"{pair} common input and first state")
            info, initial_geometry, events = analyse_run(meta, refs[p], raw, spec, stream, checks)
            geom = {**{k: meta[k] for k in ("block","template","topology","layout","supply")},
                    "heads":spec["heads"], **initial_geometry}
            del geom["k"]  # chain length changes by design; available in runs.csv
            require(templates.setdefault(label, geom) == geom, f"{pair} changed order/geometry")
            results[p], paths[p] = info, events
            runs.append(info)
        for a,b in COMPARISONS:
            contrasts.append(contrast(meta, a, b, paths, results))
    require(coverage == Counter((s,m) for s in selected for m in MODES), "geometry x mode coverage")
    require(len({r["run_id"] for r in runs}) == len(runs) == 720, "run IDs")
    for label in selected:
        for p in POLICIES:
            variants = [r for r in runs if r["template"] == label and r["policy"] == p]
            require(len({(tuple(r["dropped_roles"]),tuple(r["executed_roles"])) for r in variants}) == 1,
                    f"{label} inconsistent first-step schedule across modes")
            templates[label][p+"_dropped_roles"] = variants[0]["dropped_roles"]
            templates[label][p+"_executed_roles"] = variants[0]["executed_roles"]
            for item in variants:
                templates[label][p+"_T_"+item["mode"]] = item["makespan"]
    return checks, templates, runs, contrasts


def main():
    selected_path = ROOT/"e0/selected.json"
    selected = {x["id"]: x for x in json.loads(selected_path.read_bytes()) if x["topology"] in SHAPES}
    grid = json.loads((ROOT/"grid.json").read_bytes())
    require(grid["sources"][str(selected_path)] == sha(selected_path.read_bytes()), "E0 checksum")
    cohort = {x["pair_id"]: x for x in grid["cases"] if x["block"] in ("E2A","E2B")}
    require(len(cohort) == 144, "frozen E2 grid")
    require(Counter((x["topology"],x["layout"]) for x in selected.values()) ==
            Counter({(s,l):6 for s in SHAPES for l in ("compact","spaced")}), "E0 sample size")
    with (ROOT/"runs.csv").open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        if r["block"] in ("E2A", "E2B"):
            require(all(cohort[r["pair_id"]][k] == r[k] for k in META), "grid and trace metadata")
    OUT.mkdir(exist_ok=True)
    tmp = OUT/"drop_scores.jsonl.gz.tmp"
    with tmp.open("wb") as handle, gzip.GzipFile(filename="",fileobj=handle,mode="wb",
                                                compresslevel=5,mtime=0) as stream:
        checks, templates, runs, contrasts = process(rows, selected, stream)
    tmp.replace(OUT/"drop_scores.jsonl.gz")
    summary = []
    for s,m,l,(a,b) in itertools.product(SHAPES, (*MODES,"all"), ("all","compact","spaced"), COMPARISONS):
        name = f"{a}_to_{b}"
        part = [x for x in contrasts if x["topology"] == s and x["contrast"] == name and
                (x["mode"] == m or m=="all") and (x["layout"] == l or l=="all")]
        summary.append(aggregate(s,m,l,name,part))
    for filename, records in (("templates.csv",list(templates.values())),("runs.csv",runs),
                              ("summary.csv",summary),("contrasts.csv",contrasts)):
        table(filename, records)
    record("examples.json",examples(contrasts, runs, templates))
    primary = [r for r in summary if r["layout"]=="all" and r["mode"]!="all" and
               r["contrast"] in [f"{a}_to_{b}" for a,b in MAIN]]
    for r in primary:
        print(r["topology"],r["mode"],r["contrast"],"more/same/fewer",
              (r["more_first"],r["same_first"],r["fewer_first"]), "win/tie/loss",
              (r["win"],r["tie"],r["loss"]), "mean",round(r["mean_gain"],3))
    figure(summary)
    info = dict(passed=True, **checks, templates=len(templates), input_conditions=len(runs)//5,
                strict_four_port_geometries=sum(t["cn_kind"]=="strict" and t["block"]=="E2B"
                                                  for t in templates.values()),
                script_sha256=sha(Path(__file__).read_bytes()),
                sources={str(f):sha(f.read_bytes()) for f in (ROOT/"runs.csv",selected_path,ROOT/"grid.json")},
                outputs={f.name:sha(f.read_bytes()) for f in sorted(OUT.iterdir())
                         if f.is_file() and f.name!="checks.json" and not f.name.startswith(".")})
    info["해석"] = [
        "E2-A는 한 간선, P3, 삼각형을 따로 비교한다. E2-B의 4포트 구조는 세 구조와 합산하지 않았다.",
        "각 행에서 오른쪽 정책의 이득은 왼쪽 종료 시간에서 오른쪽 종료 시간을 뺀 값이다. C_to_N은 양수일 때 N이 더 빠르다.",
        "첫 완료 수는 step 0에서 여러 번의 drop을 모두 끝낸 후 확정한 연산의 수다. 첫 drop의 지목 대상과 완료 ID 집합을 구분했다.",
        "처리량은 전체 연산 수를 전체 step 수로 나눴다. 같은 입력에서는 종료 시간의 역수에 비례한다.",
        "one은 머리만, tail은 단일 wire 꼬리, repeat는 머리의 지지집합 반복이다. 세 모드에 같은 12개 배치를 사용했다.",
        "각 점수 벡터는 머리 역할 순서다. order는 실제 후보 정렬을 반영한 활성 경로의 순서이며 head_ids는 역할별 PCB 연산 ID다.",
        "최대 C·N 집합이 서로소이면 strict, 교집합이 있어도 동률 순서 때문에 선택이 다르면 tie_split이다.",
        "사례는 구조와 비교별로 관측된 부호 안에서 절대 step 차이가 가장 큰 것을 골랐다. 동률은 template, one·tail·repeat 순서로 풀었다.",
    ]
    record("checks.json", info)


if __name__ == "__main__":
    main()
