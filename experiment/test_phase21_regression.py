"""Phase 2.1 regression: reproduce every completion time in PLAN_UPSTREAM_V2_1 appendix A.1 (72 verified runs)."""
from __future__ import annotations

import os
from concurrent.futures import ProcessPoolExecutor

from run_v21 import execute, task

METHOD_ORDER = ("B0", "B1", "U-S1", "G-CP", "F-M1", "U-M1")
A1 = {
    ("C3", "qaoa-32-s103200"): (300, 300, 295, 239, 256, 232),
    ("C3", "qaoa-40-s104000"): (464, 466, 446, 361, 387, 349),
    ("C3", "qft-32"): (607, 599, 584, 512, 529, 502),
    ("C6", "qaoa-32-s103200"): (219, 207, 259, 170, 182, 159),
    ("C6", "qaoa-40-s104000"): (331, 325, 427, 261, 279, 243),
    ("C6", "qft-32"): (432, 419, 490, 331, 357, 319),
    ("C9", "qaoa-32-s103200"): (207, 183, 281, 174, 160, 157),
    ("C9", "qaoa-40-s104000"): (309, 284, 457, 264, 254, 241),
    ("C9", "qft-32"): (436, 371, 470, 290, 302, 294),
    ("R1", "qaoa-32-s103200"): (253, 213, 238, 215, 183, 183),
    ("R1", "qaoa-40-s104000"): (355, 309, 358, 297, 255, 255),
    ("R1", "qft-32"): (377, 307, 316, 288, 259, 259),
}


def test_appendix_a1_completion_times():
    cases = [(c, i, m, want) for (c, i), row in A1.items() for m, want in zip(METHOD_ORDER, row)]
    cases.sort(key=lambda x: x[2] not in ("U-M1", "F-M1"))  # long runs first
    with ProcessPoolExecutor(int(os.environ.get("REGRESSION_WORKERS", "4"))) as ex:
        rows = list(ex.map(execute, [task("W", i, c, m) for c, i, m, _ in cases]))
    wrong = [
        (c, i, m, want, r.get("makespan"), r["error"])
        for (c, i, m, want), r in zip(cases, rows)
        if r["status"] != "ok" or r["makespan"] != want
    ]
    assert not wrong, wrong
    assert not any(r["solver_timeout"] for r in rows)
