"""Pair original and transposed actual traces; keep the complete per-step resource count."""
import argparse,csv,gzip,json,time
from collections import defaultdict
from pathlib import Path
from statistics import mean
from analyze import pair_rows,write_csv
from analyze_expanded import read_run
from batch import write_json
from experiment import digest,file_sha,POLICIES
from identity_analysis import compact,splits,resource_key
from identity_check import indexed
from orientation_batch import A,B,ROOT,ORDER,folder,load,load_master,source
from supply_metrics import metrics
from verify_replay import read,check


def classify(a,b):
    if a*b<0:return "reversal"
    if a*b>0:return "retained"
    if not a and not b:return "both_tied"
    return "emerged" if not a else "disappeared"


def cell_usage(raw,geo,emit):
    access=set(map(tuple,geo["accessible_coordinates"]))
    check(len(access)==geo["accessible_cells"]>0,"Accessible cells")
    steps=defaultdict(set)
    for r in raw["schedule"]:
        cells={tuple(x) for x in r["nodes"] if isinstance(x,list)}
        check(cells<=access and not (steps[r["step"]]&cells),"Blocked or overlapping committed route")
        steps[r["step"]].update(cells)
    total=peak=0
    for t in range(raw["makespan"]):
        n=len(steps[t]);total+=n;peak=max(peak,n)
        emit(dict(run_id=raw["run_id"],step=t,used_cells=n,accessible_cells=len(access),use_pct=100*n/len(access)))
    return dict(cell_steps=total,accessible_cells=len(access),peak_cells=peak,
                mean_used_cells=total/raw["makespan"],mean_use_pct=100*total/(raw["makespan"]*len(access)),
                peak_use_pct=100*peak/len(access))


def resource_splits(left,right):
    # Restrict to steps where the exact same set of occurrences was completed.
    def steps(raw):
        out=defaultdict(dict)
        for r in raw["schedule"]:out[r["step"]][r["operation"]]=resource_key(r)
        return out
    a,b=steps(left),steps(right)
    tport=tpath=tterminal=None
    changed=ports=paths=0
    for t in sorted(set(a)|set(b)):
        l,r=a[t],b[t]
        if l.keys()!=r.keys():continue
        if l==r:continue
        changed+=1
        port=any(l[k][0]!=r[k][0] for k in l)
        term=any(l[k][1]!=r[k][1] for k in l)
        path=any(l[k][2:]!=r[k][2:] for k in l)
        if port and tport is None:tport=t
        if term and tterminal is None:tterminal=t
        if path and tpath is None:tpath=t
        ports+=port;paths+=path
    return dict(t_port_same=tport,t_route_same=tpath,t_terminal_same=tterminal,
                same_set_resource_steps=changed,same_set_port_steps=ports,same_set_route_steps=paths)


def one(c,stages,setting,refs,baseidx,geo,emit,previous):
    k=c["pair_id"];s=c["mode"];ori=c["orientation"]
    origin=ori=="O"
    o=refs[c["original_pair_id"]]; orig=o["case"]
    src=("B" if s=="F1" else "A1") if origin else "C"
    root=(B if s=="F1" else A) if origin else folder(s)
    mid=o["runs"]["congestion"]["manifest_id"] if origin else stages[s]["manifest_id"]
    common=dict(pair_id=k,instance=c["instance"],family=c["family"],width=c["width"],seed=c["seed"],
        layout=c["layout"],supply=s,orientation=ori,shape="x".join(map(str,c["shape"])),source=src,
        manifest_id=mid,condition_id=c["condition_id"],geometry_key=c["geometry_key"],original_pair_id=c["original_pair_id"],
        operations=c["identity"]["operations"],input_sha256=c["identity"]["input_sha256"],
        dag_sha256=c["identity"]["dag_sha256"],layout_sha256=c["identity"]["layout_sha256"],
        graph_sha256=c["identity"]["layout_details"]["graph_sha256"],geometry_sha256=geo["geometry_sha256"])
    rr=[];traces=[]
    for pol in POLICIES:
        info=o["runs"][pol];idx=(k,pol)
        case,job=baseidx[idx] if origin else setting[idx]
        rec,raw=read_run(root,case,job,mid)
        flat={**rec,**common}
        if rec["status"]=="complete" and rec["makespan"]:
            check(raw["identity"]==c["identity"] and raw["identity"]["supply"]==orig["identity"]["supply"] and
                  digest([c["width"],raw["operations"]])==orig["identity"]["dag_sha256"],"PCB or supply mismatch")
            levels=digest(raw["criticalities"])
            check(levels==info["levels_sha256"],"Different bottom levels")
            if origin:
                check(all(rec[x]==info[x] for x in ("run_id","attempt","raw_sha256","makespan")),"O link mismatch")
            flat.update(metrics(raw))
            flat.update(cell_usage(raw,geo,emit))
            flat.update(raw_file=str(root/"runs"/rec["run_id"]/("attempt-%03d"%rec["attempt"])/"raw.json.gz"),
                        levels_sha256=levels)
            traces.append(compact(raw))
        else:
            check(not origin,"Missing reference pair")
            traces.append(raw)
        rr.append(flat);del raw
    rows,evidence=pair_rows({"cases":[c]},traces)
    pair={**rows[0],**common,"valid":k in evidence}
    if pair["valid"]:
        left,right,event=evidence[k]
        pair.update(splits(left,right,event),**resource_splits(left,right))
        pair["resource_same_without_exec_difference"]=pair["t_exec"] is None and pair["t_resource_same"] is not None
        if pair["t_exec"] is None:pair["resource_same_before_exec"]=False
        check((pair["same_set_resource_steps"]>0)==(pair["t_resource_same"] is not None),"resource splits")
        pair["opportunity"]="different_choice" if event else "same_choice" if left["defers"] else "no_drop"
        if event:
            peer=next(e for e in right["decisions"] if e["common_state_id"]==event["common_state_id"])
            check(event["candidates"]==peer["candidates"] and event["active_routes"]==peer["active_routes"],"First state mismatch")
            cand={v["operation"]:v for v in event["candidates"]}
            for pol in POLICIES:
                q=cand[event[pol]]
                pair[pol+"_first_choice"]=q["operation"]
                pair[pol+"_first_port"]=q["terminals"][0]
                pair[pol+"_first_route_size"]=q["route_size"]
            pair["first_same_port"]=pair["congestion_first_port"]==pair["criticality_first_port"]
        if s=="F5":
            pair["r"]=rr[0]["r"]
            pair["bound_applicable"]=all(z["bound_applicable"] for z in rr)
            check(not pair["bound_applicable"] or abs(pair["delta_steps"])<=pair["r"],"F5 bound")
        for run in rr:
            for field in ("run_id","raw_sha256","mean_use_pct","peak_use_pct","cell_steps","wait_steps","levels_sha256"):
                pair[run["policy"]+"_"+field]=run[field]
        if origin:
            for f in ("outcome","delta_steps","t_drop","t_exec","t_resource","t_resource_same"):
                check(previous[k][f]==("" if pair[f] is None else str(pair[f])),"A/B summary discrepancy")
    return pair,rr


def collect(follow):
    master=load_master(); stages={s:load(s) for s in ORDER}
    srcA,_,_=source()
    from supply_batch import load_stage
    baseidx={**indexed(srcA),**indexed(load_stage("main"))}
    setting={};refs={};cases=[]
    for s in ORDER:
        m=stages[s];setting.update(indexed(m));refs.update(m["reference_links"])
        for t in m["cases"]:
            cases.extend([refs[t["original_pair_id"]]["case"],t])
    check(len(cases)==len({c["pair_id"] for c in cases})==1260,"Case uniqueness")
    seq={c["pair_id"]:c for c in cases};g=read(ROOT/"layout_map.json")["layouts"]
    with (B/"summary.csv").open(newline="") as f: prior={r["pair_id"]:r for r in csv.DictReader(f)}
    pending={c["pair_id"]:c for c in sorted(cases,key=lambda c:c["orientation"])}
    done={};count=0
    def phases():
        out={}
        for s in ORDER:
            f=folder(s)/"progress.json"
            q=read(f) if f.exists() else {}
            if q:check(q["manifest_id"]==stages[s]["manifest_id"],"Wrong progress")
            out[s]=q.get("state","pending")
        return out
    if not follow and any(s!="finished" for s in phases().values()):raise ValueError("Use --follow or finish batch")
    dst=ROOT/"resource_steps.jsonl.gz";tmp=dst.with_suffix(".gz.tmp")
    def progress(state):
        write_json(ROOT/"analysis_progress.json",dict(state=state,pairs=len(done),planned=1260,steps=count,manifest_id=master["manifest_id"]))
    with tmp.open("wb") as f,gzip.GzipFile(filename="",fileobj=f,mode="wb",mtime=0,compresslevel=2) as out:
        def emit(row):
            nonlocal count
            out.write((json.dumps(row,separators=(",",":"))+"\n").encode());count+=1
        progress("running")
        while pending:
            st=phases();n=len(pending)
            for k in list(pending):
                c=pending[k];s=c["mode"]
                if c["orientation"]=="T" and st[s]!="finished":
                    if st[s]=="pending" or not all(any((folder(s)/"runs"/setting[k,p][1]["run_id"]).glob("attempt-*/record.json"))
                                                     for p in POLICIES):continue
                done[k]=one(pending.pop(k),stages,setting,refs,baseidx,g[c["geometry_key"]],emit,prior)
                if len(done)%12==0:progress("running")
            if n==len(pending):time.sleep(4)
    while any(s=="running" for s in phases().values()):time.sleep(2)
    tmp.replace(dst)
    pairs=[];runs=[]
    for k in seq:
        pair,both=done[k];pairs.append(pair);runs.extend(both)
    check(len(runs)==len({r["run_id"] for r in runs})==2520 and sum(r["makespan"] or 0 for r in runs)==count,"Completeness")
    matched=[]
    for s in ORDER:
        for c in stages[s]["cases"]:
            o=done[c["original_pair_id"]][0];t=done[c["pair_id"]][0]
            v={k:t[k] for k in ("instance","family","width","seed","layout","supply","operations","dag_sha256","input_sha256")}
            v["valid"]=o["valid"] and t["valid"]
            for label,pair in (("O",o),("T",t)):
                for k in ("pair_id","shape","condition_id","graph_sha256","geometry_key","levels_sha256","outcome","opportunity",
                          "congestion_steps","criticality_steps","t_drop","t_exec","t_resource","t_resource_same",
                          "t_port_same","t_route_same","split_type","r","bound_applicable"):
                    v[label+"_"+k]=pair.get(k) if k!="levels_sha256" else pair.get("congestion_levels_sha256")
                v["D_"+label]=pair.get("delta_steps");v["R_"+label]=pair.get("delta_pct")
            if v["valid"]:
                check(v["O_levels_sha256"]==v["T_levels_sha256"] and v["O_condition_id"]!=v["T_condition_id"],"Incorrect matched pair")
                a,b=v["D_O"],v["D_T"]
                v.update(classification=classify(a,b),gap_change=b-a,rate_change_pp=v["R_T"]-v["R_O"],
                         both_nontie=a!=0 and b!=0,strict_reversal=a*b<0)
                for pol in POLICIES:
                    v[pol+"_T_minus_O"]=t[pol+"_steps"]-o[pol+"_steps"]
                check(v["gap_change"]==v["congestion_T_minus_O"]-v["criticality_T_minus_O"],"Paired contrast")
                if s=="F5":
                    v["bound_applicable"]=o["bound_applicable"] and t["bound_applicable"]
                    v["r"]=o["r"];check(v["r"]==t["r"],"F5 remainder")
            matched.append(v)
    write_csv(ROOT/"runs.csv",runs);write_csv(ROOT/"summary.csv",pairs)
    write_csv(ROOT/"orientation_pairs.csv",matched)
    keys=("instance","width","layout","supply","orientation","pair_id","valid","opportunity","t_drop","drop_index","first_state_id",
          "t_exec","t_resource","t_resource_same","t_port_same","t_route_same","t_terminal_same","resource_same_before_exec",
          "resource_same_after_exec","resource_same_without_exec_difference","only_drop_order_at_split","first_same_port","outcome")
    write_csv(ROOT/"divergence.csv",[{k:r.get(k) for k in keys} for r in pairs],list(keys))
    keys=("pair_id","run_id","source","policy","status","error")
    write_csv(ROOT/"failures.csv",[{k:r.get(k) for k in keys} for r in runs if r["status"]!="complete" or not r["makespan"]],list(keys))
    progress("reduced")
    print(len(matched),"matched units",sum(x["valid"] for x in matched),"valid",count,"steps")

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--follow",action="store_true")
    collect(p.parse_args().follow)
