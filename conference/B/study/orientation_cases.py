"""Select C's planned mechanism examples and draw their observed final-drop conflicts."""
import argparse
import csv
import gzip
import json
from collections import Counter, defaultdict
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.collections import LineCollection
from matplotlib.lines import Line2D
from matplotlib.patches import Patch, Rectangle

from analyze import first_divergence, write_csv
from batch import write_json
from experiment import POLICIES, digest, file_sha
from identity_analysis import compact, splits
from verify_replay import check, read

DEFAULT = Path("results/followup/C")
DIRECTIONS = ("O", "T")
NAVY, TEAL, ORANGE, RED = "#20476B", "#00847D", "#C26728", "#B23D46"


def select_cases(rows):
    """Match the control by number of shared factors, then smallest absolute gap change."""
    selected = {}
    available = [r for r in rows if str(r["valid"]).lower() == "true"]
    for layout in ("compact", "spaced"):
        matches = [r for r in available if (r["instance"], r["layout"], r["supply"]) == ("qft-24", layout, "U")]
        check(len(matches) <= 1, "Duplicate QFT 24q condition")
        selected["qft24_" + layout] = matches[0] if matches else None
    canonical = lambda r: (r["instance"], r["layout"], r["supply"])
    qaoa = [r for r in available if r["family"] == "qaoa"]
    reversals = [r for r in qaoa if r["classification"] == "reversal"]
    target = min(reversals, key=lambda r: (-abs(int(r["gap_change"])), canonical(r)), default=None)
    selected["qaoa_reversal"] = target
    controls = [r for r in qaoa if r["classification"] == "retained"]
    def control_key(r):
        matched = sum(r[f] == target[f] for f in ("width", "layout", "supply"))
        return -matched, abs(int(r["gap_change"])), canonical(r)
    selected["qaoa_control"] = min(controls, key=control_key, default=None) if target is not None else None
    return selected


def load_record(row, orientation, policy, layout):
    path = Path(row["raw_file"])
    check(file_sha(path) == row["raw_sha256"], f"Case raw hash mismatch at {path}")
    with gzip.open(path, "rt") as source:
        raw = json.load(source)
    check(raw["completed"] and raw["status"] == "complete" and raw["policy"] == policy and
          raw["pair_id"] == row["pair_id"] and raw["run_id"] == row["run_id"] and
          row["orientation"] == orientation and raw["makespan"] == int(row["makespan"]), "Case provenance")
    details = raw["identity"]["layout_details"]
    for key in ("mapping", "graph_sha256", "magic_terminals", "magic_port_positions"):
        check(layout[key] == details[key], "Geometry differs from recorded route state: "+key)
    return raw


def repeat_evidence(raw):
    counts = Counter(e["chosen"] for e in raw["decisions"])
    if not counts:
        return {"operation": None, "count": 0, "events": []}
    op = min(counts, key=lambda x: (-counts[x], x))
    details = []
    for event in raw["decisions"]:
        if event["chosen"] != op:
            continue
        details.append(dict(step=event["step"], drop_index=event["drop_index"], chosen=op,
                            congestion=event["congestion"], criticality=event["criticality"],
                            candidates=[(c["operation"],c["criticality"]) for c in event["candidates"]]))
    return dict(operation=op, count=len(details),
                same_choice=sum(e["congestion"] == e["criticality"] for e in details),
                all_candidate_levels_equal=sum(len({k for _,k in e["candidates"]}) == 1 for e in details),
                events=details)


def terminal_xy(layout, name):
    return layout["positions"][name]


def effective_geometry(layout, terminals):
    port = terminals[0]
    return dict(port=port, port_xy=terminal_xy(layout,port), ingress=layout["ingress"][port],
                terminal_xy={name:terminal_xy(layout,name) for name in terminals})


def event_record(event, records, layout):
    if event is None:
        return None
    t = event["step"]
    hot = {tuple(coord) for coord, _ in event["overfull"]}
    candidates = []
    for c in event["candidates"]:
        physical = effective_geometry(layout, c["terminals"])
        across_entrance = sorted(hot.intersection(map(tuple,physical["ingress"])).intersection(map(tuple,c["route_cells"])))
        candidates.append({**c, **physical, "overfull_port_ingress":across_entrance})
    event_out = {k:event[k] for k in ("step", "drop_index", "common_state_id", "overfull", "congestion", "criticality")}
    event_out.update(candidates=candidates, policies={})
    for policy, raw in records.items():
        peer = next(e for e in raw["decisions"] if e["common_state_id"] == event["common_state_id"])
        check(peer["candidates"] == event["candidates"] and peer["overfull"] == event["overfull"]
              and peer["active_routes"] == event["active_routes"], "Different conflict from same state")
        event_out["policies"][policy] = dict(
            chosen=peer["chosen"], ready=raw["admission"][t]["ready"], admitted=raw["admission"][t]["admitted"],
            ready_ports=raw["admission"][t]["ready_terminals"],
            dropped_in_step=[e["chosen"] for e in raw["decisions"] if e["step"] == t],
            committed=[row for row in raw["schedule"] if row["step"] == t])
    return event_out


def load_direction(pair, direction, runs, layout):
    k = pair[direction+"_pair_id"]
    raw_records, refs, repeats, commits = {}, {}, {}, {}
    for p in POLICIES:
        row = runs[k,direction,p]
        raw = load_record(row,direction,p,layout)
        repeats[p] = repeat_evidence(raw)
        raw_records[p] = compact(raw)
        refs[p] = {key:row[key] for key in ("pair_id","raw_file","raw_sha256","run_id","makespan")}
        commits[p] = {x["operation"]:x for x in raw["schedule"]}
        del raw
    con,crit = (raw_records[p] for p in POLICIES)
    check(con["operations"] == crit["operations"] and con["criticalities"] == crit["criticalities"], "Different circuits")
    check(con["makespan"]-crit["makespan"] == int(pair["D_"+direction]), "Case score mismatch")
    first = first_divergence(con,crit)
    times = splits(con,crit,first)
    if times["t_exec"] is None:
        times["resource_same_before_exec"] = False
    first_conflict = con["decisions"][0] if con["decisions"] else None
    report = dict(references=refs, split_times=times,
                  first_recorded_final_drop=event_record(first_conflict,raw_records,layout),
                  first_differing_drop=event_record(first,raw_records,layout),
                  repeat_defers=repeats,
                  at_first_exec={p: sorted(v["operation"] for v in raw_records[p]["schedule"] if v["step"]==times["t_exec"])
                                 for p in POLICIES} if times["t_exec"] is not None else None)
    return report, commits, con["operations"], con["criticalities"]


def linked_operations(label, layouts, ops, levels, evidence, schedules):
    focus = set()
    for d in DIRECTIONS:
        entry = evidence[d]["first_differing_drop"]
        if entry:
            focus.update(entry[p] for p in POLICIES)
    successors = {op:[x["id"] for x in ops if op in x["predecessors"]] for op in sorted(focus)}
    rows = []
    for op in ops:
        i = op["id"]
        item = {"example":label,"operation":i,"first_split_target":i in focus,
                "successor_of":json.dumps([q for q,s in successors.items() if i in s]),
                "bottom_level":levels[str(i)],"qubits":json.dumps(op["qubits"])}
        for d in DIRECTIONS:
            for p in POLICIES:
                x = schedules[d][p][i]
                name = d+"_"+p+"_"
                g = effective_geometry(layouts[d], x["terminals"])
                item.update({name+"step":x["step"], name+"port":g["port"], name+"port_xy":json.dumps(g["port_xy"]),
                             name+"port_ingress":json.dumps(g["ingress"]),
                             name+"terminal_xy":json.dumps(g["terminal_xy"],sort_keys=True),
                             name+"route_cells":sum(isinstance(node,list) for node in x["nodes"])})
        rows.append(item)
    return rows,successors


def configure_font():
    for f in (Path("/System/Library/Fonts/AppleSDGothicNeo.ttc"),
              Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc")):
        if f.exists():
            font_manager.fontManager.addfont(str(f))
            plt.rcParams["font.family"] = font_manager.FontProperties(fname=str(f)).get_name()
            break
    plt.rcParams.update({"axes.unicode_minus":False,"pdf.fonttype":42,"font.size":10.5})


def xy(node, layout):
    return terminal_xy(layout,node) if isinstance(node,str) else (node[0]+.5,node[1]+.5)


def draw_lattice(ax,layout):
    w,h=layout["width"],layout["height"]
    ax.set_xlim(-.05,w+.05)
    ax.set_ylim(h+.05,-.05)
    ax.set_aspect("equal")
    step=2 if max(w,h)<=16 else 4
    ticks=lambda n: list(range(0,n+1,step))
    ax.set_xticks(ticks(w));ax.set_yticks(ticks(h))
    ax.tick_params(length=0,labelsize=8,labelcolor="#65727A",pad=2)
    for s in ax.spines.values(): s.set_color("#A9B4BB")
    ax.grid(False)
    for i,cells in enumerate(layout["mapping"]):
        for x,y in cells:
            ax.add_patch(Rectangle((x,y),1,1,facecolor="#DFE5E8",edgecolor="#C7D1D6",lw=.4))
            ax.text(x+.5,y+.5,str(i),ha="center",va="center",fontsize=5.8,color="#70808B",clip_on=True)
    for x,y in layout.get("blocked",[]):
        ax.add_patch(Rectangle((x,y),1,1,facecolor="#B8C0C5",edgecolor="none"))
    for p in layout["magic_terminals"]:
        x,y=terminal_xy(layout,p)
        ax.plot(x,y,marker="v",ms=6.2,mec="#495667",mfc="white",mew=.8,zorder=5)
        ax.annotate(p.split(":")[1],(x,y),xytext=(0,5),textcoords="offset points",ha="center",fontsize=6.3,
                    color="#344659",zorder=6)


def draw_candidates(ax,event,layout):
    rows=event["candidates"]
    values=[event[p] for p in POLICIES]
    cands={v["operation"]:v for v in rows}
    for c in rows:
        cells=[xy(n,layout) for n in c["route_cells"]]
        if cells:
            x,y=zip(*cells)
            ax.scatter(x,y,s=10,c="#A1AAB3",zorder=2)
    for p,color,marker in (("congestion",ORANGE,"s"),("criticality",TEAL,"o")):
        c=cands[event[p]]
        if c["route_cells"]:
            pos=[xy(n,layout) for n in c["route_cells"]]
            x,y=zip(*pos)
            ax.scatter(x,y,s=32 if p=="congestion" else 17,edgecolors=color,facecolors="none",
                       marker=marker,lw=1.1,zorder=3)
        for term in c["terminals"]:
            x,y=xy(term,layout)
            ax.plot(x,y,marker="D",mfc="white",mec=color,ms=4.9,mew=1.1,zorder=7)
    for cell,_ in event["overfull"]:
        x,y=xy(cell,layout)
        ax.plot(x,y,marker="X",ms=7.2,mec="white",mew=.65,mfc=RED,zorder=8)
    return f"미룰 후보   C {values[0]}  ·  K {values[1]}"


def draw_commits(ax,record,layout,color):
    segments=[]
    for row in record["committed"]:
        segments.extend([[xy(a,layout),xy(b,layout)] for a,b in row["edges"]])
        for t in row["terminals"]:
            x,y=xy(t,layout)
            ax.plot(x,y,marker="D",mfc="white",mec=color,ms=5,mew=1.2,zorder=7)
    if segments: ax.add_collection(LineCollection(segments,colors=[color],lw=2.1,zorder=4))
    ids=[str(r["operation"]) for r in record["committed"]]
    return "실행 ID  "+", ".join(ids) if ids else "실행 0개"


def figure(root,label,pair,evidence,layouts,key,name):
    configure_font()
    fig,axes=plt.subplots(2,3,figsize=(13.4,9.9))
    fig.subplots_adjust(left=.067,right=.962,top=.816,bottom=.127,wspace=.25,hspace=.54)
    is_first=key=="first_recorded_final_drop"
    fig.text(.048,.954,f'{pair["family"].upper()} {pair["width"]}큐비트 · {pair["layout"].capitalize()} · '
             +("첫 final drop" if is_first else "최초 정책 선택 차이"),fontsize=20,weight="bold",color="#18374B")
    fig.text(.048,.914,"왼쪽은 첫 충돌의 후보 cell, 가운데와 오른쪽은 그 step에서 최종 실행된 경로다. "
             "패치 안의 숫자는 논리 qubit ID다." if is_first else
             "왼쪽은 첫 선택 분기의 후보 cell, 가운데와 오른쪽은 그 step에서 최종 실행된 경로다. 패치 안의 숫자는 논리 qubit ID다.",
             color="#435B67",fontsize=11)
    for i,d in enumerate(DIRECTIONS):
        event=evidence[d][key]
        layout=layouts[d]
        for j,ax in enumerate(axes[i]):
            draw_lattice(ax,layout)
            if event is None:
                foot="해당 사건 없음"
            elif j==0:
                foot=draw_candidates(ax,event,layout)
            else:
                p=POLICIES[j-1]
                foot=draw_commits(ax,event["policies"][p],layout,NAVY if j==1 else TEAL)
            if j==0:
                hdr=("원래 O" if d=="O" else "전치 T")+(f' · step {event["step"]}' if event else "")+"   후보"
            else:
                hdr=POLICIES[j-1].capitalize()+" 실행"
            ax.set_title(hdr,fontsize=12.5,pad=6,color="#243E50",weight="bold")
            ax.set_xlabel(foot,fontsize=10,labelpad=3,color="#34536B")
    handles=[Patch(fc="#DFE5E8",label="데이터 패치"),Line2D([],[],marker="v",ls="",mfc="white",mec="#495667",label="magic 포트"),
             Line2D([],[],marker="s",ls="",mfc="none",mec=ORANGE,label="C가 미룰 후보"),
             Line2D([],[],marker="o",ls="",mfc="none",mec=TEAL,label="K가 미룰 후보"),
             Line2D([],[],marker="X",ls="",color=RED,label="용량 초과 cell"),
             Line2D([],[],marker="D",ls="",mfc="white",mec=NAVY,label="선택 terminal"),
             Line2D([],[],color=NAVY,lw=2,label="확정 경로")]
    fig.legend(handles=handles,loc="lower center",ncol=7,frameon=False,bbox_to_anchor=(.5,.024),
               fontsize=9.6,handletextpad=.4,columnspacing=1.25)
    root.mkdir(exist_ok=True,parents=True)
    fig.savefig(root/(name+".png"),dpi=160,facecolor="white")
    fig.savefig(root/(name+".pdf"),facecolor="white")
    plt.close(fig)


def build(root):
    def csv_rows(name):
        with (root/name).open(newline="") as src:
            return list(csv.DictReader(src))
    pair_rows=csv_rows("orientation_pairs.csv")
    run_rows=csv_rows("runs.csv")
    runs={(r["pair_id"],r["orientation"],r["policy"]):r for r in run_rows}
    check(len(runs)==len(run_rows),"Ambiguous run references")
    maps=read(root/"layout_map.json")["layouts"]
    selection=select_cases(pair_rows)
    out=root/"cases"
    out.mkdir(parents=True,exist_ok=True)
    write_json(out/"selection.json",selection)
    idx=[]
    operations=[]
    for label,pair in selection.items():
        if pair is None:
            idx.append(dict(example=label,status="absent"))
            continue
        layouts={}
        directions={}
        schedules={}
        dag=None
        for d in DIRECTIONS:
            layout=maps[f'{pair["width"]}-{pair["layout"]}-{d}']
            layouts[d]=layout
            directions[d],schedules[d],ops,levels=load_direction(pair,d,runs,layout)
            op_hash=digest([ops,levels])
            if dag is None:dag=op_hash
            check(op_hash==dag,"Different operation index or level across orientation")
        linked,successors=linked_operations(label,layouts,ops,levels,directions,schedules)
        operations.extend(linked)
        break_items=[r for r in linked if r["first_split_target"] or r["successor_of"]!="[]"]
        write_json(out/(label+".json"),dict(pair=pair,directions=directions,successors=successors,
                   first_targets_and_successors=break_items,operations_and_levels_sha256=dag))
        for d in DIRECTIONS:
            data=directions[d]
            first=data["first_differing_drop"]
            conflict=data["first_recorded_final_drop"]
            rates={k:pair[k] for k in ("D_O","D_T","R_O","R_T","gap_change","rate_change_pp","classification")}
            x=dict(example=label,status="observed",instance=pair["instance"],width=pair["width"],layout=pair["layout"],
                   supply=pair["supply"],orientation=d,**rates,**data["split_times"],
                   first_final_drop_step=conflict["step"] if conflict else None)
            for p in POLICIES:
                x[p+"_steps"]=int(data["references"][p]["makespan"])
                x[p+"_first_choice"]=first[p] if first else None
                x[p+"_first_commit"]=json.dumps(data["at_first_exec"][p]) if data["at_first_exec"] else None
            idx.append(x)
        if label.startswith("qft24"):
            base="case_"+label
            figure(root/"figures",label,pair,directions,layouts,"first_recorded_final_drop",base)
            if any(x["split_times"]["t_drop"]!= (x["first_recorded_final_drop"] or {}).get("step") or
                   (x["first_differing_drop"] or {}).get("drop_index")!=(x["first_recorded_final_drop"] or {}).get("drop_index")
                   for x in directions.values()):
                figure(root/"figures",label,pair,directions,layouts,"first_differing_drop",base+"_divergence")
    write_csv(out/"index.csv",idx)
    write_csv(out/"operation_comparison.csv",operations)
    return selection


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root",type=Path,default=DEFAULT)
    result=build(parser.parse_args().root)
    print({k:(v["instance"],v["layout"],v["supply"]) if v else None for k,v in result.items()})
