# Optional hourly PM2.5 pipeline

[Run the project](running.md) · [Architecture](architecture.md)

The main study still uses the verified daily winter observations. These optional
commands fetch real OpenAQ hourly aggregates for the same five sensors and add
separate tables to an existing daily SQLite database. They do not run through the
current Airflow DAG. The integrated `dashboard/app.py` has Daily and Hourly views;
the Daily view works immediately with committed results, while Hourly needs one
of the generated inputs described below.

## Install and prepare

Use Python 3.12 (recommended) or 3.13 in an activated virtual environment, from the repository
root:

```bash
python -m pip install -e .
```

The package installs `requests` and `python-dotenv` through `requirements.txt`.
The collector reads `OPENAQ_API_KEY` from the environment or your local `.env`;
an existing environment value takes precedence. Use `.env.example` as the
template and keep your real key local.

The importer defaults to **`data/workflow/air_quality.sqlite3`**, matching the
manual daily workflow. If that database already exists, use it. Otherwise,
initialize it from the committed winter source snapshot:

```bash
python scripts/load_database.py --measurements data/samples/2025-12-01_2026-02-28/daily_pm25.csv --metadata data/samples/2025-12-01_2026-02-28/selected_stations.csv --database data/workflow/air_quality.sqlite3 --sensors 2933 2070 2934 3277 2087664 --date-from 2025-12-01 --date-to 2026-02-28 --source-reference winter-hourly-setup --report data/workflow/load_report.json
```

This imports 450 daily observations and the metadata needed by hourly foreign
keys. It does not execute daily cleaning or analysis; use [the daily workflow](running.md)
for those steps. A database from an Airflow run can also be used by supplying its
exact path with `--database`.

## Download and import

For a smaller live download before fetching the whole winter:

```bash
python scripts/fetch_hourly_for_dashboard.py --sensors 2070 --start 2026-02-01 --end 2026-02-07 --output data/hourly/test_alsip.csv --raw-dir data/hourly/raw_test_alsip
python scripts/load_hourly_database.py --csv data/hourly/test_alsip.csv --database data/workflow/air_quality.sqlite3
```

To fetch and import the five-station winter scope:

```bash
python scripts/fetch_hourly_for_dashboard.py
python scripts/load_hourly_database.py --csv data/hourly/hourly_pm25.csv --database data/workflow/air_quality.sqlite3
```

To explore the data, install the optional UI dependencies and launch the single
dashboard entry point:

```bash
python -m pip install -r requirements-dashboard.txt
python -m streamlit run dashboard/app.py
```

Choose **Hourly** in the sidebar. Under **Data source**, Auto mode prefers a
populated hourly table in `data/workflow/air_quality.sqlite3`, then falls back to
`data/hourly/hourly_pm25.csv`. Select CSV or SQLite explicitly, or change the
paths to use an Airflow database or another download. Reading CSV requires no
database import. The app opens SQLite read-only and never fetches data itself.

Downloading requires a live API key and internet access. The collector preserves
responses under `data/hourly/raw/`, writes the hourly CSV and a manifest, and
never fills missing observations. A failed download leaves an existing CSV
unchanged, though raw pages already downloaded remain. A successful rerun
replaces the selected CSV, manifest and matching raw-page files; use fresh output
and raw directories when retaining multiple downloads. Generated hourly data are
ignored by Git. The current repository has no committed hourly snapshot or
offline hourly replay command.

## Time and quality rules

Each row is a one-hour aggregate, identified by `(sensor_id, datetime_utc)`.
Both interval endpoints must have explicit timezones. The interval start
determines its Chicago-local date/hour, and UTC keys keep repeated autumn local
hours distinct. Units are normalized to `µg/m³`.

The collector labels missing/negative concentrations, API flags, unknown flags,
unknown coverage, invalid coverage and coverage below 75% separately. A valid
hour requires known nonnegative integer observation counts, a positive integer
expected count, observations no greater than expected, and reported time
coverage from 75% through 100%. Zero observations cannot have positive reported
coverage. Nonfinite or malformed fields cannot become valid.

Reported time coverage and the percentage of expected observations are distinct
quantities; they are not required to equal each other. The importer independently
recomputes quality decisions from the CSV fields and rejects inconsistent labels.
Finite invalid coverage records remain available as evidence, outside the
`hourly_valid` view; malformed/nonfinite numeric fields reject the import.

This hourly screening is not the verified daily cleaning policy. The
`hourly_daily_summary` view averages available valid hours without imposing a
minimum number of valid hours per day. It is diagnostic, not a replacement for
the team's verified daily values or evidence of a complete day.

## Database and checks

| Table or view | Purpose |
| --- | --- |
| `hourly_import_batches` | Input CSV path, hash, timestamp and row count |
| `hourly_measurements` | Hourly values, quality states and batch references |
| `hourly_valid` | Rows passing the hourly screen |
| `hourly_daily_summary` | Per-sensor/day counts and statistics of valid hours |

Imports are transactional. Identical existing sensor-hours are counted as
unchanged; conflicting records roll back the whole batch, including earlier
inserts from that batch. Original daily tables are not updated. If a live API
revision conflicts with saved hours, retain the evidence and investigate rather
than silently overwriting it.

Run the offline regressions without downloading hours:

```bash
python -m unittest discover -s tests -p 'test_hourly_pipeline.py' -v
```

Tests use synthetic hourly responses and the committed daily snapshot. They
cover CLI imports, time boundaries, repeated DST hours, quality decisions,
retries, failed-download preservation, duplicate detection, idempotent imports,
conflict rollback and unchanged daily tables. They do not validate live API
availability or represent a successful live winter download.
