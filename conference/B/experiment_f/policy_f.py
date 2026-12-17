"""F. The only state, an integer count, is owned by one whole DAG execution."""
from policy_d import ALIASES, score_for as d_score

NEW = ("KCL-P3-1", "KCL-P3")
POLICIES = ("KCL", *NEW, "CKL", "CL", "CK")


def normalize(policy):
    policy = ALIASES.get(policy, policy)
    if policy not in POLICIES:
        raise ValueError(f"Unknown F policy {policy}")
    return policy


def score_for(policy, level, conflicts, size):
    return d_score("KCL" if policy in NEW else policy, level, conflicts, size)


def rescue(policy, count, drop_index, first, active, levels, usage, capacity):
    """Evaluate the second KCL decision on a private copy of current cell usage.

    active maps operation IDs to routing-cell sets in stable packer order.
    Return a new real choice and an audit record. No caller state is mutated.
    """
    center, leaves, second, residual = None, [], None, []
    if drop_index == 0 and capacity == 1 and len(active) == 3:
        degree = {i: sum(j != i and not x.isdisjoint(y) for j, y in active.items())
                  for i, x in active.items()}
        if sorted(degree.values()) == [1, 1, 2]:
            center = max(degree, key=degree.get)
            leaves = [i for i in active if i != center]
            if first != center:
                temp = usage.copy()
                for cell in active[first]:
                    temp[cell] -= 1
                hot = {cell for cell, n in temp.items() if n > capacity}
                residual = [[i, levels[i], len(nodes & hot), len(nodes)]
                            for i, nodes in active.items() if i != first]
                second = max(residual, key=lambda v: (-v[1], v[2], v[3]))[0]
    eligible = center is not None and second == center
    fired = eligible and (policy == "KCL-P3" or count == 0)
    after = count + int(fired)
    return (center if fired else first), dict(
        p3=center is not None, center=center, leaves=leaves, first=first, second=second,
        residual=residual, eligible=eligible, fired=fired, used_before=count > 0,
        used_after=after > 0, corrections=after,
        reason="applied" if fired else "already_used" if eligible else "ineligible")
