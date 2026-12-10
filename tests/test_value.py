"""Tests for the stakeholder-value measures."""
from bikecollect import db, query as Q, value as V
from tests.test_web import paths  # noqa: F401


def test_response_times_cover_every_page_with_status_200(paths):
    out = V.response_times(paths[0], paths[1], n=12)
    assert out["requests"] == 12 and 0 < out["p95_s"] < V.TARGET_P95_S


def test_collection_quality_counts_hashed_snapshots_and_rejected_share(paths):
    c = db.connect(paths[0])
    out = V.collection_quality(c, Q.latest_valid_run(c))
    assert out["snapshots"] >= 1 and out["with_hash_and_raw_file"] == out["snapshots"]
    assert 0 <= out["quarantined_share_max"] <= 1


def test_review_effort_reports_mapped_candidates_and_sites(paths):
    c = db.connect(paths[0])
    effort = V.review_effort(c, Q.latest_valid_run(c))
    assert sum(v["mapped_candidates"] for v in effort.values()) == 1
    assert all(v["sites_to_inspect"] <= v["mapped_candidates"] for v in effort.values())
