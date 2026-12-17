"""Selected common-state examples and an exploratory direct F3/F5 alignment check."""
from collections import Counter,defaultdict
from pathlib import Path
import gzip
import json
from analyze import write_csv,first_divergence
from batch import write_json
from experiment import file_sha,POLICIES
from identity_analysis import resource_key
from supply_batch import ROOT,ORDER
from supply_tables import table
from verify_replay import check


def load_raw(r):
    f=Path(r["raw_file"])
    check(file_sha(f)==r["raw_sha256"],"Raw source")
    raw=json.loads(gzip.decompress(f.read_bytes()))
    check(raw["run_id"]==r["run_id"] and raw["policy"]==r["policy"] and raw["status"]=="complete","Raw link")
    return raw


def structural_trace(raw):
    active=[a for a in raw["admission"] if a["admitted"]]
    idx={a["step"]:i for i,a in enumerate(active)}
    commits=defaultdict(dict)
    for row in raw["schedule"]:
        commits[idx[row["step"]]][row["operation"]]=resource_key(row)
    ids=[tuple(sorted(commits[i])) for i in range(len(active))]
    ports=defaultdict(dict)
    for x in raw["schedule"]:
        ports[idx[x["step"]]][x["operation"]]=x["terminals"][0]
    choices=[(idx[x["step"]],x["drop_index"],x["chosen"]) for x in raw["decisions"]]
    return ids,ports,commits,choices,[(x["ready"],x["admitted"],x["ready_terminals"]) for x in active]


def aligned(runs):
    idx={(x["instance"],x["layout"],x["policy"],x["supply"]):x for x in runs}
    out=[]
    for k,row in idx.items():
        if k[3]!="F3":continue
        other=idx[(*k[:3],"F5")]
        if row["status"]!="complete" or other["status"]!="complete":continue
        a=load_raw(row)
        b=load_raw(other)
        x,y=structural_trace(a),structural_trace(b)
        n=len(a["operations"])
        q=(n-1)//3
        t3=sorted(v["step"] for v in a["schedule"])
        t5=sorted(v["step"] for v in b["schedule"])
        mismatches=sum(v!=u+2*(j//3) for j,(u,v) in enumerate(zip(t3,t5)))
        out.append(dict(instance=k[0],layout=k[1],policy=k[2],f3_run_id=row["run_id"],f5_run_id=other["run_id"],
            n=n,q=q,f3_steps=a["makespan"],f5_steps=b["makespan"],f5_minus_f3=b["makespan"]-a["makespan"],
            wait_diff=other["wait_steps"]-row["wait_steps"],same_exec_sets=x[0]==y[0],
            same_op_ports=x[1]==y[1],same_committed_routes=x[2]==y[2],same_choices=x[3]==y[3],
            same_admission=x[4]==y[4],mismatched_event_times=mismatches,
            all_event_times_match=(mismatches==0 and n==len(t3)==len(t5)),
            makespan_shift_2q=(b["makespan"]-a["makespan"]==2*q)))
    write_csv(ROOT/"f3_f5_alignment.csv",out)
    print("F3 F5",len(out),{k:sum(x[k] for x in out) for k in out[0] if k.startswith(("same_","all_event","makespan_shift"))},flush=True)


def examine(pair,idx):
    k=pair["pair_id"]
    records=[load_raw(idx[k,p]) for p in POLICIES]
    event=first_divergence(*records)
    info={k:pair.get(k) for k in ("supply","pair_id","congestion_steps","criticality_steps","delta_steps","delta_pct",
            "t_drop","t_exec","t_resource","t_resource_same","first_same_port","first_state_id")}
    info["first_candidates"]=event["candidates"] if event else []
    info["first_overfull"]=event["overfull"] if event else []
    info["per_policy"]={}
    step_rows=[]
    for r in records:
        pol=r["policy"]
        selected=idx[k,pol]
        times={x["operation"]:x["step"] for x in r["schedule"]}
        resources={x["operation"]:x["terminals"][0] for x in r["schedule"]}
        drops=defaultdict(list)
        completed=defaultdict(list)
        for e in r["decisions"]:
            drops[e["step"]].append(e["chosen"])
        for x in r["schedule"]:
            completed[x["step"]].append(x["operation"])
        for t,entry in enumerate(r["admission"]):
            step_rows.append(dict(supply=pair["supply"],policy=pol,run_id=r["run_id"],step=t,
                ready=json.dumps(entry["ready"]),admitted=json.dumps(entry["admitted"]),
                available_ports=json.dumps(entry["ready_terminals"]),dropped=json.dumps(drops[t]),
                committed=json.dumps(completed[t]),ports=json.dumps([resources[i] for i in completed[t]])))
        most=selected["max_defer_op"]
        repeats=[dict(step=d["step"],drop_index=d["drop_index"],chosen=d["chosen"],congestion=d["congestion"],
                  criticality=d["criticality"],candidate_levels=[(v["operation"],v["criticality"]) for v in d["candidates"]])
                 for d in r["decisions"] if d["chosen"]==most]
        targets=sorted({event[p] for p in POLICIES}) if event else []
        info["per_policy"][pol]=dict(run_id=r["run_id"],source=selected["raw_file"],raw_sha256=selected["raw_sha256"],
                wait_steps=selected["wait_steps"],defers=r["defers"],most_deferred=most,
                most_deferred_agreement=selected["max_defer_same_shadow"],most_deferred_level_tie=selected["max_defer_equal_levels"],
                repeat_events=repeats,first_choice=event[pol] if event else None,
                first_ready=r["admission"][event["step"]]["ready"] if event else None,
                first_admitted=r["admission"][event["step"]]["admitted"] if event else None,
                first_commit=completed[event["step"]] if event else None,first_drops=drops[event["step"]] if event else None,
                commits_at_first_exec=completed[pair["t_exec"]] if pair.get("t_exec") is not None else None,
                last_commit=completed[r["makespan"]-1],target_times={str(i):times[i] for i in targets},
                successors={str(i):[(x["id"],times[x["id"]]) for x in r["operations"] if i in x["predecessors"]] for i in targets})
    return info,step_rows


def examples(pairs,runs):
    idx={(r["pair_id"],r["policy"]):r for r in runs}
    grid={(r["instance"],r["layout"],r["supply"]):r for r in pairs if r["valid"]}
    selections=[("qft16_compact","qft-16","compact"),("random12_201202","harvest_random-12-s201202","compact")]
    for s in ("F1","F2"):
        for outcome in ("improved","worse"):
            valid=[r for r in pairs if r["valid"] and r["supply"]==s and r["outcome"]==outcome]
            if valid:
                v=min(valid,key=lambda r:(-abs(r["delta_steps"]),r["pair_id"]))
                selections.append((s.lower()+"_"+outcome,v["instance"],v["layout"]))
    root=ROOT/"cases"
    root.mkdir(exist_ok=True)
    index=[]
    for label,name,layout in selections:
        info,steps={},[]
        for s in ORDER:
            if (name,layout,s) not in grid: continue
            p=grid[name,layout,s]
            data,t=examine(p,idx)
            info[s]=data
            steps.extend(t)
            index.append(dict(example=label,instance=name,layout=layout,**{k:data[k] for k in
                ("supply","pair_id","congestion_steps","criticality_steps","delta_steps","delta_pct",
                 "t_drop","t_exec","t_resource","t_resource_same","first_same_port")}))
        write_json(root/(label+".json"),info)
        write_csv(root/(label+"_steps.csv"),steps)
    write_csv(root/"index.csv",index)
    print("Cases",selections,flush=True)


if __name__=="__main__":
    runs=table("runs.csv")
    aligned(runs)
    examples(table("summary.csv"),runs)
