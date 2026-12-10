"""Facility network: ways are split at shared nodes and endpoints into edges; edges form an undirected graph."""
from collections import Counter
from dataclasses import dataclass, field
from typing import List, Optional

import networkx as nx
from shapely.geometry import LineString


@dataclass
class Facility:
    facility_no: int
    category: str
    side: Optional[str]
    protection: Optional[str]
    in_length: bool
    reason: str = ""
    tags: dict = field(default_factory=dict)


@dataclass
class Way:
    way_id: int
    nodes: List[int]
    xy: List[tuple]
    facilities: List[Facility]


@dataclass
class Edge:
    edge_id: str
    way_id: int
    start_node: int
    end_node: int
    line: LineString
    length: float
    core_length: float
    facilities: List[Facility]
    component: Optional[int] = None

    def facility_core_m(self):
        return self.core_length * sum(f.in_length for f in self.facilities)


def build_edges(ways, core):
    """Split every way at nodes shared with another way and at its endpoints. Returns (edges, node_xy)."""
    use = Counter()
    for w in ways:
        for n in set(w.nodes):
            use[n] += 1
    edges, node_xy = [], {}
    for w in ways:
        if len(w.nodes) < 2 or len(w.nodes) != len(w.xy):
            continue
        cuts = [0] + [i for i in range(1, len(w.nodes) - 1) if use[w.nodes[i]] > 1] + [len(w.nodes) - 1]
        for a, b in zip(cuts, cuts[1:]):
            line = LineString(w.xy[a:b + 1])
            if line.length == 0:
                continue
            node_xy[w.nodes[a]], node_xy[w.nodes[b]] = w.xy[a], w.xy[b]
            edges.append(Edge(f"{w.way_id}:{a}", w.way_id, w.nodes[a], w.nodes[b], line, line.length,
                              line.intersection(core).length, w.facilities))
    return edges, node_xy


def build_graph(edges, core_only=False):
    g = nx.Graph()
    for e in edges:
        if core_only and e.core_length == 0:
            continue
        g.add_edge(e.start_node, e.end_node)
    return g


def label_components(edges, graph):
    """Number components 1.. by core facility length, largest first. Sets edge.component; returns {id: core_km}."""
    comp_of = {}
    for i, nodes in enumerate(nx.connected_components(graph)):
        for n in nodes:
            comp_of[n] = i
    length = Counter()
    for e in edges:
        if e.start_node in comp_of:
            length[comp_of[e.start_node]] += e.facility_core_m()
    order = sorted(set(comp_of.values()), key=lambda c: (-length[c], c))
    rank = {c: r + 1 for r, c in enumerate(order)}
    for e in edges:
        e.component = rank.get(comp_of.get(e.start_node))
    return {rank[c]: length[c] / 1000 for c in order}
