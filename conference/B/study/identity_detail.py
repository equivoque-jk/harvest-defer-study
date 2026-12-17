"""Explain diverging paths on the 48 changed conditions; no new scheduling."""
import json
from collections import Counter,defaultdict
from analyze import write_csv, first_divergence
from analyze_expanded import read_run
from batch import write_json
from identity_batch import BASE,ROOT
from identity_check import indexed,manifests
from identity_tables import load_csv,STAGES,POLICIES
from verify_replay import check


def branch(pair,stage,records,source,dest):
    left,right=records
    first=first_divergence(left,right)
    check((first["step"] if first else None)==pair[stage+"_t_drop"],"First choice check")
    out={"pair_id":pair["pair_id"],"family":pair["family"],"width":pair["width"],
         "layout":pair["layout"],"supply":pair["supply"],"stage":stage,
         "depth":left["dependency_depth"],"outcome":pair[stage+"_outcome"],
         "gap":pair[stage+"_delta_steps"],"first_drop_step":first["step"] if first else None,
         "first_exec_step":pair[stage+"_t_exec"],"first_resource_step":pair[stage+"_t_resource"],
         "first_resource_same_step":pair[stage+"_t_resource_same"]}
    if first:
        out["first_candidate_count"]=len(first["candidates"])
        out["first_removed_candidates"]=sum(dest[source[r["operation"]]] is None for r in first["candidates"])
        for pol in POLICIES:
            chosen=first[pol]
            candidate=next(r for r in first["candidates"] if r["operation"]==chosen)
            out[pol+"_first_source_id"]=source[chosen]
            out[pol+"_first_is_zero"]=dest[source[chosen]] is None
            out[pol+"_first_level"]=candidate["criticality"]
        out["first_same_port"]=len({next(x for x in first["active_routes"] if x["operation"]==first[p])["terminals"][0]
                                     for p in POLICIES})==1
    a,b=({source[e["operation"]]:e["step"] for e in raw["schedule"]} for raw in records)
    out["different_completion_times_kept"]=sum(a[i]!=b[i] for i,j in enumerate(dest) if j is not None)
    for raw in records:
        p=raw["policy"]+"_"
        clocks=defaultdict(list)
        for s in raw["schedule"]:
            clocks[s["step"]].append(source[s["operation"]])
        masks=[sum(dest[i] is None for i in group) for group in clocks.values()]
        out[p+"zero_commits"]=sum(masks)
        out[p+"zero_only_steps"]=sum(all(dest[i] is None for i in group) for group in clocks.values())
        out[p+"mixed_steps"]=sum(any(dest[i] is None for i in group) and any(dest[i] is not None for i in group)
                                  for group in clocks.values())
        out[p+"zero_defers"]=sum(dest[source[d["chosen"]]] is None for d in raw["decisions"])
        out[p+"total_defers"]=raw["defers"]
        if first:
            out[p+"committed_at_first_drop"]=json.dumps(sorted(clocks[first["step"]]))
        if pair[stage+"_t_exec"] is not None:
            out[p+"committed_at_first_exec_difference"]=json.dumps(sorted(clocks[pair[stage+"_t_exec"]]))
        check(out[p+"zero_commits"]==(pair["removed"] if stage=="a0" else 0),"Zero accounting")
        counts=Counter(e["chosen"] for e in raw["decisions"])
        if counts:
            op=min(counts,key=lambda i:(-counts[i],i))
            choices=[e for e in raw["decisions"] if e["chosen"]==op]
            out[p+"most_deferred_source"]=source[op]
            out[p+"most_deferred_count"]=counts[op]
            out[p+"most_deferred_agreement"]=sum(e["criticality"]==e["congestion"] for e in choices)
            out[p+"most_deferred_level_tie"]=sum(len({r["criticality"] for r in e["candidates"]})==1
                                                for e in choices)
    return out


def detail():
    old,new=manifests("main")
    settings={"a0":(BASE,indexed(old),old["manifest_id"]),"a1":(ROOT,indexed(new),new["manifest_id"])}
    mapping={x["instance"]:x["source_op_id_to_a1_op_id"] for x in
             map(json.loads,(ROOT/"operation_map.jsonl").read_text().splitlines())}
    rows=load_csv(ROOT/"changed_pairs.csv")
    out=[]
    for pair in rows:
        if not pair["valid"]:
            continue
        dest=mapping[pair["instance"]]
        for s in STAGES:
            folder,idx,mid=settings[s]
            records=[read_run(folder,*idx[pair["pair_id"],pol],mid)[1] for pol in POLICIES]
            source=[i for i,j in enumerate(dest) if s=="a0" or j is not None]
            out.append(branch(pair,s,records,source,dest))
            del records
    write_csv(ROOT/"changed_trace.csv",out)
    print(len(out),"changed pair-stage rows")
    results=[]
    for key in ("a0","a1"):
        for family in ("qnn","vqe_su2"):
            for mode in ("U","F5"):
                sub=[r for r in out if (r["stage"],r["family"],r["supply"])==(key,family,mode)]
                split=[r for r in sub if r["first_drop_step"] is not None]
                results.append(dict(stage=key,family=family,supply=mode,pairs=len(sub),first_split=len(split),
                    first_split_with_zero=sum(r["first_removed_candidates"]>0 for r in split),
                    first_choice_is_zero_either=sum(r["congestion_first_is_zero"] or r["criticality_first_is_zero"] for r in split),
                    first_choices_same_port=sum(r["first_same_port"] for r in split),
                    zero_defers=sum(r[p+"_zero_defers"] for r in sub for p in POLICIES),
                    total_defers=sum(r[p+"_total_defers"] for r in sub for p in POLICIES)))
    write_csv(ROOT/"changed_trace_groups.csv",results)


if __name__=="__main__":
    detail()
