"""Greedy assignment followed by single-path repair.

Each timestep starts from the greedy step of ../experiment (G-CP). While an operation is still waiting and a better
choice is possible, one assigned route is lifted, the waiting operation is routed through the freed space, and the lifted
operation is routed again. A step's choice is better if it runs more operations, or as many with longer dependency chains.

The repair step and the path search follow D1 of a collaborator's study (ftqc-harvest), used here with permission. Unlike D1
there is no initial HARVEST routing and no exhaustive selection among stored routes.
"""
from __future__ import annotations

import sys
from collections import deque
from pathlib import Path
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "experiment"))
from scheduler_v2 import (  # noqa: E402
    CandidateRoute, _copy_graph, _precompute_ranked_magic_ports, _records_from_candidates, _run_gcp_step,
)

SETTING = {"searches": 64, "insert_first": False, "skip_restore": True, "p_max": 4}  # fixed before the new circuits were run


class Grid:
    """Routing cells as integers, plus the terminals through which ports and data qubits reach them."""

    def __init__(self, processor):
        self.cells = sorted(a for a in processor.graph if isinstance(a, tuple))
        index = {a: i for i, a in enumerate(self.cells)}
        self.adj = [[index[p] for p in ((x - 1, y), (x, y - 1), (x + 1, y), (x, y + 1)) if p in index] for x, y in self.cells]
        self.cell_of = {}
        for terminal, neighbours in processor.graph.items():
            if isinstance(terminal, str):
                (self.cell_of[terminal],) = [index[b] for b, _ in neighbours if isinstance(b, tuple)]
        self.index = index


class Route:
    def __init__(self, terminals, cells, edges, patches):
        self.terminals, self.cells, self.edges = list(terminals), cells, edges
        self.used = set(cells) | set(terminals) | patches


def prune(grid, terminals, cells):
    """Breadth-first tree over the given cells, reduced to the paths that reach a terminal."""
    root = grid.cell_of[terminals[0]]
    parent, queue = {root: None}, deque([root])
    while queue:
        a = queue.popleft()
        for b in grid.adj[a]:
            if b in cells and b not in parent:
                parent[b] = a
                queue.append(b)
    kept, edges = {root}, []
    for t in terminals:
        a = grid.cell_of[t]
        edges.append((t, a))
        while a not in kept:
            kept.add(a)
            edges.append((a, parent[a]))
            a = parent[a]
    return kept, edges


def search(grid, groups, patches, busy):
    """Connect one free terminal of every group without touching a busy cell, terminal or data patch."""
    if patches & busy:
        return None
    free = [[t for t in g if t not in busy and grid.cell_of[t] not in busy] for g in groups]
    if not all(free):
        return None
    port_at = {grid.cell_of[t]: t for t in free[0]}
    cells, terminals = set(), []
    for group in free[1:]:
        target = {grid.cell_of[t]: t for t in group}
        starts = cells or port_at
        parent, queue, hit = {a: None for a in starts}, deque(sorted(starts)), None
        while queue:
            a = queue.popleft()
            if a in target:
                hit = a
                break
            for b in grid.adj[a]:
                if b not in busy and b not in parent:
                    parent[b] = a
                    queue.append(b)
        if hit is None:
            return None
        a = hit
        while a is not None:
            cells.add(a)
            last, a = a, parent[a]
        if not terminals:
            terminals.append(port_at[last])
        terminals.append(target[hit])
    return Route(terminals, *prune(grid, terminals, cells), patches)


def repair(grid, needs, chain, ready, available, best, searches, insert_first, skip_restore):
    """Improve one timestep's {operation: Route}. Returns the best choice found and the number of path searches."""
    limit = min(len(ready), len(available))
    ceiling = (limit, sum(sorted((chain[k] for k in ready), reverse=True)[:limit]))
    done = 0

    def score(choice):
        return len(choice), sum(chain[k] for k in choice)

    def groups(k):
        return [available] + [terminals for _, terminals in needs[k]]

    def find(k, others):
        nonlocal done
        done += 1
        busy = set().union(*(r.used for r in others.values())) if others else set()
        return search(grid, groups(k), {p for p, _ in needs[k]}, busy)

    def keep(choice):
        nonlocal best
        if score(choice) > score(best):
            best = dict(choice)

    def waiting():
        return sorted(set(ready) - set(best), key=lambda k: (-chain[k], k))

    def insert():
        for k in waiting():
            if done >= searches or len(best) >= limit:
                break
            route = find(k, best)
            if route is not None:
                keep({**best, k: route})

    if searches <= 0 or score(best) >= ceiling:
        return best, 0
    if insert_first:
        insert()
    for k in waiting():
        if done >= searches or score(best) >= ceiling:
            break
        if k in best or not best:
            continue
        start = dict(best)
        full = len(start) >= limit
        if full and chain[k] <= min(chain[t] for t in start):
            continue
        reach = {v for g in groups(k) for t in g for v in (t, grid.cell_of[t])} | {p for p, _ in needs[k]}
        for lifted in sorted(start, key=lambda t: (-len(reach & start[t].used), chain[t], t)):
            no_restore = full and skip_restore  # every port is taken, so the lifted operation cannot return
            if no_restore and chain[k] <= chain[lifted]:
                continue
            if done + (1 if no_restore else 2) > searches:
                break
            trial = {t: r for t, r in start.items() if t != lifted}
            route = find(k, trial)
            if route is None:
                continue
            trial[k] = route
            keep(trial)
            if no_restore:
                continue
            route = find(lifted, trial)
            if route is not None:
                trial[lifted] = route
                keep(trial)
    if not insert_first:
        insert()
    return best, done


def run_combined(dep, processor, searches=64, insert_first=False, skip_restore=True, p_max=4):
    """Schedule a whole circuit. Returns (records for verify_schedule, statistics)."""
    t0 = perf_counter()
    factory, grid = processor.magic_source, Grid(processor)
    needs = []  # per operation: (data patch, terminals that expose the required boundary)
    for op in dep.ops:
        qubits = [dep.dag.find_bit(q).index for q in op.node.qargs]
        entry = []
        for q in qubits:
            axis = processor._get_port_type_for_pauli_gate(op.node, q, qubits)
            entry += [(f"q_{q}", processor.ports_by_patch[f"q_{q}"][a]) for a in ("X", "Z") if axis in ("Y", a)]
        needs.append(entry)
    ranked, base = _precompute_ranked_magic_ports(dep, processor), _copy_graph(processor.graph)
    missing = [len(p) for p in dep.preds]
    ready = {i for i, m in enumerate(missing) if not m}
    plan, step, left, total = [], 0, dep.num_ops, 0
    while left:
        factory.tick()
        processor.used_magic_terminals = set()
        available = list(factory.get_ready_terminals())
        if not available:
            factory.record_wait_cycle()
            step += 1
            continue
        waiting = sorted(ready)
        greedy, _ = _run_gcp_step(processor, dep, [dep.ops[i] for i in waiting], available, ranked, base, p_max)
        choice = {}
        for c in greedy:
            code = lambda v: grid.index[v] if isinstance(v, tuple) else v  # noqa: E731
            choice[c.op_id] = Route(c.all_terminals, {code(v) for v in c.rnodes}, [(code(a), code(b)) for a, b in c.sol_edges],
                                    {p for p, _ in needs[c.op_id]})
        choice, used = repair(grid, needs, dep.cp, waiting, available, choice, searches, insert_first, skip_restore)
        total += used
        for i in choice:
            if not factory.consume(choice[i].terminals[0]):
                raise RuntimeError(f"port {choice[i].terminals[0]} is not ready")
        for i in choice:
            ready.remove(i)
            for j in dep.succs[i]:
                missing[j] -= 1
                if not missing[j]:
                    ready.add(j)
        plan.append((step, choice))
        left -= len(choice)
        step += 1
    seconds = perf_counter() - t0
    records = []
    for t, choice in plan:
        chosen = []
        for i in sorted(choice):
            r = choice[i]
            decode = lambda v: grid.cells[v] if isinstance(v, int) else v  # noqa: E731
            cells = frozenset(grid.cells[c] for c in r.cells)
            chosen.append(CandidateRoute(i, r.terminals[0], tuple(r.terminals[1:]), tuple(r.terminals), cells | set(r.terminals),
                                         frozenset((decode(a), decode(b)) for a, b in r.edges), cells, 1))
        records += _records_from_candidates(chosen, dep, processor, t)
    return records, {"makespan": step, "total_sec": round(seconds, 6), "searches": total}
