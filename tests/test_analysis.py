"""Tests for the network, indicators and statistics (checkpoint 3). Synthetic networks, no network access."""
import numpy as np
import pytest

from bikecollect import collect as K, config as C, db, load as Ld, metrics as M, network as N, stats as S
from bikecollect import analyse as A
from bikecollect.classify import classify
from bikecollect.grid import Area
from tests.test_collect import ok_fetcher


def area(context_half=C.CONTEXT_HALF_M):
    return Area("T", 0.0, 0.0, context_half=context_half)


def fac(category="separate_path", protection="P", side=None, in_length=True, no=0):
    return N.Facility(no, category, side, protection, in_length)


def way(wid, nodes, xy, *facs):
    return N.Way(wid, nodes, xy, list(facs) or [fac()])


def build(ways, a=None):
    a = a or area()
    edges, node_xy = N.build_edges(ways, a.core)
    return a, edges, node_xy


def test_ways_are_split_at_shared_nodes_and_endpoints():
    a, edges, _ = build([way(1, [1, 2, 3], [(-100, 0), (0, 0), (100, 0)]), way(2, [4, 2, 5], [(0, -100), (0, 0), (0, 100)])])
    assert len(edges) == 4 and {e.start_node for e in edges} | {e.end_node for e in edges} == {1, 2, 3, 4, 5}


def test_lines_that_cross_without_a_shared_node_are_not_connected():
    a, edges, _ = build([way(1, [1, 2], [(-100, 0), (100, 0)]), way(2, [3, 4], [(0, -100), (0, 100)])])
    N.label_components(edges, N.build_graph(edges))
    assert {e.component for e in edges} == {1, 2}


def test_side_facilities_count_once_per_side_and_a_path_once():
    a, edges, _ = build([way(1, [1, 2], [(0, 0), (500, 0)], fac("road_track", "P", "left", no=0), fac("road_track", "P", "right", no=1)),
                         way(2, [3, 4], [(0, 100), (500, 100)], fac())])
    arr = M.cell_arrays(M.records(edges), M.edge_cell_lengths(edges, a), a)
    assert arr["L"].sum() == pytest.approx(1.5)


def test_crossing_with_bridge_is_unknown_and_routing_link_is_topology_only():
    crossing = classify({"highway": "cycleway", "cycleway": "crossing", "bridge": "yes"})[0]
    assert crossing.protection == "X" and crossing.in_length
    link = classify({"highway": "cycleway", "cycleway": "link"})[0]
    assert not link.in_length and link.in_topology and link.protection is None
    a, edges, _ = build([way(1, [1, 2], [(0, 0), (500, 0)]), way(2, [2, 3], [(500, 0), (600, 0)], fac("routing_link", None, in_length=False))])
    arr = M.cell_arrays(M.records(edges), M.edge_cell_lengths(edges, a), a)
    assert arr["L"].sum() == pytest.approx(0.5)
    assert N.label_components(edges, N.build_graph(edges)) and {e.component for e in edges} == {1}


def test_cell_lengths_add_up_to_core_length_and_a_border_line_goes_to_the_lowest_cell():
    a, edges, _ = build([way(1, [1, 2], [(0, -3500), (0, -2500)])])
    lengths = M.edge_cell_lengths(edges, a)[0]
    assert set(lengths) == {3, 11} and sum(lengths.values()) == pytest.approx(1000)
    a, edges, _ = build([way(2, [1, 2, 3], [(-3900, -3900), (3900, 3200), (3900, -3900)])])
    arr = M.cell_arrays(M.records(edges), M.edge_cell_lengths(edges, a), a)
    assert arr["L"].sum() * 1000 == pytest.approx(edges[0].core_length, rel=1e-4)


def test_lines_leaving_the_core_are_clipped_to_the_core():
    a, edges, _ = build([way(1, [1, 2], [(3000, 0), (5000, 0)])])
    assert edges[0].length == pytest.approx(2000) and edges[0].core_length == pytest.approx(1000)
    assert M.cell_arrays(M.records(edges), M.edge_cell_lengths(edges, a), a)["L"].sum() == pytest.approx(1.0)


def test_dead_end_rate_ignores_degree_two_nodes():
    a, edges, node_xy = build([way(1, [1, 2], [(0, 0), (100, 0)]), way(2, [2, 3], [(100, 0), (200, 0)])])
    out = M.continuity(N.build_graph(edges), node_xy, a)
    assert out["structural_nodes"] == 2 and out["dead_ends"] == 2 and out["dead_end_rate_pct"] == 100
    a, edges, node_xy = build([way(1, [1, 2], [(0, 0), (100, 0)]), way(2, [2, 3], [(100, 0), (200, 0)]), way(3, [2, 4], [(100, 0), (100, 100)])])
    out = M.continuity(N.build_graph(edges), node_xy, a)
    assert out["structural_nodes"] == 4 and out["dead_ends"] == 3


def test_nodes_close_to_the_outer_boundary_are_excluded_and_counted():
    a, edges, node_xy = build([way(1, [1, 2], [(3999, 0), (0, 0)])], area(context_half=4030))
    out = M.continuity(N.build_graph(edges), node_xy, a)
    assert out["nodes_excluded_near_boundary"] == 1 and out["structural_nodes"] == 1


def test_largest_component_is_chosen_by_core_facility_length():
    ways = [way(1, [1, 2], [(0, 0), (1000, 0)]), way(2, [3, 4], [(0, 500), (500, 500)]),
            way(3, [5, 6], [(0, 900), (200, 900)])]
    a, edges, _ = build(ways)
    out = M.connectivity(edges, N.build_graph(edges), a)
    assert out["component_count"] == 3 and out["connectivity_pct"] == pytest.approx(100 * 1000 / 1700)


def test_protected_ratio_is_not_available_without_classified_length():
    arr = {k: np.zeros(64) for k in ("P", "U", "X", "crossing")}
    arr["X"][0] = 2.0
    arr["L"] = arr["P"] + arr["U"] + arr["X"]
    s = M.summary(arr)
    assert s["protected_ratio_pct"] is None and s["unknown_share_pct"] == 100 and s["protected_bounds_pct"] == [0, 100]


def test_queen_weights_are_block_diagonal_and_row_standardised():
    w = S.queen_weights(8, 2)
    assert w.n == 128 and len(w.neighbors[27]) == 8 and len(w.neighbors[0]) == 3
    assert all(j < 64 for j in w.neighbors[27]) and all(j >= 64 for j in w.neighbors[64 + 27])
    assert w.weights[27][0] == pytest.approx(1 / 8) and sum(w.weights[0]) == pytest.approx(1)


def test_moran_is_undefined_for_constant_density():
    assert S.moran_upper(np.ones(64), S.queen_weights(8, 1))["I"] is None


def test_moran_detects_a_smooth_surface_with_reproducible_p():
    surface = np.add.outer(np.arange(8), np.arange(8)).ravel().astype(float)
    r1 = S.moran_upper(surface, S.queen_weights(8, 1), permutations=499)
    assert r1["I"] > 0.5 and r1["p"] == pytest.approx(0.002) and r1 == S.moran_upper(surface, S.queen_weights(8, 1), permutations=499)


def test_unequal_variance_blocks_a_confirmatory_result():
    rng = np.random.RandomState(0)
    out = S.spatial_error_analysis(rng.normal(5, 0.1, 64), rng.normal(5, 5, 64))
    assert out["confirmatory"] is False
    assert out["confirmatory"] == all(out[k]["passed"] for k in ("d1", "d2", "d3") if k in out) or "d1" in out


def test_confirmatory_flag_follows_checks_d1_to_d3():
    rng = np.random.RandomState(3)
    out = S.spatial_error_analysis(rng.normal(6, 1, 64), rng.normal(6, 1, 64))
    assert out["confirmatory"] == all(out[k]["passed"] for k in ("d1", "d2", "d3"))
    assert out["jarque_bera"]["note"] == "diagnostic only" and out["n"] == 128


@pytest.fixture
def pair_db(tmp_path):
    out, _ = K.collect(C.ENDPOINTS[:1], root=str(tmp_path / "data"), pair_no=1, fetcher=ok_fetcher)
    c = db.connect(":memory:")
    Ld.load_run(c, out)
    c.execute("UPDATE provenance SET pair_valid = 1")
    c.execute("UPDATE snapshots SET pair_valid = 1")
    c.commit()
    return c


def test_results_are_saved_once_with_every_foreign_key_satisfied(pair_db):
    run = pair_db.execute("SELECT run_id FROM provenance").fetchone()[0]
    res, work = A.analyse_pair(pair_db, run)
    A.persist(pair_db, res, work)
    first = [pair_db.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("processing_runs", "network_nodes", "network_edges", "edge_facilities", "cell_metrics")]
    A.persist(pair_db, res, work)
    second = [pair_db.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("processing_runs", "network_nodes", "network_edges", "edge_facilities", "cell_metrics")]
    assert first == second and first[0] == 2 and first[4] == 128
    assert pair_db.execute("PRAGMA foreign_key_check").fetchall() == []
