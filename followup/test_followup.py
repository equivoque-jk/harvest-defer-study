"""Checks that the follow-up code reproduces published rows and that its claims about validity hold."""
import csv
import random
from pathlib import Path

import pytest

import run_followup as U
from combined import SETTING, run_combined
from lower_bound import lower_bound

RES = Path(__file__).resolve().parent / "results"


def table(name):
    with (RES / f"{name}.csv").open(newline="") as f:
        return list(csv.DictReader(f))


def schedule(instance, condition, **setting):
    U.R.INPUT_DIR = U.HERE / "circuits" if instance in U.NEW else U.MAIN_INPUTS
    dep = U.R.load_dag(instance, "W")
    processor, mu = U.R.make_processor(condition, U.R.CIRCUITS[instance]["width"])
    records, stats = run_combined(dep, processor, **setting)
    U.R.verify_schedule(dep, processor, records, cooldown=mu, declared_makespan=stats["makespan"])
    return dep, processor, mu, records, stats["makespan"]


@pytest.mark.parametrize("instance,condition", [("qaoa-20-s102000", "C6"), ("qft-20", "R1"), ("vqe_su2-12", "R15")])
def test_without_repair_it_is_greedy(instance, condition):
    greedy = U.R.execute(U.R.task("W", instance, condition, "G-CP"))
    assert schedule(instance, condition, searches=0)[4] == greedy["makespan"]


def test_published_rows_are_reproduced():
    rows = [r for r in table("combined") if int(r["width"]) <= 24]
    for r in random.Random(0).sample(rows, 25):
        assert schedule(r["instance"], r["condition"], **SETTING)[4] == int(r["makespan"]), r
    rows = [r for r in table("settings") if r["instance"].split("-")[1] in ("12", "20")]
    for r in random.Random(1).sample(rows, 25):
        n, first, skip, ports = map(int, r["setting"].split("/"))
        got = schedule(r["instance"], r["condition"], searches=n, insert_first=bool(first), skip_restore=bool(skip), p_max=ports)
        assert got[4] == int(r["makespan"]), r


def test_verifier_rejects_a_broken_schedule():
    dep, processor, mu, records, makespan = schedule("qaoa-12-s101200", "C6", **SETTING)
    late = max(records, key=lambda r: r["time_step"])
    late["time_step"] = 0
    with pytest.raises(AssertionError):
        U.R.verify_schedule(dep, processor, records, cooldown=mu, declared_makespan=makespan)


def test_lower_bound():
    import numpy as np

    chain = np.arange(1, 6), np.arange(5, 0, -1)
    assert lower_bound(*chain, ports=3, mu=1) == 5  # a chain of five operations
    free = np.ones(7, int), np.ones(7, int)
    assert lower_bound(*free, ports=3, mu=1) == 3 and lower_bound(*free, ports=3, mu=4) == 9  # supply only
    for r in table("lower_bound"):
        assert all(int(r["bound"]) <= int(r[m]) for m in ("B0", "G-CP", "wide", "D1", "combined")), r


def test_new_circuits_are_new():
    assert len(U.NEW) == 40 and not set(U.NEW) & {c["instance"] for c in U.R.MANIFEST["circuits"]}
    assert {c["family"] for c in U.NEW.values()} == {c["family"] for c in U.R.MANIFEST["circuits"]}
