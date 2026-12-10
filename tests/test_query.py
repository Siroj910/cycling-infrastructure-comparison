"""Tests for the query layer and record retrieval (issue #4, checkpoint 1). No network."""
import json

import pytest

from bikecollect import analyse as A, collect as K, config as C, db, load as Ld, query as Q
from tests.test_collect import ok_fetcher


@pytest.fixture
def db_path(tmp_path):
    out, _ = K.collect(C.ENDPOINTS[:1], root=str(tmp_path / "data"), pair_no=1, fetcher=ok_fetcher)
    path = str(tmp_path / "t.sqlite")
    conn = db.connect(path)
    Ld.load_run(conn, out)
    conn.execute("UPDATE provenance SET pair_valid = 1")
    conn.execute("UPDATE snapshots SET pair_valid = 1")
    conn.commit()
    conn.close()
    return path


def test_new_record_is_retrieved_with_its_provenance(db_path):
    conn = db.connect(db_path)
    snap = conn.execute("SELECT snapshot_id FROM snapshots WHERE city = 'Amsterdam'").fetchone()[0]
    rec = Q.retrieve_record(conn, snap, 1)[0]
    assert rec["category"] == "separate_path" and rec["protection"] == "P"
    assert rec["endpoint"] == C.ENDPOINTS[0] and rec["source_ts"] and len(rec["response_sha256"]) == 64
    assert rec["run_id"] in snap and rec["git_commit"]


def test_unknown_record_and_unknown_query_are_rejected(db_path):
    conn = db.connect(db_path)
    assert Q.retrieve_record(conn, "no-such-snapshot", 1) is None
    snap = conn.execute("SELECT snapshot_id FROM snapshots").fetchone()[0]
    assert Q.retrieve_record(conn, snap, 999) is None
    with pytest.raises(KeyError):
        Q.run_query(conn, "not_a_query")


def test_record_is_still_there_after_the_database_is_reopened(db_path):
    first = db.connect(db_path)
    snap = first.execute("SELECT snapshot_id FROM snapshots WHERE city = 'Copenhagen'").fetchone()[0]
    saved = Q.retrieve_record(first, snap, 1)
    first.close()
    again = db.connect(db_path)
    assert Q.retrieve_record(again, snap, 1) == saved


@pytest.fixture
def analysed(db_path):
    conn = db.connect(db_path)
    run = Q.latest_valid_run(conn)
    res, work = A.analyse_pair(conn, run)
    A.persist(conn, res, work)
    return conn


def test_the_six_approved_queries_exist_and_run(analysed):
    assert list(Q.QUERIES) == ["indicators", "cell_protection", "components", "record_quality", "source_freshness", "gap_candidates"]
    for name in Q.QUERIES:
        rows = Q.run_query(analysed, name)
        assert rows or name in ("record_quality", "gap_candidates"), name


def test_indicator_query_gives_both_cities_and_cell_rows_add_up(analysed):
    ind = Q.run_query(analysed, "indicators")
    assert [r["city"] for r in ind] == ["Amsterdam", "Copenhagen"]
    cells = Q.run_query(analysed, "cell_protection")
    assert len(cells) == 128
    for city in ("Amsterdam", "Copenhagen"):
        total = sum(r["length_km"] for r in cells if r["city"] == city)
        assert total == pytest.approx(next(r["length_km"] for r in ind if r["city"] == city), abs=0.01)
    assert all(r["bound_low_pct"] <= r["bound_high_pct"] for r in cells if r["bound_low_pct"] is not None)


def test_queries_fail_clearly_without_a_valid_pair(analysed):
    analysed.execute("UPDATE provenance SET pair_valid = 0")
    with pytest.raises(LookupError):
        Q.run_query(analysed, "indicators")
    with pytest.raises(LookupError):
        Q.save_outputs(analysed, "unused")


def test_outputs_are_saved_per_query_with_their_processing_runs(analysed, tmp_path):
    paths = Q.save_outputs(analysed, str(tmp_path / "q"))
    assert len(paths) == 6
    doc = json.load(open(paths[0]))
    assert doc["query"] == "indicators" and len(doc["processing_runs"]) == 2 and len(doc["rows"]) == 2
