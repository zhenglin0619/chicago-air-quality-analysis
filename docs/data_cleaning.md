# Pilot cleaning and independent verification

This page documents the original seven-day example and shared rule implementation.
For the completed five-station, 90-day data preparation step, use
[three-month cleaning](three_month_cleaning.md). Its primary threshold is explicitly
set to 75%; the CLI's historical default remains 100% for backward compatibility.

This step creates an analysis-eligible subset from the existing three-sensor,
November 1-7, 2026 pilot. It does not modify concentrations or the source tables.
It is a reproducible cleaning procedure, not a completed three-month dataset or
a scientific analysis. The final stations, research period, and quality policy
remain team decisions. PR #5 was still open when this branch was created; this
implementation uses the merged pilot and database loader and does not depend on
or merge that PR's completeness changes.

## Provisional policy: `pilot-conservative-v1`

The default minimum API coverage is **100%**, a conservative experimental choice,
not a regulatory threshold or an agreed final team policy. `--min-coverage` is
explicitly configurable. Meeting the percentage alone is not sufficient.

| Status | Conditions | Treatment |
| --- | --- | --- |
| `excluded` | Missing or negative PM2.5, or a valid coverage percentage below the configured threshold | Preserve source; omit from analysis view |
| `review` | No exclusion condition, but missing/inconsistent coverage, unknown/source flags, unconfirmed calendar boundaries, negative contributing minimum, inconsistent summary bounds, or unresolved earlier warnings | Preserve source; omit pending review |
| `accepted` | No exclusion or review condition under this policy | Include unchanged value in analysis view |

Status is mutually exclusive; exclusion takes precedence over review. All reasons
remain recorded, so reason counts may overlap and must not be summed as row counts.
Zero is a real value. No zero filling, interpolation, unit conversion, averaging
of duplicates, or deletion based solely on a high concentration is performed.
Means outside the supplied min/max by more than 0.01 are marked for review;
0.01 allows the daily value's displayed rounding. This is not an outlier cutoff.

Date boundaries use `America/Chicago` and actual elapsed time between consecutive
local midnights. Both UTC and local offsets must agree. Duration checks use the
API's explicit coverage intervals, not an assumption that every count equals an
hour. Count and interval ratios are separately compared with their corresponding
reported percentages using a provisional one-percentage-point tolerance for
rounding. Invalid ranges, nonintegral counts, or an expected coverage duration
different from the local-day duration require review. A 23/25-hour day is never
rewritten as 24 hours. Existing unresolved warnings are not silently cleared.

The [OpenAQ measurements documentation](https://docs.openaq.org/resources/measurements)
describes `/days` as an aggregation of hourly means with local-time hour-ending
labels. Coverage timestamp labels therefore need not start at midnight. We
preserve and cross-check those labels against raw responses; we do not equate
the difference between first/last observation labels with total covered duration.
Aggregate metadata cannot prove that each underlying hour is present. Hour-level
or provider investigation remains necessary to resolve the three DST cases.

## Inputs and database layer

Use the original merged snapshot at `data/samples/2026-11-01_2026-11-07`.
It contains CSV measurements, verified sensor metadata, nine API responses, and
request checksums. The cleaner currently requires this evidence-rich snapshot
layout. The older flat daily exporter alone lacks sufficient interval and
metadata evidence; it is not silently treated as equivalent. New date/sensor
scopes are configurable, but need matching evidence in the same documented layout.
No API requests are made by the cleaner or verifier.

First import with the existing loader. It rejects duplicates, invalid dates/IDs,
unit mismatches and non-finite values rather than hiding them. Its error identifies
the failing key or condition; retain the source and resolve the issue upstream.
The cleaner checks the original CSV and raw-response key sets against the imported
database, so omitted rows cannot silently pass. It does not bypass loader constraints.

| Object | Purpose |
| --- | --- |
| `cleaning_runs` | Deterministic run ID, policy, explicit scope, input/evidence hashes, verification status |
| `measurement_quality` | One status and reason list per source sensor/date/run, with local-day duration |
| `analysis_measurements` | SQL joins of eligible records with sensor/location metadata and source provenance |

SQL performs classification, filtering and relational joins. Always filter the
analysis view by `run_id`; different policies may include the same source key.
Original `locations`, `sensors`, `daily_measurements`, and `import_batches` remain
unchanged. Foreign keys retain traceability. Schema version 1 of the existing
loader is preserved; cleaning objects are additive. Rule changes require a new
policy version. Source edits require explicit review rather than automatic overwrite.

## Run in Docker (PowerShell)

Start Docker Desktop and run these commands from the repository directory.
No API key is required. This example uses a separate database so the earlier
database demonstration remains intact.

```powershell
docker build -t chicago-air-quality .

docker run --rm --network none -v "${PWD}/data:/app/data" chicago-air-quality python scripts/load_database.py --measurements data/samples/2026-11-01_2026-11-07/daily_pm25.csv --metadata data/samples/2026-11-01_2026-11-07/selected_stations.csv --database data/database/cleaning_pilot.sqlite3 --sensors 2933 2934 12023512 --date-from 2026-11-01 --date-to 2026-11-07 --source-reference committed-pilot-ced61d7

$result = docker run --rm --network none -v "${PWD}/data:/app/data" chicago-air-quality python scripts/clean_measurements.py --database data/database/cleaning_pilot.sqlite3 --snapshot data/samples/2026-11-01_2026-11-07 --sensors 2933 2934 12023512 --date-from 2026-11-01 --date-to 2026-11-07 --min-coverage 100
if ($LASTEXITCODE -ne 0) { throw "Cleaning failed; inspect the error before continuing." }
$run = ($result | ConvertFrom-Json).run_id

docker run --rm --network none -v "${PWD}/data:/app/data:ro" chicago-air-quality python scripts/verify_cleaning.py --database data/database/cleaning_pilot.sqlite3 --snapshot data/samples/2026-11-01_2026-11-07 --run-id $run
```

Output files are in `data/cleaning/<run_id>/`:

- `quality_results.csv`: all source records and their dispositions.
- `analysis_ready.csv`: only records eligible under the provisional policy.
- `verification.json`: source conservation, SQL/Python/raw checks, station/date
  counts, missing dates, units and review details.

The local database and generated output folder are ignored by Git. Open the CSVs
in a spreadsheet application or text editor. The filename `analysis_ready` means
eligible under the specified rules, not certified valid for every analysis.
Rerun the same cleaning command to verify repeatability. CSV bytes and database
row counts must stay the same; the command reports `repeat_run: true`.
Successful export directories are published as a complete set and are not
silently overwritten. The saved verification file remains the first successful
report; the rerun flag is printed to the terminal.

## Independent checks and failure behavior

`verify_cleaning.py` does not import the cleaner or its feature/rule helpers.
It independently reconstructs decisions from the original CSV using Python,
checks every observation against the saved API responses, and checks sensor
membership, coordinates, pollutant, units, time bounds, original timestamps,
concentrations, flags, summary min/max, counts and coverage intervals.
Saved API files must match request-manifest checksums. These are local provenance
checks, not a new API download or proof that the upstream provider is error-free.

The verifier compares SQL decisions, the full source rows and typed database
values, all source/database key sets, and the final analysis view. Missing dates
are calculated against the explicit sensor-by-date grid, including entirely
absent sensors. No concentration rows are fabricated for those dates.
The cleaner also checks that the four source tables are unchanged and that
SQLite integrity/foreign keys pass. A verification failure rolls back the entire
cleaning transaction, including newly created cleaning objects. Existing verified
runs remain intact. A CLI failure is recorded in `data/cleaning/failure.json` when
the output directory is writable; it contains the source location and error.
Export failures can occur after a valid database commit; fix the output path and
rerun safely. No partially published new export directory is used.

Run all tests, without network access:

```powershell
docker run --rm --network none -v "${PWD}/tests:/app/tests:ro" -v "${PWD}/data/samples:/app/data/samples:ro" chicago-air-quality python -m unittest discover -s tests -v
```

Tests use temporary synthetic mutations, never changes to the real committed
snapshot. Cases include NULL, zero, negative/high values, source flags, unknown
coverage, duplicates, units, missing sensors/dates, 23/25-hour days, altered raw
evidence, incorrect SQL decisions, a corrupted analysis view, transaction rollback,
repeat imports, and safe repeat exports.

## Recorded pilot result and remaining decisions

| Sensor | Source dates | Accepted | Review | Excluded | Missing dates |
| --- | ---: | ---: | ---: | ---: | ---: |
| CHI_COM (2933) | 7 | 6 | 1 | 0 | 0 |
| CHI_SP (2934) | 7 | 5 | 1 | 1 | 0 |
| CHI_WASH (12023512) | 7 | 6 | 1 | 0 | 0 |
| Total | 21 | 17 | 3 | 1 | 0 |

Examples from the unchanged real source (concentrations in µg/m³):

| Station / local date | PM2.5 | Reported counts | Status at 100% threshold |
| --- | ---: | --- | --- |
| CHI_COM / 2026-11-02 | 6.49 | 24/24 | Accepted |
| CHI_COM / 2026-11-01 | 11.2 | 24/24, but 25-hour local day | Review |
| CHI_SP / 2026-11-03 | 5.48 | 18/24 (75%) | Excluded from this analysis subset |

All 21 original observations remain in the source table. The three November 1
observations remain under review because the local day is 25 hours while API
coverage reports a 24-hour expected interval. CHI_SP's November 3 observation is
excluded under the provisional 100% rule because reported coverage is 75%
(18/24 observations). It is not declared scientifically invalid. A separately
versioned/configured policy may permit it after team agreement.

All 37 offline tests passed (15 cleaning tests and 22 existing regressions).
See [recorded verification](cleaning_validation.json) for hashes, dispositions,
and byte-identical repeat-export evidence. There are no unresolved implementation mismatches in
the tested pilot. Remaining data decisions are the three DST cases, the final
coverage policy, final sensors and dates, and verification of the eventual full
dataset. No exploratory analysis, plots, DAG, or slides are included.
