# Winter PM2.5 Data Preparation and Validation

This document describes the collection, cleaning, and independent
validation of daily PM2.5 observations across five Chicago-area
monitoring stations.

The pipeline preserves original API responses, applies SQL-based
quality rules, and independently verifies the resulting decisions
using Python.

## 1. Study Scope

| Attribute | Description |
| --- | --- |
| Data source | AirNow observations accessed through OpenAQ |
| Pollutant | PM2.5 |
| Measurement unit | µg/m³ |
| Study period | December 1, 2025 – February 28, 2026 |
| Timezone | America/Chicago |
| Monitoring stations | 5 |
| Calendar days | 90 |
| Expected station-days | 450 |
| Observed station-days | 450 |
| Missing station-days | 0 |

Station metadata, sensor identifiers, measurement units, coordinates,
and time boundaries are checked against the saved API responses.

See the [source snapshot](../data/samples/2025-12-01_2026-02-28/README.md)
for station details and data provenance.

## 2. Data Quality Framework

The pipeline evaluates each station-day against multiple quality
criteria before including it in the analysis.

| Validation | Purpose |
| --- | --- |
| Sensor identity | Verify the relationship between sensors and monitoring stations |
| Duplicate detection | Enforce unique sensor-date combinations |
| Measurement validity | Identify missing, non-finite, or negative concentrations |
| Unit consistency | Verify that measurements use µg/m³ |
| Temporal integrity | Validate local dates, time boundaries, and observation intervals |
| Source flags | Identify observations requiring additional review |
| Coverage | Evaluate the proportion of expected observations available |
| Source reconciliation | Compare processed records against original API responses |

The cleaning process preserves original measurements and records
quality decisions separately from source data.

The underlying rule version is `pilot-conservative-v1`. Its scope
is configurable independently of the original seven-day pilot.

See the [cleaning methodology](data_cleaning.md) for detailed
implementation rules.

## 3. Coverage Policy

The primary analysis requires at least **75% reported coverage**
alongside all other quality checks.

A separate **100% coverage policy** provides a stricter comparison.

| Metric | Minimum 75% | Minimum 100% |
| --- | ---: | ---: |
| Total station-days | 450 | 450 |
| Accepted observations | 450 | 428 |
| Excluded observations | 0 | 22 |
| Average station completeness | 100.0% | 95.1% |
| Lowest station completeness | 100.0% | 91.1% |

Among the 22 partial-coverage station-days:

- 21 contain 23 of 24 expected hourly observations.
- One contains 22 of 24 expected hourly observations.
- The minimum reported coverage is 92%.
- All remaining quality checks pass.

The primary policy retains these near-complete observations without
imputing missing values.

The observed data contain no records with reported coverage between
75% and 92%. Consequently, this comparison cannot establish the
suitability of the threshold for substantially less complete data.

## 4. Station-Level Results

| Station | Sensor ID | Dates Present | Accepted at 75% | Accepted at 100% |
| --- | ---: | ---: | ---: | ---: |
| CHI_COM | 2933 | 90 | 90 | 82 |
| ALSIP | 2070 | 90 | 90 | 83 |
| CHI_SP | 2934 | 90 | 90 | 86 |
| Cicero Liberty | 3277 | 90 | 90 | 90 |
| SCHILPRK | 2087664 | 90 | 90 | 87 |
| **Total** | | **450** | **450** | **428** |

All five stations contain observations for every calendar date.
The difference between the two policies results entirely from
partial hourly coverage.

No duplicate sensor-date combinations, missing concentrations,
negative daily concentrations, inconsistent units, or unresolved
source flags were identified in the winter snapshot.

## 5. Independent Verification

The pipeline validates data quality decisions through independent
SQL and Python implementations.

The recorded validation establishes that:

- All 450 SQL quality decisions match the independent Python checks
  under each coverage policy.
- All 450 observations reconcile with the original API responses.
- Cleaning preserves the original database source tables.
- Repeated cleaning runs produce identical CSV outputs.
- Offline replay reproduces the measurement exports and station metadata.

A separate historical comparison against a two-year collection of
3,536 observations confirmed that the selected winter subset contained
the same 450 observations across all 11 exported measurement fields.

See the [machine-readable validation record](validation/three_month_validation.json)
and [historical comparison](https://github.com/zhenglin0619/chicago-air-quality-analysis/blob/v1.0.0/docs/pr2_download_comparison.json).

## 6. Data Storage and Reproducibility

| Location | Purpose | Version Control |
| --- | --- | --- |
| `data/samples/2025-12-01_2026-02-28/` | Source evidence and normalized observations | Tracked |
| `data/raw/` | Regenerated measurement exports and live downloads | Ignored |
| `data/database/` | Local SQLite databases | Ignored |
| `data/cleaning/` | Quality decisions and analysis-ready exports | Ignored |
| `data/analysis/` | Generated analytical outputs | Ignored |
| `docs/results/winter_75_final/` | Verified published results | Tracked |

The committed snapshot contains 15 original API responses, request
hashes, collection metadata, station metadata, normalized observations,
and validation diagnostics.

The additional `daily_measurements.csv` export is regenerated on demand
through the offline replay workflow.

CSV files use UTF-8 encoding. Source evidence should remain unchanged
to preserve checksum verification.

## 7. Reproduce the Cleaning Pipeline

The following examples use PowerShell and Docker Desktop.

Run from the project directory with Docker Desktop running. The committed
snapshot makes the following import and cleaning steps fully offline, without an
API key. Existing evidence and conflicting database records are not overwritten.

```powershell
docker build -t chicago-air-quality .

docker run --rm --network none -v "${PWD}/data:/app/data" chicago-air-quality python scripts/load_database.py --measurements data/samples/2025-12-01_2026-02-28/daily_pm25.csv --metadata data/samples/2025-12-01_2026-02-28/selected_stations.csv --database data/database/three_month_2025-12_2026-02.sqlite3 --sensors 2933 2070 2934 3277 2087664 --date-from 2025-12-01 --date-to 2026-02-28 --source-reference confirmed-three-month-openaq-snapshot

docker run --rm --network none -v "${PWD}/data:/app/data" chicago-air-quality python scripts/clean_measurements.py --database data/database/three_month_2025-12_2026-02.sqlite3 --snapshot data/samples/2025-12-01_2026-02-28 --sensors 2933 2070 2934 3277 2087664 --date-from 2025-12-01 --date-to 2026-02-28 --min-coverage 75 --output-dir data/cleaning/three_month
```

Repeat the last command with `--min-coverage 100` for the strict comparison.
`collect_three_months.py --replay <saved-snapshot> --output-dir <new-directory>`
with the same explicit sensors/start/end replays locally; use `--network none`
and omit `--env-file` for that Docker invocation. Run IDs change when inputs or
metadata change; read the returned run ID rather than assuming a future download
has the same identifier shown above.

To make a fresh live collection, use your own key and a new output directory:

```powershell
docker run --rm --env-file .env -v "${PWD}/data:/app/data" chicago-air-quality python scripts/collect_three_months.py --start 2025-12-01 --end 2026-02-28 --sensors 2933 2070 2934 3277 2087664 --output-dir data/raw/three_month_validation/new_run
```

## 8. Reproduce the Completeness Check

The completeness check uses a measurement export generated
from the saved API responses. This export is created on demand
and does not need to be stored separately in version control.

### 1. Regenerate measurement exports

From the repository root, run the following command with a fresh
output directory:

```powershell
docker run --rm --network none -v "${PWD}/data:/app/data" chicago-air-quality python scripts/collect_three_months.py --start 2025-12-01 --end 2026-02-28 --sensors 2933 2070 2934 3277 2087664 --replay data/samples/2025-12-01_2026-02-28 --output-dir data/raw/winter_replay
```

### 2. Run the completeness check

```powershell
docker run --rm --network none -v "${PWD}/data:/app/data" chicago-air-quality python scripts/check_completeness.py --input data/raw/winter_replay/daily_measurements.csv --stations data/raw/winter_replay/selected_stations.csv --sensors 2933 2070 2934 3277 2087664 --date-from 2025-12-01 --date-to 2026-02-28 --min-coverage 75 --output-dir data/cleaning/winter_completeness_75
```

For a stricter comparison, repeat the second command with
`--min-coverage 100` and a separate output directory.

Both commands operate offline using the saved source evidence.
Generated outputs remain in Git-ignored working directories.

## 9. Related Documentation

- [Project Architecture](architecture.md)
- [Data Dictionary](data_dictionary.md)
- [Database Loading](database_loading.md)
- [Analysis Methods](basic_analysis.md)
- [Analysis Findings](analysis_insights.md)
- [Full Reproduction Guide](running.md)
