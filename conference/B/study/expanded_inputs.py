"""Input construction and a single-worker cost probe for the expanded Harvest grid."""
import gzip
import json
import resource
import signal
import time
from pathlib import Path

from mqt.bench import BenchmarkLevel, get_benchmark
from qiskit import qpy, transpile

from batch import provenance, utc_now, write_json
from experiment import case_metadata, describe, digest, file_sha, prepare, run
from harvest.compilation.pauli_block_conversion import create_random_circuit
from verify_replay import verify_trace

ROOT = Path("results/expanded")
SHAPES = {12: (4, 3), 16: (4, 4), 20: (5, 4), 24: (6, 4), 32: (8, 4), 40: (8, 5), 48: (8, 6)}
FAMILIES = ("qft", "qaoa", "harvest_random", "cdkm_ripple_carry_adder", "vqe_su2", "qnn")
SEEDED = ("qaoa", "harvest_random")
BASIS = ["h", "s", "sdg", "x", "cx", "rz"]


def circuit_for(family, width, seed):
    if family == "harvest_random":
        return create_random_circuit(num_qubits=width, depth=width, seed=seed)
    options = {"seed": seed, "repetitions": 2} if family == "qaoa" else {}
    circuit = get_benchmark(family, BenchmarkLevel.ALG, circuit_size=width, **options)
    circuit = circuit.remove_final_measurements(inplace=False)
    return transpile(circuit, basis_gates=BASIS, optimization_level=1, seed_transpiler=17)


def materialize(directory, family, width, seed):
    if (family in SEEDED) != (seed is not None):
        raise ValueError("Only the QAOA graph and Harvest random circuit take variable seeds")
    name = f"{family}-{width}" + (f"-s{seed}" if seed is not None else "")
    path = directory / f"{name}.qpy"
    path.parent.mkdir(parents=True, exist_ok=True)
    circuit = circuit_for(family, width, seed)
    if circuit.num_qubits != width:
        raise ValueError(f"{name}: actual width {circuit.num_qubits}")
    if path.exists():
        with path.open("rb") as source:
            stored, = qpy.load(source)
        if circuit != stored:
            raise ValueError(f"Saved input differs from regenerated circuit: {path}")
    else:
        temp = path.with_suffix(".qpy.tmp")
        with temp.open("wb") as file:
            qpy.dump(circuit, file)
        temp.replace(path)
    return {"instance": name, "input": str(path), "family": family, "width": width,
            "size": str(width), "seed": seed, "gates": dict(circuit.count_ops()),
            "shape": list(SHAPES[width]), "side": "top", "ports": 3}


def condition(instance, layout, cooldown):
    supply = "limited" if cooldown else "unlimited"
    case = {**instance, "layout": layout, "cooldown": cooldown,
            "pair_id": f"{instance['instance']}-{layout}-{supply}"}
    dag, processor = prepare(case)
    case["identity"] = case_metadata(case, dag, processor)
    ops, _ = describe(dag, processor)
    if not ops or any(not op["needs_magic"] for op in ops):
        raise ValueError(f"Expected nonempty PCB rotations: {case['pair_id']}")
    # Rotation angles by themselves do not affect this routing model.
    case["structural_sha256"] = digest([
        [op["qubits"], op["predecessors"], op["pauli"]] for op in ops
    ])
    return case


def probe():
    out = ROOT / "pilot"
    out.mkdir()
    specs = [(family, 16, "spaced", None) for family in FAMILIES]
    specs += [(family, 24, "compact", 5) for family in FAMILIES]
    specs += [(family, 32, "spaced", None) for family in ("harvest_random", "qnn", "qaoa", "qft")]
    cases = []
    for i, (family, width, layout, cooldown) in enumerate(specs):
        instance = materialize(out / "inputs", family, width, 90000 + i if family in SEEDED else None)
        cases.append(condition(instance, layout, cooldown))
    write_json(out / "manifest.json", {
        "environment": provenance(), "probe_source_sha256": file_sha(Path(__file__)),
        "cases": cases, "workers": 1, "timeout_seconds": 75, "frozen": utc_now(),
    })

    def alarm(signum, frame):
        raise TimeoutError("75 second cost probe limit")

    signal.signal(signal.SIGALRM, alarm)
    rows = []
    for case in cases:
        for policy in ("congestion", "criticality"):
            name = f"{case['pair_id']}-{policy}"
            start = time.monotonic()
            signal.alarm(75)
            try:
                result = run(case, policy, "diagnostic")
                if result["status"] == "complete":
                    verify_trace(result, policy)
                status = result["status"]
            except TimeoutError:
                status, result = "timeout", {"status": "timeout", "makespan": None}
            finally:
                signal.alarm(0)
            path = out / f"{name}.json.gz"
            with gzip.open(path, "wt", compresslevel=1) as file:
                json.dump(result, file, separators=(",", ":"))
            row = {k: result.get(k) for k in ("status", "makespan", "compiler_seconds", "defers",
                                               "candidate_level_varies", "discordant_choices", "reroutes")}
            row.update(pair_id=case["pair_id"], policy=policy, operations=case["identity"]["operations"],
                       elapsed=time.monotonic() - start, bytes=path.stat().st_size,
                       process_peak=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
            rows.append(row)
            write_json(out / "progress.json", {"runs": rows, "planned": len(cases)*2,
                                                "state": "finished" if len(rows)==len(cases)*2 else "running"})
            print(name, status, row["makespan"], round(row["elapsed"], 2), flush=True)
            del result
            if status == "invalid":
                raise RuntimeError(f"Invalid pilot result: {path}")


if __name__ == "__main__":
    probe()
