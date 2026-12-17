"""Dependency information for Harvest's fixed PCB operation DAG."""


def operation_ids(op_nodes):
    """Number operation occurrences in the input DAG's operation order."""
    return {node._node_id: index for index, node in enumerate(op_nodes)}


def bottom_levels(dag, ids):
    """Return unit-duration bottom levels indexed by operation occurrence."""
    levels = {}
    for node in reversed(list(dag.topological_op_nodes())):
        successors = (ids[succ._node_id] for succ in dag.successors(node) if hasattr(succ, "op"))
        levels[ids[node._node_id]] = 1 + max((levels[succ] for succ in successors), default=0)
    return levels
