"""Municipal cross-check (proposal section 5B): 50 random facility edges per city, municipal feature within 15 m.

Usage:  python -m bikecollect.crosscheck [--run RUN_ID] [--db PATH] [--out results] [--file City=path.geojson ...]

Needs network access to the municipal services unless --file is given. An Amsterdam API key, if one is required, is
read from the environment variable AMSTERDAM_API_KEY and is never stored. A layer that cannot be obtained is reported
as unavailable; it is not replaced by anything else. Neither source is ground truth, so there is no pass mark.
"""
import argparse, hashlib, json, math, os, random, sys, time
from urllib.parse import quote
from datetime import datetime, timezone

from shapely.geometry import LineString, shape
from shapely.strtree import STRtree

from . import config as C, db as D
from .grid import Area
from .query import latest_valid_run

MATCH_M = 15.0
PAGE_PAUSE_S = 0.5
SAMPLE = 50
CITY_ORDER = ("Amsterdam", "Copenhagen")
SOURCES = {
    "Amsterdam": {"url": "https://api.data.amsterdam.nl/v1/loopfietsnetwerk/edges?_format=geojson&_pageSize=1000",
                  "name": "Loop- en fietsnetwerk, edges", "licence": "CC BY 4.0"},
    "Copenhagen": {"url": "https://wfs-kbhkort.kk.dk/k101/ows?service=WFS&version=2.0.0&request=GetFeature"
                          "&typeNames=k101%3Acykeldata_kk&outputFormat=application%2Fjson&srsName=EPSG%3A4326&count=10000",
                   "name": "k101:cykeldata_kk", "licence": "CC BY 4.0"},
}


def utc():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def wilson(k, n, z=1.96):
    """Wilson score interval for k agreements in n checks."""
    if n == 0:
        return None
    p = k / n
    d = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / d
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return [round(max(0.0, centre - half), 4), round(min(1.0, centre + half), 4)]


def http_get(url, headers=None):
    import requests
    r = requests.get(url, headers={"User-Agent": C.USER_AGENT, **(headers or {})}, timeout=(30, 120))
    return r.status_code, r.content, dict(r.headers)


def fetch_amsterdam_near(get, points_lonlat, radius_m=25.0, page_size=1000):
    """Amsterdam features within radius_m of each point (one small WFS box request per point), as WGS84 features.

    The Amsterdam layer is cut into pieces a few metres long, so a whole study window holds far more features than
    the service will page through; only the neighbourhood of each sampled edge is needed."""
    from pyproj import Transformer
    from shapely.geometry import mapping
    from shapely.ops import transform
    fwd = Transformer.from_crs(4326, 28992, always_xy=True)
    back = Transformer.from_crs(28992, 4326, always_xy=True)
    base = ("https://api.data.amsterdam.nl/v1/wfs/loopfietsnetwerk?SERVICE=WFS&VERSION=2.0.0&REQUEST=GetFeature&TYPENAMES=edges"
            f"&OUTPUTFORMAT=geojson&SRSNAME=urn:ogc:def:crs:EPSG::28992&COUNT={page_size}")
    headers = {"X-Api-Key": os.environ["AMSTERDAM_API_KEY"]} if os.environ.get("AMSTERDAM_API_KEY") else {}
    seen, out, raw_hash = set(), [], hashlib.sha256()
    for n, (lon, lat) in enumerate(points_lonlat):
        if n:
            time.sleep(PAGE_PAUSE_S)
        x, y = fwd.transform(lon, lat)
        box_rd = f"{x - radius_m:.0f},{y - radius_m:.0f},{x + radius_m:.0f},{y + radius_m:.0f}"
        status, body, _ = get(f"{base}&BBOX={box_rd},urn:ogc:def:crs:EPSG::28992", headers)
        if status != 200:
            snippet = body[:200].decode("utf-8", "replace") if body else ""
            raise RuntimeError(f"Amsterdam: HTTP {status} on WFS request {n + 1} of {len(points_lonlat)}: {snippet}")
        raw_hash.update(body)
        items = json.loads(body).get("features", [])
        if len(items) >= page_size:
            raise RuntimeError(f"Amsterdam: request {n + 1} returned {len(items)} features, the page limit; the box is too large")
        for f in items:
            if f.get("id") in seen or not f.get("geometry"):
                continue
            seen.add(f.get("id"))
            g = transform(back.transform, shape(f["geometry"]))
            out.append({"type": "Feature", "id": f.get("id"), "properties": f.get("properties") or {}, "geometry": mapping(g)})
    return out, {"source": "Loop- en fietsnetwerk, edges (WFS, box around each sampled edge)", "licence": SOURCES["Amsterdam"]["licence"],
                 "retrieved_utc": utc(), "features_downloaded": len(out), "requests": len(points_lonlat), "sha256": raw_hash.hexdigest()}


def fetch_layer(city, get=http_get, max_pages=500):
    """Download one municipal layer as GeoJSON features. Returns (features, info). Raises RuntimeError if unavailable."""
    headers = {}
    key = os.environ.get("AMSTERDAM_API_KEY")
    if city == "Amsterdam" and key:
        headers["X-Api-Key"] = key
    url, features, raw_hash = SOURCES[city]["url"], [], hashlib.sha256()
    for page in range(1, max_pages + 1):
        for attempt, wait in enumerate((0, 5, 20, 60)):
            time.sleep(wait if wait else (PAGE_PAUSE_S if page > 1 else 0))
            status, body, resp_headers = get(url, headers)
            if status == 200 or status not in (403, 429, 500, 502, 503, 504):
                break
        if status != 200:
            snippet = body[:200].decode("utf-8", "replace") if body else ""
            raise RuntimeError(f"{city}: HTTP {status} on page {page} ({len(features)} features so far): {snippet}")
        raw_hash.update(body)
        doc = json.loads(body)
        items, url = layer_items(doc)
        features += items
        if not url:
            break
    if not features:
        raise RuntimeError(f"{city}: the service returned no features")
    return features, {"source": SOURCES[city]["name"], "licence": SOURCES[city]["licence"], "retrieved_utc": utc(),
                      "features_downloaded": len(features), "sha256": raw_hash.hexdigest()}


def _next_url(links):
    """Next-page URL from a HAL links object ({'next': {'href': ...}}) or a list of {'rel': 'next', 'href': ...}."""
    if isinstance(links, dict):
        nxt = links.get("next")
        return nxt.get("href") if isinstance(nxt, dict) else nxt if isinstance(nxt, str) else None
    if isinstance(links, list):
        for link in links:
            if isinstance(link, dict) and link.get("rel") == "next":
                return link.get("href")
    return None


def layer_items(doc):
    """Features of one response page and the URL of the next page. Accepts GeoJSON, HAL JSON and plain lists."""
    if isinstance(doc, list):
        return doc, None
    items = doc.get("features")
    if items is None:
        embedded = doc.get("_embedded")
        if isinstance(embedded, dict):
            items = next((v for v in embedded.values() if isinstance(v, list)), [])
        else:
            items = embedded if isinstance(embedded, list) else []
    return items, _next_url(doc.get("_links"))


def read_layer(path):
    with open(path, "rb") as fh:
        body = fh.read()
    items, _ = layer_items(json.loads(body))
    return items, {"source": os.path.basename(path), "licence": "as supplied", "retrieved_utc": utc(),
                                     "features_downloaded": len(items),
                                     "sha256": hashlib.sha256(body).hexdigest()}


def feature_geometry(f):
    g = f.get("geometry") or f.get("geometrie") or (f.get("properties") or {}).get("geometrie")
    return shape(g) if g else None


def municipal_lines(features, area):
    """Project the features that touch the context window to the city's metric CRS."""
    window = area.context
    lines, props = [], []
    for f in features:
        g = feature_geometry(f)
        if g is None or g.is_empty:
            continue
        parts = list(g.geoms) if hasattr(g, "geoms") else [g]
        for p in parts:
            if p.geom_type != "LineString" or len(p.coords) < 2:
                continue
            line = LineString(area.to_metric([(x, y) for x, y, *_ in p.coords]))
            if line.intersects(window):
                lines.append(line)
                pr = f.get("properties") or {}
                props.append({k: pr.get(k) for k in ("wegklasse", "indicatie_voet_fiets", "kategorie", "kategori", "under_kategori") if k in pr})
    return lines, props


def sample_points_lonlat(conn, city, processing_run, seed=C.SEED):
    """Midpoints (lon, lat) of the sampled edges."""
    from pyproj import Transformer
    back = Transformer.from_crs(C.CITIES[city]["epsg"], 4326, always_xy=True)
    pts = []
    for r in sample_edges(conn, processing_run, seed):
        m = LineString(json.loads(r["geometry_json"])).interpolate(0.5, normalized=True)
        pts.append(back.transform(m.x, m.y))
    return pts


def sample_edges(conn, processing_run, seed=C.SEED, n=SAMPLE):
    """50 random edges that carry a facility counted in L and have core length (seeded, ordered by edge id)."""
    rows = conn.execute("""SELECT e.edge_id, e.way_id, e.geometry_json, GROUP_CONCAT(DISTINCT f.category) AS categories
                           FROM network_edges e JOIN edge_facilities f ON f.run_id = e.run_id AND f.edge_id = e.edge_id
                           WHERE e.run_id = ? AND e.core_length_m > 0 AND f.in_length = 1
                           GROUP BY e.edge_id ORDER BY e.edge_id""", (processing_run,)).fetchall()
    return random.Random(seed).sample(rows, min(n, len(rows)))


def check_city(conn, city, processing_run, features, info, seed=C.SEED):
    area = Area.for_city(city)
    samples = sample_edges(conn, processing_run, seed)
    if features is None:
        return {"layer": info, "checked": 0, "unavailable": len(samples), "matches": 0, "agreement": None,
                "wilson95": None, "samples": [{"edge_id": s["edge_id"], "way_id": s["way_id"], "categories": s["categories"],
                                               "outcome": "unavailable", "distance_m": None} for s in samples]}
    lines, props = municipal_lines(features, area)
    tree = STRtree(lines) if lines else None
    out = []
    for s in samples:
        mid = LineString(json.loads(s["geometry_json"])).interpolate(0.5, normalized=True)
        i = int(tree.nearest(mid)) if tree is not None else None
        d = float(lines[i].distance(mid)) if i is not None else None
        out.append({"municipal_properties": props[i] if i is not None and d is not None and d <= MATCH_M else None, "edge_id": s["edge_id"], "way_id": s["way_id"], "categories": s["categories"],
                    "x": round(mid.x, 1), "y": round(mid.y, 1), "distance_m": None if d is None else round(d, 1),
                    "outcome": "match" if d is not None and d <= MATCH_M else "no_municipal_feature_within_15m"})
    k = sum(o["outcome"] == "match" for o in out)
    foot = sum(1 for o in out if o["outcome"] == "match" and any("voet" in str(v).lower() or "footway" in str(v).lower()
                                                                for v in (o["municipal_properties"] or {}).values()))
    info = {**info, "features_in_window": len(lines)}
    return {"layer": info, "checked": len(out), "unavailable": 0, "matches": k, "matches_nearest_is_footpath_class": foot,
            "agreement": round(k / len(out), 4) if out else None, "wilson95": wilson(k, len(out)), "samples": out}


def run(conn, run_id, layers, out_dir="results"):
    """layers: {city: (features or None, info)}. Writes results/crosscheck_<run>.json."""
    doc = {"collection_run": run_id, "created_utc": utc(), "match_distance_m": MATCH_M, "seed": C.SEED,
           "note": "A disagreement is evidence for review, not proof that either source is wrong.", "cities": {}}
    for city in CITY_ORDER:
        pid = conn.execute("""SELECT pr.run_id FROM processing_runs pr JOIN snapshots s ON s.snapshot_id = pr.snapshot_id
                              WHERE s.run_id = ? AND s.city = ? AND s.pair_valid = 1""", (run_id, city)).fetchone()
        if pid is None:
            raise LookupError(f"no processing run for {city}; run python -m bikecollect.analyse first")
        features, info = layers[city]
        doc["cities"][city] = {"processing_run": pid[0], **check_city(conn, city, pid[0], features, info)}
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, f"crosscheck_{run_id}.json")
    with open(path, "w") as fh:
        json.dump(doc, fh, indent=1, sort_keys=True)
    return path, doc


def main(argv=None):
    ap = argparse.ArgumentParser(description="Municipal cross-check of 50 sampled facility edges per city.")
    ap.add_argument("--run")
    ap.add_argument("--db", default=D.DEFAULT_DB)
    ap.add_argument("--out", default="results")
    ap.add_argument("--file", action="append", default=[], metavar="CITY=PATH", help="use a downloaded GeoJSON layer")
    args = ap.parse_args(argv)
    files = dict(f.split("=", 1) for f in args.file)
    conn = D.connect(args.db)
    run_id = args.run or latest_valid_run(conn)
    if run_id is None:
        print("no valid pair in the database yet")
        return 1
    layers = {}
    for city in CITY_ORDER:
        try:
            if city in files:
                layers[city] = read_layer(files[city])
            elif city == "Amsterdam":
                pr = conn.execute("""SELECT pr.run_id FROM processing_runs pr JOIN snapshots s ON s.snapshot_id = pr.snapshot_id
                                     WHERE s.run_id = ? AND s.city = ? AND s.pair_valid = 1""", (run_id, city)).fetchone()
                if pr is None:
                    raise LookupError(f"no processing run for {city}; run python -m bikecollect.analyse first")
                layers[city] = fetch_amsterdam_near(http_get, sample_points_lonlat(conn, city, pr[0]))
            else:
                layers[city] = fetch_layer(city)
        except LookupError as e:
            print(e)
            return 1
        except Exception as e:
            print(f"{city}: layer unavailable ({e})")
            layers[city] = (None, {"source": SOURCES[city]["name"], "error": str(e), "retrieved_utc": utc()})
    try:
        path, doc = run(conn, run_id, layers, args.out)
    except LookupError as e:
        print(e)
        return 1
    for city, c in doc["cities"].items():
        print(f"{city}: {c['matches']} of {c['checked']} within {MATCH_M:.0f} m"
              + (f", Wilson 95% {c['wilson95']}" if c["wilson95"] else "") + (f", {c['unavailable']} unavailable" if c["unavailable"] else ""))
    print("written", path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
