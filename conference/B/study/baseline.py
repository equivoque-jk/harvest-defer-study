"""Capture the original Harvest scheduler's routes and final drops."""
import argparse
import inspect
import json
import sys
from functools import wraps
from pathlib import Path

from qiskit import qpy

from harvest.compilation.pauli_block_conversion import convert_to_PCB, create_dag, create_random_circuit
from harvest.layout.engine import LayoutEngine
from harvest.layout.presets import nxm_fixed_magic_count_layout_single_qubits
from harvest.routing import processor as routing
from harvest.routing.scheduler import _prepare_terminal_sets


def node_key(node):
    return node._node_id


def schedule_rows(results, operation_ids):
    return [
        {
            "operation": operation_ids[node_key(row["node"])],
            "step": row["time_step"],
            "terminals": row["all_terminals"],
            "nodes": sorted(row["steiner_nodes"], key=repr),
            "edges": sorted((sorted(edge, key=repr) for edge in row["steiner_edges"]), key=repr),
        }
        for row in results
    ]


def baseline(input_path, cycles, layout, original, magic_count=None):
    if not input_path.exists():
        circuit = create_random_circuit(num_qubits=6, depth=10, seed=7)
        with input_path.open("wb") as file:
            qpy.dump(circuit, file)
    with input_path.open("rb") as file:
        circuit, = qpy.load(file)
    dag = create_dag(convert_to_PCB(circuit, verbose=False))
    operation_ids = {node_key(node): i for i, node in enumerate(dag.op_nodes())}
    engine = None if magic_count is None else nxm_fixed_magic_count_layout_single_qubits(
        *layout, magic_count
    )
    processor = routing.DAGProcessor(*layout, layout_engine=engine, magic_prep_cycles=cycles)
    actual = processor.eng.steiner_packing_harvest
    arguments = []
    stats = []
    decisions = []
    if original:
        source, start = inspect.getsourcelines(LayoutEngine.steiner_packing_harvest)
        drop_line, = (
            start + i for i, line in enumerate(source) if line.strip() == "dropped.add(best_i)"
        )
        operation_for_route = []

        def trace(frame, event, arg):
            if event == "call":
                if frame.f_code is _prepare_terminal_sets.__code__:
                    return trace
                if frame.f_code is actual.__func__.__code__:
                    return trace
                return None
            if event == "return" and frame.f_code is _prepare_terminal_sets.__code__:
                if arg is not None:
                    operation_for_route[:] = [operation_ids[node_key(n)] for n in arg[1]]
            if event == "line" and frame.f_code is actual.__func__.__code__ and frame.f_lineno == drop_line:
                decisions.append([len(arguments) - 1, operation_for_route[frame.f_locals["best_i"]]])
            return trace

    @wraps(actual)
    def observed(graph, terminal_sets, **kwargs):
        bound = inspect.signature(actual).bind(graph, terminal_sets, **kwargs)
        bound.apply_defaults()
        arguments.append({
            key: value for key, value in bound.arguments.items()
            if key in ("max_iters", "alpha", "beta", "capacity", "stagnation_limit",
                       "prune_cycles", "greedy_order", "seed")
        })
        result = actual(graph, terminal_sets, **kwargs)
        stats.append(result[2])
        return result

    processor.eng.steiner_packing_harvest = observed
    dispatches = []
    original_dispatch = routing.process_dag_with_harvest

    @wraps(original_dispatch)
    def observed_dispatch(*args, **kwargs):
        dispatches.append("process_dag_with_harvest")
        return original_dispatch(*args, **kwargs)

    routing.process_dag_with_harvest = observed_dispatch
    if original:
        sys.settrace(trace)
    try:
        kwargs = {} if original else {"harvest_observer": lambda event, row:
                                     decisions.append([len(arguments) - 1, row["chosen"]])
                                     if event == "drop" else None}
        results = processor.process_entire_dag(dag, mode="harvest", **kwargs)
    finally:
        sys.settrace(None)
        routing.process_dag_with_harvest = original_dispatch

    assert dispatches == ["process_dag_with_harvest"] and arguments
    assert len(decisions) == sum(row["dropped"] for row in stats)
    assert processor._scheduling_metadata["completed"]
    return {
        "input_gates": dict(circuit.count_ops()),
        "pcb_gates": dict(dag.count_ops()),
        "layout": {"rows_cols": layout, "magic_terminals": processor.magic_terminals},
        "cooldown": cycles,
        "dispatch": dispatches,
        "packer_arguments": arguments[0],
        "metadata": processor._scheduling_metadata,
        "supply": processor.magic_source.get_stats() if processor.magic_source else None,
        "packer_calls": stats,
        "drops": decisions,
        "schedule": schedule_rows(results, operation_ids),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--original", action="store_true")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    cases = {
        f"{shape[0]}x{shape[1]}_{cycles}": baseline(Path("inputs/baseline.qpy"), cycles, shape, args.original)
        for shape in [(3, 2), (4, 4)] for cycles in [None, 15]
    }
    for cycles in [None, 3]:
        cases[f"single_port_{cycles}"] = baseline(
            Path("inputs/baseline.qpy"), cycles, (3, 2), args.original, magic_count=1
        )
    args.output.write_text(json.dumps(cases, sort_keys=True, indent=2) + "\n")
    for name, case in cases.items():
        print(name, case["metadata"], f"drops={len(case['drops'])}")


if __name__ == "__main__":
    main()
