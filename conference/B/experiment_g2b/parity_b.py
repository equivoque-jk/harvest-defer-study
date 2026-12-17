"""Independent G2b trace and feature parity; no scheduler or prediction code.

Run only after the launcher's feature lock. The sole reference for the next
decision is the original A or the BC run for this specific event, not any
other BC in the condition. This checker exports no completion time labels.
"""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from itertools import combinations
from pathlib import Path

from common_f import BASE, check, digest, now, rawrow, read, rows, save, sha, table
from verify_d import graphs

B, G, G2 = (BASE / k for k in ("G2b", "G", "G2"))
PILOT = {(103200,"compact"), (103214,"spaced"), (104000,"spaced"),
         (104003,"compact"), (104002,"spaced")}
CONTROL_FIELDS = ("pair_id identity operations criticalities admission packing decisions schedule "
                  "factory makespan total_elapsed_steps drop_steps defers reroutes g").split()
META = "pair_id event_id ordinal step block seed width instance layout".split()
ARMS = ("A", "BC")


def index(rs, fields):
    rv = {tuple(x[k] for k in fields): x for x in rs}
    check(len(rv) == len(rs), f"Duplicate key {fields}")
    return rv


def at(z, k, t):
    return [r for r in z[k] if r["step"] == t]


def without(z, key):
    return {k:v for k,v in z.items() if k != key}


def point(pt):
    return tuple(pt) if isinstance(pt,list) else pt


def route_set(rs):
    """Map by ID. Preserve terminal order; compare canonical cells and undirected edges."""
    out = {}
    for r in rs:
        k = r["operation"]
        terms = tuple(r["terminals"])
        cells = frozenset(map(tuple,r["route_cells"])) if "route_cells" in r else (
            frozenset(map(point,r["nodes"])) - set(terms))
        edges = frozenset(frozenset((point(v),point(w))) for v,w in r["edges"])
        check(k not in out and len(edges)==len(r["edges"]), f"Duplicate route {k}")
        out[k] = terms,cells,edges
    return out


def connected(route, graph):
    terms,cells,edges = route
    adj = defaultdict(set)
    for e in edges:
        check(len(e)==2, "Self loop")
        u,v = e
        check(v in graph[u] and u in graph[v], "Initial edge outside routing graph")
        adj[u].add(v)
        adj[v].add(u)
    need = set(terms)|cells
    seen = {terms[0]}
    q = list(seen)
    while q:
        for x in adj[q.pop()]:
            if x not in seen:
                seen.add(x)
                q.append(x)
    check(seen==need==set(adj), "Initial path does not connect terminals and cells")


def conflicts(routes):
    bags = [r[1] for r in routes.values()]
    used = Counter(v for bag in bags for v in bag)
    return (sum(not i.isdisjoint(j) for i,j in combinations(bags,2)),
            sum(n>1 for n in used.values()), sum(n-1 for n in used.values()))


def current(a,e):
    t,j = e["step"],e["idx"]
    d = a["decisions"][j]
    k = e["center"]
    b,c = e["leaves"]
    paths = {r["operation"]:set(map(tuple,r["route_cells"])) for r in d["active_routes"]}
    check(d["step"]==t and d["drop_index"]==0 and d["common_state_id"]==e["state"]
          and list(paths)==[s[0] for s in e["scores"]] and set(paths)=={k,b,c}
          and paths[k]&paths[b] and paths[k]&paths[c] and paths[b].isdisjoint(paths[c]),
          "Invalid target P3")
    check([r["operation"] for r in at(a,"schedule",t)] == [k] and
          [r["chosen"] for r in at(a,"decisions",t)] == e["baseline_drops"], "Original action")
    levels = a["criticalities"]
    kb,kc,ka = (levels[str(u)] for u in (b,c,k))
    cb,cc = (len(paths[k]&paths[v]) for v in (b,c))
    check(ka>=max(kb,kc), "Negative gap")
    return dict(g=ka-max(kb,kc),kA=ka,dk=abs(kb-kc),cA=cb+cc,dc=abs(cb-cc),
                lenA=len(paths[k]),lenBC=(len(paths[b])+len(paths[c]))/2,
                ready=len(a["admission"][t]["ready"]))


def compare_arm(z, arm, name, e, counts):
    t = e["step"]
    u = t+1
    msg = f"{e['event_id']} {name} @ {u}"
    now_ids = {e["center"]} if name=="A" else set(e["leaves"])
    check(sorted(arm["now_ids"])==sorted(now_ids)==sorted(r["operation"] for r in at(z,"schedule",t)),
          msg+" wrong current action")
    adm = z["admission"][u]
    pk, = at(z,"packing",u)
    check(arm["admission"]==adm and arm["packing"]==pk and adm["step"]==u
          and len(set(adm["ready_terminals"]))==3, msg+" admission/packing")
    decisions = at(z,"decisions",u)
    first = [r for r in z["g"]["first"] if r["step"]==u]
    check(len(first)==int(bool(decisions)) and
          [without(r,"idx") for r in arm["first"]]==[without(r,"idx") for r in first] and
          [without(r,"common_state_id") for r in arm["decisions"]]==
          [without(r,"common_state_id") for r in decisions], msg+" drop sequence/virtual corrections")
    sch = at(z,"schedule",u)
    check([r["operation"] for r in sch]==[r["operation"] for r in arm["schedule"]]
          and all(r["step"]==u for r in arm["schedule"])
          and route_set(sch)==route_set(arm["schedule"]), msg+" schedule and committed edges")
    active = route_set(first[0]["routes"] if first else sch)
    check(route_set(arm["active"])==active, msg+" pre-drop routes")
    initial = route_set(arm["initial"])
    stats = pk["stats"]
    assignments = {r["operation"]:tuple(r["terminals"]) for r in pk["routes"]}
    check(list(assignments)==adm["admitted"] and len(initial)==stats["initial_routes"]
          and all(assignments[k]==v[0] for k,v in initial.items()), msg+" initial routes")
    graph = graphs()[z["identity"]["layout_details"]["graph_sha256"]][1]
    for r in initial.values():
        connected(r,graph)
    ip,io,ix = conflicts(initial)
    ep,op,ex = conflicts(active)
    check(bool(io)==bool(stats["reroutes"]) and bool(ep)==bool(decisions)
          and len(decisions)==stats["dropped"] and len(active)==len(sch)+len(decisions)
          and (not decisions or len(decisions[0]["overfull"])==op),msg+" occupancy")
    # Compare two definitions of activation independently of preview implementation.
    before = {r["operation"] for r in z["schedule"] if r["step"]<t}
    after = before|now_ids
    newly = set(adm["ready"])-(set(z["admission"][t]["ready"])-now_ids)
    parents = {r["id"]:set(r["predecessors"]) for r in z["operations"] if r["id"] not in after}
    check(sorted(arm["opened"])==sorted(newly)==sorted(k for k,v in parents.items()
          if v<=after and not v<=before),msg+" DAG activation")
    n, admitted = len(sch),len(adm["admitted"])
    joins = sorted(k for k in newly if len(parents[k])>=2)
    joined = len(joins)
    joint = [k for k in joins if len(now_ids)==2 and parents[k]-before==now_ids]
    committed = {r["operation"] for r in sch}
    hot = {frozenset((a,b)) for a,b in combinations(active,2)
           if (a in newly or b in newly) and active[a][1]&active[b][1]}
    check(arm["joins"]==joins and arm["joint"]==joint
          and arm["new_admitted"]==sorted(newly.intersection(adm["admitted"]))
          and arm["new_committed"]==sorted(newly&committed), msg+" activation diagnostics")
    check(len(arm["new_conflicts"])==len(hot) and set(map(frozenset,arm["new_conflicts"]))==hot
          and arm["excess"]==ex, msg+" activated-route conflicts")
    fired = sum(int(d["shadow"]["fired"]) for d in decisions)
    spent = {r["terminals"][0] for r in sch}
    check(len(spent)==len(sch) and arm["consumed_total"]==len(after)+len(sch)
          and arm["port_cooldowns"]=={p:int(p in spent) for p in adm["ready_terminals"]}
          and arm["correction_after"]==e["corrections_before"]+fired, msg+" supply/correction state")
    high = max((z["criticalities"][str(k)] for k in newly),default=0)
    counts["branches"] += 1
    counts["drop_"+str(len(decisions))] += 1
    counts["F_corrections"] += fired
    counts["rescued_by_rerouting"] += int(not decisions and stats["reroutes"]>0)
    counts["single_candidate"] += int(admitted==1)
    counts["failed_routes"] += admitted-len(active)
    counts["routes_compared"] += len(active)
    data=dict(n=n,a=len(newly),j=joined,h=high,e=ep,o=op,f=admitted-len(active),
              q=int(len(active)>=2),admit=admitted,initial_pairs=ip,initial_over=io,
              initial_excess=ix,reroutes=stats["reroutes"])
    return {k+"_"+name:v for k,v in data.items()}


def check_feature(f, z, mode, label):
    check(set(f)<=set(z) and all(float(z[k])==v for k,v in f.items()), f"Feature mismatch {label} {mode} "
          f"{[(k,z.get(k),v) for k,v in f.items() if k not in z or float(z[k])!=v]}")


def sign(counts, f, block):
    d = 1+f["n_BC"]-f["n_A"]
    f["s_pos"] = int(d>0)
    f["s_admit_pos"] = int(1+f["admit_BC"]-f["admit_A"]>0)
    k = "BC" if d>0 else "A" if d<0 else "tie"
    counts[block+"_"+k] += 1
    counts["s_"+str(d)] += 1
    counts["events"] += 1
    return d

def condition(task):
    c, seq, origin, alternatives, runrows, feature_rows, pilot = task
    i = c["pair_id"]
    a = rawrow(origin)
    check(a["identity"]==c["identity"] and a["g"]["interventions"]==0 and
          [r["idx"] for r in a["g"]["first"] if r["qualifies"]]==[t["idx"] for t in seq],
          "Original identity "+i)
    previews = {}
    for mode,run in runrows.items():
        z = rawrow(run)
        for field in CONTROL_FIELDS:
            check(z[field]==a[field], f"Changed baseline {i} {mode} {field}")
        if mode=="OFF":
            check(not z["previews"], "OFF called preview")
        else:
            q = z["previews"]
            check(len(q)==len(seq)-1 and [v["event_id"] for v in q]==[e["event_id"] for e in seq[1:]],
                  "Lookahead scope mismatch "+i+" "+mode)
            previews[mode]=q
        del z
    results = []
    totals = {mode:Counter() for mode in previews}
    for j,e in enumerate(seq[1:],2):
        eid = e["event_id"]
        check(j==e["ordinal"] and eid==digest([i,origin["source_run_id"],e["step"],e["idx"],e["state"]]),
              "Unsigned event "+eid)
        alt = alternatives[eid]
        b = rawrow(alt)
        check(alt["baseline_run_id"]==a["run_id"] and b["g"]["target"]==e
              and b["g"]["interventions"]==1 and b["identity"]==a["identity"]
              and b["decisions"][e["idx"]]["common_state_id"]==e["state"],"Incorrect BC "+eid)
        csvrow = feature_rows[eid]
        for col in META:
            expected = e[col] if col in e else c[col]
            check(csvrow[col]==str(expected), "Feature identity "+eid+" "+col)
        ab_key=None
        for mode in previews:
            ev = previews[mode][j-2]
            check(all(ev[k]==e[k] for k in ("event_id","idx","step","state","ordinal","center","leaves"))
                  and set(ev["arms"])==set(ARMS), "Virtual address "+eid)
            f = current(a,e)
            for name,orig in (("A",a),("BC",b)):
                f.update(compare_arm(orig,ev["arms"][name],name,e,totals[mode]))
            s=sign(totals[mode],f,c["block"])
            check_feature(f,ev["features"],mode,eid)
            check_feature(f,csvrow,mode,eid)
            check(set(csvrow)==set(f)|set(META) and set(ev["features"])==set(f),"Unexpected feature "+eid)
            # Both arms have now been compared to the same actual records.
            # Initial routes are new diagnostics, so bind them independently across executions.
            key=digest([eid, f, {x:ev["arms"][x]["initial"] for x in ARMS}])
            if ab_key is not None:
                check(ab_key==key,"Branch order changed output "+eid)
            ab_key=key
            if pilot:
                check(key==pilot[eid],"Main differs from pilot "+eid)
            for name in ARMS:
                arm = ev["arms"][name]
                run = runrows[mode]
                results.append(dict(pair_id=i,event_id=eid,ordinal=j,step=e["step"],mode=mode,
                    arm=name,run_id=run["run_id"],attempt=run["attempt"],
                    reference_id=origin["run_id"] if name=="A" else alt["run_id"],
                    target_state=e["state"],passed=1,s=s,n=f["n_"+name],opened=f["a_"+name],
                    drops=len(arm["decisions"]),corrections=sum(int(r["shadow"]["fired"])for r in arm["decisions"]),
                    event_digest=key,arm_sha256=digest(arm),pilot_match=int(bool(pilot))))
        del b
    return totals,results


def standard(counts,stage):
    ref = (dict(events=98,branches=196,drop_0=39,drop_1=108,drop_2=49,
                D_BC=70,D_tie=23,D_A=5,F_corrections=8,single_candidate=1,failed_routes=0,
                **{"s_-1":5,"s_0":23,"s_1":35,"s_2":29,"s_3":6}) if stage=="pilot" else
           dict(events=3735,branches=7470,drop_0=1492,drop_1=4366,drop_2=1612,
                D_BC=1352,D_tie=417,D_A=50,NEW_BC=1433,NEW_tie=426,NEW_A=57,
                F_corrections=359,single_candidate=43,failed_routes=0,rescued_by_rerouting=1127))
    for key,value in ref.items():
        check(counts[key]==value, f"{stage} {key}: got {counts[key]} expected {value}")


def main(stage,workers):
    folder = B/stage
    before = {str(p):sha(p) for p in (folder/"runs.csv",folder/"features.csv",BASE/"C/layout_map.json",
              G/"G0/runs.csv",G/"grid.json",G2/"main/runs.csv",G2/"protocol.json")}
    modes = ("OFF","AB","BA") if stage=="pilot" else ("OFF","AB")
    n,ne = (5,98) if stage=="pilot" else (160,3735)
    cases = read(G2/"protocol.json")["cases"]
    if stage=="pilot":
        cases = [c for c in cases if (c["seed"],c["layout"]) in PILOT]
    controls = index(rows(G/"G0/runs.csv"),["pair_id"])
    branches = index(rows(G2/"main/runs.csv"),["pair_id","event_id"])
    grid = read(G/"grid.json")["events"]
    have = index(rows(folder/"runs.csv"),["pair_id","mode"])
    features = index(rows(folder/"features.csv"),["pair_id","event_id"])
    pairs = {c["pair_id"] for c in cases}
    check(len(cases)==len(pairs)==n and set(have)=={(i,mode) for i in pairs for mode in modes}
          and len(set(r["run_id"] for r in have.values()))==len(have), "Run coverage")
    check(len(features)==ne and set(features)=={(i,e["event_id"])for i in pairs for e in grid[i][1:]},
          "Feature coverage")
    pilot = defaultdict(dict)
    if stage=="main":
        vp=read(B/"pilot/validation.json")
        check(vp["passed"] and vp["parity_sha256"]==sha(B/"pilot/parity.csv"),"Pilot lock")
        for r in rows(B/"pilot/parity.csv"):
            pilot[r["pair_id"]][r["event_id"]]=r["event_digest"]
        check(len(pilot)==5 and sum(len(d) for d in pilot.values())==98,"Pilot coverage")
    tasks = []
    for c in cases:
        i=c["pair_id"]
        events=grid[i]
        keys = [e["event_id"]for e in events[1:]]
        tasks.append((c,events,controls[i,],{eid:branches[i,eid] for eid in keys},
                      {m:have[i,m]for m in modes},{eid:features[i,eid]for eid in keys},pilot.get(i)))
    counts = {mode:Counter() for mode in modes if mode!="OFF"}
    records=[]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for k,(part,items) in enumerate(pool.map(condition,tasks),1):
            for mode,values in part.items():
                counts[mode].update(values)
            records.extend(items)
            if k%20==0:print("G2b comparison",k,"of",n,"conditions",flush=True)
    for vals in counts.values():
        standard(vals,stage)
    if stage=="pilot":
        check(counts["AB"]==counts["BA"],"Order-dependent counts")
    check(len(index(records,["run_id","event_id","arm"]))==ne*2*(len(modes)-1),"Arm coverage")
    pilot_matches=sum(r["pilot_match"] for r in records)
    check(pilot_matches==(196 if stage=="main"else 0),"Pilot recheck")
    check(all(sha(k)==v for k,v in before.items()),"Input changed during parity check")
    table(folder/"parity.csv",records)
    report=dict(passed=True,stage=stage,counts=counts,jobs=len(have),events=ne,conditions=n,
                virtual_steps=len(records),pilot_matched_arms=pilot_matches,checked=now(),
                index_sha256=sha(folder/"runs.csv"),features_sha256=sha(folder/"features.csv"),
                parity_sha256=sha(folder/"parity.csv"),validator_sha256=sha(__file__),inputs=before)
    save(folder/"validation.json",report)
    print("G2b independent comparison",stage,len(records),dict(counts["AB"]),flush=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("stage",choices=("pilot","main"))
    parser.add_argument("--workers",type=int,default=4)
    a=parser.parse_args()
    main(a.stage,a.workers)
