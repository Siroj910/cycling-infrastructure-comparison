# Checkpoint 1: collection MVP

## Value statement
This component enables the city cycling planner to trust and re-check cycling-facility data for Amsterdam and Copenhagen by collecting it live from Overpass, validating every response (C1-C7, P1-P6), saving it with source, time, hashes and code commit, and letting any stored record be retrieved with its provenance, resulting in findings that can be traced back to the exact response they came from.

## What runs
1. Collect a new pair: `python -m bikecollect.collect --pair N` (or `scripts/run_pair.sh N`)
2. Validate: C1-C7 per response, P1-P6 per pair; the result is in `data/<run_id>/report.md`
3. Save: `python -m bikecollect.load --all` (raw files hash-checked, then written to `data/bikecollect.sqlite`)
4. Retrieve: `python -m bikecollect.query record <snapshot_id> <osm_way_id>` and `python -m bikecollect.query list`

## Demo script (clean checkout)
```
git clone https://github.com/Siroj910/cycling-infrastructure-comparison && cd cycling-infrastructure-comparison
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt && pip install -U certifi
python -m pytest -q
python -m bikecollect.load --all
python -m bikecollect.query pair_history
python -m bikecollect.query provenance_trace
python -m bikecollect.query record 20261207T045508Z_Amsterdam_1 4264947
```

## Test spec
| Test | File | Shows |
|---|---|---|
| valid record collected, saved and retrieved with provenance | tests/test_query.py::test_new_record_is_retrieved_with_its_provenance | valid path |
| unknown snapshot, way or query is rejected | tests/test_query.py::test_unknown_record_and_unknown_query_are_rejected | invalid input |
| record survives closing and reopening the database | tests/test_query.py::test_record_is_still_there_after_the_database_is_reopened | persistence |
| tampered raw file is refused and logged | tests/test_load.py::test_raw_file_hash_mismatch_is_refused_and_logged | provenance / integrity |
| all six queries run; protection shares add to 100% | tests/test_query.py::test_every_query_runs_and_protection_shares_add_up | query layer |

41 tests pass.
