"""Offline gap review (issue #6): export facilities that need a human decision, import the decisions.

Usage:  python -m bikecollect.review export [--run RUN_ID] [--out FILE]
        python -m bikecollect.review import FILE

A facility needs review when its protection is X (unknown, contradictory or flagged). Fill the
decision column with confirm_P, confirm_U, confirm_X or exclude, then import the file. Rows with an
empty decision are skipped. If any row is invalid nothing is imported.
"""
import argparse, csv, os, sys
from datetime import datetime, timezone

from . import db as D
from .query import latest_valid_run

DECISIONS = ("confirm_P", "confirm_U", "confirm_X", "exclude")
COLUMNS = ["snapshot_id", "osm_way_id", "facility_no", "city", "category", "protection", "reason",
           "tags_json", "decision", "note"]

PENDING = """
SELECT snapshot_id, osm_way_id, facility_no, city, category, protection, reason, tags_json
FROM analysis_features f
WHERE run_id = ? AND protection = 'X'
  AND NOT EXISTS (SELECT 1 FROM gap_reviews g WHERE g.snapshot_id = f.snapshot_id
                  AND g.osm_way_id = f.osm_way_id AND g.facility_no = f.facility_no)
ORDER BY city, osm_way_id, facility_no"""


def export_pending(conn, path, run_id=None):
    run_id = run_id or latest_valid_run(conn)
    if run_id is None:
        raise LookupError("no valid pair in the database yet")
    rows = [dict(r) for r in conn.execute(PENDING, (run_id,))]
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", newline="") as fh:
        w = csv.DictWriter(fh, COLUMNS, restval="")
        w.writeheader()
        w.writerows(rows)
    return len(rows)


def import_decisions(conn, path):
    """Save the filled-in decisions. Raises ValueError listing every problem and imports nothing if any row is bad."""
    with open(path, newline="") as fh:
        reader = csv.DictReader(fh)
        missing = [c for c in COLUMNS if c not in (reader.fieldnames or [])]
        if missing:
            raise ValueError(f"missing columns: {', '.join(missing)}")
        rows = list(reader)
    good, problems, blank = [], [], 0
    for n, r in enumerate(rows, start=2):
        decision = (r["decision"] or "").strip()
        if not decision:
            blank += 1
            continue
        key = (r["snapshot_id"], r["osm_way_id"], r["facility_no"])
        if decision not in DECISIONS:
            problems.append(f"line {n}: decision {decision!r} is not one of {', '.join(DECISIONS)}")
        elif not conn.execute("""SELECT 1 FROM source_features WHERE snapshot_id = ? AND osm_way_id = ?
                                 AND facility_no = ?""", key).fetchone():
            problems.append(f"line {n}: no such facility {key}")
        else:
            good.append(key + (decision, (r["note"] or "").strip()))
    if problems:
        raise ValueError("; ".join(problems))
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    with conn:
        conn.executemany("""INSERT INTO gap_reviews (snapshot_id, osm_way_id, facility_no, decision, note,
                            reviewed_utc) VALUES (?, ?, ?, ?, ?, ?)""", [g + (now,) for g in good])
    return {"imported": len(good), "skipped_blank": blank}


def main(argv=None):
    ap = argparse.ArgumentParser(description="Gap review: export items to check, import decisions.")
    ap.add_argument("action", choices=["export", "import"])
    ap.add_argument("file", nargs="?")
    ap.add_argument("--run")
    ap.add_argument("--out")
    ap.add_argument("--db", default=D.DEFAULT_DB)
    args = ap.parse_args(argv)
    conn = D.connect(args.db)
    try:
        if args.action == "export":
            run_id = args.run or latest_valid_run(conn)
            out = args.out or os.path.join("reviews", f"gap_review_{run_id}.csv")
            print(f"{export_pending(conn, out, run_id)} facilities to review -> {out}")
        else:
            if not args.file:
                ap.error("import needs a file")
            print(import_decisions(conn, args.file))
    except (ValueError, LookupError, OSError) as e:
        print(e)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
