"""F v2 input controls. Data preparation only; no scheduler is called."""
import csv
import json
import os
from collections import Counter, defaultdict
from pathlib import Path

from qiskit import qpy

import experiment
from experiment import digest, file_sha
from identity_batch import convert_a1, convert_to_PCB, remove_identities
from verify_replay import check

ROOT = Path("results/followup/F")
A = ROOT.parent/"A"
PILOT = Path("results/expanded/pilot/manifest.json")
QNN = Path("results/expanded/main/inputs/qnn-12.qpy")
INPUT_SHA = "9bb2bc4df92909e6dec0a12974ec88cb806711179fcb341fb4f5e942f6f1b6b9"
DAG_SHA = "e297e4bdb9b0f6bd44a4a226a8769e1f26d446ae987eed262e8643166ad14445"
STRUCT_SHA = "668673932a1afd1a07f378acf315eb5a2f371eb7a2b0aff6e9f752b9f0ec4c8e"


def structural_hash(ops):
    return digest([[x["qubits"], x["predecessors"], x["pauli"]] for x in ops])


def guard_a1():
    """Install A1 and verify the exact prepare/describe path in this process."""
    experiment.convert_to_PCB = convert_a1
    with (A/"preprocessing.csv").open(newline="") as stream:
        ref, = [r for r in csv.DictReader(stream) if r["instance"] == "qnn-12"]
    check(file_sha(QNN) == ref["input_sha256"] == INPUT_SHA, "QNN-12 source SHA")
    with QNN.open("rb") as stream:
        qc, = qpy.load(stream)
    pcb = convert_to_PCB(qc, fix_clifford=False, verbose=False)
    filtered, mapping = remove_identities(pcb)
    zero = [i for i, item in enumerate(pcb.data) if item.operation.params[0] == 0]
    check(zero == [i for i, dest in enumerate(mapping) if dest is None], "QNN-12 exact zero mapping")
    dag, processor = experiment.prepare(dict(input=str(QNN), shape=[4, 3], layout="compact",
                                             ports=3, side="top", cooldown=1))
    ops, _ = experiment.describe(dag, processor)
    counts = len(pcb.data), len(zero), len(ops)
    check(counts == (96, 24, 72) == tuple(int(ref[k]) for k in ("a0_operations", "removed", "a1_operations"))
          and len(filtered.data) == len(ops), "QNN-12 A1 count")
    check(digest([dag.num_qubits(), ops]) == ref["a1_dag_sha256"] == DAG_SHA, "QNN-12 DAG")
    check(structural_hash(ops) == ref["a1_structural_sha256"] == STRUCT_SHA, "QNN-12 structure")
    return dict(pid=os.getpid(), passed=True, instance="qnn-12", input_sha256=INPUT_SHA,
                a0_operations=counts[0], removed=counts[1], a1_operations=counts[2],
                a1_dag_sha256=DAG_SHA, a1_structural_sha256=STRUCT_SHA)
