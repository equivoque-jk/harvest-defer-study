"""Read-only input analysis for plan F v2 §6.3. Outputs live only in F/cases.

Run from conference/B after the final F/runs.csv is available. Each trajectory
uses the physical clock of its own execution. Only the first common state is
compared as identical; cumulative differences after it are descriptive.
"""
from collections import Counter, defaultdict
from pathlib import Path

from common_f import F, INFO, PLAN, PLAN_HASH, ONCE, REPEAT, FULL, policies
from common_f import check, rawrow, rows, save, sha, table

OUT = F / "cases"
BASE = "KCL"
ARMS = (BASE, ONCE, REPEAT)
FIXED = {
    "fixed_D": "harvest_random-32-s203213-spaced-F1-2f8a55cce2c3",
    "fixed_E3_F2": "E3-c3_0004-bd5e8b4d71949e",
    "observer": "qaoa-32-s103200-compact-F1-080727c24e91",
}
FAMILIES = ("qaoa", "harvest_random")


def read_policy(row):
    obj = rawrow(row)
    expected = {"criticality": "KCL", "congestion": "CL"}.get(obj["policy"], obj["policy"])
    check(row["policy"] == expected, "Raw policy and run index differ")
    return obj


def selection(data):
    """Check the full design first. Rank by G_R only; use no post-hoc tiebreaker."""
    groups = defaultdict(dict)
    for r in data:
        k, p = r["pair_id"], r["policy"]
        check(p not in groups[k] and r["status"] == "complete", f"Bad or duplicate record {k} {p}")
        groups[k][p] = r
    check(len(data) == len({r["run_id"] for r in data}) == 9312 and len(groups) == 2008,
          "Final 9,312-record index required")
    cohort = []
    for k, records in groups.items():
        first = records[BASE]
        check(set(records) == set(policies(first)), f"Incomplete policy set {k}")
        check(all(all(first[x] == r[x] for x in INFO) for r in records.values()), f"Metadata mismatch {k}")
        if first["block"] != "NEW" or first["supply"] != "F1":
            continue
        times = [int(records[p]["makespan"]) for p in ARMS]
        g = times[0]-times[2]
        count = records[REPEAT].get("corrections")
        if count in ("", None):
            count = sum(e["shadow"]["fired"] for e in read_policy(records[REPEAT])["decisions"])
        check(int(count) >= 0 and (int(count) or g == 0), "Change without activation")
        cohort.append(dict(pair_id=k, family=first["family"], G_R=g, repeat_fired=int(count)))
    check(Counter(r["family"] for r in cohort) == {f:80 for f in FAMILIES}, "New F1 coverage")
    chosen = [dict(case=name, selector="fixed", pair_id=k) for name, k in FIXED.items()]
    for family in FAMILIES:
        sample = [r for r in cohort if r["family"] == family]
        for label, test in (("gain", lambda r: r["G_R"] > 0),
                            ("loss", lambda r: r["G_R"] < 0),
                            ("tie", lambda r: not r["G_R"] and r["repeat_fired"] > 0)):
            eligible = sorted(filter(test, sample), key=lambda r:(-abs(r["G_R"]), r["pair_id"]))
            win = eligible[0] if eligible else None
            chosen.append(dict(case=f"{family}_{label}", selector=label, family=family,
                               eligible=len(eligible), selected_gap=win["G_R"] if win else None,
                               tied_at_selected_gap=sum(r["G_R"] == win["G_R"] for r in eligible),
                               pair_id=win["pair_id"] if win else None))
    return groups, chosen, sorted(cohort, key=lambda r: r["pair_id"])


def fired(raw):
    return [d for d in raw["decisions"] if d["shadow"]["fired"]]


def timeline(name, policy, raw, anchor):
    """The ready ports are those available at step start, not reserved or consumed."""
    by_step, deferred = defaultdict(list), defaultdict(list)
    for op in raw["schedule"]:
        by_step[op["step"]].append(op)
    for ev in raw["decisions"]:
        deferred[ev["step"]].append(ev)
    pack = {r["step"]:r["routes"] for r in raw["packing"]}
    ports = raw["identity"]["layout_details"]["magic_terminals"]
    cooldown = raw["identity"]["supply"]["cooldown"]
    ready_at = dict.fromkeys(ports, 0)
    total = 0
    result = []
    for t, admission in enumerate(raw["admission"]):
        check(admission["step"] == t and admission["ready_terminals"] ==
              [port for port in ports if ready_at[port] <= t], f"Port clock {name} {policy} {t}")
        reserve = {r["operation"]: r["terminals"][0] for r in pack.get(t, [])}
        used = {r["operation"]: r["terminals"][0] for r in by_step[t]}
        check(list(reserve) == admission["admitted"] and len(set(reserve.values())) == len(reserve),
              f"Reservation {name} {policy} {t}")
        check(all(reserve[op] == port and ready_at[port] <= t for op, port in used.items()),
              f"Consumption {name} {policy} {t}")
        for port in used.values():
            ready_at[port] = t+cooldown
        total += len(used)
        result.append(dict(case=name, pair_id=raw["pair_id"], policy=policy, run_id=raw["run_id"],
                           step=t, offset=t-anchor, ready=admission["ready"], admitted=admission["admitted"],
                           ports=admission["ready_terminals"], reserved_by_op=reserve, consumed_by_op=used,
                           next_available_step=ready_at.copy(), deferred=[d["chosen"] for d in deferred[t]],
                           commits=list(used), count=len(used), cumulative=total,
                           corrected=int(any(d.get("shadow", {}).get("fired", False) for d in deferred[t]))))
    check(len(result) == raw["makespan"] and total == len(raw["operations"]) ==
          raw["factory"]["total_consumed"] and result[-1]["commits"], "Final accounting")
    return result


def common_event(raw, event):
    actual = next(d for d in raw["decisions"] if d["step"] == event["step"] and not d["drop_index"])
    for key in ("common_state_id", "active_routes", "overfull", "candidates"):
        check(event[key] == actual[key], f"Different first common state {raw['run_id']} {key}")
    return actual


def signed(x):
    return f"{x:+d}" if x else "0"


def evidence(name, records):
    raw = {p:read_policy(r) for p, r in records.items()}
    reference = raw[BASE]
    check(all(z["identity"] == reference["identity"] for z in raw.values()), "Input mismatch")
    once_events, repeat_events = fired(raw[ONCE]), fired(raw[REPEAT])
    check(len(once_events) == 1 and repeat_events and once_events[0] == repeat_events[0],
          f"Expected shared first correction {name}")
    e = once_events[0]
    k, t, shadow = reference["pair_id"], e["step"], e["shadow"]
    check(e["drop_index"] == 0 and e["chosen"] == shadow["center"] == shadow["second"],
          f"Inconsistent correction {name}")
    common_event(reference, e)
    for p in (ONCE, REPEAT):
        check(raw[p]["admission"][:t+1] == reference["admission"][:t+1] and
              [x for x in raw[p]["schedule"] if x["step"] < t] ==
              [x for x in reference["schedule"] if x["step"] < t], f"Prefix {name} {p}")
    followup = [r for r in raw[ONCE]["decisions"] if r["step"] > t and r["shadow"]["eligible"]]
    check(bool(followup) == (len(repeat_events) > 1), "First subsequent eligibility")
    second = None
    if followup:
        u, v = followup[0], repeat_events[1]
        common_event(raw[ONCE], v)
        check(u["step"] == v["step"] and u["shadow"]["reason"] == "already_used"
              and u["chosen"] != v["chosen"], "Second intervention")
        second = dict(step=u["step"], state_id=u["common_state_id"],
                      once_defer=u["chosen"], repeat_defer=v["chosen"])
    else:
        check(raw[ONCE]["schedule"] == raw[REPEAT]["schedule"], "Unexplained later divergence")

    timeline_by_arm = {p:timeline(name, p, raw[p], t) for p in ARMS}
    anchor = {p:timeline_by_arm[p][t] for p in ARMS}
    check(anchor[BASE]["deferred"] == [shadow["first"], shadow["center"]] and
          anchor[ONCE]["deferred"] == [shadow["center"]] and
          anchor[REPEAT]["deferred"] == [shadow["center"]], "Incorrect actual drop order")
    check(len(anchor[BASE]["commits"]) == 1 and
          set(anchor[BASE]["commits"]) < set(anchor[ONCE]["commits"]) == set(shadow["leaves"]) ==
          set(anchor[REPEAT]["commits"]), "First correction must preserve a leaf and add one")
    check(anchor[BASE]["reserved_by_op"] == anchor[ONCE]["reserved_by_op"] ==
          anchor[REPEAT]["reserved_by_op"], "Changed reservation")
    check(anchor[BASE]["cumulative"]+1 == anchor[ONCE]["cumulative"] == anchor[REPEAT]["cumulative"],
          "Extra completion missing")
    times = {p:raw[p]["makespan"] for p in raw}
    g1, extra, gr = times[BASE]-times[ONCE], times[ONCE]-times[REPEAT], times[BASE]-times[REPEAT]
    check(g1+extra == gr, "Effect identity")
    if name.endswith("_tie"):
        check(gr == 0 and repeat_events, "Tie selector")
    if name in FIXED:
        schedule_checks = {"fixed_D":(10, 17), "fixed_E3_F2":(0, None), "observer":(12, 32)}
        at, center = schedule_checks[name]
        check(at == t and (center is None or center == shadow["center"]), f"Fixed example {name}")
        if name == "fixed_E3_F2":
            check((times[BASE], times[ONCE], times[REPEAT], times["CKL"]) == (26,27,27,27),
                  "Archived E3 F2 loss example")
    def cumulative(policy, step):
        # Once an execution finishes it has completed exactly N operations.
        seq = timeline_by_arm[policy]
        return seq[min(step, len(seq)-1)]["cumulative"]
    end = max(times[p] for p in ARMS)
    lead = [dict(case=name, pair_id=k, step=j, offset=j-t,
                 once_minus_KCL=cumulative(ONCE,j)-cumulative(BASE,j),
                 repeat_minus_KCL=cumulative(REPEAT,j)-cumulative(BASE,j))
            for j in range(end)]
    check(lead[-1]["once_minus_KCL"] == lead[-1]["repeat_minus_KCL"] == 0, "Cumulative totals")
    info = {x:records[BASE].get(x) for x in INFO}
    row = dict(info, case=name, observed=1, t_first=t, center=shadow["center"],
               extra_leaf=shadow["first"], original_leaf=anchor[BASE]["commits"][0],
               first_state=e["common_state_id"], next_repeat=second["step"] if second else None,
               corrections=len(repeat_events), T0=times[BASE], T1=times[ONCE], TR=times[REPEAT],
               CKL=times["CKL"], CL=times.get("CL"), CK=times.get("CK"), G1=g1, G_plus=extra, GR=gr,
               first_catch_up=next((r["step"] for r in lead[t+1:] if r["repeat_minus_KCL"] <= 0),None),
               first_trailing=next((r["step"] for r in lead[t+1:] if r["repeat_minus_KCL"] < 0),None))
    focus = sorted({shadow["center"], *shadow["leaves"]})
    related = sorted(set(focus).union(x["id"] for x in reference["operations"]
                                      if set(x["predecessors"]).intersection(focus)))
    finish = {p:{x["operation"]:x["step"] for x in raw[p]["schedule"]} for p in ARMS}
    operations = [dict(operation=i, direct_member=i in focus,
                       dependencies=reference["operations"][i]["predecessors"],
                       steps={p:finish[p][i] for p in ARMS}) for i in related]
    window = {p:seq[max(0,t-1):t+4] for p, seq in timeline_by_arm.items()}
    sources = {p:{x:records[p][x] for x in ("source","raw_file","raw_sha256","run_id")} for p in raw}
    detail = dict(summary=row, sources=sources, first_choice=e, next_correction=second,
                  local_window=window, affected_operations=operations,
                  corrections=[x["step"] for x in repeat_events],
                  correction_state_ids=[x["common_state_id"] for x in repeat_events],
                  first_label="The correction state is common. Later rows are aligned by physical step only.")
    return row, detail, [r for seq in timeline_by_arm.values() for r in seq], lead


def chart(index, by_case, output=None):
    """Lead is a cumulative operation count; the rightmost column is time saved."""
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib import font_manager
    import matplotlib.pyplot as plt
    from matplotlib.patches import Rectangle

    font = Path("/System/Library/Fonts/AppleSDGothicNeo.ttc")
    ko = font.exists()
    if ko:
        font_manager.fontManager.addfont(font)
        plt.rcParams["font.family"] = font_manager.FontProperties(fname=font).get_name()
    def lang(k, e):
        return k if ko else e
    labels = {
        "fixed_D": lang("기존 D", "Prior D"),
        "fixed_E3_F2": lang("기존 E3", "Prior E3"),
        "observer": lang("관측기 대조", "Observer"),
        "gain": lang("최대 단축", "Largest gain"),
        "loss": lang("최대 증가", "Largest loss"),
        "tie": lang("발동 후 동률", "Triggered tie"),
    }
    ink, steel, teal, terra = "#153349", "#486476", "#006c60", "#af4324"
    plt.rcParams.update({"axes.unicode_minus": False, "pdf.fonttype":42, "text.color":ink})
    fig = plt.figure(figsize=(14.5, 8.25), facecolor="white")
    fig.text(.043,.924,lang("첫 교정 이후의 누적 완료 수와 최종 시간",
                            "Cumulative progress and final time after the first correction"),
             size=22, weight="bold")
    fig.text(.044,.871,lang("가운데 각 칸은 해당 step까지 반복형이 기존 KCL보다 더 완료한 연산 수다. 오른쪽은 정책별 전체 실행 시간과 단축량이다.",
                             "Each cell counts extra operations completed by the repeated rule over KCL, through that step. The right side reports time in steps."),
             size=12.2, color=steel)
    ax = fig.add_axes([.045,.161,.915,.659])
    ax.set(xlim=(0,100), ylim=(-.2,10.75))
    ax.axis("off")
    ax.text(.4,10.22,lang("선정 기준", "Selection"), weight="bold", size=12)
    ax.text(12.7,10.22,lang("입력 / 배치", "Input / layout"), weight="bold", size=12)
    ax.text(30.2,10.22,lang("첫 교정 t", "First t"), ha="center", weight="bold", size=11.4)
    for i, offset in enumerate((-1,0,1,2,3,4)):
        x = 35.1+i*5.55
        ax.text(x+2.62,10.22, "t"+(signed(offset) if offset else ""), ha="center",
                weight="bold", color=steel, size=11.6)
    for col, label in zip((72,79.4,86.8,95),("KCL",lang("일회", "Once"),lang("반복", "Repeat"),
                                             lang("반복 단축", "Saved"))):
        ax.text(col,10.22,label,ha="center",size=11.6,weight="bold")
    ax.plot([0,100],[9.91]*2,color=steel,lw=.9)
    for j, r in enumerate(index):
        y = 9.35-j*1.025
        name = r["case"]
        if j in (3,6):
            ax.plot([0,100],[y+.52]*2,color="#b4c8d2",lw=.85)
        label = labels[name] if name in labels else labels[r["selector"]]
        ax.text(.4,y,label,va="center",size=11.6)
        if not r["observed"]:
            family = "QAOA" if r["family"]=="qaoa" else "Random"
            ax.text(12.7,y,family,va="center",size=11.2)
            ax.text(30.2,y,lang("해당 조건 없음","No qualifying case"),color=steel,va="center",size=11.5)
            continue
        sample = (r["template"] if r["template"] else r["seed"]) + " / " + r["layout"]
        if name == "fixed_E3_F2":
            sample = r["template"]+" / F2"
        ax.text(12.7,y,sample,va="center",size=11.1,color=steel)
        ax.text(30.2,y,str(r["t_first"]),ha="center",va="center",weight="bold",size=12.1)
        points = {x["offset"]:x["repeat_minus_KCL"] for x in by_case[name]}
        for i, offset in enumerate((-1,0,1,2,3,4)):
            value = points.get(offset)
            color = teal if value and value>0 else terra if value else steel
            x = 35.1+i*5.55
            ax.add_patch(Rectangle((x,y-.415),5.20,.83,ec="none",fc=color,
                                   alpha=.07 if not value else .13+.033*min(abs(value),4)))
            ax.text(x+2.62,y,signed(value) if value is not None else "–",ha="center",va="center",
                    weight="bold",size=12.6,color=color)
        for x, field in zip((72,79.4,86.8),("T0","T1","TR")):
            ax.text(x,y,str(r[field]),ha="center",va="center",size=12)
        ax.text(95,y,signed(r["GR"]),ha="center",va="center",weight="bold",size=13,
                color=teal if r["GR"] > 0 else terra if r["GR"] < 0 else steel)
    fig.text(.045,.094,lang("기존 3개 사례 아래에 새 F1의 QAOA와 Harvest random을 차례로 표시했다. 마지막 열은 KCL 시간에서 반복형 시간을 뺀 값이다.",
                            "The three controls are followed by new F1 cases for QAOA and Harvest random. Saved steps are KCL time minus repeat time."),
             size=11.2,color=steel)
    fig.text(.045,.051,lang("첫 교정 때는 같은 상태에서 연산이 하나 더 완료된다. 그 뒤에는 같은 시각이라도 후보와 포트가 다를 수 있다. 대시는 관측할 step이 없다는 뜻이다.",
                            "Only the first correction has an identical pre-state. Later rows compare elapsed steps, and dashes denote an unavailable step."),
             size=11.1,color=steel)
    if output is None:
        return fig
    fig.savefig(output/"timeline.png", dpi=155)
    fig.savefig(output/"timeline.pdf", metadata={"CreationDate":None})
    plt.close(fig)


def opposite_counts(groups):
    counts = defaultdict(Counter)
    for records in groups.values():
        ref = records[BASE]
        key = ref["block"], ref["family"], ref["supply"]
        t0, t1, tr = (int(records[p]["makespan"]) for p in ARMS)
        counts[key]["valid"] += 1
        counts[key]["first_gain_later_loss"] += int(t0 > t1 < tr)
        counts[key]["first_loss_later_gain"] += int(t0 < t1 > tr)
    return [dict(block=b, family=f, supply=s, **c,
                 opposite=c["first_gain_later_loss"]+c["first_loss_later_gain"])
            for (b,f,s),c in sorted(counts.items())]


def main():
    check(sha(PLAN) == PLAN_HASH, "Plan version")
    input_sha = sha(F/"runs.csv")
    groups, chosen, cohort = selection(rows(F/"runs.csv"))
    index, trajectories, leads, details = [], [], {}, {}
    for choice in chosen:
        name, key = choice["case"], choice["pair_id"]
        if not key:
            index.append(dict(choice, observed=0))
            continue
        summary, detail, path, lead = evidence(name, groups[key])
        check(choice.get("selected_gap", summary["GR"]) == summary["GR"], f"Selection mismatch {name}")
        index.append({**choice, **summary, "file": name+".json"})
        details[name] = detail
        trajectories.extend(path)
        leads[name] = lead
    check(input_sha == sha(F/"runs.csv") and len(index) == 9, "Run input changed")
    OUT.mkdir(exist_ok=True)
    for name, detail in details.items():
        save(OUT/(name+".json"), detail)
    table(OUT/"index.csv", index)
    table(OUT/"steps.csv", trajectories)
    table(OUT/"first_window.csv", [r for r in trajectories if -1 <= r["offset"] <= 3])
    table(OUT/"cumulative_lead.csv", [r for series in leads.values() for r in series])
    table(OUT/"opposite_effects.csv", opposite_counts(groups))
    save(OUT/"selection.json", dict(
        plan_sha256=PLAN_HASH, index_source_sha256=input_sha, analysis_sha256=sha(Path(__file__)),
        fixed=FIXED, planned_examples=9, observed_examples=len(details), selection=chosen,
        new_F1=cohort, rules=["Use strictly positive or negative G_R. Tied time requires a real repeat-policy activation.",
                             "Rank by descending absolute G_R within type, then ascending pair_id.",
                             "All event steps are zero based. The cumulative lead is an operation count, not a time saving."]))
    chart(index, leads, OUT)
    for r in index:
        print(r["case"], r.get("pair_id") or "absent",
              {k:r.get(k) for k in ("t_first","T0","T1","TR","G1","G_plus","GR")})


if __name__ == "__main__":
    main()
