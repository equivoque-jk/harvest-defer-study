"""Phase 1 unit tests: MILP P3 precision, multi-port assignment, K=1 equivalence, B0 parity, A2 equivalence, and verifier negative tests."""
from __future__ import annotations

import copy
import csv
import json
import math
from pathlib import Path

import numpy as np
import pytest
from qiskit import QuantumCircuit, qpy
from qiskit.circuit.library import PauliEvolutionGate
from qiskit.quantum_info import Operator, SparseObservable, Statevector

from dag_utils import (
    DependencyGraph,
    OpRecord,
    build_anticomm_a2_dag,
    build_wire_dag,
    reconstruct_a2_with_clifford_frame,
    remove_identities,
)
from harvest.compilation.pauli_block_conversion import convert_to_PCB
from harvest.layout.presets import (
    nxm_fixed_magic_count_layout_single_qubits,
    nxm_fixed_magic_count_layout_single_qubits_large_spacing,
    nxm_ring_layout_single_qubits,
)
from harvest.routing.processor import DAGProcessor
from scheduler_v2 import METHODS, CandidateRoute, run_scheduler, solve_step_milp
from verify_schedule import compute_metrics, verify_schedule

ROOT = Path(__file__).resolve().parent
INPUT_DIR = ROOT / "inputs"
REF_DIR = ROOT / "reference"


def _load_a1_pcb(filename: str) -> QuantumCircuit:
    with (INPUT_DIR / filename).open("rb") as f:
        qc, = qpy.load(f)
    pcb = convert_to_PCB(qc, fix_clifford=False, verbose=False)
    pcb_a1, _, _ = remove_identities(pcb)
    return pcb_a1


def test_p3_conflict_three_tier_objectives():
    """Verify U-S0, U-S1, and U-S2 behave exactly as specified on a P3 conflict with alternative route lengths."""
    ops = [
        OpRecord(0, None, "PauliEvolution", (0,), {0: "Z"}, 0.3, True, 0, 1),
        OpRecord(1, None, "PauliEvolution", (1,), {1: "Z"}, 0.3, True, 0, 2),
        OpRecord(2, None, "PauliEvolution", (2,), {2: "Z"}, 0.3, True, 0, 4),
    ]
    dep = DependencyGraph(
        mode="wire",
        num_qubits=3,
        pcb=QuantumCircuit(3),
        dag=None,
        ops=ops,
        succs=[(), (), ()],
        preds=[(), (), ()],
        cp=[100, 40, 40],
        cp_max=100,
        delta_max_qubit=1,
        clifford_frame=[],
    )

    # Center op 0 shares cell (0,0) with leaf op 1 and cell (1,0) with leaf op 2.
    # Leaf ops 1 and 2 are disjoint and use distinct magic ports m1, m2.
    # Leaf op 2 has two routes: cand_2a (20 cells) and cand_2b (12 cells).
    c0 = CandidateRoute(
        0, "m0", ("q0",), ("m0", "q0"), frozenset(), frozenset(),
        frozenset((i, 0) for i in range(10)), 1,
    )
    c1 = CandidateRoute(
        1, "m1", ("q1",), ("m1", "q1"), frozenset(), frozenset(),
        frozenset([(0, 0)] + [(i, 1) for i in range(24)]), 1,
    )
    c2_long = CandidateRoute(
        2, "m2", ("q2",), ("m2", "q2"), frozenset(), frozenset(),
        frozenset([(1, 0)] + [(i, 2) for i in range(19)]), 1,
    )
    c2_short = CandidateRoute(
        2, "m2", ("q2",), ("m2", "q2"), frozenset(), frozenset(),
        frozenset([(1, 0)] + [(i, 3) for i in range(11)]), 2,
    )
    cands = {0: [c0], 1: [c1], 2: [c2_long, c2_short]}

    sel_s1, st_s1 = solve_step_milp(cands, dep, "U-S1", num_ready_magic=3, grid_area=500)
    assert st_s1 == "optimal"
    assert [(c.op_id, len(c.rnodes)) for c in sel_s1] == [(1, 25), (2, 12)]

    sel_s0, st_s0 = solve_step_milp(cands, dep, "U-S0", num_ready_magic=3, grid_area=500)
    assert st_s0 == "optimal"
    assert [(c.op_id, len(c.rnodes)) for c in sel_s0] == [(1, 25), (2, 12)]

    # U-S2 allows port sacrifice when CP_center (100) > CP_leaf1 + CP_leaf2 (80)
    sel_s2, st_s2 = solve_step_milp(cands, dep, "U-S2", num_ready_magic=3, grid_area=500)
    assert st_s2 == "optimal"
    assert [(c.op_id, len(c.rnodes)) for c in sel_s2] == [(0, 10)]


def test_resource_namespace_and_qubit_exclusivity():
    """Ensure commuting ops sharing a logical qubit cannot both be chosen even if ports and cells are disjoint."""
    ops = [
        OpRecord(0, None, "PauliEvolution", (0, 1), {0: "Z", 1: "Z"}, 0.3, True, 0, 3),
        OpRecord(1, None, "PauliEvolution", (1, 2), {1: "Z", 2: "Z"}, 0.3, True, 0, 6),
    ]
    dep = DependencyGraph(
        mode="anticomm_a2",
        num_qubits=3,
        pcb=QuantumCircuit(3),
        dag=None,
        ops=ops,
        succs=[(), ()],
        preds=[(), ()],
        cp=[10, 25],
        cp_max=25,
        delta_max_qubit=2,
        clifford_frame=[],
    )
    c0 = CandidateRoute(0, "m0", ("p0",), ("m0", "p0"), frozenset(), frozenset(), frozenset([(1, 1)]), 1)
    c1 = CandidateRoute(1, "m1", ("p1",), ("m1", "p1"), frozenset(), frozenset(), frozenset([(5, 5)]), 1)
    sel, st = solve_step_milp({0: [c0], 1: [c1]}, dep, "U-S1", num_ready_magic=2, grid_area=100)
    assert st == "optimal"
    assert [c.op_id for c in sel] == [1]  # Higher CP op 1 chosen; shared qubit 1 blocks op 0


def test_multi_port_non_crossing_joint_selection():
    """Construct a 2-op circuit where simultaneous port assignment avoids greedy crossing or improves packing."""
    qc = QuantumCircuit(6)
    # Place two independent non-Clifford rotations on top-row / interior qubits
    obs0 = SparseObservable.from_sparse_list([("ZZ", [0, 1], 1.0)], num_qubits=2)
    obs1 = SparseObservable.from_sparse_list([("XX", [0, 1], 1.0)], num_qubits=2)
    qc.append(PauliEvolutionGate(obs0, time=math.pi / 8), [qc.qubits[0], qc.qubits[2]])
    qc.append(PauliEvolutionGate(obs1, time=math.pi / 8), [qc.qubits[1], qc.qubits[3]])

    dep = build_wire_dag(qc)
    eng = nxm_fixed_magic_count_layout_single_qubits(3, 2, 2, side="top")
    for m in ("B0", "U-S1", "U-M1"):
        proc = DAGProcessor(3, 2, layout_engine=eng, magic_prep_cycles=1)
        res, stats = run_scheduler(dep, proc, m)
        verify_schedule(dep, proc, res, cooldown=1, declared_makespan=stats["makespan"])
    proc_um1 = DAGProcessor(3, 2, layout_engine=eng, magic_prep_cycles=1)
    _, stats_um1 = run_scheduler(dep, proc_um1, "U-M1")
    assert stats_um1["makespan"] == 1  # Both routed simultaneously in 1 step


def test_k_route_1_exact_equivalence():
    """Verify U-M1 with k_route_override=1 is 100% identical to U-S1."""
    pcb_a1 = _load_a1_pcb("qaoa-12-s101200.qpy")
    dep = build_wire_dag(pcb_a1)

    for eng in [
        nxm_fixed_magic_count_layout_single_qubits(4, 3, 3, side="top"),
        nxm_ring_layout_single_qubits(4, 3),
    ]:
        p1 = DAGProcessor(4, 3, layout_engine=eng, magic_prep_cycles=1)
        r_s1, st_s1 = run_scheduler(dep, p1, "U-S1")
        verify_schedule(dep, p1, r_s1, cooldown=1, declared_makespan=st_s1["makespan"])

        p2 = DAGProcessor(4, 3, layout_engine=eng, magic_prep_cycles=1)
        r_m1_k1, st_m1_k1 = run_scheduler(dep, p2, "U-M1", k_route_override=1)
        verify_schedule(dep, p2, r_m1_k1, cooldown=1, declared_makespan=st_m1_k1["makespan"])

        assert st_s1["makespan"] == st_m1_k1["makespan"]
        sig_s1 = [(r["op_id"], r["time_step"], r["magic_terminal"], sorted(r["steiner_nodes"], key=repr)) for r in r_s1]
        sig_m1 = [(r["op_id"], r["time_step"], r["magic_terminal"], sorted(r["steiner_nodes"], key=repr)) for r in r_m1_k1]
        assert sig_s1 == sig_m1


def test_b0_exact_parity_against_upstream_and_exp_b():
    """Verify scheduler_v2 B0 matches upstream process_entire_dag and stored Exp B 12q records 100%."""
    # 1. Exact route/step match on baseline.qpy
    ref = json.loads((REF_DIR / "baseline_original.json").read_text())
    with (INPUT_DIR / "baseline.qpy").open("rb") as f:
        b_qc, = qpy.load(f)
    b_pcb = convert_to_PCB(b_qc, fix_clifford=False, verbose=False)
    b_dep = build_wire_dag(b_pcb)

    for name, shape, cd, mcount in [
        ("3x2_None", (3, 2), None, None),
        ("3x2_15", (3, 2), 15, None),
        ("4x4_15", (4, 4), 15, None),
        ("single_port_3", (3, 2), 3, 1),
    ]:
        eng = None if mcount is None else nxm_fixed_magic_count_layout_single_qubits(*shape, mcount)
        proc = DAGProcessor(*shape, layout_engine=eng, magic_prep_cycles=cd)
        res, stats = run_scheduler(b_dep, proc, "B0")
        verify_schedule(b_dep, proc, res, cooldown=cd or 0, declared_makespan=stats["makespan"])
        got_sched = json.loads(
            json.dumps(
                [
                    {
                        "operation": r["op_id"],
                        "step": r["time_step"],
                        "terminals": r["all_terminals"],
                        "nodes": sorted(r["steiner_nodes"], key=repr),
                        "edges": sorted((sorted(e, key=repr) for e in r["steiner_edges"]), key=repr),
                    }
                    for r in res
                ]
            )
        )
        assert got_sched == ref[name]["schedule"], f"B0 route mismatch on {name}"

    # 2. Exact makespan match on all 6 12q families against exp_b_b0_reference.csv
    ref_map = {}
    with (REF_DIR / "exp_b_b0_reference.csv").open(newline="") as f:
        for row in csv.DictReader(f):
            ref_map[(row["instance"], row["layout"], row["supply"])] = row

    for inst in [
        "qaoa-12-s101200",
        "harvest_random-12-s201200",
        "qft-12",
        "vqe_su2-12",
        "qnn-12",
        "cdkm_ripple_carry_adder-12",
    ]:
        dep = build_wire_dag(_load_a1_pcb(f"{inst}.qpy"))
        for lname, sup, cd, builder in [
            ("compact", "F1", 1, lambda: nxm_fixed_magic_count_layout_single_qubits(4, 3, 3, side="top")),
            ("spaced", "F2", 2, lambda: nxm_fixed_magic_count_layout_single_qubits_large_spacing(4, 3, 3, side="top")),
        ]:
            proc = DAGProcessor(4, 3, layout_engine=builder(), magic_prep_cycles=cd)
            res, stats = run_scheduler(dep, proc, "B0")
            verify_schedule(dep, proc, res, cooldown=cd, declared_makespan=stats["makespan"])
            metrics = compute_metrics(dep, proc, res, cooldown=cd, makespan=stats["makespan"])
            assert stats["makespan"] == int(ref_map[(inst, lname, sup)]["makespan"])
            assert metrics["L_supply"] == int(ref_map[(inst, lname, sup)]["lower"])


def test_a2_clifford_pushing_unitary_and_statevector_equivalence():
    """Verify Option C (A2 Clifford pushing + Anti-Commutation DAG) preserves exact quantum unitary up to global phase."""
    # 1. Exact full-matrix Operator.equiv on a 4-qubit mixed Clifford + non-Clifford circuit
    qc_small = QuantumCircuit(4)
    specs = [
        ("XZ", [0, 1], math.pi / 4),       # m = +1
        ("YZ", [1, 2], 0.37),              # non-Clifford
        ("X", [1], -5 * math.pi / 4),      # m = -5 (equiv 3 mod 4)
        ("ZYX", [0, 1, 3], -0.61),         # non-Clifford
        ("ZZ", [1, 3], -6 * math.pi / 4),  # m = -6 (equiv 2 mod 4)
        ("XY", [2, 3], 0.19),              # non-Clifford
    ]
    for pstr, qs, ang in specs:
        obs = SparseObservable.from_sparse_list([(pstr, list(range(len(qs))), 1.0)], num_qubits=len(qs))
        qc_small.append(PauliEvolutionGate(obs, time=ang), [qc_small.qubits[q] for q in qs])

    dep_small = build_anticomm_a2_dag(qc_small)
    assert dep_small.num_ops == 3
    qc_small_recon = reconstruct_a2_with_clifford_frame(dep_small)
    assert Operator(qc_small_recon).equiv(Operator(qc_small), atol=1e-10)

    # 2. 12-qubit real benchmark statevector equivalence across QAOA, VQE-SU2, QNN
    rng = np.random.default_rng(20261220)
    raw_vec = rng.normal(size=2**12) + 1j * rng.normal(size=2**12)
    raw_vec /= np.linalg.norm(raw_vec)
    init_sv = Statevector(raw_vec)

    for inst, expected_non_cliff in [
        ("qaoa-12-s101200", 100),  # 148 - 48 Euler X(±pi/4, ±5pi/4) wrappers = 100
        ("vqe_su2-12", 96),        # 144 - 48 pure Pauli k=±6 ops = 96
        ("qnn-12", 48),            # 72 - 24 pure Pauli k=±6 ops = 48
    ]:
        pcb_a1 = _load_a1_pcb(f"{inst}.qpy")
        dep_c = build_anticomm_a2_dag(pcb_a1)
        assert dep_c.num_ops == expected_non_cliff
        qc_recon = reconstruct_a2_with_clifford_frame(dep_c)

        sv_a1 = init_sv.evolve(pcb_a1)
        sv_a2 = init_sv.evolve(qc_recon)
        fidelity = abs(np.vdot(sv_a1.data, sv_a2.data))
        assert abs(fidelity - 1.0) < 1e-10, f"Unitary mismatch on {inst}: fidelity={fidelity}"

    # 3. Verify all 6 methods produce valid schedules on both Option W and Option C for qaoa-12-s101200
    pcb_qaoa = _load_a1_pcb("qaoa-12-s101200.qpy")
    for dep in [build_wire_dag(pcb_qaoa), build_anticomm_a2_dag(pcb_qaoa)]:
        for m in METHODS:
            eng = nxm_fixed_magic_count_layout_single_qubits(4, 3, 3, side="top")
            proc = DAGProcessor(4, 3, layout_engine=eng, magic_prep_cycles=1)
            res, stats = run_scheduler(dep, proc, m)
            verify_schedule(dep, proc, res, cooldown=1, declared_makespan=stats["makespan"])


def test_verifier_catches_synthetic_violations():
    """Verify verify_schedule raises AssertionError on every class of constraint violation."""
    pcb = _load_a1_pcb("harvest_random-12-s201200.qpy")
    dep = build_wire_dag(pcb)
    eng = nxm_fixed_magic_count_layout_single_qubits(4, 3, 3, side="top")
    proc = DAGProcessor(4, 3, layout_engine=eng, magic_prep_cycles=2)
    res, stats = run_scheduler(dep, proc, "U-S1")
    ms = stats["makespan"]

    # Baseline passes
    verify_schedule(dep, proc, res, cooldown=2, declared_makespan=ms)

    # (a) Missing operation
    with pytest.raises(AssertionError):
        verify_schedule(dep, proc, res[:-1], cooldown=2, declared_makespan=ms)

    # (b) Precedence violation: force a successor into step 0 with its predecessor
    u_edge = next(u for u in range(dep.num_ops) if dep.succs[u])
    v_edge = dep.succs[u_edge][0]
    bad_prec = copy.deepcopy(res)
    rec_u = next(r for r in bad_prec if r["op_id"] == u_edge)
    rec_v = next(r for r in bad_prec if r["op_id"] == v_edge)
    rec_v["time_step"] = rec_u["time_step"]
    with pytest.raises(AssertionError):
        verify_schedule(dep, proc, bad_prec, cooldown=2, declared_makespan=ms)

    # (c) Duplicate magic terminal in same step
    step_counts = {}
    for r in res:
        step_counts.setdefault(r["time_step"], []).append(r)
    multi_step = next(s for s, items in step_counts.items() if len(items) >= 2)
    bad_port = copy.deepcopy(res)
    same_step_recs = [r for r in bad_port if r["time_step"] == multi_step]
    same_step_recs[1]["magic_terminal"] = same_step_recs[0]["magic_terminal"]
    same_step_recs[1]["all_terminals"][0] = same_step_recs[0]["magic_terminal"]
    same_step_recs[1]["steiner_nodes"].add(same_step_recs[0]["magic_terminal"])
    with pytest.raises(AssertionError):
        verify_schedule(dep, proc, bad_port, cooldown=2, declared_makespan=ms)

    # (d) Routing cell collision in same step
    bad_cell = copy.deepcopy(res)
    same_step_recs = [r for r in bad_cell if r["time_step"] == multi_step]
    shared_cell = next(n for n in same_step_recs[0]["steiner_nodes"] if isinstance(n, tuple))
    same_step_recs[1]["steiner_nodes"].add(shared_cell)
    with pytest.raises(AssertionError):
        verify_schedule(dep, proc, bad_cell, cooldown=2, declared_makespan=ms)

    # (e) Disconnected Steiner tree (remove all edges)
    bad_conn = copy.deepcopy(res)
    bad_conn[0]["steiner_edges"] = set()
    with pytest.raises(AssertionError):
        verify_schedule(dep, proc, bad_conn, cooldown=2, declared_makespan=ms)

    # (f) Cooldown violation (cooldown=3 when scheduled with cooldown=2)
    with pytest.raises(AssertionError):
        verify_schedule(dep, proc, res, cooldown=3, declared_makespan=ms)
