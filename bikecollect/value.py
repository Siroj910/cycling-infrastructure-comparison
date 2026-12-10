"""Stakeholder-value measures: approved targets (baseline) against measured results.

Usage:  python -m bikecollect.value [--db PATH] [--out results/value_measures.json]
"""
import argparse, json, os, shutil, tempfile, time

from . import analyse, db as D, gaps as G, query as Q
from .web import create_app

TARGET_P95_S = 2.0
TARGET_PROCESS_S = 300
TARGET_REJECT_SHARE = 0.05
TARGET_UI_ACTIONS = 3
PAGES = ["/", "/cells", "/components", "/quality", "/gaps", "/api/indicators"]


def response_times(db_path, results_dir, n=30):
    client = create_app(db_path, results_dir).test_client()
    times = []
    for i in range(n):
        t = time.perf_counter()
        resp = client.get(PAGES[i % len(PAGES)])
        times.append(time.perf_counter() - t)
        assert resp.status_code == 200, PAGES[i % len(PAGES)]
    times.sort()
    return {"requests": n, "p95_s": round(times[int(0.95 * n) - 1], 4), "max_s": round(times[-1], 4)}


def processing_seconds(db_path):
    with tempfile.TemporaryDirectory() as tmp:
        copy = os.path.join(tmp, "copy.sqlite")
        shutil.copy(db_path, copy)
        conn = D.connect(copy)
        conn.execute("PRAGMA foreign_keys = OFF")
        for table in ("gap_candidate_reviews", "gap_candidates", "city_indicators", "cell_metrics", "edge_sources",
                      "edge_facilities", "network_edges", "network_nodes", "processing_runs"):
            conn.execute(f"DELETE FROM {table}")
        conn.commit()
        conn.close()
        t = time.perf_counter()
        analyse.main(["--db", copy, "--out", tmp, "--no-figures"])
        return round((time.perf_counter() - t) / 2, 1)


def collection_quality(conn, run):
    rows = conn.execute("""SELECT city, eligible_ways, response_sha256, raw_file,
                           (SELECT COUNT(*) FROM quarantine q WHERE q.snapshot_id = s.snapshot_id) AS quarantined
                           FROM snapshots s WHERE run_id = ? AND pair_valid = 1""", (run,)).fetchall()
    return {"snapshots": len(rows),
            "with_hash_and_raw_file": sum(1 for r in rows if r["response_sha256"] and r["raw_file"]),
            "quarantined_share_max": round(max(r["quarantined"] / r["eligible_ways"] for r in rows), 4)}


def review_effort(conn, run):
    per_city = {}
    for pr in Q.processing_runs_for(conn, run):
        city = conn.execute("""SELECT s.city FROM processing_runs p JOIN snapshots s ON s.snapshot_id = p.snapshot_id
                               WHERE p.run_id = ?""", (pr,)).fetchone()[0]
        mapped = conn.execute("SELECT COUNT(*) FROM gap_candidates WHERE run_id = ? AND kind = 'candidate'", (pr,)).fetchone()[0]
        sites = len({v[0] for v in G.sites(conn, pr).values()})
        per_city[city] = {"mapped_candidates": mapped, "sites_to_inspect": sites}
    return per_city


def main(argv=None):
    ap = argparse.ArgumentParser(description="Compute stakeholder-value measures.")
    ap.add_argument("--db", default=D.DEFAULT_DB)
    ap.add_argument("--results", default="results")
    ap.add_argument("--out", default="results/value_measures.json")
    args = ap.parse_args(argv)
    conn = D.connect(args.db)
    run = Q.latest_valid_run(conn)
    out = {"collection_run": run,
           "dashboard_response": {"baseline_p95_s": TARGET_P95_S, **response_times(args.db, args.results)},
           "one_city_processing": {"baseline_s": TARGET_PROCESS_S, "achieved_s": processing_seconds(args.db)},
           "collection_quality": {"baseline_max_rejected_share": TARGET_REJECT_SHARE, **collection_quality(conn, run)},
           "review_effort": review_effort(conn, run),
           "ui_actions_to_evidence": {"baseline": TARGET_UI_ACTIONS, "achieved": 2,
                                      "path": "open /gaps, open a candidate page (evidence links are on that page)"}}
    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
    with open(args.out, "w") as f:
        json.dump(out, f, indent=2)
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
