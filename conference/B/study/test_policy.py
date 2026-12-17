from unittest.mock import Mock

import pytest
from qiskit import QuantumCircuit

from harvest.compilation.pauli_block_conversion import convert_to_PCB, create_dag
from harvest.layout.engine import LayoutEngine
from harvest.routing.criticality import bottom_levels, operation_ids


def test_post_conversion_bottom_levels_on_fork_and_join():
    qc = QuantumCircuit(3)
    for wires in [(0, 1), (0,), (1,), (1,), (0, 1), (2,)]:
        target = wires[-1]
        if len(wires) == 2:
            qc.cx(*wires)
        qc.t(target)
        if len(wires) == 2:
            qc.cx(*wires)
    dag = create_dag(convert_to_PCB(qc, verbose=False))
    ids = operation_ids(dag.op_nodes())
    assert len(ids) == 6
    assert bottom_levels(dag, ids) == {0: 4, 1: 2, 2: 3, 3: 2, 4: 1, 5: 1}


def pack(route_cells, criticalities, policy, terminal_sets=None):
    engine = LayoutEngine(1, 1)
    engine.steiner_tree = Mock(side_effect=[
        ({*cells}, set()) if cells is not None else ValueError("unroutable test net")
        for cells in route_cells
    ])
    if terminal_sets is None:
        terminal_sets = [["magic", "data"]] * len(route_cells)
    events = []
    result, _, stats = engine.steiner_packing_harvest(
        {}, terminal_sets, max_iters=0,
        operation_ids=list(criticalities), criticalities=criticalities,
        defer_policy=policy, observe_drop=events.append,
    )
    assert stats["final_conflict_score"] == 0
    return events, [row["success"] for row in result]


def test_negative_key_duplicate_terminals_and_routing_failure():
    x, y, z = (0, 1), (0, 2), (0, 3)
    events, successes = pack(
        [None, {x, y}, {x}, {z}], {10: 1, 20: 6, 30: 3, 40: 1}, "criticality"
    )
    assert events[0]["criticality"] == events[0]["chosen"] == 30
    assert events[0]["congestion"] == 20
    assert [row["operation"] for row in events[0]["candidates"]] == [20, 30]
    assert successes == [False, True, False, True]


@pytest.mark.parametrize("policy", ["congestion", "criticality"])
def test_equal_criticalities_fall_back_to_route_size_then_first(policy):
    x, y = (0, 1), (0, 2)
    events, successes = pack([{x}, {x, y}, {x, y}], {8: 4, 2: 4, 7: 4}, policy)
    assert [event["chosen"] for event in events] == [2, 7]
    assert successes == [True, False, False]


def test_multi_drop_recomputes_current_overfull_set():
    x, y = (0, 1), (0, 2)
    events, successes = pack([{x, y}, {x}, {y}], {1: 5, 2: 2, 3: 3}, "criticality")
    assert [event["chosen"] for event in events] == [2, 3]
    assert events[0]["overfull"] == [(x, 2), (y, 2)]
    assert events[1]["overfull"] == [(y, 2)]
    assert [(row["operation"], row["conflict_count"]) for row in events[1]["candidates"]] == [(1, 1), (3, 1)]
    assert successes == [True, False, False]


@pytest.mark.parametrize("policy", ["congestion", "criticality"])
@pytest.mark.parametrize("cooldown", [None, 3])
def test_complete_pipeline_capacity_dependencies_and_supply(policy, cooldown):
    from pathlib import Path

    from experiment import run
    from make_inputs import describe_case

    case = describe_case(
        "E0", Path("inputs/baseline.qpy"), family="baseline", size="small",
        shape=(3, 2), layout="compact", ports=1, cooldown=cooldown,
    )
    result = run(case, policy, "diagnostic")
    assert result["status"] == "complete", result.get("error")
    assert result["num_nodes_completed"] == 9
    if cooldown:
        assert result["factory"]["total_consumed"] == 9
        assert result["scheduler_idle_admissions"] == 16


@pytest.mark.parametrize("policy, expected_drop", [("congestion", 2), ("criticality", 3)])
def test_route_ids_after_terminal_filter_and_reroute_failure(monkeypatch, policy, expected_drop):
    from harvest.routing.processor import DAGProcessor
    from harvest.routing.scheduler import _process_time_step_with_harvest

    circuit = QuantumCircuit(4)
    circuit.t(range(4))
    dag = create_dag(convert_to_PCB(circuit, verbose=False))
    nodes = list(dag.op_nodes())
    ids = operation_ids(nodes)
    processor = DAGProcessor(2, 2)
    # Filter one interior entry. The remaining entries have identical terminals.
    port = processor._get_qubit_terminals_with_magic_direction(dag, nodes[0], processor.magic_terminals[0])
    monkeypatch.setattr(processor, "_get_qubit_terminals_with_magic_direction",
                        lambda dag, node, terminal: [] if ids[node._node_id] == 1 else port)
    calls = []

    def route(graph, terminals, *, prune_cycles):
        calls.append(tuple(terminals))
        if len(calls) == 4:  # first reroute after three successful initial routes
            raise ValueError("injected rerouting failure")
        return {(1, 1)}, set()

    monkeypatch.setattr(processor.eng, "steiner_tree", route)
    observations = []
    results = _process_time_step_with_harvest(
        processor, dag, nodes, 0, processor.graph.copy(), False,
        ids=ids, criticalities={0: 1, 1: 1, 2: 7, 3: 2}, defer_policy=policy,
        observer=lambda event, row: observations.append((event, row)),
    )
    assert len(set(calls)) == 1
    assert [ids[row["node"]._node_id] for row in results] == [0, 2, 3]
    assert results[0]["error"] == "injected rerouting failure"
    drop, = [row for event, row in observations if event == "drop"]
    assert [candidate["operation"] for candidate in drop["candidates"]] == [2, 3]
    assert drop["chosen"] == expected_drop
    committed = {ids[row["node"]._node_id] for row in results if row["success"]}
    assert committed == {2, 3} - {expected_drop}


@pytest.mark.parametrize("policy", ["congestion", "criticality"])
def test_observer_keeps_schedule_and_rng_and_timing_skips_shadow(monkeypatch, policy):
    import random
    from pathlib import Path

    from baseline import schedule_rows
    from experiment import Trace, prepare
    from harvest.routing import scheduler

    case = {"input": Path("inputs/baseline.qpy"), "layout": "compact",
            "shape": (3, 2), "ports": 1, "cooldown": None}
    levels = Mock(wraps=scheduler.bottom_levels)
    monkeypatch.setattr(scheduler, "bottom_levels", levels)
    trace = Trace("E0")
    schedules = []
    for observer in (None, trace.observe):
        dag, processor = prepare(case)
        before = random.getstate()
        results = processor.process_entire_dag(
            dag, mode="harvest", harvest_defer_policy=policy, harvest_observer=observer
        )
        assert random.getstate() == before
        schedules.append(schedule_rows(results, operation_ids(dag.op_nodes())))
        assert levels.call_count == int(policy == "criticality" or observer is not None)
        levels.reset_mock()
    assert trace.decisions
    assert schedules[0] == schedules[1]
