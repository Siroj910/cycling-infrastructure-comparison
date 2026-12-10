# Checkpoint 3: statistical analysis on own data

## Value statement
This component enables the city cycling planner to compare mapped cycling infrastructure in Amsterdam and Copenhagen by turning the latest valid paired snapshot into a facility network, four indicators and a spatial error model with pre-specified checks, resulting in a density comparison that is called statistically supported only when its model checks hold, and in sensitivity results that show which conclusions survive different mapping assumptions.

## What runs
```
pip install -r requirements.txt
python -m bikecollect.load --all
python -m bikecollect.analyse          # latest valid pair -> results/analysis_<run>.json, results/figures/*.png, database tables
```
Pipeline: `grid.py` (8 km core, 1 km buffer, 64 cells per city) -> `network.py` (ways split at shared nodes, undirected graph, components) -> `metrics.py` (density, protection, connectivity, continuity, sensitivity variants) -> `stats.py` (OLS baseline, ML spatial error model, checks D1-D3, Moran's I with Holm) -> `analyse.py` (orchestration, results file, database rows) -> `plots.py` (five figures).

## Method as approved (proposal v3 and addendum, 26 Oct 2026)
- Unit: 128 fixed 1 km cells from the latest valid pair; repeated snapshots are never pooled.
- Confirmatory test: H0 beta_city = 0, two-sided, alpha 0.05, ML spatial error model (PySAL spreg ML_Error), block-diagonal row-standardised queen weights.
- Confirmatory p-value only if D1 (convergence, lambda inside bounds, full and Ord methods agree), D2 (Koenker Breusch-Pagan on filtered residuals) and D3 (Moran's I of filtered residuals, 9,999 permutations, seed 50000310) all hold. Jarque-Bera is a diagnostic only. If a check fails the difference is reported descriptively and nothing is substituted.
- OLS with the same city term is the descriptive baseline. Per-city Moran's I with Holm correction is the secondary family.
- Sensitivity: 500 m and 2 km grids, one or two sides for unsided lane/track tags, strict protection reading, without shared paths, without cycle streets, core-only connectivity, earlier valid pairs.

## Results on pairs 1-3 (primary snapshot: run 20261210T122711Z)
| | Amsterdam | Copenhagen |
|---|---|---|
| Facility length L in core (km) | 421.96 | 379.62 |
| Window density (km per km2) | 6.59 | 5.93 |
| Protected share P/(P+U) (%) | 87.3 | 91.4 |
| Known classification (%) | 100.0 | 100.0 |
| Connectivity: largest component share (%) | 81.1 | 94.4 |
| Connectivity, core-only graph (%) | 80.9 | 93.6 |
| Components (buffered graph) | 235 | 201 |
| Structural dead-end rate (%) | 37.5 | 36.3 |
| Cells with no eligible length (of 64) | 0 | 2 |

Confirmatory model: beta_city = -0.46 km per km2 (Copenhagen minus Amsterdam), 95% CI [-3.14, 2.22], z = -0.34, p = 0.73, lambda = 0.71. D1, D2, D3 all hold, so this is the confirmatory result: H0 is not rejected and the density difference is described as an observed difference of -0.66 km per km2, not as statistically supported. The OLS baseline had residual Moran's I = 0.42 (p = 0.0001), which is why the spatial term is needed. Per-city Moran's I: Amsterdam 0.35, Copenhagen 0.49, both Holm-adjusted p = 0.0002, so density is strongly clustered in both cities.

Sensitivity: the protected-share ordering (Copenhagen higher) holds in every run, by 3.1 to 7.4 percentage points. The density ordering is not robust: counting unsided lane and track tags on both sides makes Copenhagen denser by 0.52 km per km2. The strict reading classifies only 13% (Amsterdam) and 60% (Copenhagen) of length, so no strict-reading protection ranking is made. Category mix differs by mapping convention (Amsterdam 86% separately mapped paths, Copenhagen about half tracks tagged on the road), which is a stated limit on comparing the two.

## Test spec (checkpoint 3 additions)
| Test | Shows |
|---|---|
| ways split at shared nodes and endpoints | topology |
| lines that cross without a shared node are not connected | boundary / topology |
| side facilities counted once per side, a path once | side counting |
| bridge crossing is unknown; routing link is topology only | grade separation |
| cell lengths add up to the core length; border line goes to the lowest cell | reconciliation |
| lines leaving the core are clipped | boundary effects |
| dead-end rate ignores degree-two nodes; nodes near the outer boundary excluded | structural nodes |
| largest component chosen by core facility length | connectivity |
| protected ratio not available without classified length | edge case |
| queen weights block-diagonal and row-standardised | weights |
| Moran's I undefined for constant density; reproducible permutation p | Moran |
| unequal variance blocks a confirmatory result; flag follows D1-D3 | decision route |
| results saved once, all foreign keys satisfied | persistence |

66 tests pass.

## Limits to state in the report
- Results refer to two fixed 8 km windows, not to the cities, and mapped density reflects mapping conventions as well as provision.
- Water is inside the 64 km2 denominator.
- The protection label means separated in the map, not field-verified safety.
- n = 128 cells with strong spatial dependence; the confidence interval for beta_city is wide.
