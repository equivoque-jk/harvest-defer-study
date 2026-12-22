"""DAG representations for Phase 1-5: Option W (Qiskit Wire-DAG) and Option C (A2 + Pauli Anti-Commutation DAG)."""
from __future__ import annotations

import math
from dataclasses import dataclass
from numbers import Real
from typing import Any, Dict, List, Optional, Tuple

from qiskit import QuantumCircuit
from qiskit.circuit.library import PauliEvolutionGate
from qiskit.quantum_info import SparseObservable

from harvest.compilation.pauli_block_conversion import create_dag
from harvest.compilation.utils import node_needs_magic_state

_CLIFFORD_TOL = 1e-11

# Product table for single-qubit Paulis: P * Q = (phase_power_of_i, result_char)
# where phase_power_of_i in {0, 1, 2, 3} represents i^k (1, i, -1, -i).
_PAULI_MULT: Dict[Tuple[str, str], Tuple[int, str]] = {
    ("I", "I"): (0, "I"), ("I", "X"): (0, "X"), ("I", "Y"): (0, "Y"), ("I", "Z"): (0, "Z"),
    ("X", "I"): (0, "X"), ("X", "X"): (0, "I"), ("X", "Y"): (1, "Z"), ("X", "Z"): (3, "Y"),
    ("Y", "I"): (0, "Y"), ("Y", "X"): (3, "Z"), ("Y", "Y"): (0, "I"), ("Y", "Z"): (1, "X"),
    ("Z", "I"): (0, "Z"), ("Z", "X"): (1, "Y"), ("Z", "Y"): (3, "X"), ("Z", "Z"): (0, "I"),
}


@dataclass(frozen=True)
class OpRecord:
    op_id: int
    node: Any
    gate_name: str
    qubits: Tuple[int, ...]
    pauli_map: Dict[int, str]
    theta: float
    needs_magic: bool
    x_mask: int
    z_mask: int


@dataclass
class DependencyGraph:
    mode: str  # "wire" | "anticomm_a2"
    num_qubits: int
    pcb: QuantumCircuit
    dag: Any
    ops: List[OpRecord]
    succs: List[Tuple[int, ...]]
    preds: List[Tuple[int, ...]]
    cp: List[int]
    cp_max: int
    delta_max_qubit: int
    clifford_frame: List[Tuple[Dict[int, str], int]]  # (pauli_map, m_pi4) in application order

    @property
    def num_ops(self) -> int:
        return len(self.ops)

    @property
    def num_magic_ops(self) -> int:
        return sum(1 for op in self.ops if op.needs_magic)


def remove_identities(pcb: QuantumCircuit) -> Tuple[QuantumCircuit, int, int]:
    """Exact-zero PauliEvolution filter matching A1 specification."""
    filtered = pcb.copy_empty_like()
    removed = 0
    for index, item in enumerate(pcb.data):
        gate = item.operation
        if not isinstance(gate, PauliEvolutionGate) or not hasattr(gate.operator, "to_sparse_list"):
            raise ValueError(f"Unexpected PCB operation at {index}: {gate}")
        terms = gate.operator.to_sparse_list()
        if len(terms) != 1 or len(gate.params) != 1:
            raise ValueError(f"Expected single Pauli term at {index}")
        coeff = complex(terms[0][2])
        angle = gate.params[0]
        if coeff.imag or not math.isfinite(coeff.real):
            raise ValueError(f"Invalid coefficient at {index}: {coeff}")
        if not isinstance(angle, Real) or not math.isfinite(angle):
            raise ValueError(f"Invalid angle at {index}: {angle}")
        if angle == 0:
            removed += 1
        else:
            filtered.append(gate, item.qubits, item.clbits)
    return filtered, len(pcb.data), removed


def pauli_map_to_masks(pauli_map: Dict[int, str]) -> Tuple[int, int]:
    x_mask = 0
    z_mask = 0
    for q, ch in pauli_map.items():
        bit = 1 << q
        if ch == "X":
            x_mask |= bit
        elif ch == "Z":
            z_mask |= bit
        elif ch == "Y":
            x_mask |= bit
            z_mask |= bit
        elif ch != "I":
            raise ValueError(f"Invalid Pauli char: {ch}")
    return x_mask, z_mask


def anticommutes(x1: int, z1: int, x2: int, z2: int) -> bool:
    return (((x1 & z2) ^ (z1 & x2)).bit_count() & 1) == 1


def extract_pauli_term(gate: PauliEvolutionGate, global_qubits: Tuple[int, ...]) -> Tuple[Dict[int, str], float]:
    """Extract {global_qubit: 'X'|'Y'|'Z'} and effective rotation angle theta for exp(-i * theta * P)."""
    terms = gate.operator.to_sparse_list()
    if len(terms) != 1 or len(gate.params) != 1:
        raise ValueError("Expected single-term PauliEvolutionGate")
    p_str, local_idxs, coeff_c = terms[0]
    coeff = float(complex(coeff_c).real)
    if abs(abs(coeff) - 1.0) > 1e-9:
        raise ValueError(f"Unexpected Pauli coefficient: {coeff_c}")
    theta = float(gate.params[0]) * coeff
    raw_map: Dict[int, str] = {}
    for ch, loc in zip(p_str, local_idxs):
        if ch in ("X", "Y", "Z"):
            raw_map[global_qubits[loc]] = ch
    ordered_map = {q: raw_map[q] for q in global_qubits if q in raw_map}
    return ordered_map, theta


def clifford_pi4_multiple(theta: float) -> Optional[int]:
    """Return integer m if theta == m * (pi/4) within tolerance (so exp(-i theta P) is Clifford), else None."""
    unit = math.pi / 4.0
    m = round(theta / unit)
    if abs(theta - m * unit) <= _CLIFFORD_TOL:
        return int(m)
    return None


def _multiply_pauli_maps(p_map: Dict[int, str], q_map: Dict[int, str]) -> Tuple[int, Dict[int, str]]:
    """Compute P * Q = i^phase_pow * R where phase_pow in {0, 1, 2, 3}."""
    phase_pow = 0
    out: Dict[int, str] = {}
    all_qs = sorted(set(p_map.keys()) | set(q_map.keys()))
    for q in all_qs:
        a = p_map.get(q, "I")
        b = q_map.get(q, "I")
        dp, ch = _PAULI_MULT[(a, b)]
        phase_pow = (phase_pow + dp) & 3
        if ch != "I":
            out[q] = ch
    return phase_pow, out


def _conjugate_by_pushed_clifford(
    p_map: Dict[int, str],
    m_pi4: int,
    q_map: Dict[int, str],
    beta: float,
) -> Tuple[Dict[int, str], float]:
    """Push Clifford C = exp(-i (m*pi/4) P) past subsequent gate R = exp(-i beta Q) in circuit order.

    In circuit order [C, R], unitary is R * C = C * (C^dagger R C).
    Thus R' = exp(-i beta (C^dagger Q C)).
    - If [P, Q] = 0: C^dagger Q C = Q.
    - If {P, Q} = 0:
      C^dagger Q C = cos(m*pi/2) Q + i * sin(m*pi/2) P Q.
    """
    px, pz = pauli_map_to_masks(p_map)
    qx, qz = pauli_map_to_masks(q_map)
    if not anticommutes(px, pz, qx, qz):
        return q_map, beta

    r = m_pi4 & 3
    if r == 0:
        return q_map, beta
    if r == 2:
        return q_map, -beta

    # P * Q = i^phase_pow * R_pauli. Since {P, Q} = 0, phase_pow is 1 (+i) or 3 (-i).
    phase_pow, r_map = _multiply_pauli_maps(p_map, q_map)
    if phase_pow not in (1, 3):
        raise AssertionError(f"Anticommuting Paulis yielded invalid phase i^{phase_pow}")
    # i * (P * Q) = i^(phase_pow + 1) * R_pauli:
    # if phase_pow == 1 (PQ = +i R), i*PQ = -R (sign = -1)
    # if phase_pow == 3 (PQ = -i R), i*PQ = +R (sign = +1)
    i_pq_sign = -1.0 if phase_pow == 1 else 1.0
    if r == 1:
        # C^dagger Q C = +i P Q
        return r_map, beta * i_pq_sign
    # r == 3: C^dagger Q C = -i P Q
    return r_map, -beta * i_pq_sign


def _compute_bottom_level_cp(num_ops: int, succs: List[Tuple[int, ...]], preds: List[Tuple[int, ...]]) -> List[int]:
    """Compute integer bottom-level criticality CP_v >= 1 via Kahn topological sort."""
    if num_ops == 0:
        return []
    in_deg = [len(preds[i]) for i in range(num_ops)]
    queue = [i for i in range(num_ops) if in_deg[i] == 0]
    topo: List[int] = []
    head = 0
    while head < len(queue):
        u = queue[head]
        head += 1
        topo.append(u)
        for w in succs[u]:
            in_deg[w] -= 1
            if in_deg[w] == 0:
                queue.append(w)
    if len(topo) != num_ops:
        raise ValueError("DependencyGraph contains a cycle")

    cp = [1] * num_ops
    for u in reversed(topo):
        if succs[u]:
            cp[u] = 1 + max(cp[w] for w in succs[u])
    return cp


def _compute_delta_max_qubit(num_qubits: int, ops: List[OpRecord]) -> int:
    if not ops or num_qubits == 0:
        return 0
    counts = [0] * num_qubits
    for op in ops:
        for q in op.qubits:
            counts[q] += 1
    return max(counts)


def build_wire_dag(pcb_a1: QuantumCircuit) -> DependencyGraph:
    """Option W: Exact Qiskit Wire-DAG over A1 PCB matching upstream HARVEST B0."""
    dag = create_dag(pcb_a1)
    op_nodes = list(dag.op_nodes())
    node_to_id = {node: idx for idx, node in enumerate(op_nodes)}

    ops: List[OpRecord] = []
    preds: List[Tuple[int, ...]] = []
    succs_sets: List[List[int]] = [[] for _ in range(len(op_nodes))]

    for idx, node in enumerate(op_nodes):
        q_tuple = tuple(dag.find_bit(q).index for q in node.qargs)
        p_map, theta = extract_pauli_term(node.op, q_tuple)
        xm, zm = pauli_map_to_masks(p_map)
        ops.append(
            OpRecord(
                op_id=idx,
                node=node,
                gate_name=node.op.name,
                qubits=q_tuple,
                pauli_map=p_map,
                theta=theta,
                needs_magic=node_needs_magic_state(node),
                x_mask=xm,
                z_mask=zm,
            )
        )
        p_ids = sorted({node_to_id[p] for p in dag.predecessors(node) if p in node_to_id})
        preds.append(tuple(p_ids))
        for pid in p_ids:
            succs_sets[pid].append(idx)

    succs = [tuple(sorted(set(s))) for s in succs_sets]
    cp = _compute_bottom_level_cp(len(ops), succs, preds)
    cp_max = max(cp, default=0)
    delta_max = _compute_delta_max_qubit(pcb_a1.num_qubits, ops)
    return DependencyGraph(
        mode="wire",
        num_qubits=pcb_a1.num_qubits,
        pcb=pcb_a1,
        dag=dag,
        ops=ops,
        succs=succs,
        preds=preds,
        cp=cp,
        cp_max=cp_max,
        delta_max_qubit=delta_max,
        clifford_frame=[],
    )


def build_anticomm_a2_dag(pcb_a1: QuantumCircuit) -> DependencyGraph:
    """Option C: Push Clifford rotations (theta = m*pi/4) to C_final and build Pauli Anti-Commutation DAG."""
    raw_items: List[Tuple[Dict[int, str], float]] = []
    for item in pcb_a1.data:
        gate = item.operation
        q_tuple = tuple(pcb_a1.find_bit(q).index for q in item.qubits)
        p_map, theta = extract_pauli_term(gate, q_tuple)
        if abs(theta) > 0.0:
            raw_items.append((p_map, theta))

    # Push Cliffords left-to-right to the end of the circuit.
    # Equivalence invariant: [raw_0, ..., raw_{N-1}] == non_cliffords + clifford_frame
    # When scanning left-to-right, maintain accumulated cliffords `frame` (in circuit order)
    # and push the entire `frame` past each new gate `g`:
    # [frame_0, frame_1, ..., frame_{k-1}, g] -> [g', frame_0, ..., frame_{k-1}]
    # by conjugating g sequentially by frame_{k-1}, ..., frame_1, frame_0!
    non_cliffords: List[Tuple[Dict[int, str], float]] = []
    clifford_frame: List[Tuple[Dict[int, str], int]] = []

    for p_map, theta in raw_items:
        m = clifford_pi4_multiple(theta)
        if m is not None:
            if (m & 3) != 0 or True:
                # Preserve exact m (including multiples of 4 for exact global-phase tracking if desired)
                clifford_frame.append((p_map, m))
            continue

        cur_map = p_map
        cur_theta = theta
        # Push frame_{k-1} past g, then frame_{k-2} past g, ..., down to frame_0
        for c_map, c_m in reversed(clifford_frame):
            cur_map, cur_theta = _conjugate_by_pushed_clifford(c_map, c_m, cur_map, cur_theta)

        if abs(cur_theta) > 1e-15 and cur_map:
            non_cliffords.append((cur_map, cur_theta))

    # Build clean A2 QuantumCircuit containing only non-Clifford PauliEvolutionGates
    pcb_a2 = QuantumCircuit(pcb_a1.num_qubits)
    for p_map, theta in non_cliffords:
        qs = sorted(p_map.keys())
        p_str = "".join(p_map[q] for q in qs)
        obs = SparseObservable.from_sparse_list([(p_str, list(range(len(qs))), 1.0)], num_qubits=len(qs))
        pcb_a2.append(PauliEvolutionGate(obs, time=theta), [pcb_a2.qubits[q] for q in qs])

    dag = create_dag(pcb_a2)
    op_nodes = list(dag.op_nodes())
    if len(op_nodes) != len(non_cliffords):
        raise AssertionError("DAG op_nodes count mismatch in A2 circuit")

    # Notice dag.op_nodes() topological iteration order may reorder commuting independent wires relative
    # to pcb_a2.data! Map each pcb_a2 instruction to its exact DAGOpNode so circuit sequence index i < j
    # matches the exact non_cliffords order!
    # We match via wire-order per qubit or build node mapping by matching each node in topological order.
    # Even better: match nodes to pcb_a2.data order unambiguously using per-qubit queues!
    qubit_node_queues: List[List[Any]] = [[] for _ in range(pcb_a2.num_qubits)]
    for node in dag.topological_op_nodes():
        q0 = dag.find_bit(node.qargs[0]).index
        qubit_node_queues[q0].append(node)
    qubit_heads = [0] * pcb_a2.num_qubits

    ordered_nodes: List[Any] = []
    for p_map, _ in non_cliffords:
        q0 = min(p_map.keys())
        node = qubit_node_queues[q0][qubit_heads[q0]]
        qubit_heads[q0] += 1
        ordered_nodes.append(node)

    ops: List[OpRecord] = []
    for idx, (node, (p_map, theta)) in enumerate(zip(ordered_nodes, non_cliffords)):
        q_tuple = tuple(sorted(p_map.keys()))
        xm, zm = pauli_map_to_masks(p_map)
        ops.append(
            OpRecord(
                op_id=idx,
                node=node,
                gate_name=node.op.name,
                qubits=q_tuple,
                pauli_map=p_map,
                theta=theta,
                needs_magic=True,
                x_mask=xm,
                z_mask=zm,
            )
        )

    n_ops = len(ops)
    preds_list: List[List[int]] = [[] for _ in range(n_ops)]
    succs_list: List[List[int]] = [[] for _ in range(n_ops)]
    for i in range(n_ops):
        xi, zi = ops[i].x_mask, ops[i].z_mask
        for j in range(i + 1, n_ops):
            if anticommutes(xi, zi, ops[j].x_mask, ops[j].z_mask):
                succs_list[i].append(j)
                preds_list[j].append(i)

    preds = [tuple(p) for p in preds_list]
    succs = [tuple(s) for s in succs_list]
    cp = _compute_bottom_level_cp(n_ops, succs, preds)
    cp_max = max(cp, default=0)
    delta_max = _compute_delta_max_qubit(pcb_a1.num_qubits, ops)

    return DependencyGraph(
        mode="anticomm_a2",
        num_qubits=pcb_a1.num_qubits,
        pcb=pcb_a2,
        dag=dag,
        ops=ops,
        succs=succs,
        preds=preds,
        cp=cp,
        cp_max=cp_max,
        delta_max_qubit=delta_max,
        clifford_frame=clifford_frame,
    )


def reconstruct_a2_with_clifford_frame(dep_graph: DependencyGraph) -> QuantumCircuit:
    """Append C_final to pcb_a2 for exact unitary equivalence verification against pcb_a1."""
    qc = dep_graph.pcb.copy()
    for p_map, m in dep_graph.clifford_frame:
        if not p_map:
            continue
        qs = sorted(p_map.keys())
        p_str = "".join(p_map[q] for q in qs)
        obs = SparseObservable.from_sparse_list([(p_str, list(range(len(qs))), 1.0)], num_qubits=len(qs))
        qc.append(PauliEvolutionGate(obs, time=m * (math.pi / 4.0)), [qc.qubits[q] for q in qs])
    return qc
