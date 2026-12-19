# Current seven-figure winter results

Open `report.html` locally with this directory's images beside it. GitHub shows
HTML source. Start with [the maintained interpretation](../../analysis_insights.md)
for the research narrative, or [the run guide](../../running.md) to reproduce it.

This snapshot contains 450 accepted station-days for five monitors over December
1, 2025–February 28, 2026, under the verified 75% coverage policy and other quality
checks. It includes seven figures in PNG and SVG, eight CSV exports, an HTML
report, generated findings, verification and provenance. The Daily dashboard
defaults to these CSVs. Hourly data remain a separate optional input.

| Figure | Purpose |
| --- | --- |
| `station_map` | Monitor positions and winter means, without external basemap tiles |
| `daily_heatmap` | All 450 accepted station-days |
| `daily_timeseries` | Aligned daily values and retained partial-coverage days |
| `station_distribution` | Daily distributions and station medians |
| `monthly_means` | The three within-winter monthly means |
| `station_correlations` | Ten paired level/change correlations and distances |
| `selected_dates` | February 15 values versus other-day medians |

## Verification and history

The publication run replayed saved real API responses into a new workspace and
database, applied and independently verified the 75% cleaning policy, generated
the analysis, and reran the separate-process saved-output verifier. No new live
API download was used. It used the host Python 3.12 environment with the pinned
dependencies; this is not a new Docker or Airflow execution claim.
All 90 repository tests passed in that environment. All seven PNG figures were
visually inspected, and the report's local image/file links and provenance
hashes were checked.

All eight CSV exports agree with the [historical snapshot](https://github.com/zhenglin0619/chicago-air-quality-analysis/tree/v1.0.0/docs/results/winter_75)
on scientific fields, within relative tolerance 1e-11 and absolute tolerance
1e-10. New import batch references differ, and 11 correlation entries have only
floating-point representation differences. The changed chart style and two
additional figures do not change the numerical findings. Historical files are
preserved in the v1.0.0 release.

See `publication_comparison.json` for the source base, method, per-file
comparisons and standalone verification, `verification.json` for record and
plot checks, and `provenance.json` for input, code and generated-output hashes.
The generated-code hashes include the report readiness wording correction.

Future runs should write to a fresh local working directory, not overwrite this
snapshot. SVG files are provided for scalable visualization and reuse.
