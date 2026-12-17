"""Compare the same 528 input-layout units across each of four finite periods and a separate U."""
import csv
import json
from collections import Counter,defaultdict
from statistics import mean,median
from analyze import write_csv
from analyze_expanded import equal_cell_weights,OUTCOMES
from batch import write_json
from experiment import POLICIES
from supply_batch import ROOT,ORDER
from verify_replay import check,read

SPLITS=("no_choice_difference","immediate","delayed","same_execution")
FINITE=ORDER[:4]


def cast(k,v):
    if v=="":return None
    if k.endswith(("_id","sha256")) or k in {"seed_text","instance","family","supply","layout","source"}:return v
    if v in ("True","False"):return v=="True"
    try:return int(v)
    except ValueError:
        try:return float(v)
        except ValueError:return v


def table(file):
    with (ROOT/file).open(newline="") as f:
        return [{k:cast(k,v) for k,v in r.items()} for r in csv.DictReader(f)]


def group(rows,keys):
    out=defaultdict(list)
    for r in rows:out[tuple(r.get(k) for k in keys)].append(r)
    return out


def pct(x,n):
    return 100*x/n if n else None


def describe(values):
    return {k:f(values) if values else None for k,f in (("mean",mean),("median",median),("min",min),("max",max))}


def stats(rows):
    good=[r for r in rows if r["valid"]]
    n=len(good)
    out=dict(planned=len(rows),valid=n,excluded=len(rows)-n,inputs=len({r["instance"] for r in good}))
    for x in OUTCOMES:
        out[x]=sum(r["outcome"]==x for r in good)
    for x in ("no_drop","same_choice","different_choice"):
        out[x]=sum(r["opportunity"]==x for r in good)
    for x in SPLITS:
        out[x]=sum(r["split_type"]==x for r in good)
    check(sum(out[x] for x in OUTCOMES)==sum(out[x] for x in SPLITS)==n,"Partition")
    out["different_makespan"]=n-out["equal"]
    out["different_execution"]=sum(r["t_exec"] is not None for r in good)
    out["different_resource"]=sum(r["t_resource"] is not None for r in good)
    out["different_but_tied"]=sum(r["decision_changed"] and not r["delta_steps"] for r in good)
    out["only_drop_order_at_split"]=sum(r["only_drop_order_at_split"] for r in good)
    out["first_choices_same_port"]=sum(bool(r.get("first_same_port")) for r in good)
    out["resource_only_any"]=sum(r["t_resource_same"] is not None for r in good)
    for k in ("resource_same_before_exec","resource_same_after_exec","resource_same_without_exec_difference"):
        out[k]=sum(r[k] for r in good)
    out["choice_pct"]=pct(out["different_choice"],n)
    out["nonzero_pct"]=pct(out["different_makespan"],n)
    out["nonzero_given_choice_pct"]=pct(out["different_makespan"],out["different_choice"])
    for k in ("delta_steps","delta_pct","abs_delta_steps","abs_delta_pct","congestion_steps","criticality_steps"):
        values=[abs(r[k[4:]]) if k.startswith("abs_") else r[k] for r in good]
        out.update({f"{label}_{k}":v for label,v in describe(values).items()})
    w=equal_cell_weights(good)
    out["cells"]=w["cells"]
    out["balanced_delta_pct"]=w["mean_delta_pct"]
    for o in OUTCOMES:out["balanced_"+o+"_pct"]=w[o+"_pct"]
    return out


def trajectories(rs):
    valid=[r for r in rs if r["status"]=="complete" and r["makespan"]]
    finite=bool(rs[0]["cooldown"])
    def total(k):return sum(r[k] for r in valid)
    L=total("makespan")
    out=dict(planned_runs=len(rs),valid_runs=len(valid),steps=L)
    for k in ("ready_sum","admitted_sum","excluded_sum","admitted_steps","partial_admission_steps",
              "committed_sum","drop_steps","defers","repeat_defers","reroutes","routing_failure_steps","no_ready_steps"):
        out[k]=total(k)
    for k in ("available_sum","consumed","wait_steps","progress_violations"):
        out[k]=total(k) if finite else None
    for k in ("ready_sum","admitted_sum","committed_sum"):
        out[k+"_per_step"]=total(k)/L if L else None
    out.update(admission_pct=pct(total("admitted_sum"),total("ready_sum")),
               partial_step_pct=pct(total("partial_admission_steps"),L),
               drop_step_pct=pct(total("drop_steps"),L),
               drop_admitted_pct=pct(total("drop_steps"),total("admitted_steps")),
               wait_pct=pct(total("wait_steps"),L) if finite else None,
               consumed_available_pct=pct(total("consumed"),total("available_sum")) if finite else None)
    for k in ("slack","wait_steps","makespan","drop_step_pct","drop_admitted_pct"):
        v=[r[k] for r in valid if r.get(k) is not None]
        for name,x in describe(v).items():out[name+"_run_"+k]=x
    out["bound_eligible"]=sum(bool(r["bound_applicable"]) for r in valid) if finite else None
    return out


def compare(base,row):
    a,b=base["delta_steps"],row["delta_steps"]
    return dict(delta_vs_f1=b-a,abs_delta_vs_f1=abs(b)-abs(a),rate_vs_f1_pp=row["delta_pct"]-base["delta_pct"],
                reversal_vs_f1=a*b<0,outcome_changed_vs_f1=base["outcome"]!=row["outcome"])


def tables():
    rows=table("summary.csv")
    runs=table("runs.csv")
    check(len(rows)==2640 and len(runs)==5280,"Grid size")
    units=group(rows,["instance","layout"])
    check(len(units)==528,"Unit count")
    for unit,seq in units.items():
        check(len(seq)==5 and {r["supply"] for r in seq}==set(ORDER),"Unit coverage")
    by=group(rows,["supply"])
    main=[]; breakdown=[]; paths=[]; opportunity=[]; ties=[]; blocks=[]
    for s in ORDER:
        candidates=by[s,]
        main.append(dict(supply=s,**stats(candidates)))
        for keys in (("family",),("width",),("layout",),("family","width"),("family","width","layout"),("instance",)):
            for k,v in sorted(group(candidates,keys).items()):
                breakdown.append({"supply":s,"axis":"+".join(keys),**dict(zip(keys,k)),**stats(v)})
        for key,choices in (("split_type",SPLITS),("opportunity",("no_drop","same_choice","different_choice"))):
            for typ in choices:
                v=[r for r in candidates if r["valid"] and r[key]==typ]
                opportunity.append(dict(supply=s,axis=key,category=typ,pairs=len(v),
                                        **{o:sum(r["outcome"]==o for r in v) for o in OUTCOMES}))
        if s in ("F3","F5"):
            eligible=[r for r in candidates if r["valid"] and r.get("bound_applicable")]
            for z in ("all","0","1","2","positive"):
                def match(r):
                    return z=="all" or (z=="positive" and r["r"]>0) or str(r["r"])==z
                v=[r for r in eligible if match(r)]
                counts=stats(v)
                ties.append(dict(supply=s,remainder=z,expected=528,qualified=len(eligible),
                     invalid=sum(not r["valid"] for r in candidates),
                     progress_excluded=sum(r["valid"] and not r.get("bound_applicable") for r in candidates),
                     pairs=len(v),choice=counts["different_choice"],execution=counts["different_execution"],
                     **{o:counts[o] for o in OUTCOMES},tie_pct=pct(counts["equal"],len(v)),
                     forced_share_pct=pct(sum(r["r"]==0 for r in eligible),len(eligible))))
                if z=="0": check(counts["equal"]==len(v),"Forced ties")
        rr=[r for r in runs if r["supply"]==s]
        for policy in ("both",*POLICIES):
            v=[r for r in rr if policy=="both" or r["policy"]==policy]
            paths.append(dict(supply=s,policy=policy,**trajectories(v)))
            if s not in ("F3","F5"): continue
            for status in ("not_observed","last_full","persists","broken"):
                sub=[r for r in v if r["status"]=="complete" and r["block_status"]==status]
                first=[r for r in sub if r["first_block"] is not None]
                blocks.append(dict(supply=s,policy=policy,status=status,runs=len(sub),
                    remaining_nonzero=sum(r["remaining_after_block"]>0 for r in first),
                    with_later_drops=sum(r["drops_after_block"]>0 for r in first),
                    later_drops=sum(r["drops_after_block"] for r in first),
                    later_full_blocks=sum(r["later_full_blocks"] for r in first),
                    matching_later_blocks=sum(r["matching_later_blocks"] for r in first),
                    median_first_block=median(r["first_block"] for r in first) if first else None))
    contrasts=[]; ucomp=[]; uflow=Counter(); changes=[]; grid=[]
    for key,seq in sorted(units.items()):
        t={x["supply"]:x for x in seq}
        name,layout=key
        f=t["F1"];u=t["U"]
        common=dict(instance=name,family=f["family"],width=f["width"],seed=f["seed"],layout=layout)
        full=all(t[s]["valid"] for s in FINITE)
        wide={**common,"all_four_valid":full}
        for s in ORDER:
            y=t[s]
            for fld in ("pair_id","delta_steps","delta_pct","outcome","congestion_steps","criticality_steps"):
                wide[s+"_"+fld]=y.get(fld)
            good=f["valid"] and y["valid"]
            item={**common,"supply":s,"pair_id":y["pair_id"],"f1_pair_id":f["pair_id"],"valid":good,
                  "all_four_valid":full,"D1":f.get("delta_steps"),"D":y.get("delta_steps"),
                  "R1":f.get("delta_pct"),"R":y.get("delta_pct")}
            if good:item.update(compare(f,y))
            if s in FINITE:
                contrasts.append(item)
            else:
                item.update(u_outcome=u.get("outcome"),f1_outcome=f.get("outcome"))
                if good:uflow[u["outcome"],f["outcome"]]+=1
                ucomp.append(item)
        if full:
            mags=[abs(t[s]["delta_steps"]) for s in FINITE]
            wide["abs_nonincreasing"]=all(a>=b for a,b in zip(mags,mags[1:]))
            wide["ever_reversal"]=min(t[s]["delta_steps"] for s in FINITE)<0<max(t[s]["delta_steps"] for s in FINITE)
        grid.append(wide)
    for s in ORDER:
        v=[r for r in (ucomp if s=="U" else contrasts) if r["supply"]==s and r["valid"]]
        statsrow=dict(supply=s,valid=len(v),strict_reversal=sum(x["reversal_vs_f1"] for x in v),
                      changed_outcome=sum(x["outcome_changed_vs_f1"] for x in v),
                      larger_abs=sum(x["abs_delta_vs_f1"]>0 for x in v),
                      equal_abs=sum(x["abs_delta_vs_f1"]==0 for x in v),
                      smaller_abs=sum(x["abs_delta_vs_f1"]<0 for x in v))
        for metric in ("delta_vs_f1","abs_delta_vs_f1","rate_vs_f1_pp"):
            statsrow.update({name+"_"+metric:x for name,x in describe([r[metric] for r in v]).items()})
        changes.append(statsrow)
    flow=[dict(U=i,F1=j,pairs=uflow[i,j]) for i in OUTCOMES for j in OUTCOMES]
    balanced=[unit for unit in grid if unit["all_four_valid"]]
    for file,data in (("by_supply",main),("by_group",breakdown),("execution_metrics",paths),
                      ("split_outcomes",opportunity),("ties_by_remainder",ties),("block_patterns",blocks),
                      ("supply_contrasts",contrasts),("contrasts_summary",changes),("paired_grid",grid),
                      ("unlimited_vs_f1",ucomp),("unlimited_f1_transition",flow)):
        write_csv(ROOT/(file+".csv"),data)
    report=dict(main=main,all_four_valid=len(balanced),
        nonincreasing=sum(x["abs_nonincreasing"] for x in balanced),ever_reversal=sum(x["ever_reversal"] for x in balanced),
        complete_runs=sum(r["status"]=="complete" for r in runs),valid_pairs=sum(x["valid"] for x in rows),
        source_counts=dict(Counter(r["source"] for r in runs)),manifest_id=read(ROOT/"manifest.json")["manifest_id"],
        contrasts=changes,unlimited_f1=flow,batch=read(ROOT/"progress.json"))
    write_json(ROOT/"summary.json",report)
    for r in main:
        print(r["supply"],*[r[k] for k in OUTCOMES],round(r["mean_delta_pct"],5),r["different_choice"])


if __name__=="__main__":
    tables()
