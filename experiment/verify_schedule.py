"""Independent external schedule verifier and physical-tile metric evaluator (PLAN_UPSTREAM_V2 §1.4 & Phase 1.3)."""
from __future__ import annotations

from collections import defaultdict, deque
from typing import Any, Dict, List, Set, Tuple

from dag_utils import DependencyGraph


def extract_routing_cells(steiner_nodes: Set[Any], all_terminals: List[Any]) -> Set[Tuple[int, int]]:
    tset = set(all_terminals)
    return {n for n in steiner_nodes if isinstance(n, tuple) and n not in tset}


def verify_schedule(
    dep_graph: DependencyGraph,
    processor: Any,
    results: List[Dict[str, Any]],
    cooldown: int,
    declared_makespan: int,
) -> Dict[str, Any]:
    """Verify 100% of schedule constraints outside the solver. Raises AssertionError on any violation."""
    num_ops = dep_graph.num_ops
    if len(results) != num_ops:
        raise AssertionError(f"Expected {num_ops} scheduled ops, got {len(results)}")

    node_to_op_id = {op.node: op.op_id for op in dep_graph.ops}
    seen_ops: Dict[int, int] = {}
    by_step: Dict[int, List[Tuple[int, Dict[str, Any]]]] = defaultdict(list)

    # Undirected adjacency lookup for processor.graph
    graph_adj: Dict[Any, Set[Any]] = defaultdict(set)
    for u, nbrs in processor.graph.items():
        for v, _w in nbrs:
            graph_adj[u].add(v)
            graph_adj[v].add(u)

    valid_magic_set = set(processor.magic_terminals)
    terminal_consume_steps: Dict[str, List[int]] = defaultdict(list)

    for rec in results:
        if not rec.get("success", True):
            raise AssertionError(f"Unsuccessful record present in final schedule: {rec}")
        op_id = rec.get("op_id")
        if op_id is None:
            node = rec.get("node")
            if node not in node_to_op_id:
                raise AssertionError("Schedule record missing valid op_id/node")
            op_id = node_to_op_id[node]

        if not (0 <= op_id < num_ops):
            raise AssertionError(f"Invalid op_id {op_id}")
        if op_id in seen_ops:
            raise AssertionError(f"Duplicate scheduled op_id {op_id}")

        step = rec["time_step"]
        if not isinstance(step, int) or step < 0:
            raise AssertionError(f"Invalid time_step {step} for op {op_id}")
        if step >= declared_makespan:
            raise AssertionError(f"Op {op_id} step {step} >= declared_makespan {declared_makespan}")

        seen_ops[op_id] = step
        by_step[step].append((op_id, rec))

        op = dep_graph.ops[op_id]
        m_term = rec["magic_terminal"]
        if op.needs_magic:
            if m_term not in valid_magic_set:
                raise AssertionError(f"Op {op_id} used invalid magic_terminal {m_term}")
            terminal_consume_steps[m_term].append(step)

        q_terms = list(rec["qubit_terminals"])
        all_terms = list(rec["all_terminals"])
        if all_terms != [m_term] + q_terms:
            raise AssertionError(f"Op {op_id} all_terminals mismatch: {all_terms} != {[m_term] + q_terms}")

        # Verify data-qubit port correspondence with op.pauli_map
        expected_port_count = sum(2 if p == "Y" else 1 for p in op.pauli_map.values())
        if len(q_terms) != expected_port_count:
            raise AssertionError(
                f"Op {op_id} expected {expected_port_count} qubit ports for {op.pauli_map}, got {q_terms}"
            )
        for q, p_type in op.pauli_map.items():
            patch_name = f"q_{q}"
            patch_ports = processor.ports_by_patch.get(patch_name, {})
            if p_type == "Y":
                if not any(pt in patch_ports.get("X", []) for pt in q_terms):
                    raise AssertionError(f"Op {op_id} missing X port on {patch_name}")
                if not any(pt in patch_ports.get("Z", []) for pt in q_terms):
                    raise AssertionError(f"Op {op_id} missing Z port on {patch_name}")
            else:
                if not any(pt in patch_ports.get(p_type, []) for pt in q_terms):
                    raise AssertionError(f"Op {op_id} missing {p_type} port on {patch_name}")

        # Verify Steiner subgraph validity and terminal connectivity
        s_nodes = set(rec["steiner_nodes"])
        s_edges = set(rec["steiner_edges"])
        for u in s_nodes:
            if u not in processor.graph:
                raise AssertionError(f"Op {op_id} steiner node {u} not in routing graph")
        sub_adj: Dict[Any, Set[Any]] = defaultdict(set)
        for edge in s_edges:
            a, b = tuple(edge)
            if a not in s_nodes or b not in s_nodes:
                raise AssertionError(f"Op {op_id} edge {(a, b)} endpoints not in steiner_nodes")
            if b not in graph_adj[a]:
                raise AssertionError(f"Op {op_id} edge {(a, b)} does not exist in routing graph")
            sub_adj[a].add(b)
            sub_adj[b].add(a)

        for t_node in all_terms:
            if t_node not in s_nodes:
                raise AssertionError(f"Op {op_id} terminal {t_node} missing from steiner_nodes")

        if all_terms:
            start = all_terms[0]
            visited = {start}
            q_bfs = deque([start])
            while q_bfs:
                cur = q_bfs.popleft()
                for nxt in sub_adj[cur]:
                    if nxt not in visited:
                        visited.add(nxt)
                        q_bfs.append(nxt)
            for t_node in all_terms:
                if t_node not in visited:
                    raise AssertionError(f"Op {op_id} Steiner tree disconnected: {t_node} unreachable from {start}")

    if len(seen_ops) != num_ops:
        raise AssertionError(f"Missing scheduled operations: {num_ops - len(seen_ops)}")

    if num_ops > 0:
        actual_makespan = max(seen_ops.values()) + 1
        if actual_makespan != declared_makespan:
            raise AssertionError(f"Makespan mismatch: max_step+1={actual_makespan} != declared={declared_makespan}")
    else:
        if declared_makespan != 0:
            raise AssertionError(f"Empty circuit declared non-zero makespan {declared_makespan}")

    # 2. Precedence check: s_v >= s_u + 1 for all (u, v) in E
    for u in range(num_ops):
        su = seen_ops[u]
        for v in dep_graph.succs[u]:
            sv = seen_ops[v]
            if sv < su + 1:
                raise AssertionError(f"Precedence violation on ({u} -> {v}): s_{u}={su}, s_{v}={sv}")

    # 3. Per-timestep mutual exclusion: {magic_terminal, routing_cells, logical_qubits}
    for step, items in by_step.items():
        used_magic: Set[str] = set()
        used_cells: Set[Tuple[int, int]] = set()
        used_qubits: Set[int] = set()

        for op_id, rec in items:
            op = dep_graph.ops[op_id]
            if op.needs_magic:
                m_term = rec["magic_terminal"]
                if m_term in used_magic:
                    raise AssertionError(f"Step {step}: duplicate magic terminal {m_term}")
                used_magic.add(m_term)

            rcells = extract_routing_cells(set(rec["steiner_nodes"]), list(rec["all_terminals"]))
            overlap_cells = used_cells & rcells
            if overlap_cells:
                raise AssertionError(f"Step {step}: routing cell collision on {overlap_cells}")
            used_cells |= rcells

            qset = set(op.qubits)
            overlap_q = used_qubits & qset
            if overlap_q:
                raise AssertionError(f"Step {step}: logical qubit collision on {overlap_q}")
            used_qubits |= qset

    # 4. Per-terminal cooldown check: t_{j+1} - t_j >= cooldown
    if cooldown is not None and cooldown >= 1:
        for m_term, steps in terminal_consume_steps.items():
            s_sorted = sorted(steps)
            for t1, t2 in zip(s_sorted[:-1], s_sorted[1:]):
                if t2 - t1 < cooldown:
                    raise AssertionError(
                        f"Cooldown violation on {m_term}: consumed at steps {t1} and {t2} (< {cooldown})"
                    )

    return {"verified": True, "num_ops": num_ops, "makespan": declared_makespan}


def compute_metrics(
    dep_graph: DependencyGraph,
    processor: Any,
    results: List[Dict[str, Any]],
    cooldown: int,
    makespan: int,
) -> Dict[str, Any]:
    """Compute frozen PLAN_UPSTREAM_V2 §1.4 metrics using physical lattice tiles."""
    eng = processor.eng
    m_ports = len(processor.magic_terminals)
    n_magic = dep_graph.num_magic_ops

    if n_magic == 0:
        l_supply = 0
    elif cooldown is None or cooldown <= 0:
        l_supply = 1
    else:
        l_supply = ((n_magic - 1) // m_ports) * cooldown + 1

    cp_max = dep_graph.cp_max
    delta_max = dep_graph.delta_max_qubit
    l_lb = max(l_supply, cp_max, delta_max)

    # Physical data tiles for circuit qubits q_0 .. q_{num_qubits - 1}
    data_tiles: Set[Tuple[int, int]] = set()
    for q in range(dep_graph.num_qubits):
        pname = f"q_{q}"
        if pname in eng.patches:
            data_tiles |= set(eng.patches[pname].cells)

    used_magic_tiles: Set[Tuple[int, int]] = set()
    used_routing_cells: Set[Tuple[int, int]] = set()
    vol_active = 0

    for rec in results:
        m_term = rec.get("magic_terminal")
        if m_term and m_term in processor.patch_used_by_port:
            mpatch = processor.patch_used_by_port[m_term]
            if mpatch in eng.patches:
                used_magic_tiles |= set(eng.patches[mpatch].cells)

        rcells = extract_routing_cells(set(rec["steiner_nodes"]), list(rec["all_terminals"]))
        used_routing_cells |= rcells
        vol_active += len(rcells)

    p_data_count = len(data_tiles)
    p_magic_used_count = len(used_magic_tiles)
    v_cell_used_count = len(used_routing_cells)
    a_tiles = p_data_count + p_magic_used_count + v_cell_used_count
    stv_used = a_tiles * makespan

    slack_steps = makespan - l_lb
    slack_ratio = (slack_steps / makespan) if makespan > 0 else 0.0

    return {
        "num_ops": dep_graph.num_ops,
        "num_magic_ops": n_magic,
        "num_qubits": dep_graph.num_qubits,
        "grid_w": eng.W,
        "grid_h": eng.H,
        "grid_area": eng.W * eng.H,
        "magic_ports_total": m_ports,
        "cooldown": cooldown,
        "makespan": makespan,
        "L_supply": l_supply,
        "CP_max": cp_max,
        "delta_max_qubit": delta_max,
        "L_LB": l_lb,
        "slack_steps": slack_steps,
        "slack_ratio": round(slack_ratio, 6),
        "P_data_tiles": p_data_count,
        "P_magic_used_tiles": p_magic_used_count,
        "V_cell_used_tiles": v_cell_used_count,
        "A_tiles": a_tiles,
        "STV_used": stv_used,
        "Vol_active": vol_active,
    }
