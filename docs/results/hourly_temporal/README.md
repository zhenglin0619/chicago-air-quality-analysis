# What do daily PM2.5 averages hide?

On February 26, CHI_SP averaged **21.4 µg/m³** over 24 hours. One hour reached
**93.2 µg/m³**. That peak fell within an 11-hour stretch at or above the
station's winter 90th percentile (P90). At the stricter P95 threshold, the
stretch containing the same peak lasted three hours.

Across [five Chicago-area monitors](../winter_75_final/station_map.png),
**runs lasting at least six hours made up 24.9% of P90 runs
and accounted for 66.3% of high station-hours** among runs with both
boundaries observed. A useful
monitoring summary should show both the peak and how long high readings lasted.

We studied fine airborne particles (PM2.5) from December 1, 2025 through
February 28, 2026 using AirNow data via OpenAQ. All times are Chicago local
time. Each station's threshold uses all its valid winter hours, including
hours when another station was missing. These percentiles measure relative
concentration within this winter sample.

## How long did high readings last?

A run consists of consecutive hours at one station at or above its threshold.
A missing hour breaks the sequence. For duration comparisons we require an
observed reading below the threshold immediately before and after each run.
This excludes two runs at each threshold whose full lengths were uncertain.

| Threshold | Runs with both boundaries | Runs lasting 6+ hours | High station-hours in those 6+ hour runs |
| --- | ---: | ---: | ---: |
| P90 | 225 of 227 | 56 of 225 (24.9%) | 711 of 1,072 (66.3%) |
| P95 | 114 of 116 | 26 of 114 (22.8%) | 339 of 536 (63.2%) |

![Six-hour or longer runs account for most high station-hours at both thresholds.](duration.png)

The longest bounded P90 run lasted **35 hours** at Cicero Liberty on January
5–6. Its peak was 34.8 µg/m³. Ranking runs by peak alone would put the
shorter February 26 event at CHI_SP ahead of it.

## Did monitors reach high levels together?

Of 2,137 hours with all five stations reporting, **104 (4.9%)** had all
five at or above P90. Restricting the question to hours with at least one
high station changes the denominator.

| Threshold | Any station high | Exactly one high | All five high |
| --- | ---: | ---: | ---: |
| P90 | 396 hours | 139 (35.1%) | 104 (26.3%) |
| P95 | 215 hours | 96 (44.7%) | 51 (23.7%) |

Pairwise Jaccard overlap counts hours when both stations were high divided
by hours when at least one of the two was high. ALSIP and CHI_COM had the
largest P90 overlap (165/268). At P95, CHI_SP and Cicero Liberty led (83/135).

![Same-hour Jaccard overlap ranges from 0.422 to 0.616 at P90 and 0.396 to 0.615 at P95.](overlap.png)

Daily means were strongly correlated across stations (Pearson r = 0.929–0.980).
The hourly comparisons reveal how often high readings coincided. The script
also compares one-hour shifts using 2,115 aligned hour pairs per direction.
These comparisons cannot establish transport direction or pollution sources.

## How often did an hourly peak double the daily mean?

Across **63 of 428 complete station-days (14.7%)**, the highest hourly
reading was at least twice the mean calculated from the same 24 readings.
Those 63 observations spanned 31 dates. We excluded 22 partial station-days
because a missing hour could hide the peak.

![Hourly peaks plotted against same-day means, with CHI_SP on February 26 marked at 93.2 µg/m³.](peaks.png)

The largest ratio occurred on January 14 at CHI_SP (26.9 divided by 3.7,
or 7.27×). A low daily mean can produce a large ratio even when the peak
is well below the winter maximum.

## When did concentrations tend to rise?

We averaged the five monitors equally for each shared hour, then averaged
dates within each clock hour. The mean peaked at 09:00 (10.27 µg/m³)
and reached its minimum at 15:00 (8.87 µg/m³). On the 71 dates with all
hours present at every site, the peak shifted to 08:00 and the minimum
stayed at 15:00.

![Both profiles show a morning rise, an afternoon low and a second rise around 19:00.](diurnal.png)

### Was the morning rise larger on weekdays?

We compared 07:00–10:00 and 18:00–21:00 against 14:00–17:00 on the same
date, excluding each end time. All nine hours had to be observed at all
stations. The comparison included 59 weekdays and 25 weekend dates.

| Difference from afternoon (µg/m³) | Mon–Fri | Sat–Sun | Weekday minus weekend | Exploratory 95% interval |
| --- | ---: | ---: | ---: | ---: |
| Morning | 1.434 | 0.340 | 1.094 | −1.078 to 3.102 |
| Evening | 0.935 | 0.668 | 0.267 | −1.575 to 1.827 |

We resampled 13 Monday–Sunday calendar weeks, including partial weeks,
jointly for both groups (10,000 draws, seed 42). Each eligible date had
equal weight within its group. Both percentile intervals include zero.
This winter offers limited evidence for a weekday difference, and the
analysis cannot attribute the morning rise to commuting.

## Reproduce the analysis

From the repository root, install the project with `python -m pip install -e .`.
If you need the hourly CSV, follow the [hourly setup](../../hourly_pipeline.md)
and run `python scripts/fetch_hourly_for_dashboard.py` with an OpenAQ key.
The hourly CSV is local. Once prepared, the analysis runs offline and requires
no SQLite import. A fresh download may differ if the upstream data change.

```bash
python scripts/analyze_hourly.py
python -m unittest discover -s tests -p "test_hourly*.py" -v
out=$(mktemp -d)
python scripts/analyze_hourly.py --figures "$out/figures"
```

The figure directory must be new. The analysis used 10,777 of 10,800
expected station-hours with no imputation. It reconciled all 450 station-days
against the [daily export](../winter_75_final/daily_values.csv) with a maximum
absolute mean difference of 0.05 µg/m³. The five sites cover one winter
and cannot establish annual or citywide patterns.

Hourly CSV SHA-256 for this report
`64313c06c34a6a7946afbb1f990603d7fb09f0925b597d18011609a910058169`

[Analysis code](../../../src/chicago_air_quality/hourly_analysis.py) ·
[Figure code](../../../src/chicago_air_quality/hourly_plots.py) ·
[Coverage sensitivity](../coverage_sensitivity/) · [Project overview](../../../README.md)
