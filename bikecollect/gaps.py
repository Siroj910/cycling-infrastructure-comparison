"""Candidate gaps between network components and their review (proposal section 5A).

A candidate is an internal dead-end node within 30 m of a node of another component. Grade-separated pairs
and nodes near the outer collection boundary are excluded, repeated endpoint pairs are merged. Up to 20
candidates per city (by distance, then id) plus 20 random non-flagged junctions are selected for review.
A candidate is a mapped discontinuity, not a proposed construction project.
"""
import argparse, csv, os, random, sys
from datetime import datetime, timezone

import numpy as np
from scipy.spatial import cKDTree

from . import config as C

GAP_DISTANCE_M = 30.0
SITE_M = 40.0
BOUNDARY_M = 50.0
PER_CITY = 20
STATUSES = ("processing_error", "mapping_discrepancy", "intended_or_grade_separated", "unresolved",
            "corroborated_for_field_investigation")


def _now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _separated(tags_a, tags_b):
    """True when the two sides are on different levels (bridge, tunnel or layer)."""
    def level(ts):
        out = set()
        for t in ts:
            if t.get("bridge") not in (None, "no"):
                out.add("bridge")
            if t.get("tunnel") not in (None, "no"):
                out.add("tunnel")
            out.add("layer" + str(t.get("layer", "0")))
        return out
    la, lb = level(tags_a), level(tags_b)
    return bool((la | lb) & {"bridge", "tunnel"}) or ({x for x in la if x.startswith("layer")} != {x for x in lb if x.startswith("layer")})


def find_candidates(edges, graph, node_xy, area, snapshot_key, seed=C.SEED):
    """Return (candidates, controls) as lists of dicts. Edges must carry their component ids."""
    comp, tags_at = {}, {}
    for e in edges:
        comp[e.start_node] = comp[e.end_node] = e.component
        for n in (e.start_node, e.end_node):
            tags_at.setdefault(n, []).extend(f.tags for f in e.facilities)
    nodes = sorted(node_xy)
    xy = np.array([node_xy[n] for n in nodes])
    tree = cKDTree(xy)
    ok = lambda n: area.distance_to_context_edge(*node_xy[n]) >= BOUNDARY_M
    seen, cands = set(), []
    for a in nodes:
        if graph.degree(a) != 1 or not area.in_core(*node_xy[a]) or not ok(a):
            continue
        for j in tree.query_ball_point(node_xy[a], GAP_DISTANCE_M):
            b = nodes[j]
            if b == a or comp.get(b) == comp.get(a) or not ok(b) or _separated(tags_at[a], tags_at[b]):
                continue
            key = tuple(sorted((a, b)))
            if key in seen:
                continue
            seen.add(key)
            dist = float(np.hypot(*(np.array(node_xy[a]) - np.array(node_xy[b]))))
            cands.append({"candidate_id": f"{snapshot_key}:{key[0]}-{key[1]}", "kind": "candidate", "node_a": key[0],
                          "node_b": key[1], "distance_m": dist, "component_a": comp[key[0]], "component_b": comp[key[1]], "selected_rank": None})
    cands.sort(key=lambda c: (c["distance_m"], c["candidate_id"]))
    for rank, c in enumerate(cands[:PER_CITY], start=1):
        c["selected_rank"] = rank
    flagged = {c["node_a"] for c in cands} | {c["node_b"] for c in cands}
    junctions = [n for n in nodes if graph.degree(n) >= 3 and area.in_core(*node_xy[n]) and ok(n) and n not in flagged]
    picked = random.Random(seed).sample(junctions, min(PER_CITY, len(junctions)))
    controls = [{"candidate_id": f"{snapshot_key}:junction-{n}", "kind": "control", "node_a": n, "node_b": None,
                 "distance_m": None, "component_a": comp[n], "component_b": None, "selected_rank": r}
                for r, n in enumerate(sorted(picked), start=1)]
    return cands, controls


def save_candidates(conn, run_id, cands, controls):
    """Store candidates for one processing run. Safe to repeat."""
    with conn:
        conn.executemany("""INSERT OR IGNORE INTO gap_candidates VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                         [(run_id, c["candidate_id"], c["kind"], c["node_a"], c["node_b"], c["distance_m"],
                           c["component_a"], c["component_b"], c.get("selected_rank")) for c in cands + controls])
    return len(cands), len(controls)


def record_review(conn, run_id, candidate_id, status, reviewer, evidence_url="", evidence_date="",
                  uncertainty="", note="", recheck=False):
    if status not in STATUSES:
        raise ValueError(f"status must be one of: {', '.join(STATUSES)}")
    if not (reviewer or "").strip():
        raise ValueError("reviewer is required")
    if status != "unresolved" and not (evidence_url or "").strip():
        raise ValueError("an evidence URL is required unless the status is unresolved")
    if not conn.execute("SELECT 1 FROM gap_candidates WHERE run_id = ? AND candidate_id = ?", (run_id, candidate_id)).fetchone():
        raise LookupError(f"no such candidate: {candidate_id}")
    with conn:
        cur = conn.execute("""INSERT INTO gap_candidate_reviews (run_id, candidate_id, status, evidence_url, evidence_date,
                              reviewer, uncertainty, note, is_recheck, reviewed_utc) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                           (run_id, candidate_id, status, evidence_url.strip(), evidence_date.strip(), reviewer.strip(),
                            uncertainty.strip(), note.strip(), int(bool(recheck)), _now()))
    return cur.lastrowid


def recheck_consistency(conn, run_id):
    """Share of rechecked cases whose latest recheck matches the current status (target: 9 of 10 per city).

    A correction made before the recheck replaces the earlier review; only reviews that are not rechecks count."""
    rows = conn.execute("""
        SELECT c.candidate_id, r1.status AS first, r2.status AS again
        FROM gap_candidates c
        JOIN gap_candidate_reviews r1 ON r1.run_id = c.run_id AND r1.candidate_id = c.candidate_id AND r1.is_recheck = 0
             AND r1.review_id = (SELECT MAX(review_id) FROM gap_candidate_reviews
                                 WHERE run_id = c.run_id AND candidate_id = c.candidate_id AND is_recheck = 0)
        JOIN gap_candidate_reviews r2 ON r2.run_id = c.run_id AND r2.candidate_id = c.candidate_id AND r2.is_recheck = 1
             AND r2.review_id = (SELECT MAX(review_id) FROM gap_candidate_reviews
                                 WHERE run_id = c.run_id AND candidate_id = c.candidate_id AND is_recheck = 1)
        WHERE c.run_id = ?""", (run_id,)).fetchall()
    same = sum(r["first"] == r["again"] for r in rows)
    return {"rechecked": len(rows), "same_status": same, "share": same / len(rows) if rows else None}


SHOWN_TAGS = ("highway", "cycleway", "bicycle", "foot", "access", "barrier", "bridge", "tunnel", "layer", "surface", "name", "oneway")


def hint(distance_m, tags):
    """A plain reading of stored data to speed up review. It is a hint, not a review and not evidence."""
    notes = []
    flat = {k: str(v) for t in tags for k, v in t.items()}
    if distance_m is not None and distance_m <= 2:
        notes.append("The two ends are within 2 m: often a missing shared node in the map. Check the node pages.")
    elif distance_m is not None and distance_m <= 10:
        notes.append("The ends are close together: look for a short missing link, a kerb or a barrier between them.")
    if flat.get("access") in ("private", "no") or flat.get("bicycle") in ("no", "dismount", "private"):
        notes.append("An access or bicycle restriction is tagged: the end may be intended.")
    if "barrier" in flat:
        notes.append("A barrier is tagged: the end may be intended.")
    if any(t.get("cycleway") == "crossing" or t.get("highway") == "crossing" for t in tags):
        notes.append("A crossing is involved: check whether the other side is mapped.")
    return notes or ["Nothing in the stored tags explains the gap. Look at the map and the aerial imagery."]


def export_reviews(conn, path):
    """Write every review (first reviews and rechecks) with its candidate to a CSV file that can be committed."""
    rows = conn.execute("""SELECT s.city, g.candidate_id, g.kind, g.selected_rank, g.distance_m, g.component_a, g.component_b,
                           r.review_id, r.is_recheck, r.status, r.reviewer, r.evidence_url, r.evidence_date, r.uncertainty, r.note, r.reviewed_utc
                           FROM gap_candidate_reviews r
                           JOIN gap_candidates g ON g.run_id = r.run_id AND g.candidate_id = r.candidate_id
                           JOIN processing_runs pr ON pr.run_id = g.run_id JOIN snapshots s ON s.snapshot_id = pr.snapshot_id
                           ORDER BY s.city, g.kind, g.selected_rank, r.review_id""").fetchall()
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(rows[0].keys() if rows else ["city", "candidate_id", "status"])
        w.writerows([tuple(r) for r in rows])
    return len(rows)


def main(argv=None):
    from . import db as D
    ap = argparse.ArgumentParser(description="Candidate gap reviews.")
    ap.add_argument("what", choices=["export"])
    ap.add_argument("--db", default=D.DEFAULT_DB)
    ap.add_argument("--out", default=os.path.join("reviews", "gap_reviews.csv"))
    args = ap.parse_args(argv)
    n = export_reviews(D.connect(args.db), args.out)
    print(f"{n} reviews written to {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())


def sites(conn, run_id, site_m=SITE_M):
    """Group the selected candidates of one processing run into sites: candidates whose nodes lie within site_m of each
    other are one junction seen through several node pairs, so they are not independent cases and need one judgement.
    Returns {candidate_id: (site_number, [ranks at that site])}."""
    rows = conn.execute("""SELECT g.candidate_id, g.selected_rank, n.x, n.y FROM gap_candidates g
                           JOIN network_nodes n ON n.run_id = g.run_id AND n.node_id = g.node_a
                           WHERE g.run_id = ? AND g.kind = 'candidate' AND g.selected_rank IS NOT NULL
                           ORDER BY g.selected_rank""", (run_id,)).fetchall()
    parent = list(range(len(rows)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    for i in range(len(rows)):
        for j in range(i + 1, len(rows)):
            if np.hypot(rows[i]["x"] - rows[j]["x"], rows[i]["y"] - rows[j]["y"]) <= site_m:
                parent[find(j)] = find(i)
    groups = {}
    for i, r in enumerate(rows):
        groups.setdefault(find(i), []).append(i)
    out = {}
    for no, members in enumerate(sorted(groups.values(), key=lambda m: m[0]), start=1):
        ranks = [rows[i]["selected_rank"] for i in members]
        for i in members:
            out[rows[i]["candidate_id"]] = (no, ranks)
    return out
