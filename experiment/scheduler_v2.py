"""Unified scheduler: PLAN_UPSTREAM_V2 methods plus G-CP and F-M1 (PLAN_UPSTREAM_V2_1 §2.4)."""
from __future__ import annotations

import random
from collections import Counter, defaultdict
from dataclasses import dataclass
from time import perf_counter
from typing import Any, Dict, FrozenSet, List, Optional, Set, Tuple

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import csc_matrix

from dag_utils import DependencyGraph, OpRecord
from harvest.routing.processor import DAGProcessor
from harvest.routing.scheduler import _MAX_IDLE_CYCLES, _prepare_terminal_sets

METHODS = ("B0", "B1", "U-S0", "U-S1", "U-S2", "U-M1")  # v2.0 set, still used by run_phase2.py
METHODS_V21 = ("B0", "B1", "G-CP", "F-M1", "U-S1", "U-M1")
ALL_METHODS = METHODS + ("G-CP", "F-M1")
SOLVER_TIME_LIMIT_SEC = 30.0  # safety cap only; a 1 s cap made Option C results irreproducible (v2.1 A.4)


@dataclass(frozen=True)
class CandidateRoute:
    op_id: int
    magic_terminal: str
    qubit_terminals: Tuple[str, ...]
    all_terminals: Tuple[str, ...]
    sol_nodes: FrozenSet[Any]
    sol_edges: FrozenSet[Tuple[Any, Any]]
    rnodes: FrozenSet[Tuple[int, int]]
    route_rank: int  # 1 = shortest on empty graph; 2, 3 = congestion/self-avoiding detours


def _copy_graph(g: Dict[Any, List[Tuple[Any, Any]]]) -> Dict[Any, List[Tuple[Any, Any]]]:
    return {u: list(nbrs) for u, nbrs in g.items()}


def _build_weighted_graph(
    base_graph: Dict[Any, List[Tuple[Any, Any]]],
    node_cost: Dict[Any, float],
) -> Dict[Any, List[Tuple[Any, float]]]:
    if not node_cost:
        return _copy_graph(base_graph)
    wg: Dict[Any, List[Tuple[Any, float]]] = {}
    for u, nbrs in base_graph.items():
        wg[u] = [(v, w + node_cost.get(v, 0.0)) for v, w in nbrs]
    return wg


def _routing_nodes_used(sol_nodes: Set[Any], terminals: List[Any] | Tuple[Any, ...]) -> FrozenSet[Tuple[int, int]]:
    tset = set(terminals)
    return frozenset(n for n in sol_nodes if isinstance(n, tuple) and n not in tset)


def _precompute_ranked_magic_ports(
    dep_graph: DependencyGraph,
    processor: DAGProcessor,
) -> List[Tuple[str, ...]]:
    """Pre-rank all layout magic terminals per operation by mean Manhattan distance to op's data patches."""
    eng = processor.eng
    magic_terms = list(processor.magic_terminals)
    magic_pos = {m: processor.pos[m] for m in magic_terms}

    patch_centers: Dict[int, Tuple[float, float]] = {}
    for q in range(dep_graph.num_qubits):
        pname = f"q_{q}"
        if pname in eng.patches and eng.patches[pname].cells:
            xs = [cx + 0.5 for cx, _ in eng.patches[pname].cells]
            ys = [cy + 0.5 for _, cy in eng.patches[pname].cells]
            patch_centers[q] = (sum(xs) / len(xs), sum(ys) / len(ys))
        else:
            patch_centers[q] = (0.0, 0.0)

    ranked_per_op: List[Tuple[str, ...]] = []
    for op in dep_graph.ops:
        q_coords = [patch_centers[q] for q in op.qubits] if op.qubits else [(0.0, 0.0)]
        scored: List[Tuple[float, int, str]] = []
        for m_idx, m in enumerate(magic_terms):
            mx, my = magic_pos[m]
            mean_manhattan = sum(abs(mx - qx) + abs(my - qy) for qx, qy in q_coords) / len(q_coords)
            scored.append((round(mean_manhattan, 9), m_idx, m))
        scored.sort()
        ranked_per_op.append(tuple(m for _d, _i, m in scored))
    return ranked_per_op


def _admit_fifo_step2(
    ready_ops: List[OpRecord],
    factory: Any,
    ready_terminals: Optional[List[str]],
) -> List[OpRecord]:
    """Upstream HARVEST Step-2 FIFO admission (+ qubit-disjoint guard for Option C compatibility).

    Note: On Option W (Qiskit Wire-DAG), ready_ops are already pairwise qubit-disjoint,
    so `step_qubits` never blocks any operation and behavior is 100% identical to
    upstream `_filter_by_magic_availability`.
    """
    unlimited = (factory is None) or bool(getattr(factory, "unlimited", False))
    remaining_ready = (10**9) if unlimited else (len(ready_terminals) if ready_terminals is not None else 0)

    executable: List[OpRecord] = []
    step_qubits: Set[int] = set()
    for op in ready_ops:
        if any(q in step_qubits for q in op.qubits):
            continue
        if op.needs_magic:
            if remaining_ready > 0:
                executable.append(op)
                remaining_ready -= 1
                step_qubits.update(op.qubits)
        else:
            executable.append(op)
            step_qubits.update(op.qubits)
    return executable


def solve_step_milp(
    cands_by_op: Dict[int, List[CandidateRoute]],
    dep_graph: DependencyGraph,
    objective_mode: str,  # "U-S0" | "U-S1" | "U-S2"
    num_ready_magic: int,
    grid_area: int,
    time_limit_sec: float = SOLVER_TIME_LIMIT_SEC,
) -> Tuple[List[CandidateRoute], str]:
    """Solve single-timestep simultaneous admission/port/route MILP via HiGHS.

    Returns:
        (selected_candidates, status_tag)
        where status_tag in {"optimal", "timeout_feasible", "failed", "empty"}.
    """
    ready_op_ids = [oid for oid, clist in cands_by_op.items() if clist]
    if not ready_op_ids:
        return [], "empty"

    flat_cands: List[CandidateRoute] = []
    op_var_indices: Dict[int, List[int]] = {}
    for oid in ready_op_ids:
        idxs: List[int] = []
        for cand in cands_by_op[oid]:
            idxs.append(len(flat_cands))
            flat_cands.append(cand)
        op_var_indices[oid] = idxs

    num_vars = len(flat_cands)
    s_max = max(1, min(num_ready_magic, len(ready_op_ids), max(1, dep_graph.num_qubits)))
    c_top = max(dep_graph.cp[oid] for oid in ready_op_ids)
    w_count = float(s_max * c_top + 1)
    eps_cell = 0.5 / float(grid_area)

    weights = np.empty(num_vars, dtype=np.float64)
    for j, cand in enumerate(flat_cands):
        cp_v = float(dep_graph.cp[cand.op_id])
        clen = float(len(cand.rnodes))
        if objective_mode == "U-S0":
            weights[j] = 1.0 - eps_cell * clen
        elif objective_mode == "U-S1":
            weights[j] = w_count + cp_v - eps_cell * clen
        elif objective_mode == "U-S2":
            weights[j] = cp_v - eps_cell * clen
        else:
            raise ValueError(f"Unknown objective_mode: {objective_mode}")

    # Build sparse constraint matrix A x <= 1
    row_ind: List[int] = []
    col_ind: List[int] = []
    row_cursor = 0

    # 1. Per-operation constraint: sum_{k in K_v} x_{vk} <= 1
    for oid in ready_op_ids:
        v_idxs = op_var_indices[oid]
        if len(v_idxs) >= 2:
            for j in v_idxs:
                row_ind.append(row_cursor)
                col_ind.append(j)
            row_cursor += 1

    # 2. Per-resource unit-capacity constraints across distinct operations
    # Namespace-tagged keys prevent collisions between port strings, cell tuples, and qubit ints.
    res_to_vars: Dict[Tuple[str, Any], List[int]] = defaultdict(list)
    res_to_ops: Dict[Tuple[str, Any], Set[int]] = defaultdict(set)

    for j, cand in enumerate(flat_cands):
        oid = cand.op_id
        op = dep_graph.ops[oid]
        if op.needs_magic and cand.magic_terminal:
            mkey = ("magic", cand.magic_terminal)
            res_to_vars[mkey].append(j)
            res_to_ops[mkey].add(oid)
        for cell in cand.rnodes:
            ckey = ("cell", cell)
            res_to_vars[ckey].append(j)
            res_to_ops[ckey].add(oid)
        for q in op.qubits:
            qkey = ("qubit", q)
            res_to_vars[qkey].append(j)
            res_to_ops[qkey].add(oid)

    for rkey, v_idxs in res_to_vars.items():
        # If a resource is only ever touched by candidates of a SINGLE op_id,
        # the per-operation constraint (and 0<=x<=1 bounds) already guarantees sum <= 1.
        if len(res_to_ops[rkey]) >= 2:
            for j in v_idxs:
                row_ind.append(row_cursor)
                col_ind.append(j)
            row_cursor += 1

    if row_cursor == 0:
        # Completely independent single-candidate operations: exact analytical optimum is all ones
        # (since all weights in U-S0, U-S1, U-S2 satisfy w_j >= 1 - 0.5 > 0).
        selected = [flat_cands[j] for j in range(num_vars) if weights[j] > 0.0]
        return selected, "optimal"

    data = np.ones(len(row_ind), dtype=np.float64)
    mat = csc_matrix((data, (row_ind, col_ind)), shape=(row_cursor, num_vars))
    constraints = LinearConstraint(mat, -np.inf, np.ones(row_cursor, dtype=np.float64))
    bounds = Bounds(0.0, 1.0)
    integrality = np.ones(num_vars, dtype=np.float64)

    res = milp(
        c=-weights,
        integrality=integrality,
        bounds=bounds,
        constraints=constraints,
        options={"mip_rel_gap": 0.0, "time_limit": float(time_limit_sec), "disp": False},
    )

    if res.status == 0 and res.x is not None:
        chosen = [flat_cands[j] for j, val in enumerate(res.x) if val > 0.5]
        if chosen:
            return chosen, "optimal"
        return [], "failed"

    if res.status == 1 and res.x is not None:
        chosen = [flat_cands[j] for j, val in enumerate(res.x) if val > 0.5]
        if chosen:
            return chosen, "timeout_feasible"
        return [], "failed"

    return [], "failed"


def select_candidates_greedy(
    cands_by_op: Dict[int, List[CandidateRoute]],
    dep_graph: DependencyGraph,
) -> Tuple[List[CandidateRoute], str]:
    """Greedy replacement for the MILP on the SAME candidate pool (v2.1 Phase 4 selection ablation).

    Ops by (CP desc, op_id asc); per op, the feasible candidate with the fewest routing cells.
    """
    used: Set[Tuple[str, Any]] = set()
    chosen: List[CandidateRoute] = []
    for oid in sorted(cands_by_op, key=lambda i: (-dep_graph.cp[i], i)):
        op = dep_graph.ops[oid]
        qubits = {("qubit", q) for q in op.qubits}
        if qubits & used:
            continue
        for cand in sorted(cands_by_op[oid], key=lambda c: len(c.rnodes)):
            res = {("cell", n) for n in cand.rnodes} | qubits
            if op.needs_magic:
                res.add(("magic", cand.magic_terminal))
            if not (res & used):
                used |= res
                chosen.append(cand)
                break
    return chosen, ("optimal" if chosen else "empty")


def _run_gcp_step(
    processor: DAGProcessor,
    dep_graph: DependencyGraph,
    ready_ops: List[OpRecord],
    ready_terminals: List[str],
    ranked_ports: List[Tuple[str, ...]],
    base_graph: Dict[Any, List[Tuple[Any, Any]]],
    p_max: int,
) -> Tuple[List[CandidateRoute], int]:
    """One G-CP timestep: route ops one by one, by CP, on the cells left over by earlier ops.

    No rerouting and no backtracking. Returns (chosen_candidates, steiner_calls).
    """
    free_ports = set(ready_terminals)
    used_cells: Set[Tuple[int, int]] = set()
    used_qubits: Set[int] = set()
    chosen: List[CandidateRoute] = []
    steiner_calls = 0

    for op in sorted(ready_ops, key=lambda o: (-dep_graph.cp[o.op_id], o.op_id)):
        if not free_ports:
            break
        if used_qubits.intersection(op.qubits):
            continue
        if used_cells:
            residual = {
                u: [(v, w) for v, w in nbrs if v not in used_cells]
                for u, nbrs in base_graph.items()
                if u not in used_cells
            }
        else:
            residual = base_graph
        for m in [m for m in ranked_ports[op.op_id] if m in free_ports][:p_max]:
            q_terms = processor._get_qubit_terminals_with_magic_direction(dep_graph.dag, op.node, m)
            if not q_terms:
                continue
            all_terms = (m,) + tuple(q_terms)
            steiner_calls += 1
            try:
                sol_nodes, sol_edges = processor.eng.steiner_tree(residual, all_terms, prune_cycles=True)
            except (ValueError, KeyError):
                continue
            rnodes = _routing_nodes_used(sol_nodes, all_terms)
            chosen.append(
                CandidateRoute(
                    op_id=op.op_id,
                    magic_terminal=m,
                    qubit_terminals=tuple(q_terms),
                    all_terminals=all_terms,
                    sol_nodes=frozenset(sol_nodes),
                    sol_edges=frozenset(sol_edges),
                    rnodes=rnodes,
                    route_rank=1,
                )
            )
            used_cells |= rnodes
            used_qubits.update(op.qubits)
            free_ports.discard(m)
            break
    return chosen, steiner_calls


def _records_from_candidates(
    chosen: List[CandidateRoute],
    dep_graph: DependencyGraph,
    processor: DAGProcessor,
    time_step: int,
) -> List[Dict[str, Any]]:
    records: List[Dict[str, Any]] = []
    for cand in chosen:
        op = dep_graph.ops[cand.op_id]
        processor.used_magic_terminals.add(cand.magic_terminal)
        records.append(
            {
                "op_id": op.op_id,
                "node": op.node,
                "gate_name": op.gate_name,
                "qubits": list(op.qubits),
                "time_step": time_step,
                "success": True,
                "magic_wait_cycles": 0,
                "magic_terminal": cand.magic_terminal,
                "qubit_terminals": list(cand.qubit_terminals),
                "all_terminals": list(cand.all_terminals),
                "steiner_nodes": set(cand.sol_nodes),
                "steiner_edges": set(cand.sol_edges),
                "route_rank": cand.route_rank,
            }
        )
    return records


def _run_harvest_step_b0_or_b1(
    processor: DAGProcessor,
    dep_graph: DependencyGraph,
    executable_ops: List[OpRecord],
    ready_terminals: Optional[List[str]],
    time_step: int,
    use_milp_drop: bool,
    time_limit_sec: float,
) -> Tuple[List[Dict[str, Any]], float, float, int, int, int]:
    """Execute one timestep of B0 (use_milp_drop=False) or B1 (use_milp_drop=True).

    Returns:
        (successful_records, route_sec, milp_sec, steiner_calls, milp_calls, timeout_or_fallback_flag)
        flag: 0=normal, 1=timeout_feasible, 2=fallback_to_b0_drop
    """
    t_r0 = perf_counter()
    processor.used_magic_terminals = set()
    exec_nodes = [op.node for op in executable_ops]
    node_to_op = {op.node: op for op in executable_ops}

    terminal_sets, node_to_terminals = _prepare_terminal_sets(
        processor, dep_graph.dag, exec_nodes, ready_terminals=ready_terminals
    )
    if not terminal_sets:
        return [], perf_counter() - t_r0, 0.0, 0, 0, 0

    nodes_with_terminals = [node for node in exec_nodes if node in node_to_terminals]

    if not use_milp_drop:
        # Exact upstream HARVEST call for 100% B0 parity
        working_graph = processor.graph.copy()
        packing_results, _, harvest_stats = processor.eng.steiner_packing_harvest(
            working_graph,
            terminal_sets,
            max_iters=4,
            alpha=2.0,
            beta=1.5,
            stagnation_limit=2,
            greedy_order="min_size",
        )
        steiner_calls = harvest_stats["initial_routes"] + harvest_stats["reroutes"]
        route_sec = perf_counter() - t_r0
        out_records: List[Dict[str, Any]] = []
        for node, pres in zip(nodes_with_terminals, packing_results):
            if pres["success"]:
                nt = node_to_terminals[node]
                op = node_to_op[node]
                processor.used_magic_terminals.add(nt["magic_terminal"])
                out_records.append(
                    {
                        "op_id": op.op_id,
                        "node": node,
                        "gate_name": op.gate_name,
                        "qubits": list(op.qubits),
                        "time_step": time_step,
                        "success": True,
                        "magic_wait_cycles": 0,
                        "magic_terminal": nt["magic_terminal"],
                        "qubit_terminals": nt["qubit_terminals"],
                        "all_terminals": nt["all_terminals"],
                        "steiner_nodes": pres["sol_nodes"],
                        "steiner_edges": pres["sol_edges"],
                        "route_rank": 1,
                    }
                )
        return out_records, route_sec, 0.0, steiner_calls, 0, 0

    # --- B1: Run exact Steps 3 & 4 (initial + 4-iter selective negotiated congestion),
    # then replace ONLY Step-5 final drop with HiGHS MILP (U-S1 objective) when conflicts remain.
    base_graph = _copy_graph(processor.graph)
    indexed_sets = sorted(enumerate(terminal_sets), key=lambda x: len(x[1]))
    routes: List[Optional[Dict[str, Any]]] = [None] * len(terminal_sets)
    usage: Counter = Counter()
    history: Dict[Any, float] = defaultdict(float)
    steiner_calls = 0

    wg = _build_weighted_graph(base_graph, {})
    for i, terminals in indexed_sets:
        try:
            sol_nodes, sol_edges = processor.eng.steiner_tree(wg, terminals, prune_cycles=True)
            steiner_calls += 1
            rnodes = _routing_nodes_used(sol_nodes, terminals)
            routes[i] = {
                "terminal_set": terminals,
                "sol_nodes": sol_nodes,
                "sol_edges": sol_edges,
                "rnodes": rnodes,
                "success": True,
            }
            for n in rnodes:
                usage[n] += 1
        except (ValueError, KeyError) as e:
            routes[i] = {"terminal_set": terminals, "success": False, "error": str(e)}

    best_conflict_score: Optional[int] = None
    stagnation_count = 0
    alpha, beta, capacity, max_iters, stagnation_limit = 2.0, 1.5, 1, 4, 2

    for _it in range(max_iters):
        conflict_score = sum(max(0, c - capacity) for c in usage.values())
        if conflict_score == 0:
            break
        if best_conflict_score is None:
            best_conflict_score = conflict_score
        elif conflict_score < best_conflict_score:
            best_conflict_score = conflict_score
            stagnation_count = 0
        else:
            stagnation_count += 1
            if stagnation_count >= stagnation_limit:
                break

        overcapacity = {n for n, c in usage.items() if c > capacity}
        for i, terminals in indexed_sets:
            r = routes[i]
            if not r or not r.get("success", False):
                continue
            rnodes = r["rnodes"]
            if not (rnodes & overcapacity):
                continue
            for n in rnodes:
                usage[n] -= 1
                if usage[n] <= 0:
                    del usage[n]

            node_cost: Dict[Any, float] = {}
            for n, c in usage.items():
                if c > 0:
                    node_cost[n] = node_cost.get(n, 0.0) + alpha * c
            for n, h in history.items():
                if h > 0.0:
                    node_cost[n] = node_cost.get(n, 0.0) + beta * h

            wg_it = _build_weighted_graph(base_graph, node_cost)
            try:
                sol_nodes, sol_edges = processor.eng.steiner_tree(wg_it, terminals, prune_cycles=True)
                steiner_calls += 1
                new_rnodes = _routing_nodes_used(sol_nodes, terminals)
                routes[i] = {
                    "terminal_set": terminals,
                    "sol_nodes": sol_nodes,
                    "sol_edges": sol_edges,
                    "rnodes": new_rnodes,
                    "success": True,
                }
                for n in new_rnodes:
                    usage[n] += 1
            except (ValueError, KeyError) as e:
                routes[i] = {"terminal_set": terminals, "success": False, "error": str(e)}

        for n, c in usage.items():
            if c > capacity:
                history[n] += (c - capacity)

    route_sec = perf_counter() - t_r0
    has_overfull = any(c > capacity for c in usage.values())

    if not has_overfull:
        out_records = []
        for i, node in enumerate(nodes_with_terminals):
            r = routes[i]
            if r and r.get("success", False):
                nt = node_to_terminals[node]
                op = node_to_op[node]
                processor.used_magic_terminals.add(nt["magic_terminal"])
                out_records.append(
                    {
                        "op_id": op.op_id,
                        "node": node,
                        "gate_name": op.gate_name,
                        "qubits": list(op.qubits),
                        "time_step": time_step,
                        "success": True,
                        "magic_wait_cycles": 0,
                        "magic_terminal": nt["magic_terminal"],
                        "qubit_terminals": nt["qubit_terminals"],
                        "all_terminals": nt["all_terminals"],
                        "steiner_nodes": r["sol_nodes"],
                        "steiner_edges": r["sol_edges"],
                        "route_rank": 1,
                    }
                )
        return out_records, route_sec, 0.0, steiner_calls, 0, 0

    # Residual conflicts exist: build 1-candidate-per-op MILP on surviving E_t routes
    t_m0 = perf_counter()
    cands_by_op: Dict[int, List[CandidateRoute]] = {}
    for i, node in enumerate(nodes_with_terminals):
        r = routes[i]
        if r and r.get("success", False):
            nt = node_to_terminals[node]
            op = node_to_op[node]
            cands_by_op[op.op_id] = [
                CandidateRoute(
                    op_id=op.op_id,
                    magic_terminal=nt["magic_terminal"],
                    qubit_terminals=tuple(nt["qubit_terminals"]),
                    all_terminals=tuple(nt["all_terminals"]),
                    sol_nodes=frozenset(r["sol_nodes"]),
                    sol_edges=frozenset(r["sol_edges"]),
                    rnodes=r["rnodes"],
                    route_rank=1,
                )
            ]

    num_ready_m = len(ready_terminals) if ready_terminals is not None else len(processor.magic_terminals)
    chosen_cands, status_tag = solve_step_milp(
        cands_by_op=cands_by_op,
        dep_graph=dep_graph,
        objective_mode="U-S1",
        num_ready_magic=max(1, num_ready_m),
        grid_area=processor.eng.W * processor.eng.H,
        time_limit_sec=time_limit_sec,
    )
    milp_sec = perf_counter() - t_m0

    if status_tag == "failed" or not chosen_cands:
        # Fallback to B0 step if solver failed
        b0_recs, b0_rsec, _, b0_sc, _, _ = _run_harvest_step_b0_or_b1(
            processor, dep_graph, executable_ops, ready_terminals, time_step, False, time_limit_sec
        )
        return b0_recs, route_sec + b0_rsec, milp_sec, steiner_calls + b0_sc, 1, 2

    flag = 1 if status_tag == "timeout_feasible" else 0
    out_records = []
    for cand in chosen_cands:
        op = dep_graph.ops[cand.op_id]
        processor.used_magic_terminals.add(cand.magic_terminal)
        out_records.append(
            {
                "op_id": op.op_id,
                "node": op.node,
                "gate_name": op.gate_name,
                "qubits": list(op.qubits),
                "time_step": time_step,
                "success": True,
                "magic_wait_cycles": 0,
                "magic_terminal": cand.magic_terminal,
                "qubit_terminals": list(cand.qubit_terminals),
                "all_terminals": list(cand.all_terminals),
                "steiner_nodes": set(cand.sol_nodes),
                "steiner_edges": set(cand.sol_edges),
                "route_rank": cand.route_rank,
            }
        )
    return out_records, route_sec, milp_sec, steiner_calls, 1, flag


def run_scheduler(
    dep_graph: DependencyGraph,
    processor: DAGProcessor,
    method: str,
    *,
    p_max: int = 4,
    k_route_override: Optional[int] = None,
    time_limit_sec: float = SOLVER_TIME_LIMIT_SEC,
    alpha_cong: float = 4.0,
    alpha_self: float = 2.0,
    selector: str = "milp",
    tie_shuffle_seed: Optional[int] = None,
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """Run one method on dep_graph + processor.

    F-M1 is U-M1 with candidates (and detour penalties) built from the FIFO-admitted set E_t only.
    selector="greedy" swaps the MILP for select_candidates_greedy on the same candidates (Phase 4).
    tie_shuffle_seed permutes candidate order before the MILP, to measure tie-breaking noise only.
    """
    if method not in ALL_METHODS:
        raise ValueError(f"Unknown method {method}; expected one of {ALL_METHODS}")
    if selector not in ("milp", "greedy"):
        raise ValueError(f"Unknown selector {selector}")
    uses_pool = method in ("U-S0", "U-S1", "U-S2", "U-M1", "F-M1")
    if not uses_pool and (selector != "milp" or tie_shuffle_seed is not None or k_route_override is not None):
        raise ValueError(f"selector/tie_shuffle_seed/k_route_override do not apply to {method}")
    tie_rng = random.Random(tie_shuffle_seed) if tie_shuffle_seed is not None else None

    t_total0 = perf_counter()
    num_ops = dep_graph.num_ops
    factory = processor.magic_source
    if factory is not None:
        factory.reset()

    in_deg = [len(dep_graph.preds[i]) for i in range(num_ops)]
    completed = [False] * num_ops
    num_completed = 0

    all_results: List[Dict[str, Any]] = []
    time_step = 0
    idle_streak = 0

    route_gen_sec = 0.0
    milp_sec = 0.0
    steiner_calls = 0
    k1_cache_hits = 0
    milp_calls = 0
    timeout_feasible_count = 0
    fallback_count = 0

    ready_sizes_active: List[int] = []
    admitted_sizes_active: List[int] = []
    wait_steps = 0
    active_steps = 0
    avail_port_slots_active = 0
    consumed_port_slots = 0
    max_cp_deferred_steps = 0
    route_rank_counts: Counter = Counter()

    if uses_pool or method == "G-CP":
        default_k = 3 if method in ("U-M1", "F-M1") else 1
        k_route = k_route_override if k_route_override is not None else default_k
        obj_mode = method if method in ("U-S0", "U-S2") else "U-S1"
        ranked_ports = _precompute_ranked_magic_ports(dep_graph, processor)
        k1_cache: Dict[Tuple[int, str], Optional[CandidateRoute]] = {}
        base_graph = _copy_graph(processor.graph)
    else:
        k_route = 1
        obj_mode = "U-S1"
        ranked_ports = []
        k1_cache = {}
        base_graph = {}

    max_steps = num_ops + _MAX_IDLE_CYCLES
    if factory and not factory.unlimited:
        prep = getattr(factory, "preparation_cycles", 50)
        max_steps += num_ops * prep

    # Ready list maintained in deterministic op_id ascending order (matches dag.op_nodes() scan order)
    ready_set: Set[int] = {i for i in range(num_ops) if in_deg[i] == 0}

    while num_completed < num_ops:
        if factory:
            factory.tick()

        processor.used_magic_terminals = set()
        ready_ids = sorted(ready_set)
        if not ready_ids:
            raise RuntimeError(f"Deadlock at step {time_step}: {num_completed}/{num_ops} completed, ready_ids empty")

        ready_ops = [dep_graph.ops[i] for i in ready_ids]
        ready_terminals = (
            factory.get_ready_terminals()
            if (factory is not None and not factory.unlimited)
            else list(processor.magic_terminals)
        )

        # Check magic availability stall
        has_non_magic_ready = any(not op.needs_magic for op in ready_ops)
        if not ready_terminals and not has_non_magic_ready:
            if factory:
                factory.record_wait_cycle()
            wait_steps += 1
            idle_streak += 1
            if idle_streak > _MAX_IDLE_CYCLES:
                raise RuntimeError(f"Exceeded max idle cycles ({_MAX_IDLE_CYCLES}) at step {time_step}")
            time_step += 1
            continue

        idle_streak = 0
        active_steps += 1
        ready_sizes_active.append(len(ready_ids))
        avail_port_slots_active += len(ready_terminals)
        top_cp_val = max(dep_graph.cp[i] for i in ready_ids)

        if method in ("B0", "B1"):
            # --- B0 or B1 ---
            raw_rt = (
                ready_terminals
                if (factory is not None and not factory.unlimited)
                else None
            )
            executable_ops = _admit_fifo_step2(ready_ops, factory, raw_rt)
            if not executable_ops:
                if factory:
                    factory.record_wait_cycle()
                wait_steps += 1
                time_step += 1
                continue

            admitted_sizes_active.append(len(executable_ops))
            step_records, r_sec, m_sec, sc, mc, flag = _run_harvest_step_b0_or_b1(
                processor=processor,
                dep_graph=dep_graph,
                executable_ops=executable_ops,
                ready_terminals=raw_rt,
                time_step=time_step,
                use_milp_drop=(method == "B1"),
                time_limit_sec=time_limit_sec,
            )
            route_gen_sec += r_sec
            milp_sec += m_sec
            steiner_calls += sc
            milp_calls += mc
            if flag == 1:
                timeout_feasible_count += 1
            elif flag == 2:
                fallback_count += 1
        elif method == "G-CP":
            t_r0 = perf_counter()
            admitted_sizes_active.append(len(ready_ids))
            chosen_cands, sc = _run_gcp_step(
                processor, dep_graph, ready_ops, ready_terminals, ranked_ports, base_graph, p_max
            )
            steiner_calls += sc
            step_records = _records_from_candidates(chosen_cands, dep_graph, processor, time_step)
            route_gen_sec += perf_counter() - t_r0
        else:
            # --- Candidate-pool methods: A_t = FULL D_t (U-*) or FIFO-admitted E_t (F-M1) ---
            t_r0 = perf_counter()
            ready_term_set = set(ready_terminals)
            if method == "F-M1":
                pool_ids = [op.op_id for op in _admit_fifo_step2(ready_ops, factory, ready_terminals)]
            else:
                pool_ids = ready_ids
            admitted_sizes_active.append(len(pool_ids))

            # 1. Generate/fetch k=1 shortest Steiner candidates for top-P_max ready magic ports per op
            k1_by_op: Dict[int, List[CandidateRoute]] = {}
            for oid in pool_ids:
                op = dep_graph.ops[oid]
                cand_ports = [m for m in ranked_ports[oid] if m in ready_term_set][:p_max]
                c_list: List[CandidateRoute] = []
                for m in cand_ports:
                    ckey = (oid, m)
                    if ckey in k1_cache:
                        k1_cache_hits += 1
                        cached = k1_cache[ckey]
                        if cached is not None:
                            c_list.append(cached)
                        continue

                    q_terms = processor._get_qubit_terminals_with_magic_direction(dep_graph.dag, op.node, m)
                    if not q_terms:
                        k1_cache[ckey] = None
                        continue
                    all_terms = (m,) + tuple(q_terms)
                    try:
                        sol_nodes, sol_edges = processor.eng.steiner_tree(base_graph, all_terms, prune_cycles=True)
                        steiner_calls += 1
                        rnodes = _routing_nodes_used(sol_nodes, all_terms)
                        cand = CandidateRoute(
                            op_id=oid,
                            magic_terminal=m,
                            qubit_terminals=tuple(q_terms),
                            all_terminals=all_terms,
                            sol_nodes=frozenset(sol_nodes),
                            sol_edges=frozenset(sol_edges),
                            rnodes=rnodes,
                            route_rank=1,
                        )
                        k1_cache[ckey] = cand
                        c_list.append(cand)
                    except (ValueError, KeyError):
                        k1_cache[ckey] = None
                if c_list:
                    k1_by_op[oid] = c_list

            # 2. If k_route >= 2 (U-M1) and >= 2 ready operations exist, generate congestion/self-avoiding detours
            cands_by_op: Dict[int, List[CandidateRoute]] = {}
            if k_route <= 1 or len(k1_by_op) <= 1:
                cands_by_op = k1_by_op
            else:
                op_k1_cells: Dict[int, Set[Tuple[int, int]]] = {}
                total_op_occ: Counter = Counter()
                for oid, clist in k1_by_op.items():
                    u_cells: Set[Tuple[int, int]] = set()
                    for c1 in clist:
                        u_cells.update(c1.rnodes)
                    op_k1_cells[oid] = u_cells
                    for cell in u_cells:
                        total_op_occ[cell] += 1

                for oid, clist in k1_by_op.items():
                    my_cells = op_k1_cells[oid]
                    base_cong: Dict[Any, float] = {}
                    for cell, tot in total_op_occ.items():
                        other = tot - (1 if cell in my_cells else 0)
                        if other > 0:
                            base_cong[cell] = alpha_cong * float(other)

                    full_list: List[CandidateRoute] = list(clist)
                    seen_keys: Set[Tuple[str, FrozenSet[Tuple[int, int]]]] = {
                        (c1.magic_terminal, c1.rnodes) for c1 in clist
                    }

                    for c1 in clist:
                        self_hist: Counter = Counter(c1.rnodes)
                        for rank in range(2, k_route + 1):
                            node_cost = dict(base_cong)
                            for cell, cnt in self_hist.items():
                                node_cost[cell] = node_cost.get(cell, 0.0) + alpha_self * float(cnt)
                            if not node_cost:
                                break
                            wg_alt = _build_weighted_graph(base_graph, node_cost)
                            try:
                                sol_nodes, sol_edges = processor.eng.steiner_tree(
                                    wg_alt, c1.all_terminals, prune_cycles=True
                                )
                                steiner_calls += 1
                                rnodes_alt = _routing_nodes_used(sol_nodes, c1.all_terminals)
                                for cell in rnodes_alt:
                                    self_hist[cell] += 1
                                dkey = (c1.magic_terminal, rnodes_alt)
                                if dkey not in seen_keys:
                                    seen_keys.add(dkey)
                                    full_list.append(
                                        CandidateRoute(
                                            op_id=oid,
                                            magic_terminal=c1.magic_terminal,
                                            qubit_terminals=c1.qubit_terminals,
                                            all_terminals=c1.all_terminals,
                                            sol_nodes=frozenset(sol_nodes),
                                            sol_edges=frozenset(sol_edges),
                                            rnodes=rnodes_alt,
                                            route_rank=rank,
                                        )
                                    )
                            except (ValueError, KeyError):
                                break
                    cands_by_op[oid] = full_list

            route_gen_sec += perf_counter() - t_r0

            if tie_rng is not None:
                shuffled = list(cands_by_op.items())
                tie_rng.shuffle(shuffled)
                cands_by_op = dict(shuffled)

            # 3. Solve step MILP via HiGHS
            t_m0 = perf_counter()
            if selector == "greedy":
                chosen_cands, status_tag = select_candidates_greedy(cands_by_op, dep_graph)
            else:
                chosen_cands, status_tag = solve_step_milp(
                    cands_by_op=cands_by_op,
                    dep_graph=dep_graph,
                    objective_mode=obj_mode,
                    num_ready_magic=len(ready_terminals),
                    grid_area=processor.eng.W * processor.eng.H,
                    time_limit_sec=time_limit_sec,
                )
            milp_sec += perf_counter() - t_m0
            milp_calls += 1

            if status_tag == "timeout_feasible":
                timeout_feasible_count += 1

            if status_tag in ("optimal", "timeout_feasible") and chosen_cands:
                step_records = _records_from_candidates(chosen_cands, dep_graph, processor, time_step)
            else:
                # Emergency fallback to B0 single-step procedure
                fallback_count += 1
                raw_rt = (
                    ready_terminals
                    if (factory is not None and not factory.unlimited)
                    else None
                )
                executable_ops = _admit_fifo_step2(ready_ops, factory, raw_rt)
                step_records, r_fb, _, sc_fb, _, _ = _run_harvest_step_b0_or_b1(
                    processor=processor,
                    dep_graph=dep_graph,
                    executable_ops=executable_ops,
                    ready_terminals=raw_rt,
                    time_step=time_step,
                    use_milp_drop=False,
                    time_limit_sec=time_limit_sec,
                )
                route_gen_sec += r_fb
                steiner_calls += sc_fb

        if not step_records:
            raise RuntimeError(f"Zero progress at active time step {time_step} under method {method}")

        # Commit scheduled operations, consume magic states ONLY for committed ops, and update ready_set
        scheduled_top_cp = False
        for rec in step_records:
            oid = rec["op_id"]
            op = dep_graph.ops[oid]
            if dep_graph.cp[oid] == top_cp_val:
                scheduled_top_cp = True
            route_rank_counts[rec.get("route_rank", 1)] += 1

            if factory is not None and not factory.unlimited and op.needs_magic:
                ok = factory.consume(rec["magic_terminal"])
                if not ok:
                    raise RuntimeError(
                        f"Attempted to consume unready magic terminal {rec['magic_terminal']} at step {time_step}"
                    )
            if op.needs_magic:
                consumed_port_slots += 1

            completed[oid] = True
            num_completed += 1
            ready_set.remove(oid)
            all_results.append(rec)

            for succ_id in dep_graph.succs[oid]:
                in_deg[succ_id] -= 1
                if in_deg[succ_id] == 0 and not completed[succ_id]:
                    ready_set.add(succ_id)

        if not scheduled_top_cp:
            max_cp_deferred_steps += 1

        time_step += 1
        if time_step > max_steps:
            raise RuntimeError(f"Exceeded max_steps={max_steps} under method {method}")

    total_sec = perf_counter() - t_total0
    alt_adopted = sum(cnt for rnk, cnt in route_rank_counts.items() if rnk >= 2)
    alt_rate = (alt_adopted / num_ops) if num_ops > 0 else 0.0

    processor._scheduling_metadata = {
        "total_elapsed_steps": time_step,
        "num_nodes_completed": len(all_results),
        "num_nodes_total": num_ops,
        "completed": num_completed == num_ops,
    }

    stats = {
        "method": method,
        "dag_mode": dep_graph.mode,
        "p_max": p_max,
        "k_route": k_route,
        "makespan": time_step,
        "completed": num_completed == num_ops,
        "total_sec": round(total_sec, 6),
        "route_gen_sec": round(route_gen_sec, 6),
        "milp_sec": round(milp_sec, 6),
        "steiner_calls": steiner_calls,
        "k1_cache_hits": k1_cache_hits,
        "milp_calls": milp_calls,
        "timeout_feasible_count": timeout_feasible_count,
        "fallback_count": fallback_count,
        "active_steps": active_steps,
        "wait_steps": wait_steps,
        "avg_ready_dt": round(sum(ready_sizes_active) / len(ready_sizes_active), 4) if ready_sizes_active else 0.0,
        "max_ready_dt": max(ready_sizes_active, default=0),
        "avg_admitted_et": round(sum(admitted_sizes_active) / len(admitted_sizes_active), 4)
        if admitted_sizes_active
        else 0.0,
        "max_admitted_et": max(admitted_sizes_active, default=0),
        "avail_port_slots_active": avail_port_slots_active,
        "consumed_port_slots": consumed_port_slots,
        "port_utilization_active": round(consumed_port_slots / avail_port_slots_active, 6)
        if avail_port_slots_active > 0
        else 0.0,
        "max_cp_deferred_steps": max_cp_deferred_steps,
        "alt_route_adopted_count": alt_adopted,
        "alt_route_adopted_rate": round(alt_rate, 6),
        "route_rank_1_count": route_rank_counts.get(1, 0),
        "route_rank_2_count": route_rank_counts.get(2, 0),
        "route_rank_3_count": route_rank_counts.get(3, 0),
    }
    return all_results, stats
