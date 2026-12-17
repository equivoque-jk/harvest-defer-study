"""Build replayable QPY inputs and exercise the E1 diagnostic designs."""
import argparse
import itertools
import json
from pathlib import Path

from qiskit import QuantumCircuit, qpy

from experiment import case_metadata, prepare, run


def save_circuit(path, circuit):
    with path.open("xb") as file:
        qpy.dump(circuit, file)


def parity_circuit(width, supports, tail):
    """Encode the desired Z supports using reversible Clifford sandwiches."""
    circuit = QuantumCircuit(width)
    for *controls, target in supports:
        for control in controls:
            circuit.cx(control, target)
        circuit.t(target)
        for control in reversed(controls):
            circuit.cx(control, target)
    for _ in range(tail):
        circuit.t(supports[0][-1])
    return circuit


def describe_case(name, path, *, family, size, shape, layout, ports, cooldown, side="top"):
    case = {
        "pair_id": name, "input": str(path), "family": family, "size": size,
        "layout": layout, "shape": list(shape), "ports": ports, "cooldown": cooldown, "side": side,
    }
    case["identity"] = case_metadata(case, *prepare(case))
    return case


def diagnostic_case(name, path, ports, cooldown=None, side="top"):
    return describe_case(name, path, family="diagnostic", size="small", shape=(3, 2),
                         layout="compact", ports=ports, cooldown=cooldown, side=side)


def design_diagnostics():
    out = Path("results/diagnostic_design")
    out.mkdir(parents=True, exist_ok=True)
    paths = {name: Path(f"inputs/{name}.qpy") for name in ("long_short", "equal", "multi")}
    supports = [(0, 5), (2,)]
    for name, tail in [("long_short", 3), ("equal", 0)]:
        if not paths[name].exists():
            save_circuit(paths[name], parity_circuit(6, supports, tail))

    # Try a fixed enumeration of crossing wide routes and two disjoint short
    # routes. Take the first design exhibiting the intended packing tradeoff.
    probe = out / "probe.qpy"
    trials = []
    selected = None
    layouts = [(2, "top"), (3, "top"), (2, "left"), (2, "right"), (2, "bottom")]
    for (ports, side), first in itertools.product(layouts, itertools.combinations(range(6), 2)):
        remaining = sorted(set(range(6)) - set(first))
        for b, c in itertools.combinations(remaining, 2):
            current = [first, (b,), (c,)]
            with probe.open("wb") as file:
                qpy.dump(parity_circuit(6, current, 3), file)
            case = diagnostic_case("design-probe", probe, ports, side=side)
            con = run(case, "congestion", "diagnostic")
            crit = run(case, "criticality", "diagnostic")
            drops = [[d["chosen"] for d in r["decisions"] if d["step"] == 0] for r in (con, crit)]
            first_state = con["decisions"][0] if con["decisions"] else None
            first_differs = first_state is not None and first_state["step"] == 0 and (
                first_state["congestion"] != first_state["criticality"]
            )
            wide, = [op["id"] for op in con["operations"] if sorted(op["qubits"]) == list(first)]
            short = {op["id"] for op in con["operations"] if op["qubits"] in ([b], [c])}
            trials.append({"supports": current, "side": side, "ports": ports,
                           "steps": [con["makespan"], crit["makespan"]], "wide_id": wide,
                           "short_ids": sorted(short), "drops_at_zero": drops,
                           "same_state_choices_differ": first_differs})
            if con["status"] == crit["status"] == "complete" and first_differs and (
                drops[0] == [wide] and set(drops[1]) == short
            ):
                selected = {"supports": current, "side": side, "ports": ports}
                break
        if selected is not None:
            break
    probe.unlink()
    (out / "trials.json").write_text(json.dumps({"selected": selected, "trials": trials}, indent=2) + "\n")
    if selected is not None and not paths["multi"].exists():
        save_circuit(paths["multi"], parity_circuit(6, selected["supports"], 3))

    cases = [
        diagnostic_case("E1-long-short", paths["long_short"], 1),
        diagnostic_case("E1-equal", paths["equal"], 1),
        diagnostic_case("E1-supply-limited", paths["long_short"], 1, cooldown=3),
    ]
    if selected is not None:
        cases.append(diagnostic_case("E1-multi-loss", paths["multi"], selected["ports"], side=selected["side"]))
    (out / "cases.json").write_text(json.dumps(cases, indent=2) + "\n")
    for case in cases:
        for policy in ("congestion", "criticality"):
            result = run(case, policy, "diagnostic")
            assert result["status"] == "complete", result
            print(case["pair_id"], policy, result["makespan"], result["defers"],
                  result["discordant_choices"], result["supply_admission_blocks"])
            (out / f"{case['pair_id']}-{policy}.json").write_text(json.dumps(result, indent=2) + "\n")


def benchmark_input(family, width):
    from mqt.bench import BenchmarkLevel, get_benchmark
    from qiskit import transpile

    path = Path(f"inputs/{family}-{width}.qpy")
    if not path.exists():
        kwargs = {"seed": 10, "repetitions": 2} if family == "qaoa" else {}
        circuit = get_benchmark(family, BenchmarkLevel.ALG, circuit_size=width,
                                **kwargs).remove_final_measurements(inplace=False)
        native = transpile(circuit, basis_gates=["h", "s", "sdg", "x", "cx", "rz"],
                           optimization_level=1, seed_transpiler=17)
        save_circuit(path, native)
    return path


def benchmark_cases(pilot):
    sizes = [(4, "small", (2, 2)), (10, "medium", (5, 2))]
    for family, (width, size, shape), layout, cooldown in itertools.product(
        ("qft", "qaoa"), sizes, ("compact", "spaced"), (None, 5)
    ):
        if pilot and (size, layout, cooldown) not in {
            ("small", "compact", None), ("small", "compact", 5),
            ("medium", "compact", None), ("medium", "compact", 5),
            ("medium", "spaced", None), ("medium", "spaced", 5),
        }:
            continue
        path = benchmark_input(family, width)
        supply = "limited" if cooldown is not None else "unlimited"
        name = f"{family}-{width}-{layout}-{supply}"
        yield describe_case(name, path, family=family, size=size, shape=shape,
                            layout=layout, ports=3, cooldown=cooldown)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=["diagnostics", "pilot", "main"])
    parser.add_argument("--cases", type=Path)
    args = parser.parse_args()
    if args.stage == "diagnostics":
        design_diagnostics()
    else:
        with args.cases.open("x") as file:
            json.dump(list(benchmark_cases(args.stage == "pilot")), file, indent=2)
            file.write("\n")


if __name__ == "__main__":
    main()
