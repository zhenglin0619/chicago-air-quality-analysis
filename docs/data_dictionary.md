# Data dictionary

This document describes the current SQLite schema and the two supported input
CSV layouts. The implementation is authoritative:
[database](../src/chicago_air_quality/database.py),
[quality rules](../src/chicago_air_quality/quality.py), and
[independent verification](../src/chicago_air_quality/verification/cleaning.py).
It defines no DAG interface or new scientific acceptance policy.

## Scope and conventions

The winter evidence contains five sensors and 90 Chicago local dates from
2025-12-01 through 2026-02-28 inclusive: 450 sensor/date observations.
Concentrations are PM2.5 in `µg/m³`, not AQI. Each imported daily value is preserved;
this project does not recalculate daily averages from hourly observations.
Dates use `YYYY-MM-DD`; time boundaries use offset-aware timestamps. A local
calendar day can span 23, 24 or 25 hours. API observation counts are not assumed
to be hours. Percentages use a 0–100 scale, not a 0–1 fraction.

Tables use SQLite STRICT mode. Some checks below are enforced by the Python
loader/verifier rather than by SQL constraints alone. Foreign keys must be enabled
on each connection that writes data; the project loader does so.

## Source tables

### `locations`

| Field | Type | Meaning and constraints |
| --- | --- | --- |
| `location_id` | INTEGER | Positive OpenAQ location ID; primary key |
| `name` | TEXT | Required location name; not a unique identifier |
| `latitude` | REAL | Required coordinate in degrees, −90 to 90 |
| `longitude` | REAL | Required coordinate in degrees, −180 to 180 |
| `timezone` | TEXT | Required; current loader accepts `America/Chicago` |

### `sensors`

| Field | Type | Meaning and constraints |
| --- | --- | --- |
| `sensor_id` | INTEGER | Positive OpenAQ sensor ID; primary key |
| `location_id` | INTEGER | Required foreign key to `locations` |
| `parameter` | TEXT | Required; `pm25` |
| `unit` | TEXT | Required; `µg/m³` |
| `metadata_json` | TEXT | Full supplied metadata row as canonical JSON |
| `source_batch_id` | TEXT | Foreign key to the original metadata import batch |

### `daily_measurements`

Primary key: **(`sensor_id`, `date_local`)**. There is no separate key based on
station name. Duplicate input keys are rejected, even if values are identical.

| Field | Type | Meaning and constraints |
| --- | --- | --- |
| `sensor_id` | INTEGER | Required foreign key to `sensors` |
| `date_local` | TEXT | Required Chicago local date; loader validates calendar date and requested scope |
| `pm25` | REAL, nullable | Original daily concentration; empty input becomes NULL; zero and negative values are preserved |
| `unit` | TEXT | Required; `µg/m³` |
| `period_from_utc` | TEXT, nullable | Source period start; when present, loader requires zero UTC offset and matching Chicago date |
| `observed_count` | REAL, nullable | API observed observation count; not an asserted duration |
| `expected_count` | REAL, nullable | API expected observation count |
| `percent_coverage` | REAL, nullable | API coverage percentage; questionable finite values are retained for quality review |
| `has_flags` | INTEGER, nullable | 1 = API flagged, 0 = explicitly unflagged, NULL = unknown |
| `review_reasons_json` | TEXT | Required JSON list of import-stage warnings; not the final cleaning decision |
| `source_row_json` | TEXT | Required complete original measurement CSV row, including extra fields |
| `source_row_number` | INTEGER | Logical CSV record number starting at 2 after the header; not necessarily a physical line number |
| `source_batch_id` | TEXT | Required foreign key to the original measurement import batch |

Non-finite numeric inputs are rejected. Missing, negative or flagged observations
are not silently removed during import. A changed existing value or preserved
source field is a conflict, not an automatic update.

### `import_batches`

| Field | Type | Meaning |
| --- | --- | --- |
| `batch_id` | TEXT | Primary key; SHA-256 identity derived from input hashes, scope and source reference |
| `measurements_file`, `metadata_file` | TEXT | Required input basenames |
| `measurements_sha256`, `metadata_sha256` | TEXT | Required hashes of original input bytes |
| `source_reference` | TEXT | Required non-secret source description |
| `scope_json` | TEXT | Required selected sensors and inclusive date bounds |
| `imported_at_utc` | TEXT | Required import timestamp in UTC |

The same inputs, scope and reference reuse the batch. New source references can
change batch identifiers without changing concentrations. Imports are atomic;
conflicts roll back the batch. Retain original files: hashes do not reconstruct data.

## Quality layer

### `cleaning_runs`

All fields are required. `run_id` is a TEXT primary key derived from policy,
scope, measurement hash and snapshot identity. `policy_json` stores the rule
version, threshold and provisional status; `scope_json` stores sensors/dates.
`source_sha256` hashes the measurement CSV. `snapshot_sha256` hashes the combined
request record and station metadata bytes. `verified` is INTEGER 0 or 1; a run is
published only after independent verification succeeds. Raw response hashes are
also checked through the request record.

### `measurement_quality`

| Field | Type | Meaning |
| --- | --- | --- |
| `run_id` | TEXT | Foreign key to `cleaning_runs` |
| `sensor_id`, `date_local` | INTEGER, TEXT | Composite foreign key to the original observation |
| `status` | TEXT | `accepted`, `review` or `excluded` |
| `reasons_json` | TEXT | JSON list of all applicable quality reasons |
| `local_day_hours` | REAL | Actual elapsed hours between Chicago local midnights |

All fields are required. Primary key: (`run_id`, `sensor_id`, `date_local`).
Exclusion takes precedence over review if both kinds of reason apply. Reasons
remain recorded. Different policies coexist without modifying source tables.

- **accepted:** passes implemented rules for this run; not measurement certification.
- **review:** unresolved flags, coverage/time inconsistency or other review reasons.
- **excluded:** missing/negative concentration or coverage below the chosen threshold.

The full current reason list is in `quality.py: RULES`. The main winter policy
uses 75% plus the other checks; the 100% comparison is a separate run. Neither
threshold alone proves scientific validity. NULL is unknown, never automatically
zero, false, or complete.

### `analysis_measurements` view

Joins accepted quality rows from verified runs with source observations and
location/sensor metadata. It exposes `run_id`, `sensor_id`, `location_id`,
`location_name`, `date_local`, `pm25`, `unit`, `observed_count`, `expected_count`,
`percent_coverage`, `local_day_hours`, `policy_json`, `source_batch_id`, and
`source_row_number`.

**Always filter by one explicit run ID.** The same observation can appear in
multiple verified runs. The analysis command selects a unique matching winter
75% run or requires `--run-id`; it never pools policies.

## Input CSV contracts

- Metadata: `sensor_id`, `location_id`, `location_name`, `parameter`, `unit`,
  `latitude`, `longitude`, `timezone`. Additional fields survive in metadata JSON.
- Evidence-rich `daily_pm25.csv`: local date, concentration, unit, UTC/local period
  boundaries, coverage counts/intervals/percentages, flags and summary fields.
- Legacy `daily_measurements.csv`: `date`, `value`, `datetime_from_utc`,
  `observed_hours`, `expected_hours`, `percent_coverage`, `has_flags`, `sensor_id`.
  Despite their names, the `*_hours` fields copy API counts. Units come from verified
  metadata. Extra exporter fields survive in source-row JSON.

Both measurement layouts can be loaded. The legacy layout lacks some evidence
needed by strict cleaning checks; loading compatibility does not guarantee it
passes the quality workflow. See [loading instructions](database_loading.md) and
[quality methods](three_month_cleaning.md).
