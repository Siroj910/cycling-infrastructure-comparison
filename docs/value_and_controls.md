# Stakeholder value and data controls

Measured with `python -m bikecollect.value` (output in `results/value_measures.json`). Baselines are the targets in the approved proposal (section on acceptance targets), not a measured manual process. Timings were taken on the development environment; the report values must be re-run on the assessment laptop.

## Value measures: baseline against achieved

| Measure | Baseline (approved target) | Achieved | Source |
|---|---|---|---|
| Dashboard response, 30 requests, 95th percentile | under 2 s | 0.028 s | `value.response_times` |
| One-city processing from stored snapshots | under 300 s | 1.9 s | `value.processing_seconds` |
| Steps for a reviewer to reach evidence for a candidate | at most 3 UI actions | 2 (open the list, open the candidate page) | `tests/test_web.py::test_evidence_links_are_two_actions_from_the_start_page` |
| Rejected share of eligible source ways (worst city) | at most 5% | 0.0% | `value.collection_quality` |
| Accepted snapshots with response hash and raw file | 100% | 100% (2 of 2) | `value.collection_quality` |
| Gap cases a reviewer must inspect, pair 3 | every mapped candidate: 172 Amsterdam, 89 Copenhagen | 12 and 13 independent sites (20 candidates per city reviewed) | `gaps.sites` |

## Advanced collection and data-management controls

| Control | Where | Test |
|---|---|---|
| Duplicate detection with quarantine (rows kept, excluded from analysis, repeatable) | `bikecollect/quality.py`, table `quarantine`, view `analysis_features` | `tests/test_quality.py` (duplicate, repeat, different geometry) |
| Retry with service fallback and an attempt log per request | `bikecollect/collect.py`, `config.py` (service order, retry waits) | `tests/test_collect.py::test_failed_pair_is_logged_and_exit_code_nonzero` |
| Hash check of every raw response on load, mismatch refused and logged | `bikecollect/load.py`, table `quality_events` | `tests/test_load.py::test_raw_file_hash_mismatch_is_refused_and_logged` |
| Audit log of quality checks and a freshness rule (source at most 72 h old, pair at most 24 h apart) | `quality_events`, `check_repeated_responses`, queries 4 and 5 | `tests/test_quality.py` |
