"""Prepare, execute, and validate a single Harvest run."""
import hashlib
import json
import logging
import platform
import resource
from collections import Counter, defaultdict
from pathlib import Path
from time import perf_counter

from qiskit import qpy

from harvest.compilation.pauli_block_conversion import convert_to_PCB, create_dag
from harvest.compilation.utils import node_needs_magic_state
from harvest.layout.presets import (
    nxm_fixed_magic_count_layout_single_qubits,
    nxm_fixed_magic_count_layout_single_qubits_large_spacing,
    nxm_ring_layout_single_qubits,
)
from harvest.routing.criticality import operation_ids
from harvest.routing.processor import DAGProcessor

from baseline import schedule_rows

PACKER = {
    "max_iters": 4, "alpha": 2.0, "beta": 1.5, "stagnation_limit": 2,
    "greedy_order": "min_size", "capacity": 1, "prune_cycles": True, "seed": None,
}
POLICIES = ("congestion", "criticality")


def digest(value):
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(encoded.encode()).hexdigest()


def file_sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def prepare(case):
    with Path(case["input"]).open("rb") as file:
        circuit, = qpy.load(file)
    dag = create_dag(convert_to_PCB(circuit, fix_clifford=False, verbose=False))
    rows, cols = case["shape"]
    options = {"ring": nxm_ring_layout_single_qubits,
               "compact": nxm_fixed_magic_count_layout_single_qubits,
               "spaced": nxm_fixed_magic_count_layout_single_qubits_large_spacing}
    builder = options[case["layout"]]
    layout = builder(rows, cols) if case["layout"] == "ring" else builder(
        rows, cols, case["ports"], side=case.get("side", "top")
    )
    if rows * cols < circuit.num_qubits:
        raise ValueError("Layout has fewer data patches than input qubits")
    return dag, DAGProcessor(rows, cols, layout_engine=layout, magic_prep_cycles=case["cooldown"])


def describe(dag, processor):
    ids = operation_ids(dag.op_nodes())
    operations = []
    for node in dag.op_nodes():
        operator = getattr(node.op, "operator", None)
        operations.append({
            "id": ids[node._node_id],
            "gate": node.op.name,
            "pauli": [
                [label, indices, [complex(coefficient).real, complex(coefficient).imag]]
                for label, indices, coefficient in operator.to_sparse_list()
            ] if operator is not None else None,
            "parameters": [str(parameter) for parameter in node.op.params],
            "qubits": [dag.find_bit(bit).index for bit in node.qargs],
            "clbits": [dag.find_bit(bit).index for bit in node.cargs],
            "predecessors": sorted({ids[p._node_id] for p in dag.predecessors(node) if hasattr(p, "op")}),
            "needs_magic": node_needs_magic_state(node),
        })
    layout = {
        "area": processor.eng.W * processor.eng.H,
        "width": processor.eng.W,
        "height": processor.eng.H,
        "mapping": [sorted(processor.eng.patches[f"q_{i}"].cells) for i in range(len(dag.qubits))],
        "magic_terminals": processor.magic_terminals,
        "magic_port_positions": [processor.pos[port] for port in processor.magic_terminals],
        "graph_sha256": digest(list(processor.graph.items())),
        "initial_supply": {
            "cooldown": processor.magic_source.preparation_cycles,
            "ready_terminals": processor.magic_terminals,
        } if processor.magic_source else None,
    }
    return operations, layout


class Trace:
    def __init__(self, pair_id):
        self.history = digest(pair_id)
        self.decisions = []
        self.admission = []
        self.packing = []
        self.levels = {}
        self.criticality_seconds = None

    def observe(self, event, row):
        if event == "criticality":
            self.levels = row["levels"]
            self.criticality_seconds = row["seconds"]
            return
        if event == "drop":
            state = {key: row[key] for key in ("step", "drop_index", "active_routes", "overfull")}
            row["common_state_id"] = digest([self.history, state])
            self.decisions.append(row)
            history_event = [row["common_state_id"], row["chosen"]]
        else:
            records = self.admission if event == "admission" else self.packing
            records.append(row)
            history_event = row
        self.history = digest([self.history, event, history_event])


def require(condition, message):
    if not condition:
        raise ValueError(message)


def validate(dag, processor, results, metadata):
    """Independently check dependencies, graph routes and finite supply."""
    operations, _ = describe(dag, processor)
    ids = operation_ids(dag.op_nodes())
    step_for_op = {}
    for row in results:
        operation = ids[row["node"]._node_id]
        require(row["success"] and operation not in step_for_op, f"Duplicate or failed op {operation}")
        step_for_op[operation] = row["time_step"]
    require(metadata["num_nodes_total"] == len(operations), "Wrong operation total")
    require(metadata["num_nodes_completed"] == len(results), "Wrong completed count")
    complete = len(step_for_op) == len(operations)
    require(metadata["completed"] == complete, "Wrong completion flag")
    if complete:
        require(max(step_for_op.values(), default=-1) + 1 == metadata["total_elapsed_steps"],
                "Elapsed steps do not match completion")

    tiles_by_step = defaultdict(Counter)
    available_at = dict.fromkeys(processor.magic_terminals, 0)
    magic_consumed = 0
    for row in sorted(results, key=lambda result: result["time_step"]):
        operation = operations[ids[row["node"]._node_id]]
        step = row["time_step"]
        require(0 <= step < metadata["total_elapsed_steps"], f"Operation outside elapsed steps: {step}")
        require(all(step_for_op.get(pred, step) < step for pred in operation["predecessors"]),
                f"Dependency violation for op {operation['id']}")
        nodes = row["steiner_nodes"]
        terminal_set = set(row["all_terminals"])
        require(bool(terminal_set) and terminal_set <= nodes, f"Missing route terminals for op {operation['id']}")
        adjacency = defaultdict(set)
        for a, b in row["steiner_edges"]:
            edge_exists = a in processor.graph and any(v == b for v, _ in processor.graph[a])
            require(a in nodes and b in nodes and edge_exists, f"Invalid route edge: {a!r}–{b!r}")
            adjacency[a].add(b)
            adjacency[b].add(a)
        seen = set()
        stack = [row["all_terminals"][0]]
        while stack:
            node = stack.pop()
            if node not in seen:
                seen.add(node)
                stack.extend(adjacency[node] - seen)
        require(nodes == seen, f"Disconnected route for op {operation['id']}")
        routing_tiles = {cell for cell in nodes - terminal_set if isinstance(cell, tuple)}
        tiles_by_step[step].update(routing_tiles)
        require(all(tiles_by_step[step][tile] <= PACKER["capacity"] for tile in routing_tiles),
                f"Overfull committed route at step {step}")
        terminal = row["magic_terminal"]
        require(terminal in available_at and terminal in terminal_set, f"Unknown magic terminal {terminal}")
        if processor.magic_source is not None and operation["needs_magic"]:
            require(available_at[terminal] <= step, f"Cooldown/consumption violation at step {step}")
            available_at[terminal] = step + processor.magic_source.preparation_cycles
            magic_consumed += 1

    if processor.magic_source is not None:
        actual = processor.magic_source.get_stats()["total_consumed"]
        require(actual == magic_consumed, "Supply consumption counter disagrees with schedule")
    return complete


def case_metadata(case, dag, processor):
    operations, layout = describe(dag, processor)
    supply = {"cooldown": case["cooldown"], "initial": "one ready state per terminal"
              if case["cooldown"] is not None else "upstream unlimited"}
    return {
        "input_sha256": file_sha(Path(case["input"])),
        "dag_sha256": digest([dag.num_qubits(), operations]),
        "layout_sha256": digest(layout),
        "supply": supply,
        "layout_details": layout,
        "operations": len(operations),
    }


def run(case, policy, instrumentation):
    logging.getLogger("HarvestMagicState").setLevel(logging.WARNING)
    qpy_hash = file_sha(Path(case["input"]))
    require(qpy_hash == case["identity"]["input_sha256"], "Input bytes changed")
    trace = Trace(case["pair_id"]) if instrumentation == "diagnostic" else None

    start = perf_counter()
    dag, processor = prepare(case)
    results = processor.process_entire_dag(
        dag, mode="harvest", harvest_defer_policy=policy,
        harvest_observer=trace.observe if trace is not None else None,
    )
    compiler_seconds = perf_counter() - start

    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    peak_bytes = rss if platform.system() == "Darwin" else rss * 1024
    metadata = processor._scheduling_metadata
    record = {
        **metadata, "makespan": None,
        "compiler_seconds": compiler_seconds, "peak_rss_bytes": peak_bytes,
        "identity": case_metadata(case, dag, processor),
        "factory": processor.magic_source.get_stats() if processor.magic_source else None,
    }
    try:
        require(digest(record["identity"]) == digest(case["identity"]), "Input, DAG, layout or supply differs from manifest")
        complete = validate(dag, processor, results, metadata)
        record["status"] = "complete" if complete else "incomplete"
        record["makespan"] = metadata["total_elapsed_steps"] if complete else None
    except ValueError as error:
        record["status"] = "invalid"
        record["error"] = str(error)

    if trace is not None:
        ids = operation_ids(dag.op_nodes())
        operations, _ = describe(dag, processor)
        steps = [row["stats"] for row in trace.packing]
        deferral_counts = Counter(row["chosen"] for row in trace.decisions)
        record.update({
            "schedule": schedule_rows(results, ids),
            "operations": operations,
            "criticalities": trace.levels,
            "criticality_seconds": trace.criticality_seconds,
            "dependency_depth": max(trace.levels.values(), default=0),
            "admission": trace.admission,
            "packing": trace.packing,
            "decisions": trace.decisions,
            "drop_steps": sum(row["dropped"] > 0 for row in steps),
            "defers": len(trace.decisions),
            "deferred_repeats": sum(count - 1 for count in deferral_counts.values()),
            "candidate_level_varies": sum(len({r["criticality"] for r in row["candidates"]}) > 1
                                          for row in trace.decisions),
            "discordant_choices": sum(row["congestion"] != row["criticality"] for row in trace.decisions),
            "max_overfull_cells": max((len(row["overfull"]) for row in trace.decisions), default=0),
            "reroutes": sum(row["reroutes"] for row in steps),
            "supply_admission_blocks": sum(len(row["ready"]) - len(row["admitted"]) for row in trace.admission),
            "scheduler_idle_admissions": sum(not row["admitted"] for row in trace.admission),
        })
        require(sum(row["dropped"] for row in steps) == len(trace.decisions), "Drop trace incomplete")
    return record
