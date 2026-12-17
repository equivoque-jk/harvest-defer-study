"""Orientation transitions use four-way matched runs, with both denominators reported."""
import csv
from collections import Counter,defaultdict
from statistics import mean,median
from analyze import write_csv
from batch import write_json
from orientation_batch import ROOT,ORDER,load_master
from supply_tables import cast
from verify_replay import check

LABELS=("reversal","emerged","disappeared","both_tied","retained")
OUTCOMES=("improved","equal","worse")
def rows(name):
    with (ROOT/name).open(newline="") as f:
        return [{k:cast(k,v) for k,v in r.items()} for r in csv.DictReader(f)]

def grouped(data,keys):
    g=defaultdict(list)
    for x in data:g[tuple(x[k] for k in keys)].append(x)
    return g

def percent(n,d):return 100*n/d if d else None

def summarize(data):
    ok=[r for r in data if r["valid"]]
    n=len(ok);both=sum(r["both_nontie"] for r in ok);c=Counter(r["classification"] for r in ok)
    result=dict(planned=len(data),valid=n,invalid=len(data)-n,inputs=len({r["instance"] for r in ok}),both_nontie=both,
                reversal_pct=percent(c["reversal"],n),reversal_pct_both_nontie=percent(c["reversal"],both),
                **{s:c[s] for s in LABELS})
    check(sum(c.values())==n and c["reversal"]+c["retained"]==both,"Categories")
    for key in ("D_O","D_T","gap_change","rate_change_pp","R_O","R_T","congestion_T_minus_O","criticality_T_minus_O"):
        v=[r[key] for r in ok]
        for label,op in (("mean",mean),("median",median),("min",min),("max",max)):
            result[label+"_"+key]=op(v) if n else None
    for d in ("O","T"):
        for x in OUTCOMES:result[d+"_"+x]=sum(r[d+"_outcome"]==x for r in ok)
        result[d+"_different_choice"]=sum(r[d+"_t_drop"] is not None for r in ok)
        cells=grouped(ok,("family","width"))
        result[d+"_balanced_pct"]=mean(mean(r["R_"+d] for r in v) for v in cells.values()) if cells else None
        result[d+"_mean_abs_D"]=mean(abs(r["D_"+d]) for r in ok) if n else None
    result["mean_abs_gap_change"]=mean(abs(r["gap_change"]) for r in ok) if n else None
    result["unchanged_gap"]=sum(not r["gap_change"] for r in ok)
    result["improved_to_worse"]=sum(r["D_O"]>0>r["D_T"] for r in ok)
    result["worse_to_improved"]=sum(r["D_O"]<0<r["D_T"] for r in ok)
    return result

def tables():
    data=rows("orientation_pairs.csv");runs=rows("runs.csv");pair=rows("summary.csv")
    check(len(data)==630 and len(runs)==2520 and len(pair)==1260,"Grid")
    agg=[];flow=[];bounds=[];spatial=[];seed_stats=[];div=[]
    for s in ORDER:
        units=[r for r in data if r["supply"]==s]
        check(len(units)==210 and len({r["instance"] for r in units})==105,"Input counts")
        for axes in ((),("family",),("layout",),("width",),("family","width"),("family","layout"),("family","width","layout")):
            for factors,group in sorted(grouped(units,axes).items()):
                entry=dict(supply=s,axis="+".join(axes) or "all",**dict(zip(axes,factors)))
                stat=summarize(group);agg.append({**entry,**stat})
                if axes in ((),("family",),("layout",)):
                    for a in OUTCOMES:
                        for b in OUTCOMES:
                            flow.append({**entry,"O":a,"T":b,"units":sum(r["valid"] and r["O_outcome"]==a and r["T_outcome"]==b for r in group)})
                if axes==("family","width","layout") and group[0]["family"]=="qaoa":
                    valid=[r for r in group if r["valid"]]
                    check(len({v["seed"] for v in group})==20,"Seed count")
                    seed_stats.append({**entry,**stat,"seeds":len({r["seed"] for r in valid})})
        if s=="F5":
            supported=[r for r in units if r["valid"] and r["bound_applicable"]]
            for z in ("all",0,1,2,"positive"):
                obs=[r for r in supported if z=="all" or z==r["r"] or (z=="positive" and r["r"]>0)]
                v=summarize(obs);bounds.append(dict(r=z,planned=len(units),eligible=len(supported),**{k:v[k] for k in
                    ("valid","both_nontie",*LABELS,"O_improved","O_equal","O_worse","T_improved","T_equal","T_worse","O_different_choice","T_different_choice")}))
        for keys,group in sorted(grouped([v for v in runs if v["supply"]==s and v["status"]=="complete"],("orientation","family","layout","policy")).items()):
            total=sum(r["makespan"] for r in group)
            spatial.append(dict(supply=s,orientation=keys[0],family=keys[1],layout=keys[2],policy=keys[3],runs=len(group),steps=total,
                used_cell_steps=sum(r["cell_steps"] for r in group),mean_run_use_pct=mean(r["mean_use_pct"] for r in group),
                weighted_cell_use_pct=100*sum(r["cell_steps"] for r in group)/sum(r["makespan"]*r["accessible_cells"] for r in group)))
        for ori in ("O","T"):
            v=[p for p in pair if p["supply"]==s and p["orientation"]==ori and p["valid"]]
            dd=Counter(r["split_type"] for r in v)
            div.append(dict(supply=s,orientation=ori,valid=len(v),different_choice=sum(r["t_drop"] is not None for r in v),
                **{k:dd[k] for k in ("no_choice_difference","immediate","delayed","same_execution")},
                actual_exec_diff=sum(r["t_exec"] is not None for r in v),different_time=sum(bool(r["delta_steps"]) for r in v),
                same_set_port_diff=sum(r["t_port_same"] is not None for r in v),same_set_route_diff=sum(r["t_route_same"] is not None for r in v),
                resource_before_exec=sum(r["resource_same_before_exec"] for r in v),resource_after_exec=sum(r["resource_same_after_exec"] for r in v),
                resource_without_exec_diff=sum(r["resource_same_without_exec_difference"] for r in v)))
    for name,value in (("by_group",agg),("transition",flow),("qaoa_by_width_layout",seed_stats),("f5_by_remainder",bounds),
                       ("use_by_group",spatial),("divergence_counts",div)):
        write_csv(ROOT/(name+".csv"),value)
    write_csv(ROOT/"qft_grid.csv",[r for r in data if r["family"]=="qft"])
    write_csv(ROOT/"qaoa_seeds.csv",[r for r in data if r["family"]=="qaoa"])
    overlap=[]
    for (name,layout),group in grouped(data,("instance","layout")).items():
        grid={r["supply"]:r for r in group}
        check(set(grid)==set(ORDER),"Same circuit across all supplies")
        v={"instance":name,"layout":layout,"family":group[0]["family"],"width":group[0]["width"],
           "all_valid":all(r["valid"] for r in group)}
        for s,r in grid.items():
            for k in ("classification","strict_reversal","D_O","D_T","gap_change"):
                v[s+"_"+k]=r.get(k)
        overlap.append(v)
    write_csv(ROOT/"supply_orientation_overlap.csv",overlap)
    out=[r for r in agg if r["axis"]=="all"]
    write_json(ROOT/"summary.json",dict(manifest_id=load_master()["manifest_id"],by_supply=out,
        unique_inputs=len({r["instance"] for r in data}),valid=sum(r["valid"] for r in data),f5=bounds,divergence=div))
    for s in out:print(s["supply"],[(k,s[k]) for k in (*LABELS,"both_nontie","mean_R_O","mean_R_T")])

if __name__=="__main__":
    tables()
