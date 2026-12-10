"""Tests for the municipal cross-check (checkpoint 4 extra). Fake municipal layers, no network access."""
import json

import pytest

from bikecollect import analyse as A, collect as K, config as C, crosscheck as X, db, load as Ld, query as Q
from bikecollect.grid import Area
from tests.test_collect import ok_fetcher


@pytest.fixture
def conn(tmp_path):
    out, _ = K.collect(C.ENDPOINTS[:1], root=str(tmp_path / "data"), pair_no=1, fetcher=ok_fetcher)
    c = db.connect(":memory:")
    Ld.load_run(c, out)
    c.execute("UPDATE provenance SET pair_valid = 1")
    c.execute("UPDATE snapshots SET pair_valid = 1")
    c.commit()
    res, work = A.analyse_pair(c, Q.latest_valid_run(c))
    A.persist(c, res, work)
    return c


def pid(conn, city):
    return conn.execute("SELECT pr.run_id FROM processing_runs pr JOIN snapshots s USING (snapshot_id) WHERE s.city = ?", (city,)).fetchone()[0]


def layer_around_edges(conn, city, shift_m=0.0):
    """A fake municipal layer that follows every edge of the city, optionally moved north by shift_m."""
    area = Area.for_city(city)
    inv = {"Amsterdam": 4326}
    from pyproj import Transformer
    back = Transformer.from_crs(C.CITIES[city]["epsg"], 4326, always_xy=True)
    feats = []
    for r in conn.execute("SELECT geometry_json FROM network_edges WHERE run_id = ?", (pid(conn, city),)):
        xy = [(x, y + shift_m) for x, y in json.loads(r[0])]
        feats.append({"type": "Feature", "properties": {}, "geometry": {"type": "LineString", "coordinates": [list(back.transform(x, y)) for x, y in xy]}})
    return feats


def info():
    return {"source": "fake", "licence": "test", "retrieved_utc": "2026-12-10T00:00:00Z", "features_downloaded": 0, "sha256": "x"}


def test_wilson_interval_matches_the_textbook_value_and_handles_extremes():
    assert X.wilson(45, 50) == pytest.approx([0.786, 0.957], abs=0.001)
    assert X.wilson(0, 0) is None
    lo, hi = X.wilson(50, 50)
    assert hi == 1.0 and lo < 1.0


def test_sample_is_reproducible_and_never_larger_than_the_population(conn):
    p = pid(conn, "Amsterdam")
    a, b = X.sample_edges(conn, p), X.sample_edges(conn, p)
    assert [r["edge_id"] for r in a] == [r["edge_id"] for r in b]
    assert len(a) <= X.SAMPLE and len({r["edge_id"] for r in a}) == len(a)
    assert [r["edge_id"] for r in X.sample_edges(conn, p, n=3)] == [r["edge_id"] for r in X.sample_edges(conn, p, n=3)]


def test_edges_with_a_municipal_feature_within_15_m_match_and_others_do_not(conn):
    near = X.check_city(conn, "Amsterdam", pid(conn, "Amsterdam"), layer_around_edges(conn, "Amsterdam", 10.0), info())
    far = X.check_city(conn, "Amsterdam", pid(conn, "Amsterdam"), layer_around_edges(conn, "Amsterdam", 200.0), info())
    assert near["checked"] and near["matches"] == near["checked"] and near["agreement"] == 1.0
    assert far["matches"] == 0 and all(s["outcome"] == "no_municipal_feature_within_15m" for s in far["samples"])
    assert all(s["distance_m"] is not None for s in far["samples"])


def test_an_unavailable_layer_is_reported_not_replaced(conn):
    out = X.check_city(conn, "Copenhagen", pid(conn, "Copenhagen"), None, {"error": "HTTP 403"})
    assert out["checked"] == 0 and out["unavailable"] > 0 and out["agreement"] is None
    assert {s["outcome"] for s in out["samples"]} == {"unavailable"}


def test_every_sampled_edge_has_an_outcome_and_the_result_file_is_written(conn, tmp_path):
    layers = {c: (layer_around_edges(conn, c), info()) for c in X.CITY_ORDER}
    path, doc = X.run(conn, Q.latest_valid_run(conn), layers, str(tmp_path))
    saved = json.load(open(path))
    for city in X.CITY_ORDER:
        c = saved["cities"][city]
        assert all(s["outcome"] for s in c["samples"]) and c["checked"] == len(c["samples"])


def test_layer_download_follows_pages_and_reports_http_errors(monkeypatch):
    monkeypatch.setattr(X.time, "sleep", lambda s: None)
    pages = {"a": {"features": [1], "_links": {"next": {"href": "b"}}}, "b": {"features": [2]}}
    X.SOURCES["Amsterdam"]["url"] = "a"
    feats, meta = X.fetch_layer("Amsterdam", get=lambda url, h: (200, json.dumps(pages[url]).encode(), {}))
    assert feats == [1, 2] and meta["features_downloaded"] == 2 and len(meta["sha256"]) == 64
    with pytest.raises(RuntimeError, match="HTTP 403 on page 1"):
        X.fetch_layer("Amsterdam", get=lambda url, h: (403, b"", {}))


def test_layer_items_accepts_geojson_hal_and_plain_lists():
    assert X.layer_items({"features": [1], "_links": {"next": {"href": "n"}}}) == ([1], "n")
    assert X.layer_items({"_embedded": {"edges": [1, 2]}}) == ([1, 2], None)
    assert X.layer_items([1, 2, 3]) == ([1, 2, 3], None)
    assert X.feature_geometry({"geometrie": {"type": "Point", "coordinates": [0, 0]}}) is not None


def test_next_page_link_is_found_in_object_or_list_form():
    assert X._next_url({"next": {"href": "n"}}) == "n"
    assert X._next_url([{"rel": "self", "href": "s"}, {"rel": "next", "href": "n"}]) == "n"
    assert X._next_url([{"rel": "self", "href": "s"}]) is None and X._next_url(None) is None
    assert X.layer_items({"features": [1], "_embedded": [9]})[0] == [1]


def test_amsterdam_download_asks_for_a_small_box_around_each_point_and_converts_coordinates(monkeypatch):
    from pyproj import Transformer
    monkeypatch.setattr(X.time, "sleep", lambda s: None)
    x, y = Transformer.from_crs(4326, 28992, always_xy=True).transform(4.9, 52.37)

    def feat(i):
        return {"id": f"edges.{i}", "properties": {"wegklasse": "fietspad"}, "geometry": {"type": "LineString", "coordinates": [[x + i, y], [x + i + 5, y]]}}

    urls = []

    def get(url, headers):
        urls.append(url)
        return 200, json.dumps({"features": [feat(0), feat(1)]}).encode(), {}

    feats, meta = X.fetch_amsterdam_near(get, [(4.9, 52.37), (4.9001, 52.37)])
    assert [f["id"] for f in feats] == ["edges.0", "edges.1"] and meta["requests"] == 2
    lon, lat = feats[0]["geometry"]["coordinates"][0]
    assert lon == pytest.approx(4.9, abs=0.001) and lat == pytest.approx(52.37, abs=0.001)
    assert len(urls) == 2 and all("BBOX=" in u and "EPSG::28992" in u for u in urls)


def test_amsterdam_download_reports_service_errors_and_oversized_answers(monkeypatch):
    monkeypatch.setattr(X.time, "sleep", lambda s: None)
    with pytest.raises(RuntimeError, match="HTTP 400 on WFS request 1 of 1: bad"):
        X.fetch_amsterdam_near(lambda url, h: (400, b"bad", {}), [(4.9, 52.37)])
    full = json.dumps({"features": [{"id": i, "geometry": {"type": "Point", "coordinates": [0, 0]}} for i in range(5)]}).encode()
    with pytest.raises(RuntimeError, match="page limit"):
        X.fetch_amsterdam_near(lambda url, h: (200, full, {}), [(4.9, 52.37)], page_size=5)


def test_sample_points_match_the_sampled_edges(conn):
    pts = X.sample_points_lonlat(conn, "Amsterdam", pid(conn, "Amsterdam"))
    assert len(pts) == len(X.sample_edges(conn, pid(conn, "Amsterdam")))
    assert all(4 < lon < 5.5 and 52 < lat < 53 for lon, lat in pts)


def test_matched_samples_keep_the_road_class_of_the_municipal_feature(conn):
    feats = layer_around_edges(conn, "Amsterdam", 5.0)
    for f in feats:
        f["properties"] = {"wegklasse": "fietspad"}
    out = X.check_city(conn, "Amsterdam", pid(conn, "Amsterdam"), feats, info())
    assert out["samples"][0]["municipal_properties"] == {"wegklasse": "fietspad"}
