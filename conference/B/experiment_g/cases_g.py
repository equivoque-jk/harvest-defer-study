"""G v2 §4.3 and §5.1. Read validated G0/G1 schedules only, never run a policy.

From conference/B: source experiment_g/env.sh
.venv/bin/python -B experiment_g/cases_g.py
"""
from collections import Counter, defaultdict
from pathlib import Path

from common_f import BASE, INFO, check, digest, rawrow, read, rows, save, sha, table

G = BASE / "G"
OUT = G / "cases"
MATCHED = BASE / "E/e3_tail/matched.csv"
PLAN = Path("plans/G_center_vs_leaves_v2.md")
FIXED = "qaoa-32-s103200-compact-F1-080727c24e91"
ARMS = ("A", "BC")
FAMILIES = ("qaoa", "harvest_random")
MODES = ("parallel", "serial")


def read_inputs():
    grid = read(G/"grid.json")
    check(grid["grid_id"] == digest({k:v for k,v in grid.items() if k!="grid_id"}), "Grid hash")
    check(sha(MATCHED) == grid["sources"][str(MATCHED)], "E3t source changed")
    policies = {}
    for phase, arm, n in (("G0","A",2008), ("G1","BC",1033)):
        folder = G / phase
        validation = read(folder/"validation.json")
        check(validation["passed"] and validation["index_sha256"] == sha(folder/"runs.csv"),
              f"Validated {phase} index required")
        records = rows(folder/"runs.csv")
        by_id = {r["pair_id"]:r for r in records}
        check(len(records) == n == len(by_id) and all(
            r["status"] == "complete" and r["arm"] == arm and r["stage"] == phase
            and int(r["interventions"]) == int(arm == "BC")
            and r["manifest_id"] == validation["manifest_id"] for r in records), f"{phase} coverage")
        policies[arm] = by_id
    a, bc = (policies[p] for p in ARMS)
    cases = {c["pair_id"]:c for c in grid["cases"]}
    check(set(a) == set(cases) and set(bc) == {i for i in cases if grid["events"][i]}, "Cohort mismatch")
    for k, r in bc.items():
        check(a[k]["run_id"] == r["baseline_run_id"] and a[k]["source_run_id"] == r["source_run_id"]
              and grid["events"][k][0]["event_id"] == r["event_id"] and
              all(a[k][field] == r[field] for field in INFO), f"Unmatched source {k}")
    return cases, grid["events"], a, bc


def select(a, bc, matched):
    """Preassigned and outcome-selected cases are distinct. No unexposed ties."""
    fixed = [dict(name="qaoa_103200", kind="fixed", pair_id=FIXED)]
    comparisons = [r for r in matched if r["metric"] == "P1" and r["both_strict"] == "1"]
    check(len(comparisons) == 15 and len({r["template"] for r in comparisons}) == 5, "E3t matched rows")
    for r in sorted(comparisons, key=lambda x:(x["template"],int(x["a"]))):
        for mode in MODES:
            k = r[mode+"_id"]
            check(k in bc and a[k]["block"] == "E3t" and a[k]["tier"] == "pcb"
                  and a[k]["mode"] == mode and a[k]["template"] == r["template"]
                  and a[k]["a"] == r["a"] and a[k]["m"] == r["m"], "E3t identity")
            fixed.append(dict(name=f"{r['template']}_{mode}_{r['a']}_{r['m']}", kind="matched",
                              pair_id=k, expected_A=int(r[mode+"_K"]), expected_BC=int(r[mode+"_C"])))
    check(len(fixed) == len({r["pair_id"] for r in fixed}) == 31, "Fixed cases")
    panel = []
    chosen = list(fixed)
    for family in FAMILIES:
        base = [k for k, r in a.items() if r["block"] == "NEW" and r["family"] == family
                and r["supply"] == "F1"]
        check(len(base) == 80, "New F1 denominator")
        outcomes = {k:int(a[k]["makespan"])-int(bc[k]["makespan"]) for k in base if k in bc}
        for k in sorted(base):
            panel.append(dict(family=family, pair_id=k, intervened=int(k in outcomes), Y=outcomes.get(k)))
        for category, direction in (("gain",1), ("loss",-1), ("tie",0)):
            eligible = [k for k,y in outcomes.items() if (y>0)-(y<0) == direction]
            order = sorted(eligible, key=lambda k:(-abs(outcomes[k]), k))
            win = order[0] if order else None
            chosen.append(dict(name=f"{family}_{category}", family=family, kind=category, pair_id=win,
                               selected_Y=outcomes.get(win), eligible=len(order), exposed=len(outcomes),
                               equal_extreme=sum(outcomes[k] == outcomes[win] for k in order)))
    return chosen, panel


def trajectory(z, t0):
    """Physical records at every step, including upstream supply waits."""
    done, drops = defaultdict(list), defaultdict(list)
    for s in z["schedule"]:
        done[s["step"]].append(s)
    for d in z["decisions"]:
        drops[d["step"]].append(d)
    packed = {p["step"]:p["routes"] for p in z["packing"]}
    initial = z["identity"]["layout_details"]
    ports = initial["magic_terminals"]
    cooldown = initial["initial_supply"]["cooldown"]
    clock = dict.fromkeys(ports,0)
    cumulative, result = 0, []
    for step, adm in enumerate(z["admission"]):
        available = [p for p in ports if clock[p] <= step]
        check(adm["step"] == step and available == adm["ready_terminals"], "Unexpected port clock")
        reserve = {r["operation"]:r["terminals"][0] for r in packed.get(step, [])}
        consume = {r["operation"]:r["terminals"][0] for r in done[step]}
        check(list(reserve) == adm["admitted"] and len(set(reserve.values())) == len(reserve)
              and set(reserve.values()) <= set(available) and consume.items() <= reserve.items(),
              f"Invalid reservation {z['run_id']} at {step}")
        for p in consume.values():
            clock[p] = step + cooldown
        cumulative += len(consume)
        result.append(dict(step=step, offset=step-t0, ready=adm["ready"], admitted=adm["admitted"],
                           available=available, reserved=reserve, consumed=consume, port_clock=clock.copy(),
                           deferred=[d["chosen"] for d in drops[step]], committed=list(consume),
                           F_corrections=sum(int(d["shadow"]["fired"]) for d in drops[step]),
                           n=len(consume), cumulative=cumulative))
    check(cumulative == len(z["operations"]) == z["factory"]["total_consumed"] and
          len(result) == z["makespan"] and result[-1]["n"] > 0, "Timeline totals")
    return result


def state_records(a, bc, event):
    t, j = event["step"], event["idx"]
    check(bc["g"]["target"] == event and a["g"]["target"] is None, "Event address")
    check(a["decisions"][:j] == bc["decisions"][:j] and
          a["admission"][:t+1] == bc["admission"][:t+1], "Different history")
    left, right = a["decisions"][j], bc["decisions"][j]
    check(left["step"] == right["step"] == t and left["drop_index"] == right["drop_index"] == 0
          and left["common_state_id"] == right["common_state_id"] == event["state"]
          and {**left,"chosen":event["center"]} == right, "Non-local override")
    l, r = [next(x for x in z["g"]["first"] if x["idx"] == j) for z in (a,bc)]
    check(l["qualifies"] and not l["forced"] and r == {**l, "forced":True}, "Geometry mismatch")
    labels = {event["center"]:"A", **dict(zip(event["leaves"], "BC", strict=True))}
    scores = {x["operation"]:x for x in left["candidates"]}
    check(len(scores) == len(labels) == len(l["routes"]) == 3, "P3 size")
    paths = {x["operation"]:set(map(tuple,x["route_cells"])) for x in l["routes"]}
    records = []
    for i, route in enumerate(l["routes"]):
        op = route["operation"]
        overlap = {labels[other]:sorted(paths[op] & cells) for other, cells in paths.items()
                   if other != op and paths[op] & cells}
        check(set(overlap) == ({"B","C"} if labels[op]=="A" else {"A"}), "Not a path graph")
        score = scores[op]
        check(score["conflict_count"] == sum(map(len,overlap.values())) and
              score["route_size"] == len(paths[op]), "Overlap or route size mismatch")
        records.append(dict(role=labels[op], order=i, operation=op, kappa=score["criticality"],
                            c=score["conflict_count"], L=score["route_size"], shared_cells=overlap,
                            port=route["terminals"][0], terminals=route["terminals"],
                            route_cells=route["route_cells"], edges=route["edges"]))
    return records


def e3t_trajectory(case, event, branch, seq, raw):
    """Check actual service and overlap, independently of agreement in final time."""
    center = event["center"]
    ids = {chain[0]:chain for chain in case["roles"]}
    names = dict(zip([center,*event["leaves"]],"ABC",strict=True))
    role = {i:names[head] for head,chain in ids.items() for i in chain}
    a, m = case["a"], case["m"]
    serial = case["mode"] == "serial"
    start = int(branch == "BC")
    expected_A = list(range(start,start+a))
    leaves_start = 1-start
    expected_leaves = ([leaves_start]+list(range(leaves_start,leaves_start+2*m-1)) if serial else
                       sorted(2*list(range(leaves_start,leaves_start+m))))
    actual = {s:[] for s in "ABC"}
    check(event["step"] == 0 and len(role) == 19, "E3t head structure")
    real_drops = defaultdict(list)
    for d in raw["decisions"]:
        real_drops[d["step"]].append(d)
    for step in seq:
        tick = step["step"]
        for op in step["committed"]:
            actual[role[op]].append(tick)
        if tick == 0:
            continue
        expected_conflict = serial and tick > leaves_start and {"B","C"} <= {role[i] for i in step["ready"]}
        ds = real_drops[tick]
        check(len(ds) == int(expected_conflict), "Unexpected matched E3t contention")
        if ds:
            check({role[c["operation"]] for c in ds[0]["candidates"]} == {"B","C"}
                  and len(ds[0]["candidates"]) == 2, "Wrong leaf conflict")
        check(step["ready"] == step["admitted"] and not step["F_corrections"], "E3t eligibility")
    check(actual["A"] == expected_A and sorted(actual["B"]+actual["C"]) == expected_leaves
          and len(actual["B"]) == len(actual["C"]) == m, "Changed E3t service pattern")
    return dict(steps=actual, chains={names[i]:v for i,v in ids.items()},
                first_roles={names[i]:i for i in ids})


def evidence(choice, case, event, rows_by_arm):
    raw = {arm:rawrow(rows_by_arm[arm]) for arm in ARMS}
    name, pid, t = choice["name"], choice["pair_id"], event["step"]
    check(all(r["arm"] == arm and r["policy"] == "KCL-P3" for arm,r in raw.items()) and
          raw["A"]["identity"] == raw["BC"]["identity"] == case["identity"] and
          raw["BC"]["event_id"] == event["event_id"] and event["ordinal"] == 1, "Case input or target")
    paths = state_records(raw["A"], raw["BC"], event)
    seq = {arm:trajectory(r,t) for arm,r in raw.items()}
    check(seq["A"][:t] == seq["BC"][:t], "Prefix service mismatch")
    u,v = seq["A"][t],seq["BC"][t]
    check(u["committed"] == [event["center"]] and u["deferred"] == event["baseline_drops"]
          and set(v["committed"]) == set(event["leaves"]) and v["deferred"] == [event["center"]]
          and u["reserved"] == v["reserved"] and v["cumulative"] == u["cumulative"] + 1,
          "First decision did not exchange A and BC")
    if name == "qaoa_103200":
        check((t, event["idx"], event["center"], event["leaves"]) == (11,4,24,[17,21]), "QAOA anchor")
    ta, tb = [raw[arm]["makespan"] for arm in ARMS]
    y = ta-tb
    if choice["kind"] == "matched":
        check((ta,tb) == (choice["expected_A"],choice["expected_BC"]), "Matched time mismatch")
    if "selected_Y" in choice:
        check(y == choice["selected_Y"], "Ranking mismatch")
    generic = dict(name=name, pair_id=pid, event_id=event["event_id"])
    curve = []
    for s in range(max(ta,tb)):
        row = dict(generic, step=s, offset=s-t)
        for arm in ARMS:
            r = seq[arm][s] if s<len(seq[arm]) else None
            row[arm+"_committed"] = r["committed"] if r is not None else None
            row[arm+"_n"] = r["n"] if r is not None else None
            row[arm+"_cumulative"] = r["cumulative"] if r is not None else len(raw[arm]["operations"])
            row[arm+"_available"] = r["available"] if r is not None else None
        row["BC_minus_A_count"] = row["BC_cumulative"]-row["A_cumulative"]
        curve.append(row)
    check(curve[-1]["BC_minus_A_count"] == 0, "Different work totals")
    outcome = "BC" if y>0 else "A" if y<0 else "tie"
    item = dict(generic, kind=choice["kind"], observed=1, step=t, idx=event["idx"],
                block=case["block"], family=case["family"], width=case["width"], seed=case.get("seed"),
                layout=case["layout"], supply=case["supply"], template=case.get("template"),
                mode=case.get("mode"), proposal=case.get("proposal"), a=case.get("a"), m=case.get("m"),
                state=event["state"], center=event["center"], leaves=event["leaves"], gap=event["gap"],
                A_committed=u["committed"], BC_committed=v["committed"], T_A=ta, T_BC=tb, Y=y,
                winner=outcome, first_catch_up=next((s["step"] for s in curve[t+1:]
                                                     if s["BC_minus_A_count"]<=0),None),
                first_A_lead=next((s["step"] for s in curve[t+1:] if s["BC_minus_A_count"]<0),None),
                evidence=name+".json")
    ids = {event["center"],*event["leaves"]}
    finish = {arm:{x["operation"]:x["step"] for x in z["schedule"]} for arm,z in raw.items()}
    times = [dict(op=op["id"], predecessors=op["predecessors"],
                  A_step=finish["A"][op["id"]], BC_step=finish["BC"][op["id"]])
             for op in raw["A"]["operations"] if op["id"] in ids or ids.intersection(op["predecessors"])]
    detail = dict(summary=item, event=event, paths=paths, focal_and_next=times,
                  sources={arm:{k:r[k] for k in ("raw_sha256","raw_file","run_id","source_run_id")}
                           for arm,r in rows_by_arm.items()},
                  window={arm:v[max(0,t-1):t+6] for arm,v in seq.items()})
    if choice["kind"] == "matched":
        detail["profile"] = {arm:e3t_trajectory(case,event,arm,seq[arm],raw[arm]) for arm in ARMS}
        detail["supports"] = dict(heads=case["heads"],tails=case["tails"],center=case["center"])
    records = [dict(generic, arm=arm, **r) for arm,v in seq.items() for r in v]
    return item, detail, curve, records


INK, MUTED = "#132f43","#506979"
BLUE, TEAL, AMBER = "#285a98","#087364","#a85721"
PALE, GRID = "#eef3f7", "#d3dee6"


def setup():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib import font_manager
    path = next((Path(x) for x in ("/System/Library/Fonts/AppleSDGothicNeo.ttc",
                                  "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc")
                 if Path(x).is_file()),None)
    check(path is not None,"Korean font required")
    font_manager.fontManager.addfont(path)
    plt.rcParams.update({"font.family":font_manager.FontProperties(fname=path).get_name(),
                         "font.size":11,"text.color":INK,"axes.unicode_minus":False,"pdf.fonttype":42})
    return plt


def export(plt, fig, name):
    fig.savefig(OUT/(name+".png"), dpi=165, facecolor="white")
    fig.savefig(OUT/(name+".pdf"), facecolor="white", metadata={"CreationDate":None})
    plt.close(fig)


def timeline(plt, plots):
    """Per-row operation IDs on a common clock. Fill only actual commit steps."""
    from matplotlib.patches import Rectangle
    fig = plt.figure(figsize=(13.8,9.1),facecolor="white")
    fig.text(.042,.925,"두 잎의 후속 경로에 따라 달라진 첫 선택의 효과",weight="bold",size=23)
    fig.text(.044,.87,"중심 A의 사슬은 7개, 잎 B와 C의 사슬은 각각 6개다. 색칠한 칸의 숫자는 그 시각에 완료한 연산 ID다.",
             color=MUTED,size=12.7)
    ax = fig.add_axes([.043,.109,.917,.72])
    ax.set(xlim=(-3.05,14.62),ylim=(-.5,19.7))
    ax.axis("off")
    for ix, mode in enumerate(MODES):
        data = plots[mode]
        r = data["summary"]
        block = 18.85-ix*10.0
        y = r["Y"]
        title = "두 잎의 꼬리가 함께 진행" if ix == 0 else "두 잎의 꼬리가 한 번에 하나씩 진행"
        ax.text(-3,block,title,size=15.5,weight="bold",va="center")
        label = ("두 잎 먼저" if y>0 else "중심 먼저")+f" 실행 시 {abs(y)} step 단축"
        ax.text(14.45,block,label,ha="right",va="center",weight="bold",color=TEAL if y>0 else BLUE,size=13.2)
        ax.plot([-3,14.45],[block-.54]*2,color=GRID,lw=1.3)
        ax.text(-3,block-1.12,"첫 결정",size=10.8,color=MUTED,va="center")
        ax.text(-.49,block-1.12,"사슬",size=10.8,color=MUTED,va="center",ha="center")
        for s in range(12):
            ax.text(s+.45,block-1.12,str(s),size=10.8,color=MUTED,va="center",ha="center")
        ax.text(13.23,block-1.12,"총 step",size=10.8,color=MUTED,va="center",ha="center")
        for j,arm in enumerate(ARMS):
            middle = block-3.15-j*3.52
            arm_color = BLUE if arm == "A" else TEAL
            ax.text(-3,middle,"A 실행" if arm=="A" else "B·C 실행",size=13,weight="bold",va="center",color=arm_color)
            t_total = r["T_"+arm]
            ax.text(13.23,middle,str(t_total),size=18,weight="bold",ha="center",va="center",color=arm_color)
            profile = data["profile"][arm]
            for q,(role,color) in enumerate(zip("ABC",(BLUE,TEAL,AMBER))):
                height = middle+1-q
                ax.text(-.49,height,role,size=11.9,weight="bold",color=color,va="center",ha="center")
                executed = dict(zip(profile["steps"][role],profile["chains"][role],strict=True))
                for tick in range(12):
                    present = tick in executed
                    if tick<t_total:
                        ax.add_patch(Rectangle((tick,height-.43),.91,.86,fc=color if present else PALE,ec="none"))
                    if present:
                        ax.text(tick+.455,height,str(executed[tick]),size=11.2,color="white",
                                weight="bold",va="center",ha="center")
            ax.plot([t_total-.047]*2,[middle-1.43,middle+1.43],lw=1.3,color=arm_color)
    fig.text(.044,.065,"가로축은 0부터 센 step이다. 두 실행 모두 총 19개 연산을 처리했다. 첫 결정 이후에는 같은 KCL-P3 규칙을 사용했다.",
             size=11.25,color=MUTED)
    fig.text(.044,.029,"E3t   /   c3_0004   /   compact · F1   /   병렬형 59번, 직렬형 95번   /   같은 중심 경로와 사슬 길이",
             size=10.2,color=MUTED)
    export(plt,fig,"timeline")


def benchmark(plt, examples, curves):
    from matplotlib.patches import Rectangle
    fig = plt.figure(figsize=(14,7.5),facecolor="white")
    fig.text(.043,.923,"두 잎을 먼저 실행해 얻은 1개 연산의 차이는 얼마나 남을까?",size=21.5,weight="bold")
    fig.text(.044,.858,"가운데는 각 시각까지 두 잎 우선 실행이 더 완료한 연산 수다. 오른쪽은 전체 시간과 두 잎 우선의 단축량이다.",
             color=MUTED,size=12.5)
    ax = fig.add_axes([.043,.174,.915,.627])
    ax.set(xlim=(0,100),ylim=(-.45,8.4))
    ax.axis("off")
    headers = [(0,"사례"),(17,"seed · 배치"),(32.7,"시각 t"),(78.5,"중심"),(86,"두 잎"),(95,"단축 step")]
    for x,label in headers:
        ax.text(x,7.78,label,va="center",ha="left" if x<30 else "center",size=11.7,weight="bold")
    for i in range(6):
        ax.text(39.08+6.28*i,7.78,"t" if i==0 else f"t+{i}",ha="center",va="center",color=MUTED,size=11.6)
    ax.plot([0,100],[7.3]*2,color=MUTED,lw=1)
    fmt = {"gain":"최대 단축","loss":"최대 손해","tie":"개입 동률"}
    for j,r in enumerate(examples):
        height = 6.68-j*1.045
        if j in (1,4):
            ax.plot([0,100],[height+.525]*2,color=GRID,lw=1)
        family = "QAOA" if r["family"]=="qaoa" else "Random"
        label = "QAOA 지정 사례" if r["kind"]=="fixed" else f"{family} {fmt[r['kind']]}"
        ax.text(0,height,label,va="center",size=11.6)
        if not r["observed"]:
            ax.text(17,height,"해당 사례 0건",color=MUTED,va="center")
            continue
        ax.text(17,height,f"{r['seed']} · {r['layout']}",va="center",color=MUTED,size=11.5)
        ax.text(32.7,height,str(r["step"]),ha="center",va="center",size=11.6,weight="bold")
        points = {z["offset"]:z["BC_minus_A_count"] for z in curves[r["name"]]}
        for i in range(6):
            x = 39.08+6.28*i
            val = points.get(i)
            c = TEAL if val and val>0 else AMBER if val else MUTED
            ax.add_patch(Rectangle((x-2.96,height-.417),5.92,.834,fc=c,ec="none",
                                   alpha=.06 if not val else .115+.035*min(abs(val),4)))
            text = "–" if val is None else f"{val:+d}" if val else "0"
            ax.text(x,height,text,ha="center",va="center",size=12.5,weight="bold",color=c)
        for x,k in ((78.5,"T_A"),(86,"T_BC")):
            ax.text(x,height,str(r[k]),ha="center",va="center",size=12.1)
        val = r["Y"]
        ax.text(95,height,f"{val:+d}" if val else "0",ha="center",va="center",size=13.2,weight="bold",
                color=TEAL if val>0 else AMBER if val<0 else MUTED)
    fig.text(.043,.114,"t는 중심을 지킨 최초 P3의 시각이다. 첫 선택 후에는 같은 시각에도 두 실행의 준비 연산과 포트가 다를 수 있다.",
             size=11.4,color=MUTED)
    fig.text(.043,.06,"첫 행은 기존 D의 F1 대조다. 나머지는 F NEW의 F1 개입 사례에서 골랐다. 단축량이 양수면 두 잎을 먼저 실행한 쪽이 빠르다.",
             size=11.4,color=MUTED)
    export(plt,fig,"benchmark")


def main():
    cases, events, a, bc = read_inputs()
    selections, panel = select(a, bc, rows(MATCHED))
    index, paths, step_rows, curves, details, controls = [], [], [], {}, {}, {}
    for selected in selections:
        k = selected["pair_id"]
        if not k:
            index.append({**selected, "observed":0})
            continue
        name = selected["name"]
        item, detail, curve, timeline_rows = evidence(selected,cases[k],events[k][0],{"A":a[k],"BC":bc[k]})
        index.append({**selected, **item})
        details[name] = detail
        step_rows.extend(timeline_rows)
        curves[name] = curve
        paths.extend(dict(name=name,pair_id=k,step=item["step"],**p) for p in detail["paths"])
        if selected["kind"] == "matched":
            controls.setdefault((item["template"],item["a"]),{})[item["mode"]] = detail
    check(len(controls)==15 and all(set(v) == set(MODES) for v in controls.values()),"Matched pairing")
    matching = []
    for (template,a_len),d in sorted(controls.items()):
        p,s = [d[m] for m in MODES]
        def normalized(detail):
            return [{k:v for k,v in path.items() if k!="operation"} for path in detail["paths"]]
        check(normalized(p)==normalized(s), "Different pre-drop route set across E3t arms")
        center = p["supports"]["center"]
        same_tail = p["supports"]["tails"][center] == s["supports"]["tails"][center]
        matching.append(dict(template=template,a=a_len,m=p["summary"]["m"],same_center_tail=int(same_tail),
                             parallel=p["summary"]["pair_id"],serial=s["summary"]["pair_id"],
                             parallel_Y=p["summary"]["Y"],serial_Y=s["summary"]["Y"],
                             route_signature=digest(normalized(p))))
    check(sum(r["same_center_tail"] for r in matching)==6, "Expected two matched center tails across lengths")
    plots = controls["c3_0004",7]
    check([plots[m]["summary"]["proposal"] for m in MODES] == [59,95], "Frozen example proposals")
    selected_set = [r for r in index if r["kind"] != "matched"]
    OUT.mkdir(exist_ok=True)
    table(OUT/"index.csv",index)
    table(OUT/"e3t.csv",[r for r in index if r["kind"]=="matched"])
    table(OUT/"e3t_pairs.csv",matching)
    table(OUT/"routes.csv",paths)
    table(OUT/"steps.csv",step_rows)
    table(OUT/"first_window.csv",[r for r in step_rows if -1<=r["offset"]<=5])
    table(OUT/"cumulative.csv",[r for series in curves.values() for r in series])
    for name, detail in details.items():
        save(OUT/(name+".json"),detail)
    save(OUT/"selection.json",dict(criteria=selections, new_F1=panel, expected=37, observed=len(details),
         sources={str(path):sha(path) for path in (PLAN, MATCHED, Path(__file__), G/"grid.json",
                 G/"G0/runs.csv", G/"G1/runs.csv", G/"G0/validation.json", G/"G1/validation.json")},
         notes=["BC_minus_A_count counts completed operations, Y counts saved logical steps.",
                "Each arm commits exactly the same total work. Cumulative counts hold steady after each arm ends.",
                "Unexposed conditions do not enter the triggered tie pool. Ties in selection use ascending pair_id."]))
    plt = setup()
    timeline(plt, plots)
    benchmark(plt, selected_set, curves)
    for r in selected_set:
        print(r["name"],r.get("pair_id"),{k:r.get(k) for k in ("step","center","leaves","T_A","T_BC","Y")})
    print("G1 cases",len(details),"matched E3t",len(matching)*2,"recorded timeline rows",len(step_rows))


if __name__ == "__main__":
    main()
