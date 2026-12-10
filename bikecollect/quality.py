"""Duplicate detection and quarantine (issue #5).

Two checks run when a run is loaded:
  - duplicate geometry: two ways in one snapshot with the same category, side and geometry are one
    facility mapped twice; the one with the lowest way id is kept, the others are quarantined.
  - duplicate response: a snapshot whose raw response hash equals an earlier snapshot is stale or repeated data.
Quarantined facilities stay in source_features (nothing is deleted) but are left out of analysis_features.
"""
from datetime import datetime, timezone

DUPLICATE_GEOMETRY = """
SELECT snapshot_id, osm_way_id, facility_no, first_way FROM (
    SELECT snapshot_id, osm_way_id, facility_no,
           MIN(osm_way_id) OVER w AS first_way,
           ROW_NUMBER() OVER (w ORDER BY osm_way_id, facility_no) AS rn
    FROM source_features
    WHERE snapshot_id IN (SELECT snapshot_id FROM snapshots WHERE run_id = ?)
    WINDOW w AS (PARTITION BY snapshot_id, category, COALESCE(side, ''), geometry_json)
) WHERE rn > 1"""

REPEATED_RESPONSE = """
SELECT a.snapshot_id, MIN(b.snapshot_id) AS earlier
FROM snapshots a JOIN snapshots b ON a.response_sha256 = b.response_sha256 AND b.snapshot_id < a.snapshot_id
WHERE a.run_id = ? GROUP BY a.snapshot_id"""


def _now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def record_event(conn, run_id, snapshot_id, check, passed, severity, detail=None):
    conn.execute("""INSERT INTO quality_events (run_id, snapshot_id, stage, check_name, passed, severity,
                    detail, created_utc) VALUES (?, ?, 'load', ?, ?, ?, ?, ?)""",
                 (run_id, snapshot_id, check, int(bool(passed)), severity, detail, _now()))


def quarantine_duplicates(conn, run_id):
    """Quarantine duplicate facilities of one run. Safe to repeat. Returns the number newly quarantined."""
    found = conn.execute(DUPLICATE_GEOMETRY, (run_id,)).fetchall()
    added = 0
    for r in found:
        cur = conn.execute("""INSERT OR IGNORE INTO quarantine VALUES (?, ?, ?, 'duplicate_geometry', ?, ?)""",
                           (r["snapshot_id"], r["osm_way_id"], r["facility_no"],
                            f"same category and geometry as way {r['first_way']}", _now()))
        added += cur.rowcount
    record_event(conn, run_id, None, "duplicates_quarantined", added == 0, "info" if added == 0 else "warning",
                 f"{added} duplicate facilities quarantined")
    return added


def check_repeated_responses(conn, run_id):
    """Flag snapshots whose raw response is identical to an earlier one. Returns [(snapshot, earlier), ...]."""
    repeats = [(r["snapshot_id"], r["earlier"]) for r in conn.execute(REPEATED_RESPONSE, (run_id,))]
    for snap, earlier in repeats:
        record_event(conn, run_id, snap, "repeated_response", False, "warning", f"identical to {earlier}")
    return repeats
