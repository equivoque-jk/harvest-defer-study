"""Recompute the post-hoc step counts in the review from the B archive.

Run with Python 3.12 after restoring Data_02_ABC.zip. Output goes to stdout.
"""
from collections import Counter,defaultdict
from pathlib import Path
import csv,gzip,json,sys

ROOT=Path(__file__).resolve().parents[2]/"conference/B/results/followup/B"
with (ROOT/"runs.csv").open(newline="") as f:
    runs={r["run_id"]:r for r in csv.DictReader(f)}
assert len(runs)==5280
summary=defaultdict(Counter)
with gzip.open(ROOT/"step_metrics.jsonl.gz","rt") as f:
    for line in f:
        v=json.loads(line)
        c=summary[v["run_id"]]
        d=v["drop_count"]
        assert c["steps"]==v["step"] and d==len(set(v["dropped"]))==len(v["dropped"])
        c["steps"]+=1
        c["drop1"]+=int(d>0)
        c["drop2"]+=int(d>1)
        c["total_deferred"]+=d
        c["rerouted"]+=int(v["reroutes"]>0)
        c["drop_after_reroute"]+=int(v["reroutes"]>0 and d>0)
assert summary.keys()==runs.keys()
groups=defaultdict(Counter)
for rid,r in runs.items():
    c=summary[rid]
    assert [c[k] for k in ("steps","drop1","total_deferred")]==[int(r[k]) for k in ("makespan","drop_steps","defers")]
    c["runs"]=1
    scope=["all"]
    if r["supply"]=="F1" and r["family"] in ("qaoa","harvest_random") and int(r["width"]) in (32,40):
        scope.append(r["family"]+"_32_40")
    for family in scope:
        for policy in (r["policy"],"both"):
            groups[family,r["supply"],policy].update(c)
fields="runs steps drop1 drop2 total_deferred rerouted drop_after_reroute".split()
w=csv.writer(sys.stdout,lineterminator="\n")
w.writerow(["scope","supply","policy",*fields,"drop1_pct","drop2_pct","drop_given_reroute_pct"])
for k,c in sorted(groups.items()):
    w.writerow([*k,*[c[x] for x in fields],round(100*c["drop1"]/c["steps"],6),
                round(100*c["drop2"]/c["steps"],6),round(100*c["drop_after_reroute"]/c["rerouted"],6)])
