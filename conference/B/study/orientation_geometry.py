"""Inventory the two Harvest layout orientations and check against the recorded A1 maps."""
from collections import Counter
from pathlib import Path
from statistics import mean

from analyze import write_csv
from batch import write_json
from expanded_inputs import SHAPES
from experiment import digest, file_sha
from harvest.layout.presets import (
    nxm_fixed_magic_count_layout_single_qubits,
    nxm_fixed_magic_count_layout_single_qubits_large_spacing,
)
from harvest.routing.processor import DAGProcessor
from verify_replay import check, read


WIDTHS = (12, 16, 20, 24, 32, 40)
PRESETS = {
    "compact": (2, nxm_fixed_magic_count_layout_single_qubits),
    "spaced": (3, nxm_fixed_magic_count_layout_single_qubits_large_spacing),
}


def inspect_graph(graph, magic_ports):
    """Count unique undirected edges and cells in data/magic-connected components."""
    directed = Counter((u, v, weight) for u, adj in graph.items() for v, weight in adj)
    check(all(u != v and count == 1 and directed[v, u, weight] == 1
              for (u, v, weight), count in directed.items()), "Asymmetric or repeated weighted edge")
    index = {u: i for i, u in enumerate(graph)}
    edges = [[u, v, w] for (u, v, w) in directed if index[u] < index[v]]
    cell_edges = sum(isinstance(u, tuple) and isinstance(v, tuple) for u, v, w in edges)
    terminal_edges = sum(isinstance(u, str) != isinstance(v, str) for u, v, w in edges)
    check(cell_edges + terminal_edges == len(edges), "Unexpected terminal-to-terminal edge")
    check(2 * len(edges) == len(directed), "Edge count")
    cells = sorted(u for u in graph if isinstance(u, tuple))
    terminals = set(graph) - set(cells)
    check(all(isinstance(t, str) for t in terminals) and set(magic_ports) <= terminals,
          "Unexpected graph node")
    visited = set()
    groups = []
    accessible = []
    for start in graph:
        if start in visited:
            continue
        group = {start}
        todo = [start]
        while todo:
            u = todo.pop()
            for v, _ in graph[u]:
                if v not in group:
                    todo.append(v)
                    group.add(v)
        visited.update(group)
        comp_cells = sorted(u for u in group if isinstance(u, tuple))
        data = sorted(group.intersection(terminals) - set(magic_ports))
        magic = sorted(group.intersection(magic_ports))
        groups.append(dict(vertices=len(group), routing_cells=len(comp_cells),
                           data_terminals=len(data), magic_ports=len(magic),
                           data_terminal_ids=data, magic_port_ids=magic))
        if data and magic:
            accessible.extend(comp_cells)
    check(len(visited) == len(graph), "Component coverage")
    return dict(vertices=len(graph), terminals=len(terminals), edges=len(edges),
                cell_edges=cell_edges, cell_terminal_edges=terminal_edges, weighted_edges=edges,
                routing_cells=len(cells), routing_cell_coordinates=cells, components=groups,
                accessible_cells=len(accessible), accessible_coordinates=sorted(accessible))


def geometry(n_qubits, preset, orientation):
    spacing, builder = PRESETS[preset]
    nx, ny = SHAPES[n_qubits]
    check(orientation in ("O", "T"), "Unknown orientation")
    if orientation == "T":
        nx, ny = ny, nx
    eng = builder(nx, ny, 3, side="top")
    proc = DAGProcessor(nx, ny, layout_engine=eng)
    graph = proc.graph
    ports = list(proc.magic_terminals)
    check(len(ports) == len(set(ports)) == 3, "Invalid port count")
    pos = {t: list(proc.pos[t]) for t in graph if isinstance(t, str)}
    patch_data = {}
    for name, patch in eng.patches.items():
        active = {t for group in proc.ports_by_patch[name].values() for t in group}
        check(active == {p.node_id for p in patch.ports}, f"Disconnected terminal on {name}")
        patch_data[name] = dict(kind=patch.kind, cells=[list(c) for c in sorted(patch.cells)],
             terminals=[dict(id=p.node_id, type=p.port_type, side=p.side, anchors=list(p.anchors),
                             position=pos[p.node_id]) for p in patch.ports])
    ingress = {p: [list(u) for u, _ in graph[p]] for p in ports}
    for port in ports:
        patch = eng.patches[proc.patch_used_by_port[port]]
        check(patch.kind == "magic" and len(patch.cells) == 1, "Magic port patch")
        x, y = next(iter(patch.cells))
        check(y == 0 and ingress[port] == [[x, 1]], "Top port accessibility")
    mapping = [patch_data[f"q_{i}"]["cells"] for i in range(n_qubits)]
    expected = [[[2 + spacing * (i // ny), 2 + spacing * (i % ny)]] for i in range(n_qubits)]
    check(mapping == expected and len(eng.patches) == n_qubits + 3, "Logical qubit mapping")
    check(all(patch_data[f"q_{i}"]["kind"] == "data_1cell" for i in range(n_qubits)), "Data patch types")
    centers = [[x + .5, y + .5] for [(x, y)] in mapping]
    nearest = []
    for i, (x, y) in enumerate(centers):
        ds = {t: round(abs(x - pos[t][0]) + abs(y - pos[t][1]), 10) for t in ports}
        near = min(ds.values())
        nearest.append(dict(qubit=i, center=[x, y], distances=ds, distance=near,
                            nearest_ports=[t for t in ports if ds[t] == near]))
    pp = [pos[t] for t in ports]
    gaps = [abs(left[0] - right[0]) for left, right in zip(sorted(pp), sorted(pp)[1:])]
    part = inspect_graph(graph, ports)
    check(part["accessible_cells"] > 0 and
          all(c["magic_ports"] > 0 for c in part["components"] if c["data_terminals"]),
          "Unroutable data component")
    check(all(eng.is_free(c) for c in part["routing_cell_coordinates"]), "Occupied cell in routing graph")
    blocked = [list(c) for c, value in sorted(eng.occ.items()) if value == "BLOCKED"]
    shape = [nx, ny]
    record = dict(n_qubits=n_qubits, preset=preset, orientation=orientation, shape=shape,
                  n=nx, m=ny, spacing=spacing, width=eng.W, height=eng.H, area=eng.W*eng.H,
                  side="top", graph_sha256=digest(list(graph.items())), mapping=mapping,
                  mapping_sha256=digest(mapping), magic_terminals=ports, magic_port_positions=pp,
                  ingress=ingress, positions=pos, patch_data=patch_data, blocked=blocked,
                  x_port_gaps=gaps, nearest=nearest, min_distance=min(r["distance"] for r in nearest),
                  mean_distance=mean(r["distance"] for r in nearest),
                  max_distance=max(r["distance"] for r in nearest), **part)
    record["ports_sha256"] = digest([ports, pp, ingress])
    record["geometry_sha256"] = digest({k: v for k, v in record.items() if k != "orientation"})
    return record


def build(root):
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    layouts = {}
    for width in WIDTHS:
        for preset in PRESETS:
            o, t = [geometry(width, preset, d) for d in ("O", "T")]
            check(o["width"] == t["height"] and o["height"] == t["width"] and o["area"] == t["area"],
                  "Transposed grid extent")
            check((o["geometry_sha256"] == t["geometry_sha256"]) == (width == 16),
                  "Square or rectangular geometry mismatch")
            for rec in (o, t):
                layouts[f"{width}-{preset}-{rec['orientation']}"] = rec
    a = read(Path("results/followup/A/manifest.json"))
    matches = Counter()
    for c in a["cases"]:
        rec = layouts[f"{c['width']}-{c['layout']}-O"]
        details = c["identity"]["layout_details"]
        check(c["shape"] == rec["shape"], "Shape differs from A1 original")
        check(all(rec[k] == details[k] for k in ("width", "height", "area", "mapping", "magic_terminals",
                                                 "magic_port_positions", "graph_sha256")),
              "Original geometry differs from A1")
        matches[c["width"]] += 1
    square = {c["instance"] for c in a["cases"] if c["family"] in ("qft","qaoa") and c["width"] == 16}
    check(len(square) == 21 and sum(matches.values()) == 1056, "Baseline coverage")
    scalar = ("n_qubits", "preset", "orientation", "n", "m", "spacing", "width", "height", "area",
              "vertices", "terminals", "edges", "cell_edges", "cell_terminal_edges", "routing_cells",
              "accessible_cells", "min_distance", "mean_distance", "max_distance",
              "graph_sha256", "mapping_sha256", "ports_sha256", "geometry_sha256")
    write_json(root/"layout_map.json", {"layouts": layouts})
    write_csv(root/"layout_resources.csv", [
        {**{k:r[k] for k in scalar}, "component_count":len(r["components"]), "blocked_cells":len(r["blocked"]),
         "left_gap":r["x_port_gaps"][0], "right_gap":r["x_port_gaps"][1]} for r in layouts.values()])
    write_json(root/"geometry_check.json",dict(passed=True, layouts=len(layouts), reference_manifest=a["manifest_id"],
                a1_cases_matched=sum(matches.values()), a1_case_counts_by_width=matches,
                square_reference_instances=sorted(square), square_identical_presets=list(PRESETS),
                rectangular_layout_pairs=10, csv_sha256=file_sha(root/"layout_resources.csv"),
                map_sha256=file_sha(root/"layout_map.json"), implementation_sha256=file_sha(Path(__file__))))
    return layouts


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("results/followup/C"))
    print("Verified layouts",len(build(parser.parse_args().root)))
