"""Tests for the dashboard and the end-to-end path from a new record to dashboard output (checkpoint 4)."""
import time

import pytest

from bikecollect import analyse as A, collect as K, config as C, db, gaps as G, load as Ld, query as Q
from bikecollect.web import create_app
from tests.test_collect import ok_fetcher


@pytest.fixture
def paths(tmp_path):
    out, _ = K.collect(C.ENDPOINTS[:1], root=str(tmp_path / "data"), pair_no=1, fetcher=ok_fetcher)
    path = str(tmp_path / "t.sqlite")
    c = db.connect(path)
    Ld.load_run(c, out)
    c.execute("UPDATE provenance SET pair_valid = 1")
    c.execute("UPDATE snapshots SET pair_valid = 1")
    c.commit()
    res, work = A.analyse_pair(c, Q.latest_valid_run(c))
    A.persist(c, res, work)
    pid = c.execute("SELECT run_id FROM processing_runs ORDER BY run_id LIMIT 1").fetchone()[0]
    a, b = [r[0] for r in c.execute("SELECT node_id FROM network_nodes WHERE run_id = ? ORDER BY node_id LIMIT 2", (pid,))]
    G.save_candidates(c, pid, [{"candidate_id": "c1", "kind": "candidate", "node_a": a, "node_b": b, "distance_m": 5.0,
                                "component_a": 1, "component_b": 2, "selected_rank": 1}], [])
    c.close()
    return path, str(tmp_path / "results"), pid


@pytest.fixture
def client(paths):
    return create_app(paths[0], paths[1]).test_client()


def test_a_new_record_reaches_the_dashboard_and_the_api(client, paths):
    api = client.get("/api/indicators").get_json()
    assert [r["city"] for r in api["rows"]] == ["Amsterdam", "Copenhagen"] and api["collection_run"]
    page = client.get("/")
    assert page.status_code == 200 and b"Amsterdam" in page.data and b"Copenhagen" in page.data
    c = db.connect(paths[0])
    snap = c.execute("SELECT snapshot_id FROM snapshots WHERE city = 'Amsterdam'").fetchone()[0]
    assert Q.retrieve_record(c, snap, 1)[0]["category"] == "separate_path"


def test_every_page_and_query_endpoint_answers(client):
    for url in ("/", "/cells", "/components", "/quality", "/gaps", "/health", "/gaps/c1", "/map/Amsterdam.svg"):
        assert client.get(url).status_code == 200, url
    for name in Q.QUERIES:
        assert client.get(f"/api/{name}").status_code == 200, name


def test_failures_are_reported_not_crashed(client):
    assert client.get("/api/nope").status_code == 404 and "unknown query" in client.get("/api/nope").get_json()["error"]
    assert client.get("/?run=missing").status_code == 404
    assert client.get("/gaps/does-not-exist").status_code == 404
    assert client.get("/map/Nowhere.svg").status_code == 404


def test_dashboard_says_so_when_there_is_no_valid_pair(paths):
    c = db.connect(paths[0])
    c.execute("UPDATE provenance SET pair_valid = 0")
    c.commit()
    c.close()
    client = create_app(paths[0], paths[1]).test_client()
    assert client.get("/api/indicators").status_code == 404
    assert b"No analysis yet" in client.get("/").data


def test_a_gap_review_is_saved_in_one_form_submission_and_invalid_ones_are_refused(client, paths):
    bad = client.post("/gaps/c1", data={"status": "mapping_discrepancy", "reviewer": "S"})
    assert bad.status_code == 400 and b"evidence URL is required" in bad.data
    good = client.post("/gaps/c1", data={"status": "mapping_discrepancy", "reviewer": "S", "evidence_url": "https://example.org/x",
                                         "evidence_date": "2026-12-11", "uncertainty": "photo is old"})
    assert good.status_code == 303
    c = db.connect(paths[0])
    assert c.execute("SELECT status, reviewer FROM gap_candidate_reviews").fetchall()[0][:] == ("mapping_discrepancy", "S")
    rows = Q.run_query(c, "gap_candidates")
    assert rows[0]["status"] == "mapping_discrepancy" and rows[0]["evidence_url"] == "https://example.org/x"


def test_pages_respond_within_two_seconds_at_the_95th_percentile(client):
    urls = ["/", "/cells", "/components", "/quality", "/gaps"]
    times = []
    for i in range(30):
        t = time.perf_counter()
        client.get(urls[i % 5])
        times.append(time.perf_counter() - t)
    assert sorted(times)[28] < 2.0


def test_evidence_links_are_two_actions_from_the_start_page(client):
    listing = client.get("/gaps").get_data(as_text=True)
    assert 'href="/gaps/c1"' in listing
    assert "openstreetmap.org" in client.get("/gaps/c1").get_data(as_text=True)
