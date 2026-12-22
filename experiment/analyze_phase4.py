"""Descriptive tables for PLAN_UPSTREAM_V2_1 Phase 4. Written before the Phase 4 results were read.

Eight fixed circuits, so no confidence intervals: point estimates only, ratios within 1% are called practically equal.
    ../.venv/bin/python analyze_phase4.py   -> results_v21/analysis_phase4.json, analysis_phase4.md
"""
from __future__ import annotations

import json
from typing import Any, Dict, List

import numpy as np
import pandas as pd

from analyze_v21 import METHODS, OUT, WIN
from run_phase4 import CIRCUITS8, CONDS3, TIMING4

KEY = ["instance", "condition"]


def gm(x) -> float:
    return float(np.exp(np.log(np.asarray(x, dtype=float)).mean()))


def ratio_row(num: pd.Series, den: pd.Series) -> Dict[str, Any]:
    r = (num / den).dropna()
    if len(r) != len(num) or len(r) != len(den):
        raise ValueError("Unpaired runs")
    return {
        "n": int(len(r)), "gm": gm(r), "by_condition": {c: gm(g) for c, g in r.groupby(level="condition")},
        "faster": int((r < 1 - WIN).sum()), "tie": int(((r >= 1 - WIN) & (r <= 1 + WIN)).sum()), "slower": int((r > 1 + WIN).sum()),
        "min": float(r.min()), "max": float(r.max()),
    }


def main() -> None:
    m = pd.read_csv(OUT / "main.csv")
    a = pd.read_csv(OUT / "p4_ablation.csv")
    t = pd.read_csv(OUT / "p4_timing.csv")
    for d in (a, t):
        if (d.status != "ok").any() or set(d.code_hash) != set(m.code_hash):
            raise ValueError("Failed runs or code mismatch")
    a["opt"] = a.options.map(json.loads)
    opt = lambda name: a.opt.map(lambda o: o.get(name))
    pick = lambda mask: a[mask].set_index(KEY).makespan.sort_index()
    base = lambda method, conds=CONDS3: (
        m[(m.method == method) & m.instance.isin(CIRCUITS8) & m.condition.isin(conds)].set_index(KEY).makespan.sort_index()
    )
    um1 = base("U-M1")
    count, cp = pick(a.method == "U-S0"), pick(a.method == "U-S2")
    greedy_sel = pick(opt("selector") == "greedy")
    k = {1: base("U-S1"), 3: um1, **{v: pick((a.method == "U-M1") & (opt("k_route_override") == v)) for v in (2, 5)}}
    two = ["C6", "R1"]
    p = {4: base("U-M1", two), **{v: pick(opt("p_max") == v) for v in (2, 3, 6)}}
    sec = lambda mask: float(a[mask].total_sec.mean())

    res: Dict[str, Any] = {
        "S2_objective_K3": {
            "count_only / U-M1": ratio_row(count, um1), "pure_CP / U-M1": ratio_row(cp, um1), "pure_CP / count_only": ratio_row(cp, count),
        },
        "selection_same_candidates": {
            "greedy_select / U-M1": ratio_row(greedy_sel, um1), "G-CP / greedy_select": ratio_row(base("G-CP"), greedy_sel),
        },
        "routes_per_port_vs_K3": {f"K={v}": ratio_row(k[v], um1) for v in sorted(k)},
        "ports_per_op_vs_P4": {f"P={v}": ratio_row(p[v], p[4]) for v in sorted(p)},
        "loaded_mean_sec": {
            "K=2": sec((a.method == "U-M1") & (opt("k_route_override") == 2)), "K=5": sec((a.method == "U-M1") & (opt("k_route_override") == 5)),
        },
    }
    tt = t.pivot(index=KEY, columns="method", values="total_sec")[METHODS]
    mk = t.pivot(index=KEY, columns="method", values="makespan")[METHODS]
    ref = m[m.instance.isin(TIMING4) & m.condition.isin(CONDS3)].pivot(index=KEY, columns="method", values="makespan")[METHODS]
    if not mk.sort_index().equals(ref.sort_index()):
        raise ValueError("Timing runs do not reproduce main.csv completion times")
    res["timing_single_process"] = {
        meth: {
            "mean_sec": float(tt[meth].mean()), "max_sec": float(tt[meth].max()), "time_vs_gcp_gm": gm(tt[meth] / tt["G-CP"]),
            "time_vs_b0_gm": gm(tt[meth] / tt["B0"]), "makespan_vs_b0_gm": gm(mk[meth] / mk["B0"]),
            "route_share": float(t[t.method == meth].route_gen_sec.sum() / t[t.method == meth].total_sec.sum()),
            "milp_share": float(t[t.method == meth].milp_sec.sum() / t[t.method == meth].total_sec.sum()),
        } for meth in METHODS
    }
    res["timing_um1_vs_gcp_by_condition"] = {c: gm(g["U-M1"] / g["G-CP"]) for c, g in tt.groupby(level="condition")}
    res["timing_detail_sec"] = {f"{i}|{c}": {x: round(float(v), 2) for x, v in r.items()} for (i, c), r in tt.iterrows()}

    L: List[str] = ["# v2.1 Phase 4 (자동 생성, 탐색적)", "", "대표 8회로의 점추정이며 신뢰구간은 없다. 비율이 1보다 작으면 앞의 설정이 빠르다.", ""]
    for title in ("S2_objective_K3", "selection_same_candidates", "routes_per_port_vs_K3", "ports_per_op_vs_P4"):
        L += [f"## {title}", "", "| 비교 | n | GM | C3 | C6 | R1 | 빠름/동률/느림 | 최소~최대 |", "|---|---:|---:|---:|---:|---:|---|---|"]
        for name, r in res[title].items():
            cond = " | ".join(f"{r['by_condition'][c]:.3f}" if c in r["by_condition"] else "-" for c in CONDS3)
            L.append(f"| {name} | {r['n']} | {r['gm']:.3f} | {cond} | {r['faster']}/{r['tie']}/{r['slower']} | {r['min']:.3f}~{r['max']:.3f} |")
        L.append("")
    L += ["## 컴파일 시간 (작업 1개씩, 4회로 × 3조건)", "", "| 방법 | 평균 초 | 최대 초 | G-CP 대비 | B0 대비 | 완료시간 B0 대비 | 경로 생성 비중 | MILP 비중 |", "|---|---:|---:|---:|---:|---:|---:|---:|"]
    for meth, r in res["timing_single_process"].items():
        L.append(f"| {meth} | {r['mean_sec']:.2f} | {r['max_sec']:.1f} | {r['time_vs_gcp_gm']:.1f}배 | {r['time_vs_b0_gm']:.1f}배 | {r['makespan_vs_b0_gm']:.3f} | {r['route_share']:.0%} | {r['milp_share']:.0%} |")
    (OUT / "analysis_phase4.json").write_text(json.dumps(res, indent=1, ensure_ascii=False) + "\n")
    (OUT / "analysis_phase4.md").write_text("\n".join(L) + "\n")
    print("\n".join(L)); print(json.dumps({x: res[x] for x in ("timing_um1_vs_gcp_by_condition", "loaded_mean_sec", "timing_detail_sec")}, indent=0))


if __name__ == "__main__":
    main()
