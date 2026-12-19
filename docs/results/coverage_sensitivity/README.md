# How sensitive are winter PM2.5 rankings to missing hours?

**The highest and lowest stations stayed the same, but second and third place switched.**
When we required all five Chicago-area monitors to report every hour, the
comparison window shrank from 90 to 71 days. February 15 remained the peak
day. For close station comparisons, report the size of the gap alongside
the rank and specify which dates were included.

![CHI_SP moves above CHI_COM when the analysis uses 71 complete dates. Both mean gap intervals include zero.](ranking_sensitivity.png)

## Why the ranking changed

We used the [verified daily observations](../winter_75_final/daily_values.csv)
for December 1, 2025 through February 28, 2026. Each daily value represents
one monitor on one Chicago local date. We used the coverage counts in that
export without imputing hours or rebuilding averages from the separate
hourly dataset.

| Selection rule | Station-days | Distinct dates | Mean PM2.5 (µg/m³) |
| --- | ---: | ---: | ---: |
| Baseline, at least 75% coverage | 450 | 90 | 9.519 |
| Complete station-days, each monitor assessed separately | 428 | 90 | 9.578 |
| Matched, full coverage at all five monitors | 355 | 71 | 9.715 |

Each station-day has equal weight. Only 22 station-days were incomplete,
but they fell on 19 dates. Matching removed 73 additional complete station-days
to give each station the same calendar. The overall mean rose by 2.06%.

For **CHI_SP minus CHI_COM**, the mean gap was −0.105 µg/m³ across all
90 days. It rose to +0.044 on the 79 days when both monitors were complete
and to +0.162 on the 71 days when all five were complete. The 19 excluded
dates averaged −1.101 µg/m³ for this pair. Eight of those dates were excluded
solely because a different station had missing hours.

Even on the matched dates, CHI_COM recorded higher values on 39 of 71 days.
The median gap was −0.100 µg/m³. CHI_SP's higher mean reflects the size of
the differences on days when it was higher.

## How uncertain are the gaps?

All values below are in µg/m³. Brackets show exploratory 95% moving-block
percentile intervals using seven-day blocks. Change is the matched gap
minus the baseline gap, calculated within each draw.

| Station contrast | Baseline | Matched | Change |
| --- | ---: | ---: | ---: |
| CHI_SP − CHI_COM | −0.105 [−0.854, 0.738] | 0.162 [−0.639, 1.079] | 0.267 [0.077, 0.481] |
| SCHILPRK − ALSIP | 3.167 [2.537, 3.801] | 3.333 [2.647, 4.065] | 0.166 [−0.051, 0.438] |

Both CHI_SP − CHI_COM gap intervals include zero. The positive interval
for the change describes sensitivity to date selection. The data leave
the longer-term ordering of these two stations uncertain. SCHILPRK
exceeded ALSIP on 89 of 90 baseline dates and all 71 matched dates.

The baseline CHI_SP − CHI_COM gap had a lag-one correlation of 0.655.
To preserve short-term dependence, we sampled overlapping blocks with
replacement from the original 90-day calendar, carrying each day's
inclusion flag with it. Both estimates use the same resampled calendar
in each of 10,000 draws (seed 42). The change interval was also positive
with three-day [0.063, 0.497] and fourteen-day [0.057, 0.457] blocks.

These diagnostics assume approximately stationary short-range dependence.
We selected the contrasts after inspecting ranks. The intervals do not
adjust for that selection. One winter cannot establish long-term rankings,
explain missingness, or identify pollution sources.

## Which findings held up?

| Across 10 station pairs | Baseline | Both stations complete | All five complete |
| --- | ---: | ---: | ---: |
| Paired dates | 90 | 76–87 | 71 |
| Pearson correlation of levels | 0.929–0.980 | 0.934–0.980 | 0.937–0.981 |
| Consecutive daily changes | 89 | 62–83 | 54 |
| Pearson correlation of changes | 0.891–0.979 | 0.883–0.980 | 0.894–0.984 |

Day-to-day comparisons require both stations on two consecutive calendar
dates. We never difference across a missing date. On both fixed calendars,
February 15 had the highest five-station mean (28.18 µg/m³) and largest
within-day range (13.50 µg/m³). These maxima necessarily persist because
the matched subset retained that date and the same five measurements.

## Reproduce offline

After [project setup](../../../README.md#quick-start), run from the repository
root. No API key or hourly download is required. Each run prints the tables
and saves a figure to a new temporary directory.

```bash
out=$(mktemp -d)
python scripts/analyze_sensitivity.py --figure "$out/ranking_sensitivity.png"
python scripts/analyze_sensitivity.py --left SCHILPRK --right ALSIP --figure "$out/spatial_contrast.png"
python -m unittest discover -s tests -p "test_sensitivity.py" -v
echo "$out"
```

[Analysis code](../../../src/chicago_air_quality/sensitivity.py) ·
[Figure code](../../../src/chicago_air_quality/sensitivity_plot.py) ·
[Original winter results](../winter_75_final/)
