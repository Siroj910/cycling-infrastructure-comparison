"""Tests for candidate gaps and their review (checkpoint 4). Synthetic networks, no network access."""
import pytest

from bikecollect import analyse as A, collect as K, config as C, db, gaps as G, load as Ld, network as N
from bikecollect.grid import Area
from tests.test_collect import ok_fetcher


def fac(tags=None):
    return N.Facility(0, "separate_path", None, "P", True, "", tags or {})


def way(wid, nodes, xy, tags=None):
    return N.Way(wid, nodes, xy, [fac(tags)])


def candidates(ways, area=None, seed=1):
    area = area or Area("T", 0.0, 0.0)
    edges, node_xy = N.build_edges(ways, area.core)
    graph = N.build_graph(edges)
    N.label_components(edges, graph)
    return G.find_candidates(edges, graph, node_xy, area, "k", seed)


def two_ends(gap=10, tags=None, x=0):
    return [way(1, [1, 2], [(x - 200, 0), (x, 0)]), way(2, [3, 4], [(x + gap, 0), (x + 200, 0)], tags)]


def test_two_dead_ends_in_different_components_form_one_candidate():
    cands, _ = candidates(two_ends())
    assert len(cands) == 1 and cands[0]["distance_m"] == pytest.approx(10) and cands[0]["selected_rank"] == 1
    assert {cands[0]["node_a"], cands[0]["node_b"]} == {2, 3}


def test_pairs_beyond_30_m_and_pairs_in_one_component_are_not_candidates():
    assert candidates(two_ends(gap=45))[0] == []
    one_component = [way(1, [1, 2], [(-200, 0), (0, 0)]), way(2, [2, 3], [(0, 0), (10, 0)]), way(3, [3, 4], [(10, 0), (200, 0)])]
    assert candidates(one_component)[0] == []


def test_grade_separated_pairs_are_excluded():
    assert candidates(two_ends(tags={"bridge": "yes"}))[0] == []
    assert candidates(two_ends(tags={"layer": "1"}))[0] == []
    assert len(candidates(two_ends(tags={"bridge": "no"}))[0]) == 1


def test_dead_ends_near_the_outer_boundary_are_excluded():
    area = Area("T", 0.0, 0.0, context_half=4020)
    assert candidates(two_ends(x=3990, gap=8), area)[0] == []
    assert len(candidates(two_ends(x=0), area)[0]) == 1


def test_only_the_closest_twenty_are_selected_and_selection_is_reproducible():
    ways = []
    for i in range(25):
        y = i * 100
        ways += [way(10 * i + 1, [100 * i + 1, 100 * i + 2], [(-300, y), (0, y)]), way(10 * i + 2, [100 * i + 3, 100 * i + 4], [(5 + i, y), (300, y)])]
    cands, controls = candidates(ways)
    assert len(cands) == 25 and sum(c["selected_rank"] is not None for c in cands) == 20
    assert [c["distance_m"] for c in cands] == sorted(c["distance_m"] for c in cands)
    again = candidates(ways)
    assert [c["candidate_id"] for c in again[0]] == [c["candidate_id"] for c in cands]


def test_controls_are_non_flagged_junctions_chosen_with_a_fixed_seed():
    ways = [way(1, [1, 2], [(-200, 0), (0, 0)]), way(2, [3, 4], [(10, 0), (200, 0)]),
            way(3, [5, 6, 7], [(0, 500), (0, 600), (0, 700)]), way(4, [8, 6], [(100, 600), (0, 600)]), way(5, [9, 6], [(-100, 600), (0, 600)])]
    cands, controls = candidates(ways)
    assert [c["node_a"] for c in controls] == [6] and controls[0]["kind"] == "control"
    assert candidates(ways, seed=2)[1] == controls


@pytest.fixture
def conn(tmp_path):
    out, _ = K.collect(C.ENDPOINTS[:1], root=str(tmp_path / "data"), pair_no=1, fetcher=ok_fetcher)
    c = db.connect(":memory:")
    Ld.load_run(c, out)
    c.execute("UPDATE provenance SET pair_valid = 1")
    c.execute("UPDATE snapshots SET pair_valid = 1")
    c.commit()
    res, work = A.analyse_pair(c, c.execute("SELECT run_id FROM provenance").fetchone()[0])
    A.persist(c, res, work)
    return c


@pytest.fixture
def candidate(conn):
    pid = conn.execute("SELECT run_id FROM processing_runs ORDER BY run_id LIMIT 1").fetchone()[0]
    a, b = [r[0] for r in conn.execute("SELECT node_id FROM network_nodes WHERE run_id = ? ORDER BY node_id LIMIT 2", (pid,))]
    G.save_candidates(conn, pid, [{"candidate_id": "c1", "kind": "candidate", "node_a": a, "node_b": b, "distance_m": 5.0,
                                   "component_a": 1, "component_b": 2, "selected_rank": 1}], [])
    return pid, "c1"


def test_review_needs_a_known_status_a_reviewer_and_evidence(conn, candidate):
    pid, cid = candidate
    with pytest.raises(ValueError):
        G.record_review(conn, pid, cid, "maybe", "S")
    with pytest.raises(ValueError):
        G.record_review(conn, pid, cid, "unresolved", " ")
    with pytest.raises(ValueError):
        G.record_review(conn, pid, cid, "mapping_discrepancy", "S", evidence_url="")
    with pytest.raises(LookupError):
        G.record_review(conn, pid, "nope", "unresolved", "S")
    assert conn.execute("SELECT COUNT(*) FROM gap_candidate_reviews").fetchone()[0] == 0
    G.record_review(conn, pid, cid, "unresolved", "S")
    G.record_review(conn, pid, cid, "mapping_discrepancy", "S", "https://example.org/e", "2026-12-11")
    assert conn.execute("SELECT COUNT(*) FROM gap_candidate_reviews").fetchone()[0] == 2


def test_recheck_consistency_compares_first_review_with_latest_recheck(conn, candidate):
    pid, cid = candidate
    assert G.recheck_consistency(conn, pid)["rechecked"] == 0
    G.record_review(conn, pid, cid, "unresolved", "S")
    G.record_review(conn, pid, cid, "unresolved", "S", recheck=True)
    assert G.recheck_consistency(conn, pid) == {"rechecked": 1, "same_status": 1, "share": 1.0}
    G.record_review(conn, pid, cid, "mapping_discrepancy", "S", "https://example.org/e", recheck=True)
    assert G.recheck_consistency(conn, pid)["same_status"] == 0


def test_saving_the_same_candidates_twice_changes_nothing_and_foreign_keys_hold(conn, candidate):
    pid, _ = candidate
    n = conn.execute("SELECT COUNT(*) FROM gap_candidates").fetchone()[0]
    res, work = A.analyse_pair(conn, conn.execute("SELECT run_id FROM provenance").fetchone()[0])
    A.persist(conn, res, work)
    assert conn.execute("SELECT COUNT(*) FROM gap_candidates WHERE kind = 'candidate' AND candidate_id = 'c1'").fetchone()[0] == 1
    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    assert conn.execute("SELECT COUNT(*) FROM gap_candidates").fetchone()[0] == n


def test_hint_reads_distance_and_restriction_tags_but_always_says_something():
    assert "within 2 m" in G.hint(1.0, [{}])[0]
    assert any("barrier" in h for h in G.hint(20, [{"barrier": "bollard"}]))
    assert any("restriction" in h for h in G.hint(20, [{"access": "private"}]))
    assert G.hint(25, [{"highway": "cycleway"}]) == ["Nothing in the stored tags explains the gap. Look at the map and the aerial imagery."]


def test_reviews_are_exported_with_their_candidate_and_recheck_flag(conn, candidate, tmp_path):
    import csv
    pid, cid = candidate
    G.record_review(conn, pid, cid, "unresolved", "S")
    G.record_review(conn, pid, cid, "unresolved", "S", recheck=True)
    path = str(tmp_path / "out" / "r.csv")
    assert G.export_reviews(conn, path) == 2
    rows = list(csv.DictReader(open(path)))
    assert [r["is_recheck"] for r in rows] == ["0", "1"] and rows[0]["candidate_id"] == cid and rows[0]["city"]


def test_candidates_within_40_m_form_one_site(conn, candidate):
    pid, cid = candidate
    a = conn.execute("SELECT node_a FROM gap_candidates WHERE candidate_id = ?", (cid,)).fetchone()[0]
    b = conn.execute("SELECT node_id FROM network_nodes WHERE run_id = ? AND node_id <> ? ORDER BY node_id LIMIT 1", (pid, a)).fetchone()[0]
    G.save_candidates(conn, pid, [{"candidate_id": "c2", "kind": "candidate", "node_a": a, "node_b": b, "distance_m": 6.0,
                                   "component_a": 1, "component_b": 3, "selected_rank": 2}], [])
    out = G.sites(conn, pid)
    assert out["c1"][0] == out["c2"][0] and out["c1"][1] == [1, 2]


def test_a_correction_replaces_the_earlier_review_in_the_recheck_comparison(conn, candidate):
    pid, cid = candidate
    G.record_review(conn, pid, cid, "unresolved", "S")
    G.record_review(conn, pid, cid, "mapping_discrepancy", "S", "https://example.org/e")
    G.record_review(conn, pid, cid, "mapping_discrepancy", "S", "https://example.org/e", recheck=True)
    assert G.recheck_consistency(conn, pid)["same_status"] == 1
