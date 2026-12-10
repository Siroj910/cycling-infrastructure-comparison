# AI use log

Dated record of AI assistance (tool, what was asked, what was produced, what I checked or changed).
Commits up to 28 Oct 2026 made with AI help carry a `Co-Authored-By: Claude` trailer. Later commits are under my name only; AI help is recorded in this log instead.

## 2026-10-28 (Wed)

- **Tool:** Claude (Anthropic), chat session.
- **Asked:** set up the repository from my approved collector, write the six Week 6 issues, and build the `collect` command (issue #1).
- **Produced:**
  - Baseline commit of the approved collector (no code changes; 27 tests pass on Python 3.12).
  - Issues #1-#6 with acceptance criteria.
  - `bikecollect/collect.py` (writes assessed pairs to `data/`, refuses `feasibility/`, records full queries, hashes, timestamps, attempts and code commit) and `tests/test_collect.py` (3 tests, no network). Collection rules are imported unchanged from the approved collector.
- **Checked:** all 30 tests pass; replaying the 26 Oct feasibility responses through `collect` gives the same counts and pair checks as the 26 Oct report (Amsterdam 3,326 / Copenhagen 2,024 lower-bound core segments, PAIR_VALID).
- **Also produced (issues #2, #3):** `bikecollect/db.py` (five-table SQLite schema, foreign keys and CHECK constraints enforced) with 2 tests; `bikecollect/load.py` (loads `data/<run_id>/` runs, verifies raw-file hashes, idempotent, refuses feasibility runs) with 4 tests. 36 tests in total.
- **Checked (loader):** loading the replayed 26 Oct pair gives 7,711 / 4,841 eligible ways and 421.1 / 381.0 km core length, matching the collector; 43 / 27 query-matched ways excluded by the classification rules are logged as warnings.
- **Pair 1:** Claude wrote a run script; I ran it on my Mac (Python 3.12.14). Run `20261028T065624Z` on overpass-api.de: PAIR_VALID, 3,328 / 2,024 lower-bound core segments, 421.15 / 381.0 km; loaded into SQLite (12,871 facilities). Claude then saved the procedure as `scripts/run_pair.sh` for pairs 2-4.
- **My review / changes:** _to fill in_

## 2026-12-07 (Mon)

- **Tool:** Claude (Anthropic), chat session.
- **Asked:** run the project, check its state, and build milestone 1 (query layer, issue #4).
- **Produced:** `bikecollect/query.py` (six queries and record retrieval with provenance, plus a command line), `tests/test_query.py` (5 tests), `docs/checkpoints/cp1.md` (value statement, demo script, test spec). 41 tests pass.
- **Also:** Pair 2 was collected by me on my Mac with `scripts/run_pair.sh 2` (run `20261207T045508Z`, valid).
- **Checked:** queries run on the real database; protection shares add up to 100%; record lookup returns source, times, hashes and code commit.
- **My review / changes:** _to fill in_

## 2026-12-10 (Thu)

- **Tool:** Claude (Anthropic), chat session.
- **Asked:** build milestone 2 (duplicates, quarantine, gap review) for checkpoint 2.
- **Produced:** `bikecollect/quality.py` (duplicate geometry quarantine, repeated response flag), `bikecollect/review.py` (gap review export and import), schema version 2 in `bikecollect/db.py` (quarantine, gap_reviews, analysis_features view, upgrade from version 1), loader changes in `bikecollect/load.py`, `tests/test_quality.py` (9 tests), `docs/checkpoints/cp2.md`. 50 tests pass.
- **Found and fixed:** my CP1 queries would have counted Amsterdam twice for Pair 3 (one service failed part-way). Queries now use `analysis_features`.
- **Checked:** loaded all 3 pairs into a fresh database; shares match the earlier results; no duplicates in real data; 2 facilities flagged for review.
- **My review / changes:** _to fill in_

## 2026-12-10 (Thu), evening

- **Tool:** Claude (Anthropic), chat session.
- **Asked:** build milestone 3 (statistical analysis, checkpoint 3) from my approved proposal v3 and addendum.
- **Produced:** `bikecollect/grid.py`, `network.py`, `metrics.py`, `stats.py`, `analyse.py`, `plots.py`; schema version 3 (processing_runs, network_nodes, network_edges, edge_facilities, edge_sources, cell_metrics); `tests/test_analysis.py` (16 tests); `docs/checkpoints/cp3.md`. 66 tests pass.
- **Found:** my CP1 queries differ from the six approved queries in the proposal; the approved ones will replace them. The approved gap review (candidate gaps between components) is not the same as the classification review I built in M2; it will be added later.
- **Checked:** totals and protection shares match the feasibility results and the collector reports; cell lengths reconcile to the core length; two-fit methods (full, Ord) agree; results are reproducible with the fixed seed.
- **My review / changes:** _to fill in_

## 2026-12-10 (Thu), night

- **Tool:** Claude (Anthropic), chat session.
- **Asked:** build milestone 4 (working end-to-end system, checkpoint 4).
- **Produced:** `bikecollect/gaps.py` (candidate gaps, controls, review records), `bikecollect/web.py` and templates (dashboard), the six approved queries in `bikecollect/query.py` (replacing my CP1 queries), schema version 4 (city_indicators, gap_candidates, gap_candidate_reviews), `tests/test_gaps.py`, `tests/test_web.py`, `docs/checkpoints/cp4.md`, saved query outputs in `results/queries/`. 83 tests pass.
- **Found and fixed:** a failed run against the shared database left a stale journal; I checked it, restored the database and kept the old journal in `_to_delete/`. The database is derived data and can be rebuilt with `load --all`.
- **Checked:** dashboard pages and API on the real data (95th percentile 0.03 s); candidates on real data: Amsterdam 172, Copenhagen 89 mapped candidates, 20 selected per city.
- **My review / changes:** _to fill in_

## 2026-12-10 (Thu), late evening

- **Tool:** Claude (Anthropic), chat session.
- **Asked:** add the municipal cross-check from my approved proposal and make gap review easier.
- **Produced:** `bikecollect/crosscheck.py` (seeded 50-edge sample per city, 15 m rule, Wilson interval), `tests/test_crosscheck.py` (6 tests), OSM links on the gap review page. 89 tests pass.
- **Limit:** Claude could not reach the municipal services from its own environment, so the code is tested on fake layers only; I run it on my Mac.
- **My review / changes:** _to fill in_
- **Also (22:30):** added a hint panel and way tags to the gap review page. Claude cannot reach OpenStreetMap or imagery from its environment, so the hint only reads stored data; the reviewer, status and evidence link are always entered by me.
- **Gap reviews, first 20 candidates per city (22:50-23:20):** I asked Claude to review them. It read current OpenStreetMap data through my Chrome (node tags, ways on each node, mapped features within about 25 m) and entered the reviews in the dashboard with reviewer "Claude (AI-assisted)". It did not look at imagery. Rule used: crossing or access tag at an end, or both ends on the same street way, means intended; water, bridge or barrier nearby means unresolved; two cycleway ends within 8 m with nothing between them means mapping discrepancy. Candidate 1 in Amsterdam was reviewed by me. Results: Amsterdam 17 intended, 2 unresolved, 1 mapping discrepancy; Copenhagen 14 intended, 6 unresolved. I will check a sample and correct any I disagree with.
- **Gap review correction (23:30):** I found that the 20 selected candidates per city are only 12 (Amsterdam) and 13 (Copenhagen) separate junctions, because several node pairs sit at the same place. Seven of them had been given different statuses. Claude added site numbers to the dashboard (candidates within 40 m), looked at the map for the two Amsterdam sites, and corrected the reviews so that each site has one status. Amsterdam is now 2 mapping discrepancy and 18 intended; Copenhagen 10 intended and 10 unresolved, where tags and the map did not settle it. The method as approved is unchanged; the site grouping is a reporting aid, and the report will say the review covers 25 sites.

## 2026-12-11 (Fri), just after midnight

- **Tool:** Claude (Anthropic), chat session.
- **Asked:** review the 40 control junctions (20 per city, seed 50000310) with the same method as the gap candidates.
- **Done:** Claude read current OpenStreetMap data around each control through my Chrome (area about 100 m by 140 m) and looked for a cycle path end that is not connected to any other way within 30 m of the junction. It found none for all 40 controls (the nearest unconnected ends were more than 80 m away, and those are cut-off ways at the edge of the downloaded area). All 40 were entered in the dashboard with reviewer "Claude (AI-assisted)", status intended or grade separated, the OSM node as evidence, and a note that no discontinuity was found. No imagery was used.
- **Limit:** the status list has no "no gap" value, so intended or grade separated was used for connected junctions. The report must say this. Candidates: 2 of 40 are mapping discrepancies, controls 0 of 40; with 25 independent sites this is a small comparison and is not a test.
- **My review / changes:** _to fill in_

## 2026-12-11 (Fri), early morning

- **Tool:** Claude (Anthropic), chat session.
- **Asked:** value measures against the approved targets, data-control evidence, and a first draft of the report.
- **Produced:** `bikecollect/value.py`, `tests/test_value.py`, one more test in `tests/test_web.py`, `docs/value_and_controls.md`, `results/value_measures.json` (103 tests pass); a draft of the report (cover page, Sections 1 to 6, appendices) written from the approved proposal, the analysis output and this repository.
- **Limit:** the value baselines are the approved targets, not a measured manual process. The draft has marked gaps (approval reference, academic year, recheck result, clean-checkout result, final hash) that I must fill in myself.
- **My review / changes:** _to fill in_
