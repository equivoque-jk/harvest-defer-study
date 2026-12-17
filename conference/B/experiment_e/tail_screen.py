"""E0 geometry screen for E3. Run from conference/B after sourcing experiment_d/env.sh.

Probe individual, fully supplied F1 frontiers. No elapsed-time variables, tail
lengths, policy outcomes or completed circuit schedules enter this selection.
A is always the P3 centre. B and C follow the other heads in their input order.
Lowercase letters denote tail supports, not separate logical chains.
"""
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
import gzip
import itertools
import json
import logging
import os
from pathlib import Path
import random

from qiskit import QuantumCircuit
from qiskit.converters import circuit_to_dag

from harvest.layout.presets import (
    nxm_fixed_magic_count_layout_single_qubits as compact,
    nxm_fixed_magic_count_layout_single_qubits_large_spacing as spaced,
)
from harvest.routing.processor import DAGProcessor
from harvest.routing.scheduler import _prepare_terminal_sets
from experiment import PACKER, digest, file_sha, require
from identity_batch import convert_a1

BASE = Path("results/followup/E")
SOURCE = BASE / "e0/p3.json"
OUT = BASE / "tail_screen"
SEED = 151903
LIMIT = 300
TEMPLATES = 12
FRONTS = ("aBC", "Abc", "abc", "ab", "ac", "Ab", "Ac", "bc")
GOALS = ("parallel", "serial")


def dump(path, data):
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False)+"\n")
    tmp.replace(path)


def strings(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def edges(order, routes):
    """Pairwise intersections of negotiated routes before ANY final drop."""
    if len(routes) != len(order):
        return ("unrouted",)
    return tuple(sorted("".join(sorted((order[i], order[j])))
                        for i, j in itertools.combinations(range(len(routes)), 2)
                        if not routes[i].isdisjoint(routes[j])))


def expected(name, target):
    return ("bc",) if target == "serial" and "b" in name and "c" in name else ()


def generate(heads, rng):
    free = sorted(set(range(16)) - set(itertools.chain.from_iterable(heads)))
    require(len(free) == 10 and len(heads) == 3 and all(len(h) == 2 for h in heads),
            "Require three disjoint two-wire supports in 0..15")
    # Trial numbering is one-based. Generate before spawning any workers.
    universe = [tuple(tuple(sorted(pair)) for pair in zip(anchors, extra))
                for anchors in itertools.product(*heads)
                for extra in itertools.permutations(free, 3)]
    require(len(universe) == len(set(universe)) == 5760, "Bad proposal space")
    return rng.sample(universe, LIMIT)


class Probe:
    """Map physical supports in the requested order to a single packer call."""

    def __init__(self, layout, writer):
        logging.getLogger("HarvestMagicState").setLevel(logging.WARNING)
        engine = {"compact": compact, "spaced": spaced}[layout](4, 4, 3, side="top")
        self.processor = DAGProcessor(4, 4, layout_engine=engine, magic_prep_cycles=1)
        self.writer = writer
        self.cache = {}
        # A lookup of ordinary ZZ PCB nodes. They are passed in explicit order
        # to the terminal resolver. DAG readiness is neither queried nor inferred.
        qc = QuantumCircuit(16)
        for u, v in itertools.combinations(range(16), 2):
            qc.cx(u, v)
            qc.t(v)
            qc.cx(u, v)
        self.dag = circuit_to_dag(convert_a1(qc, fix_clifford=False, verbose=False))
        self.nodes = {tuple(sorted(self.dag.find_bit(q).index for q in node.qargs)): node
                      for node in self.dag.op_nodes()}
        require(len(self.nodes) == len(self.dag.op_nodes()) == 120 and
                all(n.op.operator.to_sparse_list()[0][0] == "ZZ" for n in self.nodes.values()),
                "Incomplete two-Z support catalogue")
        self.head_signature = None

    def routes(self, keys):
        if keys in self.cache:
            return self.cache[keys]
        processor = self.processor
        require(all(w == tuple(sorted(w)) for w in keys), f"Unsorted support: {keys}")
        require(len(set(itertools.chain.from_iterable(keys))) == 2*len(keys), "Shared data wire")
        ready = [self.nodes[w] for w in keys]
        processor.used_magic_terminals = set()
        ports = processor.magic_source.get_ready_terminals()
        require(len(ports) == 3, "F1 supply must remain full")
        sets, mapping = _prepare_terminal_sets(processor, self.dag, ready, ready_terminals=ports)
        require(list(mapping) == ready and len(sets) == len(keys), "Terminal omission")
        require(len({t[0] for t in sets}) == len(keys), "Port reuse")
        for w, ts in zip(keys, sets):
            require(len(ts) == 3 and ts[0] in ports and
                    {t.split(":")[1] for t in ts[1:]} == {f"q_{q}" for q in w}
                    and all(t.endswith(":Z") for t in ts[1:]), "Mismatched ZZ terminal")
        # IDs are local to this single frontier. Dummy levels only satisfy
        # the diagnostic hook; neither C nor L uses them. If a drop is needed,
        # use the complete state BEFORE the first drop, not the packed subset.
        snapshots = []
        ids = list(range(len(keys)))
        packed, _, stats = processor.eng.steiner_packing_harvest(
            processor.graph.copy(), sets, **PACKER, defer_policy="CL",
            operation_ids=ids, criticalities=dict.fromkeys(ids, 1), observe_drop=snapshots.append)
        if snapshots:
            active = snapshots[0]["active_routes"]
            cells = {r["operation"]: frozenset(tuple(c) for c in r["route_cells"]) for r in active}
        else:
            cells = {i: frozenset(x for x in r["sol_nodes"] if isinstance(x, tuple) and x not in sets[i])
                     for i, r in enumerate(packed) if r["success"]}
        routes = tuple(cells[i] for i in ids if i in cells)
        if len(routes) == len(keys):
            require(bool(edges("012"[:len(keys)], routes)) == bool(snapshots), "Overlap mismatch")
        rid = len(self.cache)
        if rid == 0:
            self.head_signature = digest([(i, sets[i], sorted(cells[i])) for i in sorted(cells)])
        record = dict(probe_id=rid, supports=keys, terminals=sets, stats=stats,
                      active=[dict(position=i, cells=sorted(c)) for i, c in sorted(cells.items())])
        self.writer.write((strings(record)+"\n").encode("utf-8"))
        self.cache[keys] = rid, routes
        return rid, routes


def evaluate(template, tails, index, probe, letters, heads):
    wire_for = dict(zip(letters, heads))
    wire_for.update(zip(letters.lower(), tails))
    patterns = {}
    for frontier in FRONTS:
        for items in itertools.permutations(frontier):
            order = "".join(items)
            rid, paths = probe.routes(tuple(wire_for[x] for x in order))
            patterns[order] = (rid, edges(order, paths))
    require(len(patterns) == 28, "Missing frontier order")
    scores = {}
    inherited = ["".join(next(x for x in f if x.upper() == role)
                         for role in letters if role in f.upper()) for f in FRONTS]
    for target in GOALS:
        failed = [order for order, (_, obs) in patterns.items() if obs != expected(order, target)]
        missed = [f for f in FRONTS if any(set(f) == set(s) for s in failed)]
        ordered_failures = [o for o in inherited if o in failed]
        critical_failures = [o for o in ordered_failures if set(o) in (set("abc"), set("bc"))]
        scores[target] = dict(failed_frontiers=missed, failed_orders=failed,
                              passing_orders=len(patterns)-len(failed), exact=not failed,
                              ordered_failures=ordered_failures, ordered_pass=not ordered_failures,
                              critical_failures=critical_failures)
    return dict(id=template["id"], proposal=index, tails=tails, observations=patterns,
                unrouted_orders=sum(obs == ("unrouted",) for _, obs in patterns.values()),
                targets=scores)


def screen(job):
    seq, template, trials = job
    require(tuple(template["shape"]) == (4, 4), "Only fixed 4 × 4 layouts")
    center = template["center"]
    require(center in range(3), "Unknown centre index")
    letters = ["B", "C"]
    letters.insert(center, "A")
    letters = "".join(letters)
    heads = tuple(tuple(w) for w in template["heads"])
    folder = OUT / f"template_{seq:02d}"
    folder.mkdir(exist_ok=True)
    best, failures, passed = {}, {target: Counter() for target in GOALS}, Counter()
    ordered, order_counts = {}, Counter()
    no_path = 0

    def writer(name):
        return gzip.GzipFile(str(folder / (name+".jsonl.gz")), mode="wb", mtime=0, compresslevel=2)

    with writer("probes") as records, writer("proposals") as log:
        probe = Probe(template["layout"], records)
        head_rid, head_paths = probe.routes(heads)
        require(edges(letters, head_paths) == ("AB", "AC"), f"P3 mismatch in {template['id']}")
        require(probe.head_signature == template["signature"], f"Head routing signature mismatch: {template['id']}")
        for index, tails in enumerate(trials, start=1):
            rec = evaluate(template, tails, index, probe, letters, heads)
            log.write((strings(rec)+"\n").encode("utf-8"))
            if rec["unrouted_orders"]:
                no_path += 1
            for target, scores in rec["targets"].items():
                failures[target].update(scores["failed_frontiers"])
                passed[target] += int(scores["exact"])
                if rec["unrouted_orders"]:
                    continue
                key = (len(scores["failed_frontiers"]), len(scores["failed_orders"]),
                       len(scores["critical_failures"]), index)
                proposal = dict(template, tails=tails, target=target, proposal=index,
                                template_index=seq, chain_labels=letters, **scores)
                if scores["ordered_pass"]:
                    order_counts[target] += 1
                    ordered.setdefault(target, dict(proposal, match="ordered"))
                if target not in best or key < best[target][0]:
                    best[target] = key, dict(proposal, match="exact" if scores["exact"] else "near")
            if index % 100 == 0:
                print(f"Template {seq:02d}: {index}/{len(trials)} proposals, "
                      f"{len(probe.cache)} unique probes", flush=True)
    picks = [best[g][1] for g in GOALS if g in best]
    alternatives = [ordered[g] for g in GOALS if g in ordered and not passed[g]]
    stats = dict(template_index=seq, id=template["id"], layout=template["layout"], labels=letters,
                 head_probe=head_rid, head_signature=probe.head_signature, proposals=len(trials), unrouted_proposals=no_path,
                 order_checks=28*len(trials), unique_packer_calls_including_head=len(probe.cache),
                 coverage={g: dict(exact=passed[g], rejected=len(trials)-passed[g],
                                   inherited_order_hits=order_counts[g],
                                   first_inherited_order=ordered[g]["proposal"] if g in ordered else None,
                                   failed_frontiers=dict(failures[g]),
                                   selected=best[g][1]["proposal"] if g in best else None,
                                   match=best[g][1]["match"] if g in best else "no_routable_proposal")
                           for g in GOALS})
    dump(folder / "coverage.json", stats)
    return stats, picks, alternatives


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    require(1 <= args.workers <= 8 and os.environ.get("PYTHONHASHSEED") == "0",
            "Source experiment_d/env.sh and use 1–8 workers")
    root = Path("experiment_d/runtime/harvest")
    import harvest
    require((root / "__init__.py").resolve() == Path(harvest.__file__).resolve(),
            "Use experiment_d/runtime")
    data = json.loads(SOURCE.read_text())
    require(isinstance(data, list) and data and len(data) == len({r["id"] for r in data}),
            "Expected ordered, uniquely identified P3 templates")
    jobs, rng = [], random.Random(SEED)
    for seq, tpl in enumerate(data[:TEMPLATES], start=1):
        jobs.append((seq, tpl, generate(tpl["heads"], rng)))
    OUT.mkdir(parents=True, exist_ok=True)
    manifest = dict(source=str(SOURCE), input_sha256=file_sha(SOURCE),
                    sources={str(p): file_sha(p) for p in [
                        Path("experiment_e/tail_screen.py"), Path("study/experiment.py"),
                        Path("study/identity_batch.py"), Path("plans/E_controlled_circuits_v2.md"),
                        root / "routing/scheduler.py", root / "routing/processor.py",
                        root / "layout/engine.py", root / "layout/presets.py"]},
                    seed=SEED, max_templates=TEMPLATES, proposals_per_template=LIMIT, packer=PACKER,
                    workers=args.workers, layout=[4, 4], ports=3, side="top", cooldown=1,
                    frontiers=FRONTS, order_checks_per_proposal=28, targets=GOALS,
                    parallel="no post-negotiation overlap in any frontier order",
                    serial="only b and c overlap, whenever both are present",
                    ranking=["failed_frontiers", "failed_orders", "failed_inherited_bc_abc", "proposal"],
                    ordered="first passing all eight inherited orders when no exact solution",
                    proposals=[dict(template=t["id"], sha256=digest(u)) for _, t, u in jobs])
    dump(OUT / "manifest.json", manifest)
    dump(OUT / "planned.json", [dict(template=t["id"], tails=u) for _, t, u in jobs])
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        results = list(pool.map(screen, jobs))
    records = [p for _, picks, _ in results for p in picks]
    ordered = [p for _, _, alternatives in results for p in alternatives]
    all_stats = [s for s, _, _ in results]
    require(len(all_stats) == len(jobs), "Incomplete template coverage")
    summary = dict(templates=len(jobs), ordered_fallbacks=len(ordered),
                   proposals=sum(s["proposals"] for s in all_stats),
                   order_checks=sum(s["order_checks"] for s in all_stats),
                   unique_packer_calls_including_heads=sum(s["unique_packer_calls_including_head"]
                                                          for s in all_stats),
                   exact_by_target={g: sum(p["match"] == "exact" and p["target"] == g
                                           for p in records) for g in GOALS},
                   paired_exact=sum(all(s["coverage"][g]["match"] == "exact" for g in GOALS)
                                    for s in all_stats))
    dump(OUT / "coverage.json", dict(summary, by_template=all_stats))
    dump(OUT / "selected.json", records)
    dump(OUT / "ordered.json", ordered)
    dump(OUT / "exact.json", [p for p in records if p["match"] == "exact"])
    dump(OUT / "near.json", [p for p in records if p["match"] == "near"])
    print(strings(summary), flush=True)


if __name__ == "__main__":
    main()
