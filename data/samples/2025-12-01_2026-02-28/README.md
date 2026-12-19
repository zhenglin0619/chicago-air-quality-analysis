# Winter PM2.5 Data Snapshot

This directory contains the source evidence for the winter
2025–2026 Chicago-area PM2.5 analysis. It supports offline
reproduction, data quality validation, and integration testing.

## Data Source

- **Provider:** AirNow
- **Access:** OpenAQ API v3
- **Period:** December 1, 2025 – February 28, 2026
- **Timezone:** America/Chicago
- **Monitoring stations:** 5
- **Daily observations:** 450
- **Original API responses:** 15

All observations originate from real API responses. Provider
metadata, licensing information, and request hashes are retained
for traceability. No API credentials are included.

## Monitoring Stations

| Station | Sensor ID | Observations |
| --- | ---: | ---: |
| CHI_COM | 2933 | 90 |
| ALSIP | 2070 | 90 |
| CHI_SP | 2934 | 90 |
| Cicero Liberty | 3277 | 90 |
| SCHILPRK | 2087664 | 90 |

## Directory Contents

| File | Purpose |
| --- | --- |
| `raw/` | Original OpenAQ API responses |
| `requests.json` | Request metadata and response checksums |
| `manifest.json` | Collection scope and provenance |
| `validation.json` | Collection diagnostics and coverage checks |
| `daily_pm25.csv` | Normalized observations for database loading and independent verification |
| `selected_stations.csv` | Station metadata, coordinates, and sensor-specific time bounds |

## Data Quality

All five stations contain observations for all 90 study dates.

| Metric | Count |
| --- | ---: |
| Total station-days | 450 |
| Full coverage | 428 |
| Partial coverage | 22 |
| Missing station-days | 0 |
| Minimum reported coverage | 92% |

Of the 22 partial-coverage observations, 21 contain 23 of 24
expected hourly measurements and one contains 22 of 24.

The primary analysis applies a 75% minimum coverage threshold
alongside additional source, unit, flag, and time validation
checks. All 450 observations satisfy this policy.

Partial observations are retained without imputation.

## Offline Reproduction

The collection pipeline can regenerate the normalized exports
from the saved API responses without an API key.

Run from the repository root using a new output directory:

```bash
python scripts/collect_three_months.py \
  --start 2025-12-01 \
  --end 2026-02-28 \
  --sensors 2933 2070 2934 3277 2087664 \
  --replay data/samples/2025-12-01_2026-02-28 \
  --output-dir data/raw/winter_replay
```

The pipeline regenerates `daily_measurements.csv` for completeness
checks alongside the normalized PM2.5 observations and station
metadata. This additional export is generated on demand to avoid
maintaining redundant CSV files in version control.

Generated databases, intermediate exports, and working files
remain outside the committed snapshot.

## Related Documentation

- [Data Dictionary](../../../docs/data_dictionary.md)
- [Data Quality and Cleaning](../../../docs/three_month_cleaning.md)
- [Reproduction Guide](../../../docs/running.md)
- [Analysis Findings](../../../docs/analysis_insights.md)
