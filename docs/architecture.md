# Project architecture

[Project overview](../README.md) · [Run the project](running.md) · [Documentation index](README.md)

The project follows one reproducible path from source evidence to descriptive
PM2.5 results. Reusable implementation lives in the installable
`chicago_air_quality` package under `src/`. Command-line scripts, Airflow tasks
and the dashboard provide entry points around that package.

## Components and responsibilities

| Layer | Location | Responsibility |
| --- | --- | --- |
| Command-line entry points | [`scripts/`](../scripts/) | Parse existing flags and call package functions |
| Source access | [`api.py`](../src/chicago_air_quality/api.py), [`collection/`](../src/chicago_air_quality/collection/) | HTTP safeguards, station discovery, measurements, sample replay and winter collection |
| Completeness diagnostics | [`completeness.py`](../src/chicago_air_quality/completeness.py) | Summarize coverage for explicit sensors and local dates |
| Database loading | [`database.py`](../src/chicago_air_quality/database.py) | Validate structure, preserve provenance and import atomically into SQLite |
| Quality layer | [`quality.py`](../src/chicago_air_quality/quality.py) | Record versioned quality decisions without changing source observations |
| Analysis | [`analysis.py`](../src/chicago_air_quality/analysis.py), [`station_comparison.py`](../src/chicago_air_quality/station_comparison.py), [`sql/basic_analysis/`](../src/chicago_air_quality/sql/basic_analysis/) | Select one verified run, summarize in SQL, calculate descriptive comparisons, export figures and reports |
| Independent verification | [`verification/`](../src/chicago_air_quality/verification/) | Check quality decisions and analysis against source evidence |
| Orchestration | [`dags/pm25_pipeline.py`](../dags/pm25_pipeline.py) | Invoke the same CLI commands in dependency order and record timings |
| Interactive exploration | [`dashboard/app.py`](../dashboard/app.py), [`dashboard_data.py`](../src/chicago_air_quality/dashboard_data.py) | One Daily/Hourly app: read daily result CSVs and optional hourly CSV/SQLite inputs, filter and summarize the selection |

Dependencies flow from command-line entries into the package. Package modules
never import executable scripts. Verification does not import the decision rules
or analysis calculations it checks. The existing request policies are preserved.

## Data flow and storage

```mermaid
flowchart LR
    Source["OpenAQ API or saved responses"] --> Snapshot["Raw JSON + measurement CSVs + metadata"]
    Snapshot --> Load["Transactional SQLite import"]
    Load --> Raw["Original observations + import provenance"]
    Raw --> Clean["Versioned quality decisions"]
    Clean --> Verify["Independent source verification"]
    Verify --> Select["One verified 75% winter run"]
    Select --> Analyze["SQL summaries + Python analysis"]
    Analyze --> Exports["Verified CSVs + verification + provenance"]
    Exports --> Report["Report + figures"]
    Exports --> Dashboard["Streamlit dashboard"]
```

The source snapshot retains API responses, request records and station metadata.
Loading preserves original daily values and import warnings. Cleaning adds
accepted/review/excluded decisions for a policy and run; it does not overwrite
the original observations.

Analysis opens SQLite read-only and selects exactly one verified winter 75%
run. It writes result CSVs, a report, figures, verification and provenance to a
new output directory. The Daily dashboard reads those CSV exports; its coverage
filter hides already accepted rows and does not rerun cleaning. The Hourly view
reads the optional collector's CSV or opens its SQLite tables read-only. Auto
mode prefers a populated hourly table and otherwise falls back to the CSV.
Hourly extraction/import are separate commands, outside the existing daily DAG.
See [the hourly pipeline](hourly_pipeline.md) for quality rules and setup.

### Database layers

| Layer | Tables or view | Role |
| --- | --- | --- |
| Source and provenance | `locations`, `sensors`, `daily_measurements`, `import_batches` | Station identities, original observations, source rows and input hashes |
| Quality decisions | `cleaning_runs`, `measurement_quality` | Policy/scope identity, verification state and per-observation decisions |
| Analysis access | `analysis_measurements` view | Accepted observations from verified runs, with source lineage |

One location has sensors; each sensor has dated daily observations. An observation
can have quality decisions under multiple runs, so analysis must select one run.
See the [data dictionary](data_dictionary.md) for keys, units, NULL meanings and
CSV contracts, and [database loading](database_loading.md) for import behavior.

## Airflow task graph

The `pm25_pipeline` DAG has eight tasks. Completeness diagnostics and database
loading run after collection; the final summary waits for both the completeness
branch and verified analysis.

```mermaid
flowchart TD
    Collect["collect_data"] --> Completeness["check_completeness"]
    Collect --> Load["load_database"]
    Load --> Clean["clean_data"]
    Clean --> CheckClean["verify_cleaning"]
    CheckClean --> Analyze["analyze"]
    Analyze --> CheckAnalysis["verify_analysis"]
    Completeness --> Summary["summarize"]
    CheckAnalysis --> Summary
```

The DAG calls the existing `scripts/*.py` commands rather than duplicating
business logic. The cleaning run ID is passed to verification, analysis and
summary tasks through XCom. Each run gets a separate
`data/airflow_runs/<sanitized-run-id>_<hash>/` workspace. Seven timed script
steps feed the eighth task's `pipeline_summary.json`.

Only the data source is selectable: `api` (the default, requiring an API key) or
`snapshot` (saved real responses). Both use the same five sensors, winter dates
and 75% quality policy. See [Airflow run instructions](running.md#run-the-whole-pipeline-with-airflow).

## Entry points and environments

| Entry point | Environment | Inputs and outputs |
| --- | --- | --- |
| Manual pipeline | `Dockerfile` installs Python dependencies and the package | Explicit source/data paths; results persist through the mounted `data/` directory |
| Airflow DAG | `Dockerfile.airflow` and `docker-compose.yml` | Same scripts, one workspace per run, task timings and pipeline summary |
| Streamlit | Host Python with `requirements-dashboard.txt` and the installed package | `dashboard/app.py` is the single entry; defaults to committed daily results, with configurable hourly CSV/SQLite inputs |
| Local development | Python 3.12 (recommended) or 3.13, editable package install | Same package imports as tests; no `sys.path` changes required |

SQL queries resolve as installed package resources. Input and output paths stay
explicit or relative to the working directory. Run all documented commands from
the repository root. See [run and reproduction instructions](running.md).

## Source evidence, generated outputs and published results

| Location | Purpose |
| --- | --- |
| `data/samples/2025-12-01_2026-02-28/` | Committed winter source evidence for replay and tests |
| `data/samples/2026-11-01_2026-11-07/` | Earlier seven-day pilot; separate scope |
| `data/workflow/`, `data/airflow_runs/` | Ignored local pipeline runs |
| `data/database/`, `data/cleaning/`, `data/analysis/` | Ignored generated databases and working outputs |
| `docs/results/winter_75_final/` | Current seven-figure report, PNG/SVG exports, CSVs and verification evidence; Daily dashboard default |
| [v1.0.0 archive](https://github.com/zhenglin0619/chicago-air-quality-analysis/tree/v1.0.0/docs/results/winter_75) | Historical analysis results and verification evidence |
| `docs/analysis_insights.md` | Maintained research interpretation |

Current analysis code and the current curated snapshot both contain seven figures
in PNG and SVG formats. The publication comparison checks the new CSVs against
the historical result values, with differences limited to import references and
floating-point representation. Historical snapshot files remain unchanged.

## Checks and further reading

The [Offline checks workflow](../.github/workflows/offline-checks.yml) builds the
pipeline image and runs repository tests with networking disabled.
It then extends that image with the dashboard dependencies, mounts the app and
published daily results read-only, and runs the Daily/Hourly dashboard tests
offline, including synthetic hourly CSV and SQLite cases.
The [Airflow DAG check](../.github/workflows/airflow-dag-check.yml) checks DAG
imports and runs the saved-snapshot pipeline, requiring successful steps and
450 analysis-ready rows. These workflows run for PRs into `develop` or `main`,
pushes to those branches, and manual dispatch.

- [Run commands and test instructions](running.md)
- [Collection and quality methods](three_month_cleaning.md)
- [Analysis calculations and verification](basic_analysis.md)
- [Historical review and reproduction evidence](analysis_review.md)
