"""Pre-registered analysis for PLAN_UPSTREAM_V2_1 section 4. Written before the Phase 3 results were read.

    ../.venv/bin/python analyze_v21.py      -> results_v21/analysis_v21.json, analysis_v21.md
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "results_v21"
METHODS = ["B0", "B1", "G-CP", "F-M1", "U-S1", "U-M1"]
CONDS = ["C3", "C6", "C9", "S3", "R1", "R15"]
S1_CONDS = ["C3", "C6", "R1"]
# question -> (numerator, denominator, conditions) ; ratio < 1 means the numerator is faster
PRIMARY = {
    "RQ1": ("U-M1", "F-M1", ["C3", "C6", "C9"]),
    "RQ2": ("U-M1", "G-CP", CONDS),
    "RQ3": ("U-M1", "U-S1", CONDS),
}
DESIGN = {
    "qaoa-32-s103200", "qaoa-40-s104000", "qft-32", "qft-40",
    "harvest_random-32-s203200", "vqe_su2-32", "qaoa-20-s102000",
}
N_BOOT, SEED = 10_000, 20261221
ALPHA, N_PRIMARY = 0.05, 3
MARGIN, WIN = 0.01, 0.02


def log_ratios(df: pd.DataFrame, num: str, den: str, conds: Sequence[str], value: str = "makespan") -> pd.DataFrame:
    """One row per circuit: its mean log ratio over the conditions (all conditions of a circuit stay together)."""
    d = df[df.condition.isin(conds)]
    w = d.pivot(index=["family", "width", "instance", "condition"], columns="method", values=value)
    lr = np.log(w[num] / w[den]).rename("lr").reset_index()
    if lr.lr.isna().any() or (lr.groupby("instance").size() != len(conds)).any():
        raise ValueError(f"Incomplete pairs for {num}/{den}")
    return lr.groupby(["family", "width", "instance"], as_index=False).lr.mean()


def equal_weight_gm(per_circuit: pd.DataFrame) -> float:
    return float(np.exp(per_circuit.groupby(["family", "width"]).lr.mean().mean()))


def bootstrap(per_circuit: pd.DataFrame) -> np.ndarray:
    """Resample seeds within each family x width cell; single-circuit cells stay fixed (plan 4.2)."""
    rng = np.random.default_rng(SEED)
    total, cells = np.zeros(N_BOOT), 0
    for _, g in per_circuit.sort_values("instance").groupby(["family", "width"], sort=True):
        x = g.lr.to_numpy()
        total += x[rng.integers(0, len(x), size=(N_BOOT, len(x)))].mean(axis=1) if len(x) > 1 else x[0]
        cells += 1
    return np.exp(total / cells)


def interval(boot: np.ndarray, alpha: float) -> List[float]:
    return [float(v) for v in np.quantile(boot, [alpha / 2, 1 - alpha / 2])]


def verdict(lo: float, hi: float) -> str:
    if hi < 1 - MARGIN:
        return "개선"
    if lo > 1 + MARGIN:
        return "악화"
    if lo >= 1 - MARGIN and hi <= 1 + MARGIN:
        return "실질적으로 같음"
    return "판단 유보"


def compare(df: pd.DataFrame, num: str, den: str, conds: Sequence[str]) -> Dict[str, Any]:
    pc = log_ratios(df, num, den, conds)
    boot = bootstrap(pc)
    adj = interval(boot, ALPHA / N_PRIMARY)
    w = df[df.condition.isin(conds)].pivot(index=["instance", "condition"], columns="method", values="makespan")
    r = w[num] / w[den]
    return {
        "ratio": f"{num}/{den}", "conditions": list(conds), "circuits": int(len(pc)),
        "cells": int(pc.groupby(["family", "width"]).ngroups),
        "gm": equal_weight_gm(pc), "gm_simple": float(np.exp(np.log(r).mean())),
        "ci95": interval(boot, ALPHA), "ci_adjusted": adj, "verdict": verdict(*adj),
        "faster": int((r < 1 - WIN).sum()), "tie": int(((r >= 1 - WIN) & (r <= 1 + WIN)).sum()),
        "slower": int((r > 1 + WIN).sum()),
    }


def by_group(df: pd.DataFrame, num: str, den: str, conds: Sequence[str], key: str) -> Dict[str, Dict[str, Any]]:
    """Exploratory breakdown by condition or family, with unadjusted 95% intervals."""
    out: Dict[str, Dict[str, Any]] = {}
    groups = conds if key == "condition" else sorted(df.family.unique())
    for g in groups:
        sub = df[df[key] == g]
        pc = log_ratios(sub, num, den, [g] if key == "condition" else conds)
        boot = bootstrap(pc)
        out[str(g)] = {"gm": equal_weight_gm(pc), "ci95": interval(boot, ALPHA)}
    return out


def slack_recovery(df: pd.DataFrame) -> Dict[str, Dict[str, Any]]:
    """Per condition, never averaged across conditions (plan section 3). B0 slack >= 3% only."""
    out: Dict[str, Dict[str, Any]] = {}
    for c in CONDS:
        w = df[df.condition == c].pivot(index="instance", columns="method", values="makespan")
        lb = df[(df.condition == c) & (df.method == "B0")].set_index("instance").L_LB
        keep = (w["B0"] - lb) / w["B0"] >= 0.03
        gap = (w["B0"] - lb)[keep]
        out[c] = {"eligible": int(keep.sum())}
        out[c].update({m: float(((w["B0"] - w[m])[keep] / gap).mean() * 100) for m in METHODS[1:]})
    return out


def s1_comparison(main: pd.DataFrame, s1: pd.DataFrame) -> Dict[str, Any]:
    """Does the ranking survive W -> C? A pair reverses if it is >1% faster under one DAG and >1% slower under the other."""
    w = main[main.instance.isin(set(s1.instance)) & main.condition.isin(S1_CONDS)]
    gms, primary = {}, {}
    for tag, d in (("W", w), ("C", s1)):
        gms[tag] = {m: equal_weight_gm(log_ratios(d, m, "B0", S1_CONDS)) for m in METHODS}
        primary[tag] = {
            q: compare(d, a, b, [c for c in conds if c in S1_CONDS]) for q, (a, b, conds) in PRIMARY.items()
        }
    pair = lambda t, a, b: gms[t][a] / gms[t][b]
    side = lambda r: -1 if r < 1 - MARGIN else (1 if r > 1 + MARGIN else 0)
    reversals = [
        {"pair": f"{a}/{b}", "W": pair("W", a, b), "C": pair("C", a, b)}
        for i, a in enumerate(METHODS) for b in METHODS[i + 1:]
        if side(pair("W", a, b)) * side(pair("C", a, b)) == -1
    ]
    return {
        "circuits": sorted(set(s1.instance)), "gm_vs_b0": gms, "primary": primary, "reversals": reversals,
        "order": {t: sorted(METHODS, key=lambda m: gms[t][m]) for t in gms},
        "by_family": {
            t: {q: by_group(d, a, b, [c for c in conds if c in S1_CONDS], "family") for q, (a, b, conds) in PRIMARY.items()}
            for t, d in (("W", w), ("C", s1))
        },
    }


def integrity(df: pd.DataFrame, expected: int, code_hash: Optional[str]) -> Dict[str, Any]:
    ok = df[df.status == "ok"]
    out = {
        "rows": int(len(df)), "expected": expected, "ok": int(len(ok)), "failed": int((df.status != "ok").sum()),
        "duplicate_keys": int(df.key.duplicated().sum()),
        "code_matches_freeze": bool(code_hash is not None and (df.code_hash == code_hash).all()),
        "solver_timeout_runs": int(ok.solver_timeout.astype(bool).sum()), "fallbacks": int(ok.fallback_count.sum()),
        "over_run_cap": int(ok.over_run_cap.astype(bool).sum()), "max_run_sec": float(ok.total_sec.max()),
        "below_lower_bound": int((ok.makespan < ok.L_LB).sum()),
    }
    if set(ok.dag) == {"W"}:
        r1 = ok[ok.condition == "R1"].pivot(index="instance", columns="method", values="makespan")
        out["r1_fm1_vs_um1_mismatches"] = int((r1["F-M1"] != r1["U-M1"]).sum())
    return out


def analyze(main: pd.DataFrame, s1: Optional[pd.DataFrame], code_hash: Optional[str] = None) -> Dict[str, Any]:
    res: Dict[str, Any] = {"integrity": {"main": integrity(main, 2016, code_hash)}}
    held = main[~main.instance.isin(DESIGN)]
    cells = lambda d: {f"{f}-{w}" for f, w in d[["family", "width"]].drop_duplicates().itertuples(index=False)}
    res["primary"] = {q: compare(main, *PRIMARY[q]) for q in PRIMARY}
    res["primary_held_out"] = {q: compare(held, *PRIMARY[q]) for q in PRIMARY}
    res["held_out_dropped_cells"] = sorted(cells(main) - cells(held))
    res["by_condition"] = {q: by_group(main, a, b, c, "condition") for q, (a, b, c) in PRIMARY.items()}
    res["by_family"] = {q: by_group(main, a, b, c, "family") for q, (a, b, c) in PRIMARY.items()}
    for name, value in (("makespan", "makespan"), ("stv", "STV_used"), ("vol", "Vol_active")):
        res[f"{name}_vs_b0"] = {
            c: {m: equal_weight_gm(log_ratios(main, m, "B0", [c] if c != "all" else CONDS, value)) for m in METHODS}
            for c in CONDS + ["all"]
        }
    res["slack_recovery_pct"] = slack_recovery(main)
    res["mean_sec_reference_only"] = {
        c: {m: float(v) for m, v in g.groupby("method").total_sec.mean().items()} for c, g in main.groupby("condition")
    }
    if s1 is not None:
        res["integrity"]["s1"] = integrity(s1, 288, code_hash)
        res["s1"] = s1_comparison(main, s1)
    return res


def _ci(x: Sequence[float]) -> str:
    return f"[{x[0]:.3f}, {x[1]:.3f}]"


def to_markdown(r: Dict[str, Any]) -> str:
    L = ["# v2.1 본 실험 분석 (자동 생성)", "", "비율이 1보다 작으면 앞의 방법이 빠르다. 신뢰구간은 시드에 따른 변동만 나타낸다.", ""]
    L += ["## 무결성", "```json", json.dumps(r["integrity"], indent=1, ensure_ascii=False), "```", ""]
    for title, k in (("주 비교 (56개 회로)", "primary"), ("설계에 쓴 7개 회로 제외 (49개)", "primary_held_out")):
        L += [f"## {title}", "", "| 질문 | 비교 | GM | 95% 구간 | 보정 구간 | 판정 | 빠름/동률/느림 | 단순 GM |", "|---|---|---:|---|---|---|---|---:|"]
        for q, v in r[k].items():
            L.append(f"| {q} | {v['ratio']} | {v['gm']:.3f} | {_ci(v['ci95'])} | {_ci(v['ci_adjusted'])} | {v['verdict']} | {v['faster']}/{v['tie']}/{v['slower']} | {v['gm_simple']:.3f} |")
        L.append("")
    L += [f"제외된 칸: {', '.join(r['held_out_dropped_cells'])}", ""]
    for title, k in (("조건별 (탐색적)", "by_condition"), ("계열별 (탐색적)", "by_family")):
        L += [f"## {title}", "", "| 질문 | 구분 | GM | 95% 구간 |", "|---|---|---:|---|"]
        L += [f"| {q} | {g} | {v['gm']:.3f} | {_ci(v['ci95'])} |" for q, d in r[k].items() for g, v in d.items()] + [""]
    for title, k in (("B0 대비 완료시간", "makespan_vs_b0"), ("B0 대비 유효 부피", "stv_vs_b0"), ("B0 대비 누적 라우팅 볼륨", "vol_vs_b0")):
        L += [f"## {title}", "", "| 조건 | " + " | ".join(METHODS) + " |", "|---|" + "---:|" * len(METHODS)]
        L += [f"| {c} | " + " | ".join(f"{d[m]:.3f}" for m in METHODS) + " |" for c, d in r[k].items()] + [""]
    L += ["## 여유분 회수율 (%, B0 여유분 3% 이상)", "", "| 조건 | 대상 회로 | " + " | ".join(METHODS[1:]) + " |", "|---|---:|" + "---:|" * 5]
    L += [f"| {c} | {d['eligible']} | " + " | ".join(f"{d[m]:.1f}" for m in METHODS[1:]) + " |" for c, d in r["slack_recovery_pct"].items()] + [""]
    if "s1" in r:
        s = r["s1"]
        L += ["## S1: 입력 DAG 비교 (12·20q 16개 회로, C3·C6·R1)", "", "| DAG | " + " | ".join(METHODS) + " | 빠른 순서 |", "|---|" + "---:|" * 6 + "---|"]
        L += [f"| {t} | " + " | ".join(f"{s['gm_vs_b0'][t][m]:.3f}" for m in METHODS) + f" | {' < '.join(s['order'][t])} |" for t in ("W", "C")]
        L += ["", "| 질문 | W | C |", "|---|---|---|"]
        for q in PRIMARY:
            a, b = s["primary"]["W"][q], s["primary"]["C"][q]
            L.append(f"| {q} | {a['gm']:.3f} {_ci(a['ci_adjusted'])} {a['verdict']} | {b['gm']:.3f} {_ci(b['ci_adjusted'])} {b['verdict']} |")
        L += ["", f"순위가 뒤집힌 쌍: {json.dumps(s['reversals'], ensure_ascii=False) if s['reversals'] else '없음'}", ""]
    return "\n".join(L)


def main() -> None:
    code_hash = json.loads((ROOT / "freeze_v21.json").read_text())["code_hash"]
    main_df = pd.read_csv(OUT / "main.csv")
    s1_path = OUT / "s1.csv"
    res = analyze(main_df, pd.read_csv(s1_path) if s1_path.exists() else None, code_hash)
    (OUT / "analysis_v21.json").write_text(json.dumps(res, indent=1, ensure_ascii=False) + "\n")
    (OUT / "analysis_v21.md").write_text(to_markdown(res) + "\n")
    print(to_markdown(res))


if __name__ == "__main__":
    main()
