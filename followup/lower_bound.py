"""A number of timesteps that no scheduler can beat under this study's cost model.

An operation at position a of its longest incoming chain cannot run before timestep a. If the longest chain starting at it has
b operations, it cannot run after timestep T-b+1. All operations with positions >= a and >= b therefore share T-a-b+2 timesteps,
and in W timesteps M ports with refill interval mu serve at most M*ceil(W/mu) of them. The bound is the largest T this forces.
It ignores route conflicts and qubit sharing beyond the dependency graph, so it can be lower than the true optimum.
"""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "experiment"))


def positions(dep):
    before = [1] * dep.num_ops
    for i in range(dep.num_ops):  # predecessors always have smaller ids
        for p in dep.preds[i]:
            assert p < i
            before[i] = max(before[i], before[p] + 1)
    return np.array(before), np.array(dep.cp)


def lower_bound(before, after, ports, mu):
    count = np.zeros((before.max() + 2, after.max() + 2), int)
    np.add.at(count, (before, after), 1)
    at_least = count[::-1, ::-1].cumsum(0).cumsum(1)[::-1, ::-1]
    a, b = np.nonzero(at_least)
    keep = (a > 0) & (b > 0)
    a, b = a[keep], b[keep]
    return int((a + b - 1 + mu * ((at_least[a, b] - 1) // ports)).max())
