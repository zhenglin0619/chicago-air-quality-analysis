# Winter PM2.5: findings from five Chicago-area monitors

This is the main maintained interpretation of the winter results. The adjacent
result snapshot’s `findings.md` is an automatically generated summary, not a
separate manually maintained analysis.

**Question:** How do PM2.5 levels differ across these monitors, and do they rise
and fall together?

**Sample:** December 1, 2025-February 28, 2026; Chicago local dates; five monitors;
90 days per monitor; 450 daily observations. We use the 75% coverage policy plus
the existing independent source, flag, concentration, unit and time checks.
The minimum actual reported coverage is 92%. All values are in **µg/m³**.

![Monitor locations and winter means](results/winter_75_final/station_map.png)

## 1. Levels differ, even though the monitors share much of their timing

| Monitor | Days | Mean | Median | Maximum |
| --- | ---: | ---: | ---: | ---: |
| SCHILPRK | 90 | 11.04 | 9.59 | 32.40 |
| CHI_COM | 90 | 9.96 | 8.54 | 26.40 |
| CHI_SP | 90 | 9.85 | 7.86 | 34.80 |
| Cicero Liberty | 90 | 8.86 | 6.78 | 26.00 |
| ALSIP | 90 | 7.88 | 6.45 | 21.30 |

SCHILPRK has the highest mean and median; ALSIP has the lowest. Their mean
difference is **3.17 µg/m³**, calculated before display rounding. Every monitor's
mean is above its median, consistent with the upper tails in the distributions.
These are descriptive sample differences, not a representative ranking of all
Chicago neighborhoods or a formal significance test.

![Daily distributions, all observations retained](results/winter_75_final/station_distribution.png)

Source: [station statistics](results/winter_75_final/station_summary.csv).

## 2. January has lower monthly means at all five monitors

| Monitor | Dec 2025, 31 days | Jan 2026, 31 days | Feb 2026, 28 days |
| --- | ---: | ---: | ---: |
| CHI_COM | 11.40 | 7.27 | 11.34 |
| ALSIP | 8.59 | 6.08 | 9.07 |
| CHI_SP | 9.85 | 7.23 | 12.76 |
| Cicero Liberty | 9.83 | 6.62 | 10.28 |
| SCHILPRK | 11.42 | 9.16 | 12.71 |

The lower January means are shared across all five monitors. This is a pattern
within these three months, **not evidence of a recurring seasonal cycle**. The
overall mean uses the daily observations, accounting for unequal month lengths.

![Monthly means and sample sizes](results/winter_75_final/monthly_means.png)

Source: [monthly statistics](results/winter_75_final/monthly_summary.csv).

## 3. Daily levels and day-to-day changes are strongly positively associated

Across the ten unique station pairs:

- Daily Pearson correlations: **0.929-0.980**, using 90 matched local dates per pair.
- Spearman rank correlations: **0.901-0.983**, using the same dates and average tied ranks.
- Pearson correlations of day-to-day changes: **0.891-0.979**, using 89 consecutive changes per pair.

For daily levels, ALSIP / Cicero Liberty has the highest correlation (**0.980**);
CHI_COM / SCHILPRK has the lowest within this sample (**0.929**, still strongly
positive). Coefficients near +1 indicate that values tend to vary together.
The change comparison shows that the association is also present in daily
movement, not just in concentration levels.

This does **not** mean the monitors have equal concentrations, identify a common
pollution source, or establish causation. Adjacent days may be dependent; no
inferential p-values or independence claims are made.

![All accepted station-days](results/winter_75_final/daily_heatmap.png)

![Aligned daily concentrations](results/winter_75_final/daily_timeseries.png)

![Level and consecutive-day change correlations](results/winter_75_final/station_correlations.png)

Source: [all pairwise coefficients and counts](results/winter_75_final/correlations.csv),
[paired daily values](results/winter_75_final/paired_daily.csv).

## 4. February 15 is selected by both extreme-date rules

We fixed two rules before interpreting the results: the largest five-monitor
mean, and the largest maximum-minus-minimum gap between monitors. Both select
**February 15, 2026**, so this is one date, not two independent episodes.

The five-monitor mean is **28.18 µg/m³**, with a between-monitor gap of
**13.50 µg/m³**. All five observations have **100% coverage**.

| Monitor | Feb 15 concentration | Median of other 89 days | Difference | Times other-day median |
| --- | ---: | ---: | ---: | ---: |
| CHI_COM | 26.40 | 8.54 | 17.86 | 3.09 |
| ALSIP | 21.30 | 6.35 | 14.95 | 3.35 |
| CHI_SP | 34.80 | 7.72 | 27.08 | 4.51 |
| Cicero Liberty | 26.00 | 6.73 | 19.27 | 3.86 |
| SCHILPRK | 32.40 | 9.54 | 22.86 | 3.40 |

All five monitors are elevated relative to their own other-day medians. The
largest between-monitor gap therefore coincides with a shared elevated day; it
does not establish an isolated local-source event. The selected day is an extreme
within this sample, not a representative day. Its causes remain unexamined.

![The single date selected by both rules](results/winter_75_final/selected_dates.png)

Source: [rule selection, coverage, baselines and source lineage](results/winter_75_final/event_comparison.csv).
The CSV preserves both rule labels, so its ten rows represent five distinct
station/date observations.

## Confidence in the calculations and limits of the conclusions

The checks independently match all 450 source observations, 20 overall/monthly
groups, 90 aligned dates, 900 paired rows, 30 coefficients and ten rule/station
baseline comparisons. The current seven-figure snapshot was regenerated from
saved real API responses in a new database with the pinned Python 3.12 dependencies,
then checked in a separate verification process. All eight CSV exports agree with
the historical scientific values within the stated tolerance; import batch
references and floating-point representation differ. See the
[publication comparison](results/winter_75_final/publication_comparison.json).
This is an offline source replay, not a new live fetch or a fresh Docker/Airflow
run. The earlier 47-test and Docker reproduction evidence remains in the
[historical review](analysis_review.md).

We retain 22 near-complete days (21 with 23/24 observations, one with 22/24).
Acceptance does not mean all hours were observed or that instruments are error-free.
Sensitivity of these findings to the separate 100% policy has not been evaluated.
Five monitors and one winter cannot establish citywide, annual or causal conclusions;
450 station-days are only 90 aligned dates. PM2.5 concentrations are not AQI values.

**Readiness:** the agreed descriptive questions now have evidence, figures and
checks. See the [project implementation status](../README.md#implementation-status)
for current DAG and presentation readiness; this is not a claim that the whole
final project is complete.

## Read or reproduce

- [Step-by-step workflow](running.md): get data → load → clean → analyze → view.
- [Analysis methods](basic_analysis.md) and [review/reproduction record](analysis_review.md).
- [Saved English HTML report](results/winter_75_final/report.html): download the result
  directory together and open `report.html` locally; GitHub displays HTML source.
- [Verification](results/winter_75_final/verification.json) and [provenance](results/winter_75_final/provenance.json).

Data: AirNow observations accessed through OpenAQ. Original response metadata and
licensing are retained in the [source snapshot](../data/samples/2025-12-01_2026-02-28/README.md).
