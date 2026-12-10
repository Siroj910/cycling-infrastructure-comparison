# Collection run 20261210T122711Z (pair 3)

Assessed post-approval collection. Pair valid: **True** on https://maps.mail.ru/osm/tools/overpass/api/interpreter
Code: 3ea2126f62169c86599ca7aab63877e5076ffe9e (uncommitted changes: False)

## Service 1: https://overpass-api.de/api/interpreter

| Item | Amsterdam | Copenhagen |
|---|---|---|
| request_utc | 2026-12-10T12:27:11Z | - |
| response_utc | 2026-12-10T12:27:53Z | - |
| source_ts | 2026-12-10T12:26:04Z | - |
| http_status | 200 | - |
| response_sha256 | e0b6c1df202b2803b216f57bbc4d9d4bdc91a27753e7fd1e6d82f2fef89e2cc7 | - |
| C1_http_200 | True | False |
| C2_json_parsed | True | False |
| C3_no_runtime_remark | True | False |
| C4_source_timestamp | True | False |
| C5_count_matches | True | False |
| C6_way_structure | True | False |
| C7_within_envelope | True | False |
| eligible_ways | 7716 | - |
| core_segments_lower | 3348 | - |
| core_segments_upper | 7379 | - |
| L_km | 421.96 | - |
| primary_P_U_X_pct | {'P': 87.3, 'U': 12.7, 'X': 0.0} | - |
| known_share_pct | 100.0 | - |
| protected_ratio_P_over_PU_pct | 87.3 | - |
| crossing_share_of_L_pct | 0.4 | - |
| P_pct_excluding_crossings | 87.7 | - |
| routing_link_km_excluded_from_L | 0.01 | - |

Pair checks: PAIR_VALID=False, note=a request failed

## Service 2: https://maps.mail.ru/osm/tools/overpass/api/interpreter

| Item | Amsterdam | Copenhagen |
|---|---|---|
| request_utc | 2026-12-10T12:32:57Z | 2026-12-10T12:33:18Z |
| response_utc | 2026-12-10T12:33:17Z | 2026-12-10T12:33:28Z |
| source_ts | 2026-12-10T12:31:08Z | 2026-12-10T12:32:06Z |
| http_status | 200 | 200 |
| response_sha256 | fc28de29666b64196e02faa8d9854d073aa389ea0720fb0a9f6396da9b4eb2ff | b0a4cdca980a37cea37c4195af527379fc411790155df9ab6d4aa81049800434 |
| C1_http_200 | True | True |
| C2_json_parsed | True | True |
| C3_no_runtime_remark | True | True |
| C4_source_timestamp | True | True |
| C5_count_matches | True | True |
| C6_way_structure | True | True |
| C7_within_envelope | True | True |
| eligible_ways | 7716 | 4836 |
| core_segments_lower | 3348 | 2010 |
| core_segments_upper | 7379 | 4408 |
| L_km | 421.96 | 379.62 |
| primary_P_U_X_pct | {'P': 87.3, 'U': 12.7, 'X': 0.0} | {'P': 91.4, 'U': 8.6, 'X': 0.0} |
| known_share_pct | 100.0 | 100.0 |
| protected_ratio_P_over_PU_pct | 87.3 | 91.4 |
| crossing_share_of_L_pct | 0.4 | 0.4 |
| P_pct_excluding_crossings | 87.7 | 91.8 |
| routing_link_km_excluded_from_L | 0.01 | 0.05 |

Pair checks: P1_same_endpoint=True, P2_both_complete=True, P3_both_fresh_72h=True, P4_source_gap_24h=True, P5_pair_within_24h=True, P6_coverage_500=True, PAIR_VALID=True

## Request log

| service | try | request UTC | response UTC | status | bytes |
|---|---|---|---|---|---|
| https://overpass-api.de/api/interpreter | 1 | 2026-12-10T12:27:11Z | 2026-12-10T12:27:53Z | 200 | 6675154 |
| https://overpass-api.de/api/interpreter | 1 | 2026-12-10T12:27:54Z | 2026-12-10T12:27:55Z | 502 | 534 |
| https://overpass-api.de/api/interpreter | 2 | 2026-12-10T12:28:25Z | 2026-12-10T12:28:25Z | 502 | 534 |
| https://overpass-api.de/api/interpreter | 3 | 2026-12-10T12:30:25Z | 2026-12-10T12:30:25Z | 502 | 534 |
| https://maps.mail.ru/osm/tools/overpass/api/interpreter | 1 | 2026-12-10T12:30:25Z | 2026-12-10T12:30:26Z | 504 | 160 |
| https://maps.mail.ru/osm/tools/overpass/api/interpreter | 2 | 2026-12-10T12:30:56Z | 2026-12-10T12:30:57Z | 504 | 160 |
| https://maps.mail.ru/osm/tools/overpass/api/interpreter | 3 | 2026-12-10T12:32:57Z | 2026-12-10T12:33:17Z | 200 | 6675153 |
| https://maps.mail.ru/osm/tools/overpass/api/interpreter | 1 | 2026-12-10T12:33:18Z | 2026-12-10T12:33:28Z | 200 | 4329558 |
