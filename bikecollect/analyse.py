"""Run the approved analysis on the latest valid pair and write results, figures and database rows.

Usage:  python -m bikecollect.analyse [--run RUN_ID] [--db PATH] [--out results] [--no-figures]
"""
import argparse, hashlib, json, os, subprocess, sys
from datetime import datetime, timezone

import numpy as np

from . import config as C, db as D, gaps as G, metrics as M, network as N, stats as S
from .grid import Area
from .query import latest_valid_run

CITY_ORDER = ("Amsterdam", "Copenhagen")
SIZES = {"500m": 500, "1km": 1000, "2km": 2000}
METHOD_VERSION = "cp3-1"


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load_ways(conn, snapshot_id, area):
    rows = conn.execute("""SELECT osm_way_id, facility_no, category, side, protection, in_length, reason, tags_json,
                           nodes_json, geometry_json FROM analysis_features WHERE snapshot_id = ?
                           ORDER BY osm_way_id, facility_no""", (snapshot_id,)).fetchall()
    ways = {}
    for r in rows:
        fac = N.Facility(r["facility_no"], r["category"], r["side"], r["protection"], bool(r["in_length"]),
                         r["reason"], json.loads(r["tags_json"]))
        if r["osm_way_id"] not in ways:
            ways[r["osm_way_id"]] = N.Way(r["osm_way_id"], json.loads(r["nodes_json"]),
                                          area.to_metric(json.loads(r["geometry_json"])), [])
        ways[r["osm_way_id"]].facilities.append(fac)
    return list(ways.values())


def city_snapshots(conn, run_id):
    rows = conn.execute("SELECT city, snapshot_id FROM snapshots WHERE run_id = ? AND pair_valid = 1", (run_id,)).fetchall()
    return {r["city"]: r["snapshot_id"] for r in rows}


def analyse_city(conn, city, snapshot_id):
    area = Area.for_city(city)
    ways = load_ways(conn, snapshot_id, area)
    edges, node_xy = N.build_edges(ways, area.core)
    recs = M.records(edges)
    graph = N.build_graph(edges)
    result = {"snapshot_id": snapshot_id, "ways": len(ways), "edges": len(edges), "nodes": len(node_xy),
              "boundary_hash": area.boundary_hash()}
    cell_len = {name: M.edge_cell_lengths(edges, area, size) for name, size in SIZES.items()}
    arrays = {}
    for variant, kw in M.VARIANTS.items():
        arrays[variant] = M.cell_arrays(recs, cell_len["1km"], area, 1000, **kw)
    result["variants"] = {v: M.summary(a) for v, a in arrays.items()}
    result["grids"] = {name: M.summary(M.cell_arrays(recs, cell_len[name], area, size), size)
                       for name, size in SIZES.items() if name != "1km"}
    result["grids"]["1km"] = result["variants"]["primary"]
    core_len = sum(e.facility_core_m() for e in edges) / 1000
    result["reconciliation_rel_error"] = abs(arrays["primary"]["L"].sum() - core_len) / core_len if core_len else None
    conn_primary = M.connectivity(edges, graph, area)
    cont = M.continuity(graph, node_xy, area)
    g_core = N.build_graph(edges, core_only=True)
    conn_core = M.connectivity(edges, g_core, area)
    M.connectivity(edges, graph, area)  # leave primary component labels on the edges
    result["indicators"] = {**conn_primary, **cont, "connectivity_core_only_pct": conn_core["connectivity_pct"]}
    result["routing_link_km"] = sum(e.core_length for e in edges for f in e.facilities if f.category == "routing_link") / 1000
    return result, {"area": area, "edges": edges, "graph": graph, "node_xy": node_xy, "arrays": arrays, "cell_len": cell_len}


def ordering(a, c):
    return None if a is None or c is None else ("Copenhagen > Amsterdam" if c > a else "Amsterdam > Copenhagen" if a > c else "equal")


def analyse_pair(conn, run_id):
    snaps = city_snapshots(conn, run_id)
    if set(snaps) != set(CITY_ORDER):
        raise LookupError(f"run {run_id} has no valid snapshot for both cities")
    res, work = {}, {}
    for city in CITY_ORDER:
        res[city], work[city] = analyse_city(conn, city, snaps[city])
    da, dc = (work[c]["arrays"]["primary"]["L"] / 1.0 for c in CITY_ORDER)
    out = {"run_id": run_id, "method_version": METHOD_VERSION, "created_utc": now(), "cities": res}
    out["comparison"] = {
        "window_density": {c: res[c]["variants"]["primary"]["window_density_km_per_km2"] for c in CITY_ORDER},
        "density_difference_c_minus_a": res["Copenhagen"]["variants"]["primary"]["window_density_km_per_km2"]
        - res["Amsterdam"]["variants"]["primary"]["window_density_km_per_km2"]}
    w = S.queen_weights(8, 2)
    out["spatial_error"] = S.spatial_error_analysis(da, dc, w)
    out["moran_per_city"] = S.per_city_moran(da, dc, S.queen_weights(8, 1))
    rows = {}
    for v in M.VARIANTS:
        a, c = (res[x]["variants"][v] for x in CITY_ORDER)
        rows[v] = {"density_order": ordering(a["window_density_km_per_km2"], c["window_density_km_per_km2"]),
                   "protection_order": ordering(a["protected_ratio_pct"], c["protected_ratio_pct"]),
                   "density_diff": c["window_density_km_per_km2"] - a["window_density_km_per_km2"],
                   "protection_diff_pp": None if a["protected_ratio_pct"] is None or c["protected_ratio_pct"] is None
                   else c["protected_ratio_pct"] - a["protected_ratio_pct"]}
    for g in ("500m", "2km"):
        a, c = (res[x]["grids"][g] for x in CITY_ORDER)
        rows[f"grid_{g}"] = {"density_order": ordering(a["cell_density_median"], c["cell_density_median"]),
                             "density_diff": c["cell_density_mean"] - a["cell_density_mean"],
                             "median_diff": c["cell_density_median"] - a["cell_density_median"],
                             "zero_cells": [a["zero_cells"], c["zero_cells"]], "cells": a["cells"]}
    rows["strict_reading"]["known_share_pct"] = [res[x]["variants"]["strict_reading"]["known_share_pct"] for x in CITY_ORDER]
    a, c = (res[x]["indicators"] for x in CITY_ORDER)
    rows["core_only_connectivity"] = {"connectivity_pct": [a["connectivity_core_only_pct"], c["connectivity_core_only_pct"]]}
    out["sensitivity"] = rows
    out["ordering_robust"] = {k: len({r[k] for r in rows.values() if k in r}) == 1 for k in ("density_order", "protection_order")}
    return out, work


def earlier_pairs(conn, primary_run):
    out = []
    for r in conn.execute("""SELECT run_id FROM provenance WHERE pair_valid = 1 AND run_id <> ? ORDER BY started_utc""", (primary_run,)):
        row = {"run_id": r[0]}
        for city, snap in city_snapshots(conn, r[0]).items():
            area = Area.for_city(city)
            edges, _ = N.build_edges(load_ways(conn, snap, area), area.core)
            s = M.summary(M.cell_arrays(M.records(edges), M.edge_cell_lengths(edges, area), area))
            row[city] = {k: s[k] for k in ("L_km", "window_density_km_per_km2", "protected_ratio_pct")}
        out.append(row)
    return out


def git_commit():
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
    except Exception:
        return None


def persist(conn, res, work):
    """Write network, facilities and cell metrics for each city snapshot. Idempotent for the same inputs."""
    config_hash = hashlib.sha256(json.dumps({"v": METHOD_VERSION, "cell": C.CELL_M, "core": C.CORE_HALF_M,
                                             "context": C.CONTEXT_HALF_M}, sort_keys=True).encode()).hexdigest()
    ids = {}
    for city in CITY_ORDER:
        snap = res["cities"][city]["snapshot_id"]
        pid = f"{snap}_p_{config_hash[:8]}"
        ids[city] = pid
        w = work[city]
        area, edges, graph = w["area"], w["edges"], w["graph"]
        if conn.execute("SELECT 1 FROM processing_runs WHERE run_id = ?", (pid,)).fetchone():
            save_derived(conn, pid, res["cities"][city], w)
            continue
        with conn:
            conn.execute("INSERT INTO processing_runs VALUES (?, ?, ?, ?, ?, 'complete')", (pid, snap, git_commit(), config_hash, now()))
            conn.executemany("INSERT INTO network_nodes VALUES (?, ?, ?, ?, ?, ?, ?)",
                             [(pid, n, x, y, int(area.in_core(x, y)), int(area.distance_to_context_edge(x, y) < 50),
                               graph.degree(n)) for n, (x, y) in w["node_xy"].items()])
            conn.executemany("INSERT INTO network_edges VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                             [(pid, e.edge_id, e.start_node, e.end_node, e.length, e.core_length, e.way_id, e.component,
                               json.dumps([[round(x, 2), round(y, 2)] for x, y in e.line.coords])) for e in edges])
            conn.executemany("INSERT INTO edge_facilities VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                             [(pid, e.edge_id, f.facility_no, f.side, f.category, f.protection, int(f.in_length),
                               e.length if f.in_length else 0.0, f.reason) for e in edges for f in e.facilities])
            conn.executemany("INSERT INTO edge_sources VALUES (?, ?, ?, ?, ?)",
                             [(pid, e.edge_id, snap, e.way_id, f.facility_no) for e in edges for f in e.facilities])
            a = w["arrays"]["primary"]
            conn.executemany("INSERT INTO cell_metrics VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                             [(pid, i, float(a["L"][i]), float(a["P"][i]), float(a["U"][i]), float(a["X"][i]),
                               float(a["L"][i]), METHOD_VERSION) for i in range(len(a["L"]))])
        save_derived(conn, pid, res["cities"][city], w)
    return ids


def save_derived(conn, pid, city_res, w):
    """Store the indicator row and the candidate gaps for one processing run. Safe to repeat."""
    p, ind = city_res["variants"]["primary"], city_res["indicators"]
    with conn:
        conn.execute("INSERT OR REPLACE INTO city_indicators VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                     (pid, p["L_km"], p["P_km"], p["U_km"], p["X_km"], p["window_density_km_per_km2"],
                      p["protected_ratio_pct"], p["unknown_share_pct"], ind["connectivity_pct"], ind["component_count"],
                      ind["structural_nodes"], ind["dead_ends"], ind["dead_end_rate_pct"]))
    cands, controls = G.find_candidates(w["edges"], w["graph"], w["node_xy"], w["area"], pid)
    G.save_candidates(conn, pid, cands, controls)


def to_jsonable(o):
    if isinstance(o, dict):
        return {str(k): to_jsonable(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [to_jsonable(v) for v in o]
    if isinstance(o, (np.floating, np.integer)):
        return o.item()
    if isinstance(o, float):
        return round(o, 6)
    return o


def main(argv=None):
    ap = argparse.ArgumentParser(description="Analyse the latest valid pair.")
    ap.add_argument("--run")
    ap.add_argument("--db", default=D.DEFAULT_DB)
    ap.add_argument("--out", default="results")
    ap.add_argument("--no-figures", action="store_true")
    args = ap.parse_args(argv)
    conn = D.connect(args.db)
    run_id = args.run or latest_valid_run(conn)
    if run_id is None:
        print("no valid pair in the database yet")
        return 1
    res, work = analyse_pair(conn, run_id)
    res["earlier_pairs"] = earlier_pairs(conn, run_id)
    res["processing_runs"] = persist(conn, res, work)
    os.makedirs(args.out, exist_ok=True)
    path = os.path.join(args.out, f"analysis_{run_id}.json")
    with open(path, "w") as fh:
        json.dump(to_jsonable(res), fh, indent=1, sort_keys=True)
    if not args.no_figures:
        from . import plots
        plots.make_all(res, work, os.path.join(args.out, "figures"))
    se = res["spatial_error"]
    print(f"run {run_id}: density A {res['comparison']['window_density']['Amsterdam']:.3f} / "
          f"C {res['comparison']['window_density']['Copenhagen']:.3f} km/km2; confirmatory={se['confirmatory']}; {se.get('decision','')}")
    print(f"written {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
