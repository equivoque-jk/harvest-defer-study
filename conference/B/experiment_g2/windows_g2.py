"""G2 §5.4. Read only validated complete schedules to explain the paired outcomes.

From conference/B run source experiment_g/env.sh then
.venv/bin/python -B experiment_g2/windows_g2.py --workers 4
"""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from math import fsum, isclose
from pathlib import Path

from common_f import BASE, check, digest, rawrow, read, rows, save, sha, table
from cases_g import trajectory, state_records

G = BASE / "G"
MAIN = BASE / "G2/main"
OUT = BASE / "G2/cases"
FIXED = (103200, 104021)
ARMS = ("A", "BC")
DIRECTIONS = ("BC", "tie", "A")


def direction(value):
    return "BC" if value > 0 else "A" if value < 0 else "tie"


def by_key(data, keys):
    keymap = {tuple(d[k] for k in keys):d for d in data}
    check(len(keymap) == len(data), f"Duplicate keys {keys}")
    return keymap


def checked_index(path, arm):
    report = read(path / "validation.json")
    check(report["passed"], f"Unvalidated stage {path}")
    if report.get("index_sha256"):
        check(sha(path / "runs.csv") == report["index_sha256"], f"Index changed {path}")
    data = rows(path / "runs.csv")
    check(all(r["arm"] == arm and r["status"] == "complete"
              and int(r["interventions"]) == int(arm == "BC")
              and r["manifest_id"] == report.get("manifest_id", r["manifest_id"])
              for r in data), f"Incomplete index {path}")
    check(len(set(r["run_id"] for r in data)) == len(data), "Duplicate run")
    return data


def jobs():
    grid = read(G / "grid.json")
    check(grid["grid_id"] == digest({k:v for k,v in grid.items() if k != "grid_id"}), "Grid hash")
    eligible = [p for p in rows(G / "pairs.csv") if p["family"] == "qaoa"
                and p["supply"] == "F1" and p["block"] in ("D", "NEW")]
    check(len(eligible) == 160 == len({p["pair_id"] for p in eligible}), "QAOA F1 cohort")
    a = by_key(checked_index(G / "G0", "A"), ("pair_id",))
    bc = by_key(checked_index(MAIN, "BC"), ("pair_id", "event_id"))
    div = by_key(rows(MAIN / "divergence.csv"), ("pair_id", "event_id"))
    keys = {(p["pair_id"], t["event_id"]) for p in eligible for t in grid["events"][p["pair_id"]][1:]}
    check(len(keys) == 3735 and set(div) == set(bc) == keys, "Incomplete post-first records")
    for p in sorted(eligible, key=lambda r:r["pair_id"]):
        pid = p["pair_id"]
        anchor = a[(pid,)]
        seq = grid["events"][pid]
        check(len(seq) == int(p["n_events"]) and seq[0]["event_id"] == p["event_id"]
              and anchor["run_id"] == p["baseline_run_id"], f"Wrong first record {pid}")
        group = []
        for ordinal, t in enumerate(seq[1:], 2):
            key = (pid, t["event_id"])
            b, d = bc[key], div[key]
            check(t["ordinal"] == ordinal and b["run_id"] == d["alternative_run_id"]
                  and anchor["run_id"] == b["baseline_run_id"] == d["baseline_run_id"]
                  and b["source_run_id"] == t["source_run_id"] == anchor["source_run_id"]
                  and t["state"] == d["common_state_id"]
                  and int(b["makespan"]) == int(d["T_BC"])
                  and int(anchor["makespan"]) == int(d["T_A"]) == int(p["T_A"])
                  and int(d["Y"]) == int(d["T_A"]) - int(d["T_BC"]), f"Wrong linkage {key}")
            group.append((t,b))
        yield p, anchor, group


def timeline(z):
    seq = trajectory(z, 0)
    stats = {p["step"]:p["stats"] for p in z["packing"]}
    for s in seq:
        d = stats.get(s["step"], {})
        s["reroutes"] = d.get("reroutes", 0)
        s["drops"] = len(s["deferred"])
        check(s["drops"] == d.get("dropped", 0), "Drop mismatch")
    check(sum(s["reroutes"] for s in seq) == z["reroutes"], "Reroute total")
    return seq


def slice_step(seq, t, offset):
    k = t + offset
    if k >= len(seq):
        return dict(step=k, offset=offset, observed=0, cumulative=seq[-1]["cumulative"])
    return {**seq[k], "offset":offset, "observed":1}


def inspect(p, a, b, seq_a, t):
    """A clock tick k is observed iff 0 <= k < makespan. Afterward only totals persist."""
    start, j = t["step"], t["ordinal"]
    check(a["pair_id"] == b["pair_id"] == p["pair_id"] and a["identity"] == b["identity"]
          and a["arm"] == "A" and b["arm"] == "BC" and b["event_id"] == t["event_id"]
          and b["g"]["interventions"] == 1 and a["g"]["interventions"] == 0,
          f"Arm mismatch {t['event_id']}")
    paths = state_records(a,b,t)
    seq_b = timeline(b)
    check(seq_a[:start] == seq_b[:start], "Pre-intervention service")
    u,v = seq_a[start],seq_b[start]
    check(u["committed"] == [t["center"]] and u["deferred"] == t["baseline_drops"]
          and set(v["committed"]) == set(t["leaves"]) and v["deferred"] == [t["center"]]
          and u["reserved"] == v["reserved"] and v["cumulative"] == u["cumulative"] + 1
          and seq_a[-1]["cumulative"] == seq_b[-1]["cumulative"], "Unexpected action or work")
    key = dict(pair_id=p["pair_id"], event_id=t["event_id"], ordinal=j)
    y = a["makespan"] - b["makespan"]
    row = dict(key, block=p["block"], instance=p["instance"], width=int(p["width"]),
               seed=int(p["seed"]), layout=p["layout"], n_events=int(p["n_events"]),
               step=start, idx=t["idx"], center=t["center"], leaves=t["leaves"],
               g=t["gap"], c_A=next(x["c"] for x in paths if x["role"] == "A"),
               baseline_run_id=a["run_id"], alternative_run_id=b["run_id"],
               T_A=a["makespan"], T_BC=b["makespan"], Y=y, winner=direction(y))
    detailed = []
    for k in range(6):
        x,z = slice_step(seq_a,start,k),slice_step(seq_b,start,k)
        delta = z["cumulative"] - x["cumulative"]
        row[f"delta_{k}"] = delta
        for arm,s in zip(ARMS,(x,z)):
            detailed.append(dict(key, arm=arm, **s, BC_minus_A_count=delta))
    for arm, seq in zip(ARMS,(seq_a,seq_b)):
        row[f"{arm}_observed_steps"] = min(len(seq)-start,6)
    return row, detailed, paths


def process(job):
    p, r, targets = job
    a = rawrow(r)
    seq = timeline(a)
    return [inspect(p, a, rawrow(b), seq, t) for t,b in targets]


def crosstab(records, label):
    """Normalize equal-condition masses within each population, then each lead category."""
    size = Counter(r["pair_id"] for r in records)
    check(all(size[r["pair_id"]] + 1 == r["n_events"] for r in records), "Partial records")
    result, totals = [], []
    for k in (1,5):
        groups = defaultdict(list)
        for r in records:
            groups[direction(r[f"delta_{k}"]), r["winner"]].append(1.0 / (len(size) * size[r["pair_id"]]))
        check(isclose(fsum(x for v in groups.values() for x in v), 1.0), "Weights")
        for lead in DIRECTIONS:
            count = sum(len(groups[lead,w]) for w in DIRECTIONS)
            mass = fsum(x for w in DIRECTIONS for x in groups[lead,w])
            base = dict(block=label, offset=k, lead=lead, events=len(records), conditions=len(size))
            totals.append(dict(base, n=count, raw_share=count/len(records), equal_pair_share=mass))
            for winner in DIRECTIONS:
                cohort = groups[lead,winner]
                amount = fsum(cohort)
                result.append(dict(base, winner=winner, n=len(cohort), lead_n=count,
                                   raw_joint=len(cohort)/len(records), equal_pair_joint=amount,
                                   raw_given_lead=len(cohort)/count if count else None,
                                   equal_pair_given_lead=amount/mass if mass else None))
    return totals,result


def selected(records):
    """Return slots, including empty slots and overlaps, independently of outcome frequencies."""
    fixed, blocks = [], defaultdict(list)
    for r in records:
        blocks[r["block"]].append(r)
        if r["seed"] in FIXED and r["layout"] == "compact":
            m = r["n_events"]
            if r["ordinal"] in (2,m//2+1,m):
                fixed.append((f"fixed_{r['seed']}_{r['ordinal']}",r))
    fixed.sort(key=lambda kv:(kv[1]["seed"],kv[1]["ordinal"]))
    check(len(fixed) == 6, "Missing fixed selections")
    def extreme(seq, sign):
        candidates = [r for r in seq if sign*r["Y"] > 0]
        return min(candidates, key=lambda r:(-sign*r["Y"],r["pair_id"],r["ordinal"]), default=None)
    yield from fixed
    for block in ("D","NEW"):
        sample = blocks[block]
        yield block+"_gain", extreme(sample,1)
        yield block+"_loss", extreme(sample,-1)
        per_pair = defaultdict(list)
        for r in sample:
            per_pair[r["pair_id"]].append(r)
        switches = []
        for pid, group in per_pair.items():
            hi,lo = extreme(group,1),extreme(group,-1)
            if hi and lo:
                switches.append((hi["Y"]-lo["Y"],pid,hi,lo))
        _,_,hi,lo = min(switches,key=lambda x:(-x[0],x[1]),default=(None,)*4)
        yield block+"_switch_gain",hi
        yield block+"_switch_loss",lo


def main(workers):
    prepared = list(jobs())
    records, windows, paths = [], {}, {}
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for cluster in pool.map(process,prepared):
            for r, steps, routes in cluster:
                event = r["event_id"]
                check(event not in windows, "Duplicate event")
                records.append(r)
                windows[event] = steps
                paths[event] = routes
    check(len(records) == 3735 and sum(map(len,windows.values())) == 3735*12, "Window dimensions")
    leads, cells = [], []
    for label in ("ALL","D","NEW"):
        sample = [r for r in records if label == "ALL" or r["block"] == label]
        marginal,joint = crosstab(sample,label)
        leads.extend(marginal)
        cells.extend(joint)
    index, reps, pre = [], [], []
    OUT.mkdir(exist_ok=True,parents=True)
    for name,r in selected(records):
        if r is None:
            index.append(dict(name=name,observed=0))
            continue
        event = r["event_id"]
        info = dict(name=name, observed=1, **r, evidence=name+".json")
        index.append(info)
        reps.extend(dict(name=name, **s) for s in windows[event])
        pre.extend(dict(name=name, pair_id=r["pair_id"], event_id=event, step=r["step"], **s)
                   for s in paths[event])
        save(OUT/(name+".json"), dict(case=info, paths=paths[event], window=windows[event]))
    table(OUT/"index.csv",index)
    table(OUT/"routes.csv",pre)
    table(OUT/"representatives.csv",reps)
    table(OUT/"trajectory.csv",records)
    table(OUT/"windows.csv",(s for v in windows.values() for s in v))
    table(OUT/"crosstab.csv",cells)
    table(OUT/"leads.csv",leads)
    summary = dict(events=len(records),conditions=len(prepared),rows=len(records)*12,
                   observed_slots=sum(x["observed"] for x in index),
                   distinct_examples=len({x["event_id"] for x in index if x["observed"]}),
                   truncated_windows={arm:sum(r[arm+"_observed_steps"]<6 for r in records) for arm in ARMS},
                   sources={str(p):sha(p) for p in (G/"G0/runs.csv",G/"G0/validation.json",G/"grid.json",
                        G/"pairs.csv",MAIN/"runs.csv",MAIN/"validation.json",MAIN/"divergence.csv",
                        Path("experiment_g/cases_g.py"),Path("experiment_g2/windows_g2.py"))},
                   lead_shares=leads,
                   notes=["delta_k is cumulative BC completions minus A completions through t+k.",
                          "Lead is the sign of delta_k. Winner is the sign of T_A minus T_BC.",
                          "Missing actual data after finish are blank. Cumulative work stays constant.",
                          "Each event has equal_pair mass 1/(conditions * follow-ups within its condition).",
                          "Selections can overlap. Population tables count each event once."])
    save(OUT/"summary.json",summary)
    print("G2 windows", summary["events"], "events,", summary["observed_slots"], "assignments,",
          summary["distinct_examples"], "distinct cases", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--workers",type=int,default=4)
    main(parser.parse_args().workers)
