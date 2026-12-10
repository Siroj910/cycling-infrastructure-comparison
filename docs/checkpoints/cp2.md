# Checkpoint 2: reliable collection and data quality

## Value statement
This component enables the city cycling planner to rely on the comparison between Amsterdam and Copenhagen by retrying failed requests, rejecting incomplete or stale pairs, quarantining duplicate facilities, flagging repeated responses, and routing uncertain facilities to a human gap review, resulting in indicators that are built only from complete, fresh, de-duplicated data with every exclusion recorded and explainable.

## What runs
1. Reliable collection (since CP1): fixed service order, retries with waits, freshness and pair rules C1-C7, P1-P6. Pair 3 (10 Dec) shows it working: service 1 failed for Copenhagen, the pair was rejected, service 2 gave a valid pair.
2. Duplicates and quarantine: `python -m bikecollect.load --all` quarantines duplicate facilities (same category and geometry), skips repeated way ids and flags identical raw responses. Quarantined rows stay in the database and are left out of the `analysis_features` view.
3. Cleaning rule for pairs: only snapshots from the valid service of a valid pair are used (`analysis_features`, queries).
4. Stakeholder queries: `python -m bikecollect.query list`
5. Gap review: `python -m bikecollect.review export` writes `reviews/gap_review_<run>.csv`; fill the `decision` column (confirm_P, confirm_U, confirm_X, exclude); `python -m bikecollect.review import <file>`.

## Test spec
| Test | File | Covers |
|---|---|---|
| duplicate geometry quarantined, left out of analysis, nothing deleted | tests/test_quality.py | duplicates |
| quarantine repeated adds nothing | tests/test_quality.py | idempotence |
| different geometry is not a duplicate | tests/test_quality.py | edge case |
| repeated way ids in one response skipped and counted | tests/test_quality.py | duplicates in raw data |
| identical raw responses flagged | tests/test_quality.py | stale data |
| queries ignore failed-pair snapshots and quarantined rows | tests/test_quality.py | cleaning |
| v1 database upgraded and keeps data | tests/test_quality.py | schema migration |
| gap review export lists only unreviewed X facilities | tests/test_quality.py | review workflow |
| gap review import rejects bad rows and imports nothing | tests/test_quality.py | invalid input |
| hash mismatch refused and logged | tests/test_load.py | integrity |

50 tests pass.

## Real data result
Pairs 1-3 loaded: 0 duplicates quarantined, 0 repeated responses, 2 facilities flagged for gap review (Amsterdam bridge cycle lane with an unrecognised separation value). The duplicate rules are tested on constructed cases because the real data contained none.

## Fix made at this checkpoint
CP1 queries used every snapshot of the latest valid run. When one service fails part-way (Pair 3), the failed service's Amsterdam snapshot would have been counted twice. Queries now read `analysis_features`, which keeps only snapshots with `pair_valid = 1`, and a regression test covers it.
