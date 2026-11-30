# Winter analysis methods and verification

The [run guide](running.md) is the complete execution entry point: get data, load,
clean, analyze, and view. This document explains how the calculations work.

## Scope

Five monitors (CHI_COM, ALSIP, CHI_SP, Cicero Liberty, SCHILPRK), 90 Chicago local
dates from December 1, 2025 through February 28, 2026, and 450 accepted station-days.
The main policy requires coverage >=75% **and** all other existing source, flag,
unit, concentration, metadata, interval and time-boundary checks. The saved sample
has 428 full-coverage rows, 21 rows with 23/24 observations and one with 22/24.
Its minimum reported coverage is 92%; acceptance is not measurement certification.

This follows the existing README research questions and the station/period choice
from PR #2, with PR #5's completeness convention and PR #7's independently checked
preparation. Preparation and analysis are merged into `develop`. Use the current [run guide](running.md) for
execution commands and the reproduction record below for historical validation.

## SQL selection and summaries

SQLite is opened read-only. A connection-local parameter identifies exactly one
verified cleaning run. `src/chicago_air_quality/sql/basic_analysis/scope.sql` joins quality results, runs,
measurements, sensors and locations; only accepted records from that run are used.
Automatic run selection requires exactly one verified 75% run for the agreed
scope, otherwise the user must explicitly provide `--run-id`.

SQL owns counts, sums, means, ranked medians, minima/maxima, partial-coverage counts,
monthly grouping, date alignment, consecutive-day differences and event baselines.
The three-month mean is calculated from the 90 daily values, not from an unweighted
mean of the three monthly means. Month lengths are 31, 31 and 28 days. Each retained
API daily value receives equal weight; hourly observations are not reaggregated.
Values, dates, and quality flags are never filled or silently changed.

## Correlations: levels and changes

`pairs.sql` joins station pairs by the same local date, using each unordered pair
once: five stations yield ten pairs and 900 paired rows. Each pair has 90 common
dates. A windowed `LAG` computes changes before the join; it only accepts a previous
observation exactly one calendar day earlier. The first day's change is NULL.
There are 89 paired changes for each pair; no gap is bridged or filled.

Python/NumPy calculates:

- **Pearson of levels:** linear association between daily concentrations.
- **Spearman of levels:** Pearson correlation of average tied ranks calculated
  with pandas; reduces reliance on the magnitudes of high observations.
- **Pearson of changes:** association between today's concentration minus
  yesterday's at the two stations, to distinguish movement from levels.

The implementation rejects constant or insufficient paired series rather than
reporting a fabricated zero. Coefficients are descriptive. No p-values, confidence
intervals or claims of independent daily observations are made. Serial dependence,
weather, emissions and common sources are not modeled. Correlation does not imply
concentration equality, agreement, causation, or a shared pollution source.

References: [NumPy corrcoef](https://numpy.org/doc/stable/reference/generated/numpy.corrcoef.html),
[pandas average tied ranks](https://pandas.pydata.org/docs/reference/api/pandas.Series.rank.html),
and [Python statistics correlation](https://docs.python.org/3.12/library/statistics.html#statistics.correlation).

## Rule-selected dates

Before interpreting results, two rules were fixed in `events.sql`:

1. The date with the largest arithmetic mean across all five monitors.
2. The date with the largest maximum-minus-minimum concentration across monitors.

Both break ties by earliest local date. In this sample, **both select February 15,
2026**. The chart shows it once, rather than implying two independent episodes.
The evidence CSV retains ten rule/station rows, representing five distinct
station/date observations. This also means the largest gap occurred on a shared
elevated day; it is not evidence of a separately established isolated local event.

For each station, the baseline is its median over the **other 89 dates**, excluding
the selected day. Exports include the absolute difference, dimensionless ratio,
baseline count, coverage, and source row pointers. A zero baseline produces NULL
for the ratio. Selection favors sample extremes, so these are illustrative
extreme dates, not representative days or inferential evidence.

## Independent checks

`scripts/verify_basic_analysis.py` does not import the generator, correlation
implementation, or SQL queries. It reruns the independent cleaning verifier,
checking source hashes, API response values, metadata and database rows.
It then independently reconstructs the accepted source CSV records:

- Decimal and standard-library statistics verify 450 daily rows, five overall and
  15 monthly summaries, and 90 five-monitor date summaries.
- The calendar grid, month lengths, units, uniqueness and row lineage are checked.
- All 900 paired values and changes are checked against source dates/values.
- Standard-library `statistics.correlation` and a separately implemented average-
  rank routine verify all 30 coefficients and their actual sample counts.
- Independent date sorting and median calculation verify ten rule/station rows,
  both date selections and the 89-day baselines.

Comparisons use relative tolerance 1e-11 and absolute tolerance 1e-10 for numeric
floating-point differences. A mismatch stops publication of the output directory.
Database and all snapshot file hashes must remain unchanged. An existing output
directory is rejected, so previous results are preserved.

The full tests include a fresh database with both cleaning policies, intentional
summary/duplicate corruption, incorrect paired values, altered coefficients,
incorrect event baselines, tied ranks and constant series. Saved outputs are also
checked by a standalone verifier. See [the review and clean-environment record](analysis_review.md)
for the historical five-figure run. The current seven-figure publication has a
separate [comparison and verification record](results/winter_75_final/publication_comparison.json).

## Reading the figures and files

All figures are produced from verified CSVs and share one style
(`src/chicago_air_quality/figure_style.py`): a left-aligned title that states the
finding, a subtitle with units and period, and a footnote with method caveats.
Each station keeps one color in every figure. The five station colors were checked
for separation under simulated protanopia, deuteranopia and tritanopia; the earlier
palette made Cicero Liberty and SCHILPRK nearly identical for deuteranopes. Station
names are always printed as text, so identity never depends on color alone.

- `station_map`: relative monitor locations in an equal-distance projection with a
  5 km scale bar and winter means. No basemap is drawn, so it runs offline.
- `daily_heatmap`: one cell per accepted station-day on a single-hue scale; shared
  high days appear as vertical stripes. Feb 15 (rule-selected) is marked.
- `daily_timeseries`: aligned local dates and a shared vertical scale; hollow
  markers indicate retained days below 100% coverage. A dashed line marks the
  WHO 2021 24-hour guideline (15 µg/m³) for context only, and each panel reports
  its mean and the number of days above it. The rule-selected date is shaded.
- `station_distribution`: all 90 observations per station, median (labeled) and
  25th/75th percentiles. Whiskers end at observations within 1.5 IQR of the box; points
  outside them are displayed and retained. Percentiles use linear interpolation.
  Dot jitter uses a deterministic golden-ratio sequence, so x-position does not
  follow date order and repeated renders are identical.
- `monthly_means`: slope chart, one line per station across the three months,
  equal weight per daily value, zero-based axis, direct labels with February values.
- `station_correlations`: ranked dot plot of the ten pairs. Filled dots: Pearson r
  of daily levels (90 dates); hollow dots: Pearson r of day-to-day changes (89).
  Pair labels include great-circle distance. The axis is zoomed (starts at 0.85,
  stated on the figure) because all coefficients fall between 0.89 and 0.99; on
  the former fixed -1 to +1 color scale every cell looked the same.
- `selected_dates`: observed values, other-day median baselines and the ratio of
  each value to its baseline; repeated rule selections of the same date are
  consolidated visually.

Plotted coordinates, medians, slope-chart points, heatmap cells, correlation dots and
baseline markers are checked against their verified inputs. Local runs and the
current [published snapshot](results/winter_75_final/) retain PNG and SVG exports.
The historical five-figure snapshot retains PNG only.
The English HTML report starts with a short findings list; detailed interpretation
can be expanded, and tables/CSV links provide the underlying values.

Numerical CSVs retain precision; displayed concentrations use two decimal places.
New CSVs have a UTF-8 BOM for Excel. Never edit the checksummed source files to
correct display issues. The report must stay beside its image files.

## Limits and readiness

The scoped exploratory questions now have statistics, visuals, interpretation and
source-based cross-checks. This is a complete descriptive analysis for the agreed
five-monitor winter sample, not completion of the entire course project. See the
[project implementation status](../README.md#implementation-status) for current
DAG and presentation readiness.

The monitors are not a representative Chicago-wide sample; three winter months do
not establish annual or seasonal patterns. Daily means hide short peaks. PM2.5 is
not AQI. There are 90 dates, not 450 independent time observations. The 100% policy
is retained in preparation but sensitivity of analysis conclusions to that policy
has not been evaluated, as requested. No causal or regulatory claim is made.
