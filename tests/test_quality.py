"""Tests for duplicate detection, quarantine, schema migration and gap review (issues #5, #6, checkpoint 2). No network."""
import csv

import pytest

from bikecollect import collect as K, config as C, db, load as Ld, quality as Q, query as Qy, review as R
from tests.test_collect import ok_fetcher


@pytest.fixture
def run(tmp_path):
    out, _ = K.collect(C.ENDPOINTS[:1], root=str(tmp_path / "data"), pair_no=1, fetcher=ok_fetcher)
    return out


@pytest.fixture
def conn(run):
    c = db.connect(":memory:")
    Ld.load_run(c, run)
    c.execute("UPDATE provenance SET pair_valid = 1")
    c.execute("UPDATE snapshots SET pair_valid = 1")
    c.commit()
    return c


def run_id(conn):
    return conn.execute("SELECT run_id FROM provenance").fetchone()[0]


def clone_way(conn, from_id, to_id):
    conn.execute("""INSERT INTO source_features SELECT snapshot_id, ?, facility_no, category, side, protection,
                    in_length, in_topology, reason, highway, length_m, core_length_m, tags_json, nodes_json,
                    geometry_json FROM source_features WHERE osm_way_id = ?""", (to_id, from_id))


def test_duplicate_geometry_is_quarantined_and_left_out_of_analysis(conn):
    clone_way(conn, 1, 2)
    assert Q.quarantine_duplicates(conn, run_id(conn)) == 2          # one clone per city
    q = conn.execute("SELECT * FROM quarantine").fetchall()
    assert {r["osm_way_id"] for r in q} == {2} and "way 1" in q[0]["detail"]
    assert conn.execute("SELECT COUNT(*) FROM source_features").fetchone()[0] == 4   # nothing deleted
    assert {r[0] for r in conn.execute("SELECT osm_way_id FROM analysis_features")} == {1}


def test_quarantine_can_be_repeated_without_adding_rows(conn):
    clone_way(conn, 1, 2)
    Q.quarantine_duplicates(conn, run_id(conn))
    assert Q.quarantine_duplicates(conn, run_id(conn)) == 0
    assert conn.execute("SELECT COUNT(*) FROM quarantine").fetchone()[0] == 2


def test_ways_with_different_geometry_are_not_duplicates(conn):
    clone_way(conn, 1, 2)
    conn.execute("UPDATE source_features SET geometry_json = '[[0, 0], [1, 1]]' WHERE osm_way_id = 2")
    assert Q.quarantine_duplicates(conn, run_id(conn)) == 0


def test_repeated_way_ids_in_one_response_are_skipped_and_counted():
    way = {"type": "way", "id": 7, "nodes": [1, 2], "tags": {"highway": "cycleway"},
           "geometry": [{"lat": 52.373, "lon": 4.892}, {"lat": 52.374, "lon": 4.893}]}
    rows, unclassified, repeated = Ld._features({"elements": [way, dict(way)]}, "Amsterdam")
    assert len(rows) == 1 and repeated == 1 and unclassified == 0


def test_identical_raw_responses_are_flagged(conn):
    h = conn.execute("SELECT response_sha256 FROM snapshots WHERE city = 'Amsterdam'").fetchone()[0]
    conn.execute("UPDATE snapshots SET response_sha256 = ? WHERE city = 'Copenhagen'", (h,))
    repeats = Q.check_repeated_responses(conn, run_id(conn))
    assert len(repeats) == 1 and repeats[0][0].endswith("Copenhagen_1")
    assert conn.execute("SELECT COUNT(*) FROM quality_events WHERE check_name = 'repeated_response'").fetchone()[0] == 1


def test_analysis_view_skips_snapshots_of_a_failed_pair_and_quarantined_duplicates(conn):
    count = lambda: conn.execute("SELECT COUNT(*) FROM analysis_features").fetchone()[0]
    before = count()
    clone_way(conn, 1, 2)
    Q.quarantine_duplicates(conn, run_id(conn))
    assert count() == before
    conn.execute("UPDATE snapshots SET pair_valid = 0 WHERE city = 'Amsterdam'")
    assert {r["city"] for r in conn.execute("SELECT city FROM analysis_features")} == {"Copenhagen"}


def test_old_database_is_upgraded_and_keeps_its_data(tmp_path, run):
    path = str(tmp_path / "old.sqlite")
    c = db.connect(path)
    Ld.load_run(c, run)
    for stmt in ("DROP VIEW analysis_features", "DROP TABLE gap_reviews", "DROP TABLE quarantine", "PRAGMA user_version = 1"):
        c.execute(stmt)
    c.commit()
    c.close()
    c = db.connect(path)
    assert c.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
    assert {"quarantine", "gap_reviews"} <= set(db.table_names(c))
    assert c.execute("SELECT COUNT(*) FROM source_features").fetchone()[0] == 2


def test_gap_review_export_lists_only_unreviewed_x_facilities(conn, tmp_path):
    conn.execute("UPDATE source_features SET protection = 'X' WHERE snapshot_id LIKE '%Amsterdam%'")
    out = str(tmp_path / "review.csv")
    assert R.export_pending(conn, out) == 1
    rows = list(csv.DictReader(open(out)))
    assert rows[0]["city"] == "Amsterdam" and rows[0]["decision"] == ""
    rows[0]["decision"], rows[0]["note"] = "confirm_P", "separated path on aerial photo"
    with open(out, "w", newline="") as fh:
        w = csv.DictWriter(fh, R.COLUMNS)
        w.writeheader()
        w.writerows(rows)
    assert R.import_decisions(conn, out) == {"imported": 1, "skipped_blank": 0}
    assert R.export_pending(conn, str(tmp_path / "again.csv")) == 0


def test_gap_review_import_rejects_bad_rows_and_imports_nothing(conn, tmp_path):
    conn.execute("UPDATE source_features SET protection = 'X'")
    path = str(tmp_path / "review.csv")
    R.export_pending(conn, path)
    rows = list(csv.DictReader(open(path)))
    rows[0]["decision"] = "confirm_P"
    rows[1]["decision"] = "maybe"
    with open(path, "w", newline="") as fh:
        w = csv.DictWriter(fh, R.COLUMNS)
        w.writeheader()
        w.writerows(rows)
    with pytest.raises(ValueError, match="maybe"):
        R.import_decisions(conn, path)
    assert conn.execute("SELECT COUNT(*) FROM gap_reviews").fetchone()[0] == 0
    rows[1]["decision"], rows[1]["osm_way_id"] = "exclude", "999"
    with open(path, "w", newline="") as fh:
        w = csv.DictWriter(fh, R.COLUMNS)
        w.writeheader()
        w.writerows(rows)
    with pytest.raises(ValueError, match="no such facility"):
        R.import_decisions(conn, path)
    assert conn.execute("SELECT COUNT(*) FROM gap_reviews").fetchone()[0] == 0
