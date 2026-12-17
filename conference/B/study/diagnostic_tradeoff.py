"""Look for a small crossing-route packing tradeoff using valid PCB inputs."""
import itertools
import json
import random
from pathlib import Path

from qiskit import QuantumCircuit, qpy

from experiment import run
from make_inputs import describe_case, save_circuit


def circuit_for(supports, x_wires):
    circuit = QuantumCircuit(8)
    for *controls, target in supports:
        rotated = sorted(set([*controls, target]) & x_wires)
        for wire in rotated:
            circuit.h(wire)
        for control in controls:
            circuit.cx(control, target)
        circuit.t(target)
        for control in reversed(controls):
            circuit.cx(control, target)
        for wire in rotated:
            circuit.h(wire)
    for _ in range(3):
        circuit.t(supports[0][-1])
    return circuit


def main():
    out = Path("results/diagnostic_tradeoff")
    out.mkdir(parents=True, exist_ok=True)
    probe = out / "probe.qpy"
    rng = random.Random(203)
    choices = list(itertools.product(("compact", "spaced"), ("top", "left", "bottom"), (2, 3, 4)))
    path = Path("inputs/mixed_tradeoff.qpy")
    selection = None
    with (out / "trials.jsonl").open("w") as trial_file:
        for trial in range(1200):
            length = rng.choice((2, 3, 4))
            wires = rng.sample(range(8), length + 4)
            supports = [tuple(sorted(wires[:length])), tuple(sorted(wires[length:length + 2])),
                        tuple(sorted(wires[length + 2:]))]
            x_wires = {wire for wire in wires if rng.random() < 0.5}
            layout, side, ports = rng.choice(choices)
            circuit = circuit_for(supports, x_wires)
            with probe.open("wb") as file:
                qpy.dump(circuit, file)
            options = dict(family="diagnostic", size="small", shape=(4, 2), layout=layout,
                           ports=ports, cooldown=None, side=side)
            case = describe_case("tradeoff-probe", probe, **options)
            con = run(case, "congestion", "diagnostic")
            crit = run(case, "criticality", "diagnostic")
            first = next((d for d in con["decisions"] if d["congestion"] != d["criticality"]), None)
            record = {"trial": trial, "supports": supports, "x_wires": sorted(x_wires), **options,
                      "steps": [con["makespan"], crit["makespan"]],
                      "statuses": [con["status"], crit["status"]]}
            if first is not None:
                first_step = first["step"]
                criticality_event = next((d for d in crit["decisions"]
                                          if d["common_state_id"] == first["common_state_id"]), None)
                if criticality_event is None:
                    raise ValueError("Failed to locate common pre-divergence state")
                left = {row["operation"] for row in con["schedule"] if row["step"] == first_step}
                right = {row["operation"] for row in crit["schedule"] if row["step"] == first_step}
                record["first_divergence_step"] = first_step
                record["congestion_commits"] = sorted(left)
                record["criticality_commits"] = sorted(right)
                if (con["status"] == crit["status"] == "complete" and first["congestion"] in right
                        and len(left - right) >= 2 and len(left) > len(right)):
                    if not path.exists():
                        save_circuit(path, circuit)
                    selection = describe_case("E1-mixed-tradeoff", path, **options)
            trial_file.write(json.dumps(record) + "\n")
            if selection is not None:
                break
    probe.unlink()
    (out / "selection.json").write_text(json.dumps(selection, indent=2) + "\n")
    if selection is None:
        print("No qualifying tradeoff in the fixed design search")
    else:
        for policy in ("congestion", "criticality"):
            result = run(selection, policy, "diagnostic")
            (out / f"{policy}.json").write_text(json.dumps(result, indent=2) + "\n")
        print("First qualifying tradeoff:", record)


if __name__ == "__main__":
    main()
