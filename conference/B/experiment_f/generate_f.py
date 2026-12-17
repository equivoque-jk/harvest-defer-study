"""F v2 generate and freeze held-out inputs, with no scheduling."""
import csv
import json
import os
from collections import Counter, defaultdict
from pathlib import Path

from qiskit import qpy

import experiment
from experiment import digest, file_sha
from identity_batch import convert_a1, convert_to_PCB
from inputs_f import ROOT, A, PILOT, QNN, structural_hash, guard_a1
from verify_replay import check


STRATA = (("qaoa", 32), ("qaoa", 40), ("harvest_random", 32), ("harvest_random", 40))
HASH_FIELDS = ("input_sha256", "a1_dag_sha256", "a1_structural_sha256")
D_PATH = ROOT.parent/"D"/"manifest.json"
E_PATH = ROOT.parent/"E"/"grid.json"


def seed_for(family, width, index):
    check((family, width) in STRATA and 20 <= index < 100, "F held-out seed range")
    return (100000 if family == "qaoa" else 200000) + 100*width + index


def condition_id(c):
    x = c["identity"]
    return digest(["F-v2", c["instance"], x["input_sha256"], x["dag_sha256"], c["shape"],
                   c["layout"], c["ports"], c["side"], x["layout_sha256"], c["cooldown"]])


def spatial(c):
    return digest({k: v for k, v in c["identity"]["layout_details"].items() if k != "initial_supply"})


def metadata(c):
    from harvest.routing.criticality import operation_ids, bottom_levels
    check(experiment.convert_to_PCB is convert_a1, "A1 not installed")
    dag, processor = experiment.prepare(c)
    ops, _ = experiment.describe(dag, processor)
    check(ops and all(x["needs_magic"] for x in ops) and dag.num_qubits() == c["width"], "PCB work")
    levels = bottom_levels(dag, operation_ids(dag.op_nodes()))
    identity = experiment.case_metadata(c, dag, processor)
    check(identity["dag_sha256"] == digest([c["width"], ops]), "A1 DAG mismatch")
    return dict(identity=identity, structural_sha256=structural_hash(ops),
                levels_sha256=digest({str(k): v for k, v in levels.items()}))


def fingerprints(meta):
    x = meta["identity"]
    return dict(input_sha256=x["input_sha256"], a1_dag_sha256=x["dag_sha256"],
                a1_structural_sha256=meta["structural_sha256"], a1_operations=x["operations"])


def historical():
    """A's main table already uses A1. Expanded pilot records are A0 and must be reconverted."""
    with (A/"preprocessing.csv").open(newline="") as stream:
        main = list(csv.DictReader(stream))
    manifest = json.loads((A/"manifest.json").read_bytes())
    check(len(main) == 264 and
          file_sha(A/"preprocessing.csv") == manifest["preprocessing"]["preprocessing.csv"], "A1 table")
    cases = {x["instance"]: x for x in manifest["cases"]}
    check(len(cases) == 264, "A1 source count")
    rows = []
    for r in main:
        c = cases[r["instance"]]
        fp = fingerprints(c)
        check(all(r[k] == str(v) for k, v in fp.items()) and
              file_sha(Path(c["input"])) == fp["input_sha256"], f"A archive {c['instance']}")
        rows.append(dict(label="A/"+r["instance"], width=int(r["width"]), **fp))
    pilot = []
    for c in json.loads(PILOT.read_bytes())["cases"]:
        if c["width"] not in (32, 40):
            continue
        fp = fingerprints(metadata(c))
        check(fp["input_sha256"] == c["identity"]["input_sha256"], "pilot QPY")
        pilot.append(dict(label="expanded_pilot/"+c["instance"], width=c["width"], **fp))
    check({r["label"].split("/")[1] for r in pilot} ==
          {"qaoa-32-s90014", "harvest_random-32-s90012", "qft-32", "qnn-32"}, "pilot coverage")
    return rows, pilot


def old_pairs():
    d = json.loads(D_PATH.read_bytes())["cases"]
    e = json.loads(E_PATH.read_bytes())["cases"]
    existing = {x["pair_id"] for x in d}
    existing.update(x["pair_id"] for x in e if x["block"] in ("E3", "E3t"))
    check(len(existing) == 1688, "D/E comparison grid")
    return existing


def make_cases(instance, expected):
    """Hold the logical workload fixed while rebuilding layout and finite availability."""
    with Path(instance["input"]).open("rb") as stream:
        qc, = qpy.load(stream)
    pcb = convert_to_PCB(qc, fix_clifford=False, verbose=False)
    base = dict(instance, layout="compact", cooldown=1)
    _, proc = experiment.prepare(base)
    a0, _ = experiment.describe(experiment.create_dag(pcb), proc)
    a0_dag = digest([qc.num_qubits, a0])
    removed = sum(item.operation.params[0] == 0 for item in pcb.data)
    check(len(a0)-removed == expected["a1_operations"], "A0 removal count")
    batch = []
    for layout in ("compact", "spaced"):
        for d in (1, 2):
            case = dict(instance, block="NEW", layout=layout, cooldown=d, supply=f"F{d}",
                        removed=removed, a0_dag_sha256=a0_dag)
            case.update(metadata(case))
            check(fingerprints(case) == expected, "A1 changed between layout / factory settings")
            identity = case["identity"]
            details = identity["layout_details"]
            check(details["initial_supply"] == dict(cooldown=d, ready_terminals=details["magic_terminals"])
                  and identity["supply"]["cooldown"] == d and len(set(details["magic_terminals"])) == 3
                  and digest(details) == identity["layout_sha256"], "finite top ports or layout digest")
            cid = condition_id(case)
            case.update(condition_id=cid, spatial_sha256=spatial(case),
                        pair_id=f"F-new-{case['instance']}-{layout}-F{d}-{cid[:12]}")
            batch.append(case)
        check(batch[-2]["spatial_sha256"] == batch[-1]["spatial_sha256"], "geometry changed with cooldown")
    check(len({c["levels_sha256"] for c in batch}) == 1, "bottom-level mismatch")
    return batch


def overlaps(record, history):
    width = record["width"]
    return {k: [x["label"] for x in history if x["width"] == width and x[k] == record[k]]
            for k in HASH_FIELDS}


def choose(generate, history):
    """Evaluate all primary candidates before filling any duplicate slots. No schedules."""
    attempts, retained, pending = [], {}, defaultdict(list)
    def try_one(family, width, index, original_index):
        seed = seed_for(family, width, index)
        source = seed_for(family, width, original_index)
        instance, fp = generate(family, width, seed)
        entry = dict(label="NEW/"+instance["instance"], width=width, **fp)
        hits = overlaps(entry, history)
        duplicate = bool(hits["a1_structural_sha256"])
        check(duplicate or not hits["input_sha256"] and not hits["a1_dag_sha256"],
              "identical QPY or DAG produced different A1 structure")
        row = dict(instance=instance["instance"], family=family, width=width, index=index, seed=seed,
                   original_seed=source, replacement_seed=seed if index != original_index else "",
                   input=instance["input"], **fp, selected=int(not duplicate),
                   reason="structural_duplicate" if duplicate else "replacement" if index != original_index else "primary",
                   matching_input="|".join(hits["input_sha256"]),
                   matching_dag="|".join(hits["a1_dag_sha256"]),
                   matching_structure="|".join(hits["a1_structural_sha256"]))
        attempts.append(row)
        if not duplicate:
            retained[family, width, seed] = (instance, fp)
            history.append(entry)
        return not duplicate
    for family, width in STRATA:
        for index in range(20,40):
            if not try_one(family, width, index, index):
                pending[family, width].append(index)
    for family, width in STRATA:
        wait = pending[family, width]
        for index in range(40,100):
            if not wait:
                break
            if try_one(family, width, index, wait[0]):
                wait.pop(0)
    accepted = [retained[f,w,s] for f,w,s in sorted(retained, key=lambda key:
                (STRATA.index(key[:2]),key[2]))]
    return attempts, accepted


def generate_input(family, width, seed):
    from expanded_inputs import materialize, circuit_for
    item = materialize(ROOT/"inputs", family, width, seed)
    with Path(item["input"]).open("rb") as stream:
        stored, = qpy.load(stream)
    # No concurrent generation: Harvest random resets process-global RNGs.
    check(stored == circuit_for(family, width, seed), f"QPY round trip: {item['instance']}")
    return item, fingerprints(metadata(dict(item, layout="compact", cooldown=1)))


def freeze():
    from batch import utc_now, write_json
    check(os.environ.get("PYTHONHASHSEED") == "0", "use source experiment_f/env.sh")
    target = ROOT/"new_grid.json"
    if target.exists():
        raise FileExistsError(target)
    guard = dict(guard_a1(), role="input_parent")
    references, pilot = historical()
    previous = old_pairs()
    attempts, accepted = choose(generate_input, references + pilot)
    audit = ROOT/"input_checks.csv"
    tmp = audit.with_suffix(".csv.tmp")
    with tmp.open("w", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=list(attempts[0]))
        writer.writeheader()
        writer.writerows(attempts)
    tmp.replace(audit)
    counts = Counter((x["family"], x["width"]) for x, _ in accepted)
    strata = [dict(family=f, width=w, accepted=counts[f,w]) for f,w in STRATA]
    if any(counts[key] != 20 for key in STRATA):
        write_json(ROOT/"input_shortfall.json", dict(strata=strata, attempts=len(attempts)))
        raise ValueError("Held-out sample incomplete. See input_shortfall.json")
    cases = [case for item, fp in accepted for case in make_cases(item, fp)]
    pids = {x["pair_id"] for x in cases}
    check(len(pids) == len({x["condition_id"] for x in cases}) == len(cases) == 320
          and len(previous | pids) == 2008 and Counter(x["supply"] for x in cases) == {"F1":160, "F2":160}
          and len({(x["instance"], x["layout"], x["supply"]) for x in cases}) == 320,
          "pair/condition uniqueness")
    source_files = [Path("experiment_f/generate_f.py"), Path("experiment_f/inputs_f.py"), Path("plans/F_p3_criticality_v2.md"),
                    QNN, PILOT, A/"preprocessing.csv", A/"manifest.json", D_PATH, E_PATH,
                    Path("study/identity_batch.py"), Path("study/experiment.py"), Path("study/expanded_inputs.py")]
    grid = dict(schema="F-v2", cases=cases, guard=guard, frozen_utc=utc_now(), strata=strata,
                sources={str(p): file_sha(p) for p in source_files}, attempts=len(attempts),
                historical_main_inputs=len(references), historical_pilot=pilot, existing_pairs=len(previous),
                accepted=len(accepted), rejected=len(attempts)-len(accepted), input_checks_sha256=file_sha(audit),
                generation=dict(primary_index=[20,39], reserve_index=[40,99], mqt_parameters=10,
                                repetitions=2, seed_transpiler=17, optimization_level=1,
                                harvest_random_depth="width", order="sequential"))
    grid["grid_id"] = digest(grid)
    write_json(target, grid)
    print("F grid frozen", grid["grid_id"], "accepted", len(accepted), "conditions", len(cases),
          "duplicate attempts", grid["rejected"], flush=True)


if __name__ == "__main__":
    freeze()
