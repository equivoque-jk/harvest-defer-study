"""Join the earlier final-drop study (../prior_study) with the v2.1 results on identical circuits.

Post hoc: written after both result sets were known. It motivates the present study; it is not an independent test.
    PYTHONHASHSEED=0 ../.venv/bin/python link_prior_study.py   -> results_v21/prior_link.json
"""
from __future__ import annotations

import csv
import json
import math
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from run_phase4 import trace
from run_v21 import CIRCUITS, OUT_DIR, ROOT

PRIOR = ROOT.parent / "prior_study"
LAYOUT = {"compact": "C3", "spaced": "S3"}  # earlier supply "F1" = 3 ports, reusable every timestep
RULES = "O K C L KC KL CL KCL CK CKL".split()  # CL is the original HARVEST rule


def rows(path: Path):
    with path.open(newline="") as f:
        return list(csv.DictReader(f))


def reduction(data, value) -> float:
    """Percent fewer timesteps than original HARVEST, equal weight per family x size."""
    cells = defaultdict(list)
    for r in data:
        cells[(r["family"], r["width"])].append(math.log(value(r) / int(r["CL"])))
    return 100 * (1 - math.exp(sum(sum(v) / len(v) for v in cells.values()) / len(cells)))


def port_use(task):
    instance, condition, method = task
    steps = trace(instance, condition, method)["steps"]
    crowded = [s for s in steps if s["ready"] > 3]  # more executable operations than ports
    return {"instance": instance, "method": method, "steps": len(steps), "crowded": len(crowded),
            "crowded_with_unused_port": sum(s["ran"] < 3 for s in crowded)}


def main() -> None:
    now = {(r["instance"], r["condition"], r["method"]): int(r["makespan"]) for r in rows(OUT_DIR / "main.csv")}
    here = lambda r, m: now.get((r["instance"], LAYOUT[r["layout"]], m))

    runs = [r for r in rows(PRIOR / "B_supply_runs.csv") if r["supply"] == "F1" and r["policy"] == "congestion"]
    shared = [r for r in runs if here(r, "B0") is not None]
    out = {"continuity": {"conditions": len(shared), "mismatches": sum(int(r["makespan"]) != here(r, "B0") for r in shared)}}

    d = [r for r in rows(PRIOR / "D_rule_makespans.csv") if r["supply"] == "F1"]
    both = [r for r in d if here(r, "B0") is not None]
    best = lambda r: min(int(r[p]) for p in RULES)
    out["final_stage_ceiling"] = {
        "all_prior_conditions": {"n": len(d), "best_of_10": reduction(d, best)},
        "shared": {
            name: {
                "n": len(x), "circuits": len({r["instance"] for r in x}), "best_of_10": reduction(x, best),
                **{m: reduction(x, lambda r, m=m: here(r, m)) for m in ("G-CP", "U-M1")},
            }
            for name, x in (("qaoa", [r for r in both if r["family"] == "qaoa"]),
                            ("harvest_random", [r for r in both if r["family"] == "harvest_random"]), ("all", both))
        },
        "greedy_faster_than_best_of_10": sum(here(r, "G-CP") < best(r) for r in both),
    }

    tasks = [(i, c, m) for i in CIRCUITS for c in ("C3", "S3") for m in ("B0", "G-CP")]
    tasks.sort(key=lambda t: -CIRCUITS[t[0]]["a1_ops"])
    with ProcessPoolExecutor(8) as ex:
        use = list(ex.map(port_use, tasks))
    out["port_use_3_ports"] = {}
    for name, keep in (("all_56", lambda i: True), ("qaoa_40q", lambda i: i.startswith("qaoa-40"))):
        for m in ("B0", "G-CP"):
            x = [u for u in use if u["method"] == m and keep(u["instance"])]
            total = lambda k: sum(u[k] for u in x)
            out["port_use_3_ports"][f"{name}|{m}"] = {
                "runs": len(x), "crowded_steps_pct": 100 * total("crowded") / total("steps"),
                "crowded_with_unused_port_pct": 100 * total("crowded_with_unused_port") / total("crowded"),
            }

    by_supply = {}
    pairs = defaultdict(dict)
    for r in rows(PRIOR / "B_supply_runs.csv"):
        pairs[(r["supply"], r["pair_id"])][r["policy"]] = int(r["makespan"])
    for s in ("F1", "F3", "F5"):
        v = [p for (supply, _), p in pairs.items() if supply == s]
        by_supply[s] = {"conditions": len(v), "ties": sum(p["congestion"] == p["criticality"] for p in v)}
    out["supply_interval"] = by_supply

    qaoa = [r for r in d if r["family"] == "qaoa"]
    rand = [r for r in d if r["family"] == "harvest_random"]
    mean = lambda x, a, b: sum(int(r[a]) - int(r[b]) for r in x) / len(x)
    out["criterion_mean_steps"] = {"qaoa_KCL_minus_CL": mean(qaoa, "KCL", "CL"), "random_L_minus_KL": mean(rand, "L", "KL")}

    turned = [r for r in rows(PRIOR / "C_layout_pairs.csv") if r["supply"] == "F1"]
    out["layout_transpose"] = {"conditions": len(turned), "winner_reversed": sum(float(r["D_O"]) * float(r["D_T"]) < 0 for r in turned)}

    (OUT_DIR / "prior_link.json").write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
