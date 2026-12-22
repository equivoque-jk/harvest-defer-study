"""Phase 2.1 unit tests: G-CP, F-M1, the six conditions, Phase 4 options, and the checkpointing runner."""
from __future__ import annotations

import itertools
import json
import random

import pytest

from run_v21 import CIRCUITS, CONDITIONS, SHAPES, build_batch, load_dag, make_processor, run_batch, task  # isort: skip (sets sys.path)
from dag_utils import DependencyGraph, OpRecord
from harvest.layout.presets import nxm_fixed_magic_count_layout_single_qubits
from harvest.routing.processor import DAGProcessor
from scheduler_v2 import METHODS_V21, CandidateRoute, run_scheduler, select_candidates_greedy, solve_step_milp
from verify_schedule import verify_schedule


def _signature(results):
    return sorted(
        (r["op_id"], r["time_step"], r["magic_terminal"], tuple(sorted(map(repr, r["steiner_nodes"])))) for r in results
    )


def _run(dep, condition, method, width, **options):
    proc, mu = make_processor(condition, width)
    results, stats = run_scheduler(dep, proc, method, **options)
    verify_schedule(dep, proc, results, cooldown=mu, declared_makespan=stats["makespan"])
    return results, stats


def test_conditions_have_the_planned_ports_and_cooldowns():
    ring_ports = {12: 32, 20: 40, 32: 52, 40: 56}
    for width in SHAPES:
        for cond, (family, ports, mu) in CONDITIONS.items():
            proc, got_mu = make_processor(cond, width)
            assert got_mu == mu == (15 if cond == "R15" else 1)
            assert len(proc.magic_terminals) == (ring_ports[width] if family == "ring" else ports)
        assert ring_ports[width] > width  # hence FIFO admission can never bind on R1 with the Wire-DAG


@pytest.mark.parametrize("instance", ["qaoa-12-s101200", "qft-12", "qaoa-20-s102000", "vqe_su2-32"])
def test_fm1_is_identical_to_um1_when_admission_cannot_bind(instance):
    dep, width = load_dag(instance, "W"), CIRCUITS[instance]["width"]
    res_f, st_f = _run(dep, "R1", "F-M1", width)
    res_u, st_u = _run(dep, "R1", "U-M1", width)
    assert st_u["max_ready_dt"] <= width
    assert st_f["max_admitted_et"] == st_f["max_ready_dt"]
    assert _signature(res_f) == _signature(res_u)


def test_fm1_only_sees_the_fifo_admitted_ops_when_ports_are_scarce():
    dep = load_dag("qaoa-12-s101200", "W")
    res_f, st_f = _run(dep, "C3", "F-M1", 12)
    _, st_u = _run(dep, "C3", "U-M1", 12)
    assert st_f["max_ready_dt"] > 3 and st_f["max_admitted_et"] == 3
    assert st_u["max_admitted_et"] == st_u["max_ready_dt"] > 3

    # Replay: every op F-M1 ran must be among the first 3 ready ops in circuit order (mu=1, so 3 ports each step).
    by_step = {}
    for r in res_f:
        by_step.setdefault(r["time_step"], set()).add(r["op_id"])
    completed = set()
    for step in sorted(by_step):
        ready = [i for i in range(dep.num_ops) if i not in completed and set(dep.preds[i]) <= completed]
        assert by_step[step] <= set(ready[:3])
        completed |= by_step[step]


def test_gcp_runs_the_highest_cp_op_first():
    dep = load_dag("qaoa-12-s101200", "W")
    eng = nxm_fixed_magic_count_layout_single_qubits(*SHAPES[12], 1, side="top")
    proc = DAGProcessor(*SHAPES[12], layout_engine=eng, magic_prep_cycles=1)
    results, stats = run_scheduler(dep, proc, "G-CP")
    verify_schedule(dep, proc, results, cooldown=1, declared_makespan=stats["makespan"])
    completed = set()
    for r in sorted(results, key=lambda r: r["time_step"]):  # one port: exactly one op per step
        ready = [i for i in range(dep.num_ops) if i not in completed and set(dep.preds[i]) <= completed]
        assert r["op_id"] == min(ready, key=lambda i: (-dep.cp[i], i))
        completed.add(r["op_id"])
    assert stats["makespan"] == dep.num_ops


@pytest.mark.parametrize("condition", ["C6", "R1"])
def test_gcp_respects_logical_qubits_on_option_c(condition):
    dep = load_dag("qaoa-12-s101200", "C")
    first_ready = [dep.ops[i] for i in range(dep.num_ops) if not dep.preds[i]]
    assert any(set(a.qubits) & set(b.qubits) for a, b in itertools.combinations(first_ready, 2))  # not vacuous
    results, _ = _run(dep, condition, "G-CP", 12)
    by_step = {}
    for r in results:
        by_step.setdefault(r["time_step"], []).extend(dep.ops[r["op_id"]].qubits)
    assert all(len(qs) == len(set(qs)) for qs in by_step.values())


def _random_pool(rng):
    n_ops = rng.randint(2, 5)
    ops, cands = [], {}
    for i in range(n_ops):
        qubits = tuple(sorted(rng.sample(range(6), rng.randint(1, 2))))
        ops.append(OpRecord(i, None, "PauliEvolution", qubits, {q: "Z" for q in qubits}, 0.3, True, 0, 0))
        cands[i] = [
            CandidateRoute(
                i, f"m{rng.randrange(3)}", (), (), frozenset(), frozenset(),
                frozenset((rng.randrange(4), rng.randrange(4)) for _ in range(rng.randint(1, 4))), 1,
            )
            for _ in range(rng.randint(1, 3))
        ]
    dep = DependencyGraph(
        mode="wire", num_qubits=6, pcb=None, dag=None, ops=ops, succs=[()] * n_ops, preds=[()] * n_ops,
        cp=[rng.randint(1, 9) for _ in range(n_ops)], cp_max=9, delta_max_qubit=1, clifford_frame=[],
    )
    return dep, cands


def _conflict_free(dep, chosen):
    used = [
        x for c in chosen
        for x in [("m", c.magic_terminal), *(("c", n) for n in c.rnodes), *(("q", q) for q in dep.ops[c.op_id].qubits)]
    ]
    return len(used) == len(set(used)) and len({c.op_id for c in chosen}) == len(chosen)


def test_milp_matches_brute_force_lexicographic_optimum():
    """Rank 1 op count, rank 2 sum of CP, rank 3 fewest cells - checked against full enumeration."""
    rng = random.Random(20261221)
    rank = lambda dep, sel: (len(sel), sum(dep.cp[c.op_id] for c in sel), -sum(len(c.rnodes) for c in sel))
    for _ in range(60):
        dep, cands = _random_pool(rng)
        options = [[None, *cands[i]] for i in cands]
        best = max(
            rank(dep, sel)
            for combo in itertools.product(*options)
            for sel in [[c for c in combo if c is not None]]
            if _conflict_free(dep, sel)
        )
        chosen, status = solve_step_milp(cands, dep, "U-S1", num_ready_magic=3, grid_area=100)
        assert status == "optimal" and _conflict_free(dep, chosen) and rank(dep, chosen) == best
        greedy, _ = select_candidates_greedy(cands, dep)
        assert _conflict_free(dep, greedy) and rank(dep, greedy) <= best


def test_phase4_options_are_valid_deterministic_and_restricted():
    dep = load_dag("qaoa-12-s101200", "W")
    for options in ({"selector": "greedy"}, {"tie_shuffle_seed": 3}, {"k_route_override": 2}):
        assert _signature(_run(dep, "C6", "U-M1", 12, **options)[0]) == _signature(_run(dep, "C6", "U-M1", 12, **options)[0])
    for objective in ("U-S0", "U-S2"):
        assert _run(dep, "C6", objective, 12, k_route_override=3)[1]["k_route"] == 3
    for method in ("B0", "B1", "G-CP"):
        with pytest.raises(ValueError):
            _run(dep, "C6", method, 12, selector="greedy")


def test_planned_batch_sizes():
    main, s1 = build_batch("main"), build_batch("s1")
    assert len(main) == 56 * 6 * 6 == 2016 and len(s1) == 16 * 3 * 6 == 288
    assert {t["method"] for t in main} == set(METHODS_V21) and {t["dag"] for t in s1} == {"C"}
    assert {CIRCUITS[t["instance"]]["width"] for t in s1} == {12, 20}


def test_runner_resumes_retries_failures_and_rejects_other_code(tmp_path):
    good = [task("W", "qnn-12", "C3", m) for m in ("B0", "G-CP")]
    bad = task("W", "qnn-12", "C3", "B0", selector="greedy")  # rejected by run_scheduler -> recorded as failed
    rows = run_batch("t", good + [bad], tmp_path, 1, "hash-a")
    assert sorted(r["status"] for r in rows) == ["failed", "ok", "ok"]

    log = tmp_path / "t.jsonl"
    with log.open("a") as f:
        f.write('{"key": "cut off mid-wri')  # simulate a killed run
    before = len(log.read_text().splitlines()) - 1
    run_batch("t", good + [bad], tmp_path, 1, "hash-a")
    lines = [json.loads(x) for x in log.read_text().splitlines()]
    assert len(lines) == before + 1 and lines[-1]["status"] == "failed"  # only the failure was retried
    with pytest.raises(RuntimeError, match="different code"):
        run_batch("t", good, tmp_path, 1, "hash-b")
