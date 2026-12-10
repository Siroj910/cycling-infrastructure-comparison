"""Indicators from the facility network: density, protection, connectivity, continuity (proposal section 4C)."""
from dataclasses import dataclass
from statistics import median
from typing import Callable, Optional

import numpy as np
import networkx as nx

from . import config as C
from .classify import classify
from .network import label_components


@dataclass
class Record:
    edge_idx: int
    way_id: int
    facility_no: int
    category: str
    side: Optional[str]
    protection: Optional[str]
    tags: dict


def records(edges):
    return [Record(i, e.way_id, f.facility_no, f.category, f.side, f.protection, f.tags)
            for i, e in enumerate(edges) for f in e.facilities if f.in_length]


def edge_cell_lengths(edges, area, size=C.CELL_M):
    """Per edge: {cell_id: metres inside that cell}. A line on a shared border goes to the lowest cell id."""
    n, core = area.cells_per_side(size), area.core
    out = []
    for e in edges:
        piece = e.line.intersection(core) if e.core_length else None
        if piece is None or piece.is_empty:
            out.append({})
            continue
        cells = area.cell_ids_for_bounds(piece.bounds, size)
        if len(cells) == 1:
            out.append({cells[0]: piece.length})
            continue
        lengths, remaining = {}, piece
        for cid in cells:
            box = area.cell_box(cid, size)
            part = remaining.intersection(box)
            if part.length > 0:
                lengths[cid] = lengths.get(cid, 0) + part.length
                remaining = remaining.difference(box)
            if remaining.is_empty:
                break
        out.append(lengths)
    return out


def strict_protection(rec):
    facs = classify(rec.tags, strict=True)
    return facs[rec.facility_no].protection if rec.facility_no < len(facs) else rec.protection


VARIANTS = {
    "primary": {},
    "strict_reading": {"protection_of": strict_protection},
    "two_sides_for_unsided_tags": {"weight": lambda r: 2 if r.side == "unknown" and r.category in ("road_lane", "road_track") else 1},
    "without_shared_paths": {"keep": lambda r: r.category != "shared_path"},
    "without_cycle_streets": {"keep": lambda r: r.category != "cycle_street"},
}


def cell_arrays(recs, cell_len, area, size=C.CELL_M, protection_of=None, weight=None, keep=None):
    """Facility length in km per cell, split P/U/X, plus crossing length."""
    n = area.cells_per_side(size) ** 2
    arr = {k: np.zeros(n) for k in ("P", "U", "X", "crossing")}
    for r in recs:
        if keep and not keep(r):
            continue
        prot = protection_of(r) if protection_of else r.protection
        w = weight(r) if weight else 1
        for cid, m in cell_len[r.edge_idx].items():
            arr[prot][cid] += m * w / 1000
            if r.category == "crossing":
                arr["crossing"][cid] += m * w / 1000
    arr["L"] = arr["P"] + arr["U"] + arr["X"]
    return arr


def _pct(a, b):
    return None if not b else 100 * a / b


def summary(arr, size=C.CELL_M, window_km2=64.0):
    P, U, X, L, crossing = (arr[k].sum() for k in ("P", "U", "X", "L", "crossing"))
    cell_km2 = size ** 2 / 1e6
    dens = arr["L"] / cell_km2
    q1, q3 = np.percentile(dens, [25, 75])
    return {
        "L_km": L, "P_km": P, "U_km": U, "X_km": X, "crossing_km": crossing,
        "window_density_km_per_km2": L / window_km2,
        "cell_density_mean": float(dens.mean()), "cell_density_median": float(median(dens)),
        "cell_density_iqr": float(q3 - q1), "zero_cells": int((arr["L"] == 0).sum()), "cells": len(dens),
        "protected_ratio_pct": _pct(P, P + U),
        "unknown_share_pct": _pct(X, L),
        "protected_bounds_pct": [_pct(P, L), _pct(P + X, L)],
        "known_share_pct": _pct(P + U, L),
        "crossing_share_pct": _pct(crossing, L),
        "protected_ratio_excl_crossings_pct": _pct(P, P + U - crossing),
    }


def connectivity(edges, graph, area):
    """Share of core facility length in the largest component (largest by core facility length), and components."""
    comps = label_components(edges, graph)
    total = sum(comps.values())
    return {"connectivity_pct": _pct(comps[1], total) if comps else None,
            "component_count": len(comps),
            "components_core_km": {str(k): round(v, 4) for k, v in list(comps.items())[:10]}}


def continuity(graph, node_xy, area, boundary_m=50.0):
    """Structural dead-end rate: core nodes with degree != 2 that have exactly one distinct neighbour."""
    structural = dead = excluded = 0
    for node in graph.nodes:
        x, y = node_xy[node]
        if not area.in_core(x, y):
            continue
        if area.distance_to_context_edge(x, y) < boundary_m:
            excluded += 1
            continue
        deg = graph.degree(node) - (2 if graph.has_edge(node, node) else 0)
        if deg != 2:
            structural += 1
            dead += deg == 1
    return {"structural_nodes": structural, "dead_ends": dead, "dead_end_rate_pct": _pct(dead, structural),
            "nodes_excluded_near_boundary": excluded}
