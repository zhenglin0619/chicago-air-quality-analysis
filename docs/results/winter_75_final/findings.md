# Winter PM2.5 exploratory analysis

This first-stage descriptive analysis uses five monitors and 90 local dates, with 450 accepted station-days. The 75% coverage rule is combined with all existing source, flag, concentration, unit and time-boundary checks. All selected records passed those checks; this is not regulatory certification.

SCHILPRK has the highest three-month daily mean (11.04 µg/m³); ALSIP has the lowest (7.88 µg/m³). The difference is 3.17 µg/m³. The median and distribution plot show whether a mean is influenced by higher-value days; neither a ranking nor a maximum explains a pollution source.

In 2025-12, station monthly means range from 8.59 (ALSIP) to 11.42 µg/m³ (SCHILPRK); each station contributes 31 days.

In 2026-01, station monthly means range from 6.08 (ALSIP) to 9.16 µg/m³ (SCHILPRK); each station contributes 31 days.

In 2026-02, station monthly means range from 9.07 (ALSIP) to 12.76 µg/m³ (CHI_SP); each station contributes 28 days.

All five stations have a lower monthly mean in January than in both December and February. This shared monthly pattern describes this sample only; it does not establish a recurring seasonal cycle.

Every station has a mean above its median, consistent with the upper tails visible in the distribution plot. SCHILPRK has the highest median and ALSIP the lowest median in this sample. The difference in typical levels is therefore visible beyond the single largest observation.

The largest equally weighted five-monitor daily mean occurs on 2026-02-15: 28.18 µg/m³. The five station values span 21.30-34.80 µg/m³. This date is selected by a stated numeric rule, not a visual choice. It is a candidate for later examination, not evidence of a common pollution source or a citywide average.

The minimum reported coverage is 92%. 22 retained station-days have partial coverage: 1 with 22/24 reported observations; 21 with 23/24 reported observations. This phase does not compare findings with the 100% policy, so sensitivity to that policy is not established.

Across the ten unique station pairs, daily Pearson correlations range from 0.929 to 0.980, each using 90 aligned local dates. The strongest pair is ALSIP / Cicero Liberty; the weakest within this sample is CHI_COM / SCHILPRK.

Spearman rank correlations range from 0.901 to 0.983. Pearson correlations of consecutive-day changes range from 0.891 to 0.979, each using 89 changes. These complementary summaries distinguish concentration levels from day-to-day movement. They do not test causation, independent observations, or robustness to the 100% coverage policy.

The date selected for the highest five-monitor mean and largest between-monitor concentration range is 2026-02-15. Values range from 21.30 to 34.80 µg/m³; the between-monitor gap is 13.50 µg/m³. 5 of five monitors are above their own median of the other 89 days, at 3.09-4.51 times those medians. Coverage on the selected day ranges from 100% to 100%. These dates were chosen by fixed rules with earliest-date tie breaking; no values were removed.

Both selection rules identify the same date, so the figure shows it once. The largest between-station gap coincides with a shared elevated day, not a separately established isolated station event.

## Station statistics

| location_name | n_days | mean_pm25 | median_pm25 | min_pm25 | max_pm25 | partial_days |
|---|---|---|---|---|---|---|
| SCHILPRK | 90 | 11.04 | 9.59 | 3.90 | 32.40 | 3 |
| CHI_COM | 90 | 9.96 | 8.54 | 2.67 | 26.40 | 8 |
| CHI_SP | 90 | 9.85 | 7.86 | 2.78 | 34.80 | 4 |
| Cicero Liberty | 90 | 8.86 | 6.78 | 2.55 | 26.00 | 0 |
| ALSIP | 90 | 7.88 | 6.45 | 2.19 | 21.30 | 7 |

## Verification

All 450 source records, 20 station/period groups and 90 aligned dates were independently checked. Source CSV statistics were calculated with Decimal and Python statistics, independently of SQL aggregation. All seven figures use verified exports; line values, medians, bars, correlation matrices and event baselines were checked. All 900 paired date rows, 30 correlation coefficients and ten selected-date rows were independently verified. See verification.json and provenance.json for the actual run evidence.

## Limitations

These are five Chicago-area monitors over one winter period, not a representative citywide or annual sample. The 450 station-days cover only 90 aligned dates and are not 450 independent time observations. Monthly differences do not establish seasonality. Daily values can hide short peaks. Correlations are descriptive: adjacent days may be dependent, and shared timing does not identify a source. No significance tests, causal attribution or forecasting are performed. Selected extreme dates are not representative days.

## Readiness

The scoped descriptive questions now have numerical results, figures and independent checks. The project includes an Airflow DAG and a Daily/Hourly dashboard; the final presentation remains to be completed. Any source or weather explanation needs additional evidence.
