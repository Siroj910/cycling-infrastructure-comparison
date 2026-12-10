# cycling-infrastructure-comparison
Collects bike lane data for Amsterdam and Copenhagen from OpenStreetMap, checks its quality, stores it in a database and compares how well each city’s network protects cyclists. UDE5014CM coursework.

Approved 27 Oct 2026 (Version 3 + Addendum 26 Oct 2026). Tag `approval-baseline` marks the collector as approved.

## Setup (Python 3.12)

```
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
pip install -U certifi        # fixes the TLS errors seen with overpass-api.de
python -m pytest -q           # all tests should pass before any collection
```

## Collecting an assessed pair

```
python -m bikecollect.collect --pair 1     # scheduled days: 28 Oct, 31 Oct, 4 Nov, 7 Nov (pairs 1-4)
```

Or run the whole collection day (pull, tests, collect, load, commit, push) with `scripts/run_pair.sh <N>`;
it stops before collecting if any test fails or the code has uncommitted changes.

Writes `data/<run_id>/`: `raw_<city>_<service>.json.gz`, `provenance.json` (full queries, query and response
SHA-256, timestamps, every attempt including failures, C1-C7 / P1-P6 results, code commit) and `report.md`.
Exit code 0 = valid pair, 1 = no valid pair. Failed runs are kept and committed: they are evidence too.
Commit the code before collecting so `provenance.json` records a clean commit.

## Saving to the database

```
python -m bikecollect.load --all              # or: python -m bikecollect.load data/<run_id>
```

Builds `data/bikecollect.sqlite` (git-ignored; always rebuilt from the raw snapshots) with five tables:
`provenance`, `sources`, `snapshots`, `source_features`, `quality_events`. Each raw file is checked against its
SHA-256 in `provenance.json` before loading; a mismatch is logged and that snapshot is refused. Re-loading a run
does nothing.

## Queries, quality and review

```
python -m bikecollect.query list                  # the six approved queries
python -m bikecollect.query indicators            # latest valid pair
python -m bikecollect.query save                  # all six -> results/queries/*.json
python -m bikecollect.query record <snapshot_id> <osm_way_id>
python -m bikecollect.review export               # facilities that need a human decision -> reviews/*.csv
python -m bikecollect.review import <file.csv>
```

Loading a run quarantines duplicate facilities and flags repeated responses. Queries and analysis read the
`analysis_features` view: valid pairs only, quarantined facilities left out. Checkpoint notes are in `docs/checkpoints/`.

## Dashboard and gap review

```
python -m bikecollect.load --all && python -m bikecollect.analyse     # fills the tables the dashboard reads
python -m bikecollect.web                                           # http://127.0.0.1:5000
```

Pages: overview (four indicators and the spatial error result), cells, components with a map, data quality and
source freshness, and gap review. A candidate gap is a mapped dead end within 30 m of another component; reviewing one
is one form on its page. JSON for every query is at `/api/<query>`. See `docs/checkpoints/cp4.md`.

```
python -m bikecollect.crosscheck     # 50 sampled edges per city against the municipal layers -> results/crosscheck_<run>.json
```

## Analysis

```
pip install -r requirements.txt
python -m bikecollect.analyse        # latest valid pair: results/analysis_<run>.json, results/figures/, database tables
```

Network, indicators (density, protected share, connectivity, dead-end rate), spatial error model with checks D1-D3,
Moran's I with Holm correction and the sensitivity runs follow proposal v3 and its addendum. See `docs/checkpoints/cp3.md`.

## Feasibility run (pre-approval, not assessed)

`feasibility/20261026T142511Z/` holds the paired test from 26 Oct 2026. It is never moved into `data/` or used in
assessed analysis; `collect` refuses to write under `feasibility/`.
`python -m bikecollect.feasibility_pair` reproduces that test.
