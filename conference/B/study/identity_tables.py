"""Summarize the paired analysis without treating layouts or supplies as new circuits."""
import csv
from collections import Counter, defaultdict
from statistics import mean, median
from analyze import write_csv
from analyze_expanded import OUTCOMES, equal_cell_weights
from batch import write_json
from identity_batch import ROOT
from verify_replay import check, read

STAGES = ("a0","a1")
POLICIES = ("congestion","criticality")
TYPES = ("no_choice_difference","immediate","delayed","same_execution")
INDICES = ("all","changed","unchanged")


def as_value(x):
    if x=="": return None
    if x=="True": return True
    if x=="False": return False
    try: return int(x)
    except ValueError:
        try: return float(x)
        except ValueError: return x


def load_csv(p):
    with p.open(newline="") as f:
        return [{k:as_value(v) for k,v in r.items()} for r in csv.DictReader(f)]


def stage_row(r,s):
    return dict(instance=r["instance"],width=r["width"],family=r["family"],
                outcome=r[s+"_outcome"],delta_pct=r[s+"_delta_pct"])


def partitions(rows):
    yield "all",rows
    for changed,name in [(True,"changed"),(False,"unchanged")]:
        yield name,[r for r in rows if r["changed"]==changed]


def summarize(rows):
    valid=[r for r in rows if r["valid"]]
    out={"planned":len(rows),"valid":len(valid),"excluded":len(rows)-len(valid),
         "inputs":len({r["instance"] for r in valid})}
    for s in STAGES:
        vals=Counter(r[s+"_outcome"] for r in valid)
        for x in OUTCOMES:
            out[s+"_"+x]=vals[x]
        for x in ("no_drop","same_choice","different_choice"):
            out[s+"_"+x]=sum(r[s+"_opportunity"]==x for r in valid)
        for x in ("congestion_steps","criticality_steps","delta_steps","delta_pct","depth"):
            v=[r[s+"_"+x] for r in valid]
            out[s+"_mean_"+x]=mean(v) if v else None
            out[s+"_median_"+x]=median(v) if v else None
        w=equal_cell_weights([stage_row(r,s) for r in valid])
        out[s+"_balanced_pct"]=w["mean_delta_pct"]
        out[s+"_cells"]=w["cells"]
    for pol in POLICIES:
        v=[r[pol+"_saving"] for r in valid]
        for label,fn in (("mean",mean),("median",median),("min",min),("max",max),("sum",sum)):
            out[pol+"_"+label+"_saving"]=fn(v) if v else None
        out[pol+"_mean_saving_pct"]=mean(100*r[pol+"_saving"]/r["a0_"+pol+"_steps"] for r in valid) if v else None
        out[pol+"_shorter"]=sum(x>0 for x in v)
        out[pol+"_same"]=sum(x==0 for x in v)
        out[pol+"_longer"]=sum(x<0 for x in v)
    for k in ("gap_change","rate_change_pp"):
        v=[r[k] for r in valid]
        for label,fn in (("mean",mean),("median",median),("min",min),("max",max)):
            out[label+"_"+k]=fn(v) if v else None
    out["changed_outcomes"]=sum(r["outcome_change"] for r in valid)
    out["reversals"]=sum(r["reversal"] for r in valid)
    out["gap_increased"]=sum(r["gap_change"]>0 for r in valid)
    out["gap_unchanged"]=sum(r["gap_change"]==0 for r in valid)
    out["gap_decreased"]=sum(r["gap_change"]<0 for r in valid)
    return out


def groups(rows,axes):
    by=defaultdict(list)
    for r in rows:
        by[tuple(r[k] for k in axes)].append(r)
    for key,members in sorted(by.items()):
        yield dict(zip(axes,key)),members


def transitions(rows):
    counts=Counter((r["a0_outcome"],r["a1_outcome"]) for r in rows if r["valid"])
    for before in OUTCOMES:
        for after in OUTCOMES:
            yield dict(a0=before,a1=after,count=counts[(before,after)])


def record_splits(rows,s):
    valid=[r for r in rows if r["valid"]]
    result=dict(stage=s,valid=len(valid))
    for cat in TYPES:
        result[cat]=sum(r[s+"_split_type"]==cat for r in valid)
    check(sum(result[k] for k in TYPES)==len(valid),"Split classification")
    result["resource_same"]=sum(r[s+"_t_resource_same"] is not None for r in valid)
    for key in ("only_drop_order_at_split","resource_same_after_exec"):
        result[key]=sum(r[s+"_"+key] for r in valid)
    result["resource_same_before_exec"]=sum(r[s+"_resource_same_before_exec"] and r[s+"_t_exec"] is not None
                                             for r in valid)
    result["resource_same_without_exec_difference"]=sum(r[s+"_t_resource_same"] is not None and
                                                       r[s+"_t_exec"] is None for r in valid)
    for cat in TYPES:
        for outcome in OUTCOMES:
            result[cat+"_"+outcome]=sum(r[s+"_split_type"]==cat and r[s+"_outcome"]==outcome for r in valid)
    result["different_time_when_choice_diff"]=sum(r[s+"_t_drop"] is not None and r[s+"_delta_steps"]!=0 for r in valid)
    return result


def tables():
    rows=load_csv(ROOT/"summary.csv")
    runs=load_csv(ROOT/"runs.csv")
    check(len(rows)==1056 and len(runs)==2112,"Grid")
    agg,flow,splits=[],[],[]
    for section,subset in partitions(rows):
        for axes in [(),("supply",),("layout",),("family",),("width",),("family","supply"),
                     ("layout","supply"),("family","layout","supply"),("family","width"),
                     ("family","width","layout","supply"),("instance",)]:
            for key,part in groups(subset,axes):
                ident={"subset":section,"group_by":"+".join(axes) or "overall",**key}
                agg.append({**ident,**summarize(part)})
                if axes in [(),("supply",),("family","supply"),("family",),("layout",)]:
                    flow.extend({**ident,**r} for r in transitions(part))
                    splits.extend({**ident,**record_splits(part,s)} for s in STAGES)
    overall=[x for x in agg if x["group_by"]=="overall"]
    check([x["planned"] for x in overall]==[1056,48,1008],"Preprocessing counts")
    write_csv(ROOT/"grouped.csv",agg)
    write_csv(ROOT/"transition.csv",[x for x in flow if x["group_by"]=="overall"])
    write_csv(ROOT/"transition_by_group.csv",flow)
    write_csv(ROOT/"splits.csv",splits)
    write_csv(ROOT/"changed_pairs.csv",[r for r in rows if r["changed"]])
    write_csv(ROOT/"by_instance.csv",[r for r in agg if r["group_by"]=="instance" and r["subset"]=="all"])
    indexed={(r["pair_id"],r["policy"]):r for r in runs}
    finite=[]
    for s in STAGES:
        for section,part in partitions(rows):
            f5=[r for r in part if r["supply"]=="F5" and r["valid"]]
            for remainder in range(3):
                matched=[r for r in f5 if (r[s+"_operations"]-1)%3==remainder]
                for r in matched:
                    for policy in POLICIES:
                        run=indexed[r["pair_id"],policy]
                        check(run[s+"_f5_remainder"]==remainder and abs(r[s+"_delta_steps"])<=remainder,"Supply ceiling")
                finite.append(dict(stage=s,subset=section,r=remainder,pairs=len(matched),
                              ties=sum(r[s+"_delta_steps"]==0 for r in matched),forced=remainder==0,
                              different_choice=sum(r[s+"_t_drop"] is not None for r in matched)))
    write_csv(ROOT/"f5_bounds.csv",finite)
    d=read(ROOT/"progress.json")
    write_json(ROOT/"summary.json",dict(manifest_id=d["manifest_id"],planned=d["planned"],statuses=d["statuses"],
          batch_seconds=d["budget_seconds_used"],subsets=overall,valid_pairs=overall[0]["valid"],
          exact_control_runs=sum(r.get("full_control_match") is True for r in runs),
          overall_splits=[r for r in splits if r["group_by"]=="overall"],
          transitions=[r for r in flow if r["group_by"]=="overall"]))
    for r in overall:
        print(r["subset"],r["valid"],[r[s+"_"+k] for s in STAGES for k in OUTCOMES],r["changed_outcomes"],r["reversals"])


if __name__=="__main__":
    tables()
