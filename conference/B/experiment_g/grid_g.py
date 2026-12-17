"""G0. Rebuild the frozen source-event index from F, without invoking Harvest.

Run from conference/B after sourcing experiment_g/env.sh. Only main() writes.
"""
import gzip
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

from common_f import F, digest, read, rows, save, sha, table, check


G = F.parent/"G"
MATCHED = F.parent/"E/e3_tail/matched.csv"
INVENTORY = "43ae4db5343c405f7eba918e14ac3eac2051ad61a13cc6788552dd649bf4cbaa"
EXPECTED = {  # conditions, any target, two or more targets, all target events
    "D-F1": (160,122,107,1996), "NEW-F1": (160,118,95,2060),
    "E3-F1": (624,393,309,1671), "E3t-F1": (120,120,9,143),
    "D-F2": (160,3,0,3), "NEW-F2": (160,1,0,1), "E3-F2": (624,276,0,276),
}
FIRST = {  # strict positive gap, tied gap, total events
    ("D","qaoa"): (68,12,1899), ("D","harvest_random"): (34,8,97),
    ("NEW","qaoa"): (71,9,1996), ("NEW","harvest_random"): (27,11,64),
}


def signed(path, field):
    body = read(path)
    check(body[field] == digest({k:v for k,v in body.items() if k!=field}), str(path))
    return body


def sources():
    inv = signed(F/"manifest.json", "inventory_id")
    check(inv["inventory_id"] == INVENTORY, "unexpected F inventory")
    for path, expected in inv["files"].items():
        check(sha(path) == expected, f"F inventory mismatch: {path}")
    audit = read(F/"audit.json")
    check(audit["passed"] and audit["conditions"] == 2008 and audit["plan_sha256"] == inv["plan"],
          "F audit")
    for name in ("runs.csv","opportunities.csv","prior_grid.json","new_grid.json"):
        path = F/name
        check(sha(path) == audit["sources"][str(path)], f"F audit mismatch: {name}")
    cases = []
    for stage in ("prior","new"):
        index = signed(F/(stage+"_grid.json"), "grid_id")
        m = signed(F/stage/"manifest.json", "manifest_id")
        check(m["grid_id"]==index["grid_id"] and m["manifest_id"]==inv["stages"][stage]
              and m["cases"]==index["cases"], f"{stage} grid")
        cases.extend(index["cases"])
    links = [r for r in rows(F/"runs.csv") if r["policy"]=="KCL-P3"]
    reference = {r["pair_id"]:r for r in links}
    check(len(links)==len(reference)==len({r["run_id"] for r in links})==len(cases)==2008 and
          reference.keys()=={c["pair_id"] for c in cases}, "incomplete KCL-P3 panel")
    opportunities = defaultdict(dict)
    for r in rows(F/"opportunities.csv"):
        if r["policy"]!="KCL-P3":
            continue
        pid, idx = r["pair_id"], int(r["idx"])
        check(pid in reference and idx not in opportunities[pid], "invalid opportunity linkage")
        opportunities[pid][idx] = r
    return cases, reference, opportunities, inv["stages"]


def classify(d, levels):
    """Independently apply KCL twice, using stable active order. No observed target labels."""
    if d["drop_index"] or len(d["active_routes"]) != 3:
        return None
    paths = {x["operation"]: set(map(tuple,x["route_cells"])) for x in d["active_routes"]}
    degree = {i:sum(i!=j and bool(a&b) for j,b in paths.items()) for i,a in paths.items()}
    if sorted(degree.values()) != [1,1,2]:
        return None
    center = max(degree,key=degree.get)
    leaves = [x for x in paths if x!=center]
    def score(active):
        uses = Counter(cell for i in active for cell in paths[i])
        return {i:(-levels[i],sum(uses[p]>1 for p in paths[i]),len(paths[i])) for i in active}
    keys = score(paths)
    check(list(paths)==[x["operation"] for x in d["candidates"]] and
          all(keys[x["operation"]]==(-x["criticality"],x["conflict_count"],x["route_size"])
              for x in d["candidates"]), "candidate order or KCL score")
    first = max(keys,key=keys.get)
    second = None
    if first != center:
        residual = score([x for x in paths if x!=first])
        check(len({v[1] for v in residual.values()})==1, "P3 residual C tie")
        second = max(residual,key=residual.get)
    # If KCL would drop leaf then center, F's repeat rule actually drops center first.
    target = first in leaves and second in leaves
    gap = levels[center]-max(levels[x] for x in leaves)
    check(not target or gap>=0, "center shorter than surviving leaf")
    return dict(center=center, leaves=leaves, gap=gap, first=first, second=second, target=target,
                scores=[[i, -x[0], x[1], x[2]] for i,x in keys.items()])


def extract(case, link, opportunities, stages):
    pid = case["pair_id"]
    stage = "new" if case["block"]=="NEW" else "prior"
    check(link["manifest_id"]==stages[stage] and link["source"]==stage and
          link["run_id"]==digest([stages[stage],stage,pid,"KCL-P3",0])[:24] and
          all(link[k]==str(case[k]) for k in ("block","layout","supply","family","instance")) and
          sha(case["input"])==case["identity"]["input_sha256"]==link["input_sha256"], f"source {pid}")
    blob = Path(link["raw_file"]).read_bytes()
    check(hashlib.sha256(blob).hexdigest()==link["raw_sha256"], f"raw hash {pid}")
    raw = json.loads(gzip.decompress(blob))
    check(raw["status"]==link["status"]=="complete" and raw["completed"] and
          raw["pair_id"]==pid and raw["policy"]=="KCL-P3" and raw["run_id"]==link["run_id"]
          and raw["identity"]==case["identity"] and raw["makespan"]==int(link["makespan"]) and
          len(raw["decisions"])==int(link["defers"]), f"raw identity {pid}")
    levels = {}
    for op in reversed(raw["operations"]):
        i = op["id"]
        levels.setdefault(i,1)
        for parent in op["predecessors"]:
            levels[parent] = max(levels.get(parent,1),levels[i]+1)
    check(levels=={int(k):v for k,v in raw["criticalities"].items()}, "K reconstruction")
    done, drops = defaultdict(list), defaultdict(list)
    for row in raw["schedule"]:
        done[row["step"]].append(row["operation"])
    for d in raw["decisions"]:
        drops[d["step"]].append(d["chosen"])
    found, seen = [], set()
    p3_first = None
    corrected = 0
    for j,d in enumerate(raw["decisions"]):
        pred = classify(d,levels)
        if pred is None:
            continue
        if p3_first is None:
            p3_first = j
        seen.add(j)
        t, state = d["step"], d["common_state_id"]
        center, leaves = pred["center"], pred["leaves"]
        rec = opportunities[j]
        fired = pred["second"] == center
        expected_drops = [pred["first"],pred["second"]] if pred["target"] else [center]
        expected_commit = {center} if pred["target"] else set(leaves)
        check(set(done[t])==expected_commit and len(done[t])==len(expected_commit) and
              drops[t]==expected_drops and d["criticality"]==pred["first"], f"KCL-P3 decision {pid}/{j}")
        check(int(rec["step"])==t and rec["state"]==state and int(rec["center"])==center and
              json.loads(rec["leaves"])==leaves and json.loads(rec["commit"])==done[t] and
              int(rec["first"])==pred["first"] and int(rec["actual"])==d["chosen"] and
              (int(rec["second"]) if rec["second"] else None)==pred["second"] and
              int(rec["eligible"])==int(rec["applied"])==int(fired) and
              int(rec["count"])==corrected+int(fired), f"opportunity {pid}/{j}")
        if pred["target"]:
            check(case["cooldown"]!=2 or j==0, "F2 target after first drop")
            eid = digest([pid, link["run_id"], t, j, state])
            found.append(dict(event_id=eid,source_run_id=link["run_id"],step=t,idx=j,state=state,
                              center=center,leaves=leaves,gap=pred["gap"],scores=pred["scores"],
                              baseline_drops=expected_drops,baseline_commit=[center],
                              corrections_before=corrected,first_p3=(j==p3_first),ordinal=len(found)+1))
        corrected += int(fired)
    check(seen==set(opportunities) and len(seen)==int(link["p3"]) and
          corrected==int(link["corrections"]), f"event coverage {pid}")
    return found


def pilots(cases, events):
    bench = {("D",103200,"compact","F1"):[11,21], ("D",203200,"compact","F1"):[8],
             ("D",203201,"spaced","F1"):[], ("D",103210,"compact","F2"):[2],
             ("D",203207,"spaced","F2"):[8], ("NEW",204031,"compact","F2"):[6]}
    selected = {c["pair_id"]:bench[k] for c in cases
                if (k:=(c["block"],c.get("seed"),c["layout"],c["supply"])) in bench}
    check(len(selected)==6, "pilot benchmark rows")
    selected.update({"E3-c3_0010-d3d91b35e6e713":[5],"E3-c3_0004-49f4c3b32ea3d5":[0]})
    pairs = [r for r in rows(MATCHED) if r["template"]=="c3_0004" and r["metric"]=="P1"
             and r["both_strict"]=="1"]
    check(len(pairs)==3 and {int(r["a"]) for r in pairs}=={7,9,11}, "strict E3t pairs")
    for r in pairs:
        for mode in ("parallel","serial"):
            selected[r[mode+"_id"]] = [0]
    check(len(selected)==14, "pilot input count")
    targets = []
    for pid, steps in selected.items():
        seq = events[pid]
        check([e["step"] for e in seq[:len(steps)]]==steps and bool(seq)==bool(steps),
              f"pilot events {pid}")
        targets.extend(e["event_id"] for e in seq[:len(steps)])
    anchor = events["qaoa-32-s103200-compact-F1-080727c24e91"]
    check([(x["idx"], x["center"], set(x["leaves"]), x["corrections_before"]) for x in anchor[:2]]==
          [(4,24,{17,21},0),(15,23,{49,53},1)] and len(set(targets))==14,"pilot anchors")
    return list(selected), targets


def build():
    cases, ref, op, stages = sources()
    events, counts, gaps, flat = {}, defaultdict(list), defaultdict(list), []
    for c in cases:
        pid = c["pair_id"]
        seq = extract(c, ref[pid], op[pid], stages)
        events[pid] = seq
        counts[c["block"]+"-"+c["supply"]].append(len(seq))
        if c["block"] in ("D","NEW") and c["supply"]=="F1" and seq:
            gaps[c["block"],c["family"]].append((seq[0]["gap"],len(seq),seq[0]["first_p3"]))
        for e in seq:
            flat.append(dict(pair_id=pid,block=c["block"],supply=c["supply"],**e))
    summary = {k:(len(ns),sum(x>0 for x in ns),sum(x>1 for x in ns),sum(ns)) for k,ns in counts.items()}
    check(summary==EXPECTED, f"G source counts {summary}")
    for key, g in gaps.items():
        check((sum(x>0 for x,n,f in g),sum(x==0 for x,n,f in g),sum(n for x,n,f in g))==FIRST[key],
              f"first gap strata {key}")
    check(gaps.keys()==FIRST.keys() and sum(f for g in gaps.values() for x,n,f in g)==94 and
          len(flat)==len({e["event_id"] for e in flat})==6150 and
          sum(bool(v) for v in events.values())==1033 and sum(len(v)>1 for v in events.values())==520,
          "first vs later targets")
    pilot_cases, pilot_events = pilots(cases,events)
    body = dict(cases=cases,events=events,pilot_cases=pilot_cases,pilot_events=pilot_events,
                summary=summary,source_inventory_id=INVENTORY,
                sources={str(p):sha(p) for p in (F/"manifest.json",F/"audit.json",F/"prior_grid.json",
                        F/"new_grid.json",F/"runs.csv",F/"opportunities.csv",MATCHED,Path("experiment_g/grid_g.py"))})
    return body, flat, list(ref.values())


def main():
    out = [G/"grid.json", G/"source_events.csv", G/"reference_links.csv"]
    check(not any(p.exists() for p in out), "G index exists")
    body, flat, links = build()
    G.mkdir(parents=True,exist_ok=True)
    table(out[1],flat)
    table(out[2],links)
    body.update(events_sha256=sha(out[1]),reference_sha256=sha(out[2]))
    save(out[0],dict(body,grid_id=digest(body)))
    print("G source index",len(links),"cases",len(flat),"events",digest(body),flush=True)


if __name__ == "__main__":
    main()
