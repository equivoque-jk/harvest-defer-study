"""Create the 40 new circuits in circuits/ with the recipe of the original inputs.

    PYTHONHASHSEED=0 PYTHONPATH=../harvest/src ../.venv/bin/python make_circuits.py [--check]

--check only regenerates nine original circuits and compares every operation; nothing is written.
"""
import json
import sys
from pathlib import Path

from qiskit import qpy, transpile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "experiment"))
import run_v21 as R  # noqa: E402
from harvest.compilation.pauli_block_conversion import create_random_circuit  # noqa: E402

ORIGINALS = (("qaoa", 12, 101201), ("qaoa", 40, 104003), ("harvest_random", 20, 202004), ("harvest_random", 32, 203202),
             ("qft", 20, None), ("qft", 40, None), ("qnn", 32, None), ("vqe_su2", 40, None), ("cdkm_ripple_carry_adder", 32, None))
SEEDS = (60, 61, 62)  # the main and prior experiments use 00-39
NEW = [(f, w, base + 100 * w + s) for f, base in (("qaoa", 100000), ("harvest_random", 200000)) for w in (12, 20, 32, 40) for s in SEEDS]
NEW += [(f, w, None) for f in ("qft", "qnn", "vqe_su2", "cdkm_ripple_carry_adder") for w in (16, 24, 28, 36)]


def name(family, width, seed):
    return f"{family}-{width}" + (f"-s{seed}" if seed else "")


def make(family, width, seed):
    if family == "harvest_random":
        return create_random_circuit(width, width, seed)
    from mqt.bench import BenchmarkLevel, get_benchmark

    options = {"seed": seed, "repetitions": 2} if family == "qaoa" else {}
    circuit = get_benchmark(family, BenchmarkLevel.ALG, circuit_size=width, **options).remove_final_measurements(inplace=False)
    return transpile(circuit, basis_gates=["h", "s", "sdg", "x", "cx", "rz"], optimization_level=1, seed_transpiler=17)


def operations(circuit):
    pcb, _, _ = R.remove_identities(R.convert_to_PCB(circuit, fix_clifford=False, verbose=False))
    return [(o.qubits, sorted(o.pauli_map.items()), round(o.theta, 12)) for o in R.build_wire_dag(pcb).ops]


def load(path):
    with path.open("rb") as f:
        return qpy.load(f)[0]


def check():
    for spec in ORIGINALS:
        assert operations(make(*spec)) == operations(load(R.INPUT_DIR / f"{name(*spec)}.qpy")), spec
    print(f"{len(ORIGINALS)} original circuits reproduced operation by operation")


if __name__ == "__main__":
    check()
    if "--check" not in sys.argv:
        manifest = []
        for spec in NEW:
            assert name(*spec) not in R.CIRCUITS, spec
            path = HERE / "circuits" / f"{name(*spec)}.qpy"
            if not path.exists():
                with path.open("wb") as f:
                    qpy.dump(make(*spec), f)
            manifest.append({"instance": name(*spec), "filename": path.name, "family": spec[0], "width": spec[1],
                             "a1_ops": len(operations(load(path))), "qpy_sha256": R._sha(path)})
        (HERE / "circuits" / "manifest.json").write_text(json.dumps(manifest, indent=1) + "\n")
        print(len(manifest), "new circuits")
