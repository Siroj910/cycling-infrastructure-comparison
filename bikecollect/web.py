"""Local dashboard. It reads stored results only; no page makes a live API call.

Usage:  python -m bikecollect.web [--db PATH] [--port 5000]
Pages: /  /cells  /components  /quality  /gaps  /gaps/<candidate>   JSON: /api/<query>   health: /health
"""
import argparse, json, os
from collections import defaultdict

from flask import Flask, Response, abort, g, jsonify, redirect, render_template, request, send_from_directory, url_for

from pyproj import Transformer

from . import config as C, db as D, gaps as G, query as Q

CITIES = ("Amsterdam", "Copenhagen")
COLORS = {1: "#1b6ca8", "other": "#e67e22", "small": "#999999"}


def create_app(db_path=D.DEFAULT_DB, results_dir="results"):
    app = Flask(__name__)
    app.config.update(DB=db_path, RESULTS=results_dir)
    svg_cache = {}

    def conn():
        if "conn" not in g:
            g.conn = D.connect(app.config["DB"])
        return g.conn

    @app.teardown_appcontext
    def close(_):
        c = g.pop("conn", None)
        if c is not None:
            c.close()

    def selected_run():
        c = conn()
        run = request.args.get("run") or Q.latest_valid_run(c)
        if run and not c.execute("SELECT 1 FROM provenance WHERE run_id = ?", (run,)).fetchone():
            abort(404, f"unknown run {run}")
        return run

    def page(template, **ctx):
        run = selected_run()
        c = conn()
        ctx.update(run=run, processing_runs=Q.processing_runs_for(c, run) if run else [])
        return render_template(template, **ctx)

    def analysis_result(run):
        path = os.path.join(app.config["RESULTS"], f"analysis_{run}.json")
        if run and os.path.isfile(path):
            with open(path) as fh:
                return json.load(fh)
        return None

    @app.route("/health")
    def health():
        c = conn()
        return jsonify(status="ok", valid_pairs=c.execute("SELECT COUNT(*) FROM provenance WHERE pair_valid = 1").fetchone()[0])

    @app.route("/")
    def overview():
        run = selected_run()
        rows = Q.run_query(conn(), "indicators", run) if run else []
        return page("overview.html", rows=rows, analysis=analysis_result(run), figures=sorted(
            f for f in os.listdir(os.path.join(app.config["RESULTS"], "figures"))) if os.path.isdir(
            os.path.join(app.config["RESULTS"], "figures")) else [])

    @app.route("/cells")
    def cells():
        run = selected_run()
        rows = Q.run_query(conn(), "cell_protection", run) if run else []
        grids = defaultdict(lambda: [[None] * 8 for _ in range(8)])
        for r in rows:
            grids[r["city"]][r["cell_id"] // 8][r["cell_id"] % 8] = r
        top = max((r["length_km"] for r in rows), default=1) or 1
        return page("cells.html", rows=rows, grids={c: grids[c][::-1] for c in grids}, top=top)

    @app.route("/components")
    def components():
        run = selected_run()
        rows = Q.run_query(conn(), "components", run) if run else []
        return page("components.html", rows=rows, cities=CITIES)

    @app.route("/quality")
    def quality():
        run = selected_run()
        c = conn()
        return page("quality.html", quality=Q.run_query(c, "record_quality", run) if run else [],
                    freshness=Q.run_query(c, "source_freshness", run) if run else [])

    @app.route("/gaps")
    def gap_list():
        run = selected_run()
        c = conn()
        rows = Q.run_query(c, "gap_candidates", run) if run else []
        site_of = {}
        for pr in (Q.processing_runs_for(c, run) if run else []):
            site_of.update(G.sites(c, pr))
        for r in rows:
            r["site"] = site_of.get(r["candidate_id"], (None, []))[0]
        n_sites = {r["city"]: len({x["site"] for x in rows if x["city"] == r["city"] and x["site"]}) for r in rows}
        reviewed = sum(r["status"] != "not reviewed" for r in rows)
        consistency = {pr: G.recheck_consistency(c, pr) for pr in Q.processing_runs_for(c, run)} if run else {}
        return page("gaps.html", rows=rows, n_sites=n_sites, reviewed=reviewed, consistency=consistency, statuses=G.STATUSES)

    def candidate_context(candidate_id):
        c = conn()
        cand = c.execute("""SELECT g.*, s.city FROM gap_candidates g JOIN processing_runs pr ON pr.run_id = g.run_id
                            JOIN snapshots s ON s.snapshot_id = pr.snapshot_id WHERE g.candidate_id = ?""", (candidate_id,)).fetchone()
        if cand is None:
            abort(404, f"no such candidate: {candidate_id}")
        nodes = [dict(r) for r in c.execute("""SELECT node_id, x, y FROM network_nodes WHERE run_id = ? AND node_id IN (?, ?)""",
                                            (cand["run_id"], cand["node_a"], cand["node_b"] or cand["node_a"]))]
        nd = (cand["node_a"], cand["node_b"] or cand["node_a"])
        ways = []
        for r in c.execute("""SELECT DISTINCT e.way_id, e.component_id, f.category, f.protection, sf.tags_json
                    FROM network_edges e JOIN edge_facilities f ON f.run_id = e.run_id AND f.edge_id = e.edge_id
                    JOIN edge_sources es ON es.run_id = f.run_id AND es.edge_id = f.edge_id AND es.facility_no = f.facility_no
                    JOIN source_features sf ON sf.snapshot_id = es.snapshot_id AND sf.osm_way_id = es.osm_way_id AND sf.facility_no = es.facility_no
                    WHERE e.run_id = ? AND (e.start_node_id IN (?, ?) OR e.end_node_id IN (?, ?))""", (cand["run_id"],) + nd * 2):
            tags = json.loads(r["tags_json"])
            ways.append({"way_id": r["way_id"], "component_id": r["component_id"], "category": r["category"],
                         "protection": r["protection"], "tags": {k: tags[k] for k in G.SHOWN_TAGS if k in tags}})
        back = Transformer.from_crs(C.CITIES[cand["city"]]["epsg"], 4326, always_xy=True)
        for n in nodes:
            n["lon"], n["lat"] = back.transform(n["x"], n["y"])
        hints = G.hint(cand["distance_m"], [w["tags"] for w in ways])
        same_site = G.sites(c, cand["run_id"]).get(candidate_id, (None, []))
        reviews = [dict(r) for r in c.execute("SELECT * FROM gap_candidate_reviews WHERE run_id = ? AND candidate_id = ? ORDER BY review_id",
                                              (cand["run_id"], candidate_id))]
        return dict(cand=dict(cand), nodes=nodes, ways=ways, hints=hints, same_site=same_site, reviews=reviews, statuses=G.STATUSES)

    @app.route("/gaps/<path:candidate_id>", methods=["GET", "POST"])
    def gap_detail(candidate_id):
        ctx = candidate_context(candidate_id)
        error = None
        if request.method == "POST":
            f = request.form
            try:
                G.record_review(conn(), ctx["cand"]["run_id"], candidate_id, f.get("status", ""), f.get("reviewer", ""),
                                f.get("evidence_url", ""), f.get("evidence_date", ""), f.get("uncertainty", ""),
                                f.get("note", ""), recheck=bool(f.get("is_recheck")))
                return redirect(url_for("gap_detail", candidate_id=candidate_id), code=303)
            except ValueError as e:
                error = str(e)
                ctx = candidate_context(candidate_id)
        resp = render_template("gap.html", error=error, run=request.args.get("run"), processing_runs=[], **ctx)
        return Response(resp, status=400 if error else 200)

    def build_svg(pid, city, candidates):
        area_half = 5000
        edges = conn().execute("SELECT component_id, geometry_json FROM network_edges WHERE run_id = ?", (pid,)).fetchall()
        cx = conn().execute("SELECT AVG(x), AVG(y) FROM network_nodes WHERE run_id = ? AND in_core = 1", (pid,)).fetchone()
        x0, y0 = cx[0], cx[1]
        paths = {"main": [], "other": [], "small": []}
        for e in edges:
            pts = json.loads(e["geometry_json"])
            kind = "main" if e["component_id"] == 1 else "other" if (e["component_id"] or 99) <= 5 else "small"
            paths[kind].append("M" + " L".join(f"{(x - x0 + area_half) / 10:.1f} {(area_half - (y - y0)) / 10:.1f}" for x, y in pts))
        dots = "".join(f'<circle cx="{(x - x0 + area_half) / 10:.1f}" cy="{(area_half - (y - y0)) / 10:.1f}" r="5" fill="none" stroke="#c0392b" stroke-width="2"/>'
                       for x, y in candidates)
        stroke = {"main": "#1b6ca8", "other": "#e67e22", "small": "#999"}
        body = "".join(f'<path d="{" ".join(p)}" fill="none" stroke="{stroke[k]}" stroke-width="0.8"/>' for k, p in paths.items())
        return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1000 1000" width="100%"><rect width="1000" height="1000" fill="#fff"/>'
                f'{body}{dots}<rect x="100" y="100" width="800" height="800" fill="none" stroke="#000" stroke-dasharray="4"/>'
                f'<text x="10" y="20" font-size="16">{city}: blue largest component, orange next four, grey others, red rings = candidate gaps</text></svg>')

    @app.route("/map/<city>.svg")
    def city_map(city):
        run = selected_run()
        c = conn()
        row = c.execute("""SELECT pr.run_id FROM processing_runs pr JOIN snapshots s ON s.snapshot_id = pr.snapshot_id
                           WHERE s.run_id = ? AND s.city = ? AND s.pair_valid = 1""", (run, city)).fetchone() if run else None
        if row is None:
            abort(404, f"no analysed snapshot for {city}")
        pid = row[0]
        if pid not in svg_cache:
            pts = [(r["x"], r["y"]) for r in c.execute("""SELECT n.x, n.y FROM gap_candidates g JOIN network_nodes n
                   ON n.run_id = g.run_id AND n.node_id = g.node_a WHERE g.run_id = ? AND g.kind = 'candidate'
                   AND g.selected_rank IS NOT NULL""", (pid,))]
            svg_cache[pid] = build_svg(pid, city, pts)
        return Response(svg_cache[pid], mimetype="image/svg+xml")

    @app.route("/figures/<path:name>")
    def figure(name):
        return send_from_directory(os.path.abspath(os.path.join(app.config["RESULTS"], "figures")), name)

    @app.route("/api/<name>")
    def api(name):
        if name not in Q.QUERIES:
            return jsonify(error=f"unknown query {name!r}", queries=list(Q.QUERIES)), 404
        run = selected_run()
        if run is None:
            return jsonify(error="no valid pair in the database yet"), 404
        return jsonify(query=name, collection_run=run, rows=Q.run_query(conn(), name, run))

    @app.errorhandler(404)
    def not_found(e):
        if request.path.startswith("/api/"):
            return jsonify(error=str(e.description)), 404
        return render_template("error.html", message=e.description, run=None, processing_runs=[]), 404

    return app


def main(argv=None):
    ap = argparse.ArgumentParser(description="Run the local dashboard.")
    ap.add_argument("--db", default=D.DEFAULT_DB)
    ap.add_argument("--results", default="results")
    ap.add_argument("--port", type=int, default=5000)
    args = ap.parse_args(argv)
    create_app(args.db, args.results).run(host="127.0.0.1", port=args.port)


if __name__ == "__main__":
    main()
