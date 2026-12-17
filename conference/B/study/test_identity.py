import math

import pytest
from qiskit import QuantumCircuit
from qiskit.circuit import Parameter
from qiskit.circuit.library import PauliEvolutionGate
from qiskit.quantum_info import Operator, SparsePauliOp

from identity_batch import create_dag, remove_identities


def rotation(circuit, label, time, wires):
    circuit.append(PauliEvolutionGate(SparsePauliOp(label), time=time), wires)


def test_signed_zeros_only_and_repeated_occurrences():
    circuit = QuantumCircuit(2, global_phase=0.125)
    angles = [0.0, 1e-20, -0.0, -1e-18, math.pi / 4, math.pi / 4]
    for angle in angles:
        rotation(circuit, "XZ", angle, [1, 0])
    result, mapping = remove_identities(circuit)
    assert mapping == [None, 0, None, 1, 2, 3]
    assert [item.operation.params[0] for item in result.data] == [angles[i] for i in (1, 3, 4, 5)]
    assert all([result.find_bit(q).index for q in item.qubits] == [1, 0] for item in result.data)
    assert len(circuit.data) == 6 and result.global_phase == circuit.global_phase
    assert Operator(circuit).equiv(Operator(result))


def test_delete_middle_join_rebuild_wire_dependencies():
    circuit = QuantumCircuit(2)
    rotation(circuit, "Y", 0.2, [0])
    rotation(circuit, "X", 0.3, [1])
    rotation(circuit, "ZZ", -0.0, [0, 1])
    rotation(circuit, "Z", -0.1, [0])
    rotation(circuit, "XY", 0.1, [0, 1])
    result, mapping = remove_identities(circuit)
    assert mapping == [0, 1, None, 2, 3]
    dag = create_dag(result)
    ids = {node._node_id: i for i, node in enumerate(dag.op_nodes())}
    predecessors = [{ids[p._node_id] for p in dag.predecessors(n) if hasattr(p, "op")}
                    for n in dag.op_nodes()]
    assert predecessors == [set(), set(), {0}, {1, 2}]
    assert Operator(circuit).equiv(Operator(result))


def test_all_deleted():
    circuit = QuantumCircuit(2)
    rotation(circuit, "XX", -0.0, [0, 1])
    rotation(circuit, "Z", 0.0, [1])
    result, mapping = remove_identities(circuit)
    assert mapping == [None, None] and not result.data
    assert result.num_qubits == 2 and Operator(circuit).equiv(Operator(result))


@pytest.mark.parametrize("angle", [Parameter("theta"), float("nan"), float("inf")])
def test_invalid_time(angle):
    circuit = QuantumCircuit(1)
    rotation(circuit, "Z", angle, [0])
    with pytest.raises(ValueError, match="time"):
        remove_identities(circuit)


def test_unexpected_form_and_nonfinite_coefficient():
    circuit = QuantumCircuit(1)
    circuit.h(0)
    with pytest.raises(ValueError, match="Unexpected"):
        remove_identities(circuit)
    circuit = QuantumCircuit(1)
    circuit.append(PauliEvolutionGate(SparsePauliOp(["Z", "X"]), time=0.0), [0])
    with pytest.raises(ValueError, match="single Pauli"):
        remove_identities(circuit)
    circuit = QuantumCircuit(1)
    rotation(circuit, "Z", 0.0, [0])
    # Inject after construction: Qiskit rejects an infinite coefficient at construction time.
    circuit.data[0].operation.operator.coeffs[0] = complex(math.inf, 0)
    with pytest.raises(ValueError, match="coefficient"):
        remove_identities(circuit)
