"""The six assessed queries and record retrieval over the local database (proposal section 4D).

Usage:  python -m bikecollect.query list
        python -m bikecollect.query <query_name> [--run RUN_ID] [--db PATH]
        python -m bikecollect.query save [--run RUN_ID] [--out results/queries]
        python -m bikecollect.query record <snapshot_id> <osm_way_id> [--db PATH]

Queries use the latest valid pair unless --run is given. Each saved output names its processing runs.
"""
import argparse, json, os, sys

from . import db as D

LATEST_VALID_RUN = "SELECT run_id FROM provenance WHERE pair_valid = 1 ORDER BY started_utc DESC LIMIT 1"

PR_JOIN = """JOIN processing_runs pr ON pr.run_id = {t}.run_id JOIN snapshots s ON s.snapshot_id = pr.snapshot_id"""

QUERIES = {
    "indicators": ("1. The four indicators for both cities in the selected paired snapshot", True, f"""
        SELECT s.city, ROUND(ci.length_km, 2) AS length_km, ROUND(ci.density_km_per_km2, 3) AS density_km_per_km2,
               ROUND(ci.protected_ratio_pct, 1) AS protected_ratio_pct, ROUND(ci.unknown_share_pct, 2) AS unknown_share_pct,
               ROUND(ci.connectivity_pct, 1) AS connectivity_pct, ci.component_count,
               ROUND(ci.dead_end_rate_pct, 1) AS dead_end_rate_pct
        FROM city_indicators ci {PR_JOIN.format(t='ci')}
        WHERE s.run_id = :run_id AND s.pair_valid = 1 ORDER BY s.city"""),
    "cell_protection": ("2. Protection share, bounds and unknown coverage per 1 km cell", True, f"""
        SELECT s.city, cm.cell_id, ROUND(cm.length_km, 3) AS length_km,
               CASE WHEN cm.protected_km + cm.unprotected_km > 0
                    THEN ROUND(100.0 * cm.protected_km / (cm.protected_km + cm.unprotected_km), 1) END AS protected_ratio_pct,
               CASE WHEN cm.length_km > 0 THEN ROUND(100.0 * cm.protected_km / cm.length_km, 1) END AS bound_low_pct,
               CASE WHEN cm.length_km > 0 THEN ROUND(100.0 * (cm.protected_km + cm.unknown_km) / cm.length_km, 1) END AS bound_high_pct,
               CASE WHEN cm.length_km > 0 THEN ROUND(100.0 * cm.unknown_km / cm.length_km, 2) END AS unknown_pct
        FROM cell_metrics cm {PR_JOIN.format(t='cm')}
        WHERE s.run_id = :run_id AND s.pair_valid = 1 ORDER BY s.city, cm.cell_id"""),
    "components": ("3. Disconnected components by core facility length", True, f"""
        SELECT s.city, e.component_id, COUNT(DISTINCT e.edge_id) AS edges,
               ROUND(SUM(e.core_length_m * f.in_length) / 1000.0, 3) AS core_facility_km
        FROM network_edges e {PR_JOIN.format(t='e')}
        JOIN edge_facilities f ON f.run_id = e.run_id AND f.edge_id = e.edge_id
        WHERE s.run_id = :run_id AND s.pair_valid = 1
        GROUP BY s.city, e.component_id HAVING core_facility_km > 0
        ORDER BY s.city, core_facility_km DESC"""),
    "record_quality": ("4. Invalid, duplicate and quarantined records by rule", True, """
        SELECT 'quality_check' AS source, check_name AS rule, severity, COUNT(*) AS records
        FROM quality_events WHERE run_id = :run_id AND passed = 0 GROUP BY check_name, severity
        UNION ALL
        SELECT 'quarantine', q.reason, 'warning', COUNT(*)
        FROM quarantine q JOIN snapshots s ON s.snapshot_id = q.snapshot_id WHERE s.run_id = :run_id GROUP BY q.reason
        ORDER BY 1, 2"""),
    "source_freshness": ("5. Source freshness, collection outcomes, distinct source ids and repeated hashes", True, """
        SELECT s.snapshot_id, s.city, so.endpoint, s.request_utc, s.source_ts,
               ROUND((julianday(s.request_utc) - julianday(s.source_ts)) * 24, 2) AS source_age_h,
               s.http_status, s.complete, s.pair_valid,
               (SELECT COUNT(DISTINCT osm_way_id) FROM source_features f WHERE f.snapshot_id = s.snapshot_id) AS distinct_way_ids,
               (SELECT COUNT(*) FROM snapshots t WHERE t.response_sha256 = s.response_sha256) AS same_hash_count,
               substr(s.response_sha256, 1, 12) AS response_hash
        FROM snapshots s JOIN sources so ON so.source_id = s.source_id
        WHERE s.run_id = :run_id ORDER BY s.city, s.service_no"""),
    "gap_candidates": ("6. Candidate gaps with review evidence and status", True, f"""
        SELECT s.city, g.candidate_id, g.kind, g.selected_rank AS rank, ROUND(g.distance_m, 1) AS distance_m,
               g.component_a, g.component_b, COALESCE(r.status, 'not reviewed') AS status,
               r.evidence_url, r.evidence_date, r.reviewer
        FROM gap_candidates g {PR_JOIN.format(t='g')}
        LEFT JOIN gap_candidate_reviews r ON r.run_id = g.run_id AND r.candidate_id = g.candidate_id AND r.is_recheck = 0
             AND r.review_id = (SELECT MAX(review_id) FROM gap_candidate_reviews
                                WHERE run_id = g.run_id AND candidate_id = g.candidate_id AND is_recheck = 0)
        WHERE s.run_id = :run_id AND g.selected_rank IS NOT NULL
        ORDER BY s.city, g.kind, g.selected_rank"""),
}


def latest_valid_run(conn):
    row = conn.execute(LATEST_VALID_RUN).fetchone()
    return row[0] if row else None


def run_query(conn, name, run_id=None):
    if name not in QUERIES:
        raise KeyError(f"unknown query {name!r}; choose from {', '.join(QUERIES)}")
    run_id = run_id or latest_valid_run(conn)
    if run_id is None:
        raise LookupError("no valid pair in the database yet")
    return [dict(r) for r in conn.execute(QUERIES[name][2], {"run_id": run_id})]


def processing_runs_for(conn, run_id):
    return [r[0] for r in conn.execute("""SELECT pr.run_id FROM processing_runs pr JOIN snapshots s ON s.snapshot_id = pr.snapshot_id
                                          WHERE s.run_id = ? AND s.pair_valid = 1 ORDER BY pr.run_id""", (run_id,))]


def save_outputs(conn, folder, run_id=None):
    """Write every query result to <folder>/<name>.json together with the processing runs it comes from."""
    run_id = run_id or latest_valid_run(conn)
    if run_id is None:
        raise LookupError("no valid pair in the database yet")
    os.makedirs(folder, exist_ok=True)
    paths = []
    for name, (about, _, _) in QUERIES.items():
        doc = {"query": name, "description": about, "collection_run": run_id,
               "processing_runs": processing_runs_for(conn, run_id), "rows": run_query(conn, name, run_id)}
        paths.append(os.path.join(folder, f"{name}.json"))
        with open(paths[-1], "w") as fh:
            json.dump(doc, fh, indent=1, sort_keys=True)
    return paths


def retrieve_record(conn, snapshot_id, osm_way_id):
    """One stored facility with the provenance of the snapshot it came from; None if not found."""
    rows = conn.execute("""
        SELECT f.snapshot_id, f.osm_way_id, f.facility_no, f.category, f.side, f.protection, f.reason,
               f.highway, f.length_m, f.core_length_m, f.tags_json,
               s.city, s.request_utc, s.response_utc, s.source_ts, s.response_sha256, s.raw_file,
               so.endpoint, p.run_id, p.pair_valid, p.git_commit
        FROM source_features f
        JOIN snapshots s USING (snapshot_id) JOIN sources so USING (source_id) JOIN provenance p USING (run_id)
        WHERE f.snapshot_id = ? AND f.osm_way_id = ? ORDER BY f.facility_no""", (snapshot_id, int(osm_way_id)))
    records = [dict(r) for r in rows]
    return records or None


def format_table(rows):
    if not rows:
        return "(no rows)"
    cols = list(rows[0])
    widths = [max(len(c), *(len(str(r[c])) for r in rows)) for c in cols]
    line = lambda vals: "  ".join(str(v).ljust(w) for v, w in zip(vals, widths))
    return "\n".join([line(cols), line("-" * w for w in widths), *(line(r[c] for c in cols) for r in rows)])


def main(argv=None):
    ap = argparse.ArgumentParser(description="Run the assessed queries on the local database.")
    ap.add_argument("what", help="'list', 'save', 'record', or a query name")
    ap.add_argument("ids", nargs="*", help="for 'record': snapshot_id osm_way_id")
    ap.add_argument("--run", help="collection run_id (default: latest valid pair)")
    ap.add_argument("--db", default=D.DEFAULT_DB)
    ap.add_argument("--out", default=os.path.join("results", "queries"))
    args = ap.parse_args(argv)
    if args.what == "list":
        for name, (about, _, _) in QUERIES.items():
            print(f"{name:17} {about}")
        return 0
    conn = D.connect(args.db)
    try:
        if args.what == "save":
            for p in save_outputs(conn, args.out, args.run):
                print(p)
            return 0
        if args.what == "record":
            if len(args.ids) != 2 or not args.ids[1].isdigit():
                ap.error("record needs: <snapshot_id> <osm_way_id>")
            rows = retrieve_record(conn, *args.ids)
            if rows is None:
                print("record not found")
                return 1
        else:
            rows = run_query(conn, args.what, args.run)
    except (KeyError, LookupError) as e:
        print(e.args[0])
        return 1
    print(format_table(rows))
    return 0


if __name__ == "__main__":
    sys.exit(main())
