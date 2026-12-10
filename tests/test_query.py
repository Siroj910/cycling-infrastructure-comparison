"""Tests for the query layer and record retrieval (issue #4, checkpoint 1). No network."""
import pytest

from bikecollect import collect as K, config as C, db, load as Ld, query as Q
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


def test_every_query_runs_and_protection_shares_add_up(db_path):
    conn = db.connect(db_path)
    for name in Q.QUERIES:
        assert Q.run_query(conn, name), name
    shares = Q.run_query(conn, "protection_share")
    for city in ("Amsterdam", "Copenhagen"):
        assert sum(r["pct_of_l"] for r in shares if r["city"] == city) == pytest.approx(100.0, abs=0.2)


def test_queries_that_need_a_valid_pair_fail_clearly_without_one(db_path):
    conn = db.connect(db_path)
    conn.execute("UPDATE provenance SET pair_valid = 0")
    with pytest.raises(LookupError):
        Q.run_query(conn, "protection_share")
    assert Q.run_query(conn, "pair_history")
