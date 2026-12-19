# Basic checks and database loading

This step loads existing PM2.5 observations into a local SQLite database. It does
not fetch more observations, select the final three-month research period, clean
concentrations, impute missing data, implement a DAG, or perform analysis.
SQLite uses Python's standard library and needs no additional server or package.
This is a small local database foundation, not a decision about a shared production
database for the team.

## Run the reproducible seven-day example

Run these PowerShell commands from the repository directory containing `Dockerfile`.
Start Docker Desktop first. No API key or network access is needed for the import.

```powershell
docker build -t chicago-air-quality .
docker run --rm --network none -v "${PWD}/data:/app/data" chicago-air-quality python scripts/load_database.py --measurements data/samples/2026-11-01_2026-11-07/daily_pm25.csv --metadata data/samples/2026-11-01_2026-11-07/selected_stations.csv --sensors 2933 2934 12023512 --date-from 2026-11-01 --date-to 2026-11-07 --source-reference sample-validation-ced61d7 --report data/database/import_report.json
```

For Git Bash, macOS, or Linux, replace `${PWD}` with `$(pwd)` in volume arguments.
The database persists at `data/database/air_quality.sqlite3` on the host after
the container exits. The JSON report is at `data/database/import_report.json`.
These generated files are ignored by Git. They contain data, not an API key.
To test repeatability, run the same import command again: it should insert zero
new measurement rows and report 21 unchanged rows.

View a few rows without installing a database application:

```powershell
docker run --rm --network none -v "${PWD}/data:/app/data:ro" chicago-air-quality python -m sqlite3 data/database/air_quality.sqlite3 "SELECT l.name, d.date_local, d.pm25, d.unit, d.observed_count, d.expected_count FROM daily_measurements d JOIN sensors s USING(sensor_id) JOIN locations l USING(location_id) ORDER BY d.sensor_id, d.date_local LIMIT 5;"
```

Run the offline tests:

```powershell
docker run --rm --network none -v "${PWD}/tests:/app/tests:ro" chicago-air-quality python -m unittest discover -s tests -p test_load_database.py -v
```

## Input contract

Both existing measurement export layouts are supported:

- `daily_pm25.csv` from the seven-day validation: `date_local`, `pm25`, `unit`,
  `period_from_utc`, coverage fields, and existing review reasons.
- `daily_measurements.csv` from `fetch_measurements.py`: `date`, `value`,
  `datetime_from_utc`, `observed_hours`, `expected_hours`, `percent_coverage`,
  and `has_flags`. The fields named `*_hours` in that exporter actually copy
  API counts; the database calls them `*_count` and does not assert a duration.
  Units missing from this layout come from the supplied metadata, not an API
  recheck. Metadata and measurements must refer to the same sensors and source.

Metadata must contain `sensor_id`, `location_id`, `location_name`, `parameter`,
`unit`, `latitude`, `longitude`, and `timezone`. The example's
`selected_stations.csv` satisfies this contract. Older discovery CSVs lack an explicit `parameter` column and are rejected.
New discovery exports include it, but this alone does not establish verified
sensor metadata. Obtain verified sensor metadata before loading other
sensors; do not assume location date bounds prove sensor data availability.
Any additional metadata columns, including sensor-specific date bounds, are
retained verbatim in `sensors.metadata_json`.

Supply explicit `--sensors`, `--date-from`, and `--date-to` for any new input.
Both dates are inclusive Chicago local dates. All input measurement rows must
fit that scope; the loader never silently filters an oversized CSV. Extra
unselected metadata rows are allowed. An entirely absent sensor still needs
metadata and will have all expected dates listed as missing.

The date from the source is preserved. When a UTC period start is available,
it must map to that local date in `America/Chicago`; UTC dates are not substituted
for local dates. No new daily means are calculated.

## Basic checks and preservation

The entire batch fails before commit on malformed rows, invalid IDs/dates,
missing metadata, inconsistent sensor/location/timezone mappings, unexpected
units, non-finite numeric values, duplicate sensor/date keys, or conflicting
existing records. Both identical and conflicting duplicates within one input
must be resolved explicitly upstream. No automatic deduplication is performed.

Empty concentrations become SQL `NULL`, never zero. Zero and negative numeric
values are preserved. Missing concentrations, negative concentrations, source
flags, unknown coverage, partial coverage, and inconsistent coverage are marked
for review. Existing sample review reasons are retained. These are basic checks,
not a scientific quality filter. A row without a review flag is not certified
complete or suitable for analysis. In particular, the older exporter lacks the
sample's DST checks and interval detail; a reported 100% coverage is not enough
to establish a fully observed local day.

Every original measurement field, including coverage intervals, summary values,
and flags when supplied, is retained in `source_row_json`. No values are
interpolated, converted to different units, or removed for low coverage.

## Tables and repeat imports

| Table | Purpose |
| --- | --- |
| `locations` | Location ID, name, coordinates, timezone |
| `sensors` | Sensor ID, location foreign key, pollutant, unit, full source metadata |
| `daily_measurements` | Unique `(sensor_id, date_local)`, concentration, coverage, review reasons, full source row |
| `import_batches` | Input filenames and SHA-256 hashes, explicit scope, source reference, import time |

Foreign keys are enabled on the loader's connection. Inserts use SQL parameters
and a single explicit transaction. A late conflict rolls back all changes in
that batch, including its provenance record. Use a separate database path for
unrelated datasets. Schema version 1 is recorded in `PRAGMA user_version`;
unrelated existing databases are rejected.

Reimporting identical content leaves existing measurements unchanged. A new
file can add new sensor/date keys, but it cannot silently revise old records or
metadata. Differences even in preserved source fields require explicit review.
The first import's source reference and logical CSV record number remain attached
to each observation. A different input file or scope gets its own batch record;
repeating the same files, scope, and source reference reuses that batch.
Keep original files: hashes establish identity but cannot reconstruct deleted files.

Before commit, the loader compares all imported typed fields and complete source
row JSON against the stored rows, checks foreign keys and SQLite integrity,
and builds a report with counts, date bounds, missing dates, nulls, review flags,
units, and duplicate keys. It reports input missing dates separately from database
missing dates, because a prior import may already contain a missing input day.

The report is written after the database commits. If writing the report fails,
rerun the import safely with a writable report destination; the database commit
may already have succeeded.

## Validation scope

The database-loading tests reuse the verified seven-day OpenAQ sample,
containing 21 observations across CHI_COM, CHI_SP, and CHI_WASH from
November 1–7, 2026. The sample supports regression testing independently
of the five-station winter analysis.

See the [sample provenance](../data/samples/2026-11-01_2026-11-07/README.md)
and [recorded verification results](validation/database_validation.json).

All three sensors have seven dates. The existing four review cases remain:
three November 1 DST coverage inconsistencies and CHI_SP's November 3 partial
coverage (18 of 24 reported observations). They remain in the database for later
team decisions. No new conclusion about their scientific usability is made.

Implementation references: [Python sqlite3](https://docs.python.org/3.12/library/sqlite3.html)
and [SQLite foreign keys](https://www.sqlite.org/foreignkeys.html).
