"""Stakeholder queries and record retrieval over the local database (issue #4).

Usage:  python -m bikecollect.query list
        python -m bikecollect.query <query_name> [--run RUN_ID] [--db PATH]
        python -m bikecollect.query record <snapshot_id> <osm_way_id> [--db PATH]

Queries that need a run use the latest valid pair unless --run is given.
"""
import argparse, sys

from . import db as D

LATEST_VALID_RUN = "SELECT run_id FROM provenance WHERE pair_valid = 1 ORDER BY started_utc DESC LIMIT 1"

QUERIES = {
    "protection_share": ("Facility length by protection level (P, U, X) per city and its share of L", True, """
        SELECT s.city, f.protection,
               ROUND(SUM(f.core_length_m) / 1000.0, 2) AS km,
               ROUND(100.0 * SUM(f.core_length_m) / SUM(SUM(f.core_length_m)) OVER (PARTITION BY s.city), 1) AS pct_of_l
        FROM source_features f JOIN snapshots s USING (snapshot_id)
        WHERE s.run_id = :run_id AND f.in_length = 1
        GROUP BY s.city, f.protection ORDER BY s.city, f.protection"""),
    "category_mix": ("Facility count and length per category and city", True, """
        SELECT s.city, f.category, COUNT(*) AS facilities,
               ROUND(SUM(f.core_length_m) / 1000.0, 2) AS km
        FROM source_features f JOIN snapshots s USING (snapshot_id)
        WHERE s.run_id = :run_id AND f.in_length = 1
        GROUP BY s.city, f.category ORDER BY s.city, km DESC"""),
    "crossing_share": ("Share of facility length that is carriageway crossings, per city", True, """
        SELECT s.city,
               ROUND(SUM(CASE WHEN f.category = 'crossing' THEN f.core_length_m ELSE 0 END) / 1000.0, 2) AS crossing_km,
               ROUND(SUM(f.core_length_m) / 1000.0, 2) AS l_km,
               ROUND(100.0 * SUM(CASE WHEN f.category = 'crossing' THEN f.core_length_m ELSE 0 END)
                     / SUM(f.core_length_m), 2) AS crossing_pct
        FROM source_features f JOIN snapshots s USING (snapshot_id)
        WHERE s.run_id = :run_id AND f.in_length = 1
        GROUP BY s.city ORDER BY s.city"""),
    "pair_history": ("Every collected run: validity, time and headline counts per city", False, """
        SELECT p.run_id, p.pair_no, p.pair_valid, p.started_utc, s.city,
               s.eligible_ways, s.core_segments_lower, s.l_km
        FROM provenance p JOIN snapshots s USING (run_id)
        ORDER BY p.started_utc, s.city"""),
    "quality_summary": ("Quality checks for one run: how many passed and failed", True, """
        SELECT stage, check_name, severity, COUNT(*) AS checks, SUM(1 - passed) AS failed
        FROM quality_events WHERE run_id = :run_id
        GROUP BY stage, check_name, severity ORDER BY stage, check_name"""),
    "provenance_trace": ("Where and when each snapshot of a run came from, with hashes and code commit", True, """
        SELECT s.snapshot_id, so.endpoint, s.request_utc, s.response_utc, s.source_ts,
               s.response_sha256, p.git_commit
        FROM snapshots s JOIN provenance p USING (run_id) JOIN sources so USING (source_id)
        WHERE s.run_id = :run_id ORDER BY s.city"""),
}


def latest_valid_run(conn):
    row = conn.execute(LATEST_VALID_RUN).fetchone()
    return row[0] if row else None


def run_query(conn, name, run_id=None):
    if name not in QUERIES:
        raise KeyError(f"unknown query {name!r}; choose from {', '.join(QUERIES)}")
    _, needs_run, sql = QUERIES[name]
    if needs_run:
        run_id = run_id or latest_valid_run(conn)
        if run_id is None:
            raise LookupError("no valid pair in the database yet")
    return [dict(r) for r in conn.execute(sql, {"run_id": run_id})]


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
    ap = argparse.ArgumentParser(description="Run stakeholder queries on the local database.")
    ap.add_argument("what", help="'list', 'record', or a query name")
    ap.add_argument("ids", nargs="*", help="for 'record': snapshot_id osm_way_id")
    ap.add_argument("--run", help="run_id (default: latest valid pair)")
    ap.add_argument("--db", default=D.DEFAULT_DB)
    args = ap.parse_args(argv)
    if args.what == "list":
        for name, (about, _, _) in QUERIES.items():
            print(f"{name:18} {about}")
        return 0
    conn = D.connect(args.db)
    try:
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
