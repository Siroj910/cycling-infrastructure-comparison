# Checkpoint 4: working end-to-end system

## Value statement
This component enables the city cycling planner to see, for the latest valid paired snapshot of Amsterdam and Copenhagen, the four indicators, the cells behind them, the disconnected network components and the data quality of the source, and to review candidate network gaps with recorded evidence, resulting in a stored, reproducible comparison in which every figure can be traced to a snapshot, a source and a code version.

## What runs (clean checkout)
```
pip install -r requirements.txt
python -m pytest -q
python -m bikecollect.load --all        # raw snapshots -> SQLite
python -m bikecollect.analyse           # network, indicators, model, candidate gaps -> database and results/
python -m bikecollect.query save        # the six approved queries -> results/queries/*.json
python -m bikecollect.web               # dashboard at http://127.0.0.1:5000
```
The dashboard reads stored results only. It makes no live API call and needs no credentials.

## Path of one new record
collect (`scripts/run_pair.sh N`) -> `load` (checks C1-C7, P1-P6, duplicate quarantine) -> `analyse` (network, indicators, candidate gaps, `city_indicators`, `cell_metrics`) -> dashboard page or `/api/<query>`. `tests/test_web.py::test_a_new_record_reaches_the_dashboard_and_the_api` runs this path on a synthetic record.

## The six approved queries (proposal section 4D)
| Query | Answers |
|---|---|
| `indicators` | the four indicators for both cities in one paired snapshot |
| `cell_protection` | protection share, bounds and unknown share per 1 km cell |
| `components` | disconnected components by core facility length |
| `record_quality` | invalid, duplicate and quarantined records by rule |
| `source_freshness` | source age, collection outcome, distinct way ids, repeated response hashes |
| `gap_candidates` | candidate gaps with review evidence and status |

Saved outputs for the primary pair are in `results/queries/`; each file names the processing runs it came from.

## Candidate gaps and review
- Candidate: an internal dead-end node within 30 m of a node of another component. Grade-separated pairs (bridge, tunnel, layer) and nodes within 50 m of the outer boundary are excluded; repeated endpoint pairs are merged.
- Up to 20 candidates per city by distance then id, plus 20 random non-flagged junctions per city as controls (seed 50000310).
- Statuses: processing error, mapping discrepancy, intended or grade-separated connection, unresolved, corroborated candidate for field investigation. Any status except unresolved needs an evidence URL; the reviewer is always recorded.
- A recheck is stored as a second review row; the dashboard shows how many kept their first status (target 9 of 10).
- A candidate is a mapped discontinuity. It is not a proposed construction project.

## Municipal cross-check
`python -m bikecollect.crosscheck` draws 50 random facility edges per city (seed 50000310, edges with length counted in L), downloads the Copenhagen `cykeldata_kk` layer and, for Amsterdam, the Loop- en fietsnetwerk features in a 25 m box around each sampled edge (the Amsterdam layer is cut into pieces a few metres long, so a whole window cannot be paged through), and records for each edge whether a municipal feature lies within 15 m of its midpoint. Output: `results/crosscheck_<run>.json` with every sampled edge and its outcome, the agreement rate and a Wilson 95% interval. A layer that cannot be downloaded is reported as unavailable (an Amsterdam key, if needed, is read from `AMSTERDAM_API_KEY` and never stored; a catalogue download can be used with `--file Amsterdam=path.geojson`). The Amsterdam layer also contains footpath classes, so each match records the road class of the nearest feature and the result file counts matches whose nearest feature is a footpath class; report both. There is no pass mark; a disagreement is evidence for review, not proof of an error.

## Dashboard
Overview, cells, components (SVG map: largest component blue, next four orange, rest grey, selected candidates ringed), quality and freshness, gap list and a review form per candidate. Errors give a 404 or 400 with a message; with no valid pair the pages say so.

## Test spec (checkpoint 4 additions)
| Test | Shows |
|---|---|
| two dead ends in different components form one candidate | gap rule |
| pairs beyond 30 m or inside one component are not candidates | gap rule limits |
| bridge or layer separated pairs excluded | grade separation |
| dead ends near the outer boundary excluded | boundary effect |
| only 20 closest selected; reproducible | selection |
| controls are non-flagged junctions with a fixed seed | controls |
| review needs a status, a reviewer and evidence | validation |
| recheck consistency | reliability |
| six approved queries run; cell rows add up to the indicator length | query layer |
| queries fail clearly without a valid pair | failure case |
| new record reaches the dashboard and API | end to end |
| unknown query, run or candidate give 404; no valid pair says so | failure handling |
| a review is saved from one form submission; invalid ones refused | workflow |
| 30 page requests, 95th percentile under 2 s | performance |
| Wilson interval, seeded sample, 15 m match rule, unavailable layer, layer paging | cross-check |

89 tests pass.

## Limits to state in the report
- The 48-hour rechecks are not done yet. The cross-check code is tested on fake layers; the real run depends on the municipal services being reachable.
- Candidates are screened on mapped geometry only. Evidence for or against a gap comes from the reviewer, not from the program.
- Same limits as checkpoint 3: two fixed windows, mapped density reflects mapping conventions, protection means separated in the map.
