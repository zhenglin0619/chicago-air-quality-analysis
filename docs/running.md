# Run and reproduce the project

[Project overview](../README.md) · [Architecture](architecture.md) · [Documentation index](README.md)

Use this guide to run the existing five-monitor winter workflow. For the research
questions, scope and findings, start with the [project overview](../README.md).
All commands run from the repository root, even though this guide lives in `docs/`.

Choose an entry point:

- [Manual Docker pipeline](#manual-docker-pipeline): replay → load → clean → analyze → verify.
- [Interactive dashboard](#explore-the-results-in-the-interactive-dashboard): browse the saved CSV results.
- [Optional hourly pipeline](hourly_pipeline.md): fetch live hourly aggregates and import them into the daily database.
- [Airflow DAG](#run-the-whole-pipeline-with-airflow): run the same pipeline with task dependencies and timings.
- [Tests and CI](#testing-and-reproducibility): validate the checkout without a live API key.
- [Optional coverage comparison](#compare-coverage-for-an-explicit-scope) and [local outputs](#local-outputs-and-version-control).

## Get the project

The published workflow is available on `main`. Use that branch for the commands
below; `develop` is used to integrate ongoing project changes.

```bash
git clone --branch main https://github.com/zhenglin0619/chicago-air-quality-analysis.git
cd chicago-air-quality-analysis
```

## Manual Docker pipeline

### Before starting

Install Git and Docker Desktop, and start Docker Desktop. Obtain a checkout of
the reviewed project revision (repository: [chicago-air-quality-analysis](https://github.com/zhenglin0619/chicago-air-quality-analysis)).
Open PowerShell **in the repository folder containing `Dockerfile`**. Windows
users can right-click that folder and select **Open in Terminal**. You do not need
Python installed on the host.

```powershell
docker build -t chicago-air-quality .
```

Only the Docker build needs internet access for dependencies. The default workflow
below replays saved real API responses and then runs fully offline, without a key.
Use a fresh `data/workflow` directory. Existing snapshot and analysis directories
are deliberately never overwritten; for a repeat, replace `data/workflow` with
another unused path in **every** command. Keep the quoted volume argument when
paths contain spaces. Stop and resolve any error before proceeding.

### 1. Get data

#### Recommended: replay the committed real API snapshot

This validates saved response hashes and recreates measurement CSVs and station
metadata. It does not contact OpenAQ or synthesize measurements. The raw responses
were originally downloaded from the live API and remain available for inspection.

```powershell
docker run --rm --network none -v "${PWD}/data:/app/data" chicago-air-quality python scripts/collect_three_months.py --start 2025-12-01 --end 2026-02-28 --sensors 2933 2070 2934 3277 2087664 --replay data/samples/2025-12-01_2026-02-28 --output-dir data/workflow/snapshot
```

Output: `data/workflow/snapshot/`, including original JSON responses,
`daily_pm25.csv`, `selected_stations.csv`, and request provenance. The collector's
strict/full-coverage diagnostic may flag 22 partial days; the agreed 75% cleaning
policy is applied in step 3. A daily record being present does not mean every hour
was observed.

#### Optional alternative: fetch the same period from OpenAQ again

Use this **instead of** the replay command, with a fresh output path. Set your own
`OPENAQ_API_KEY` in a local `.env` using `.env.example` as the template. Do not
commit or share the key. Previously verified station metadata supplies candidate
IDs; live metadata and location membership are checked again. New upstream data
can legitimately differ from the saved snapshot. This fixed-scope analysis stops
if it no longer has the agreed complete 450-row quality-approved grid.

```powershell
docker run --rm --env-file .env -v "${PWD}/data:/app/data" chicago-air-quality python scripts/collect_three_months.py --start 2025-12-01 --end 2026-02-28 --sensors 2933 2070 2934 3277 2087664 --candidates data/samples/2025-12-01_2026-02-28/selected_stations.csv --output-dir data/workflow/snapshot
```

See [collection and cleaning methods](three_month_cleaning.md). Broad station
discovery remains available separately in [the discovery guide](station_discovery.md).
It produces metadata, not concentration observations, and is not required to replay
this agreed five-station sample.

### 2. Load the database

```powershell
docker run --rm --network none -v "${PWD}/data:/app/data" chicago-air-quality python scripts/load_database.py --measurements data/workflow/snapshot/daily_pm25.csv --metadata data/workflow/snapshot/selected_stations.csv --database data/workflow/air_quality.sqlite3 --sensors 2933 2070 2934 3277 2087664 --date-from 2025-12-01 --date-to 2026-02-28 --source-reference verified-winter-snapshot --report data/workflow/load_report.json
```

Output: a new SQLite database plus an import report. Expected: 450 measurements,
five sensors, five locations, no duplicate sensor/date keys, and successful
integrity/foreign-key/round-trip checks. Loading retains raw values and warnings;
it does not itself declare measurements analysis-ready. See [database design and
loading](database_loading.md).

### 3. Clean and verify

```powershell
docker run --rm --network none -v "${PWD}/data:/app/data" chicago-air-quality python scripts/clean_measurements.py --database data/workflow/air_quality.sqlite3 --snapshot data/workflow/snapshot --sensors 2933 2070 2934 3277 2087664 --date-from 2025-12-01 --date-to 2026-02-28 --min-coverage 75 --output-dir data/workflow/cleaning
```

Output: a verified quality layer in SQLite and a versioned folder containing
`analysis_ready.csv`, `quality_results.csv` and `verification.json`. For the saved
snapshot, 450 records are accepted with no unresolved review cases. Values are not
filled, interpolated, changed, or removed merely because they are high. Original
source tables remain unchanged. See [75% policy and cross-check rationale](three_month_cleaning.md).

### 4. Analyze

```powershell
docker run --rm --network none -v "${PWD}/data:/app/data" chicago-air-quality python scripts/analyze_basic.py --database data/workflow/air_quality.sqlite3 --snapshot data/workflow/snapshot --output-dir data/workflow/analysis
```

The database is opened read-only. The script selects the unique verified winter
75% run, never mixes the 100% alternative into the analysis, and stops if multiple
matching runs require an explicit `--run-id`. SQL joins and aggregates the data;
Python produces descriptive statistics/figures and independently verifies them
against source records. See [analysis methods and outputs](basic_analysis.md).

Verify the saved numerical outputs again in a separate process:

```powershell
docker run --rm --network none -v "${PWD}/data:/app/data:ro" chicago-air-quality python scripts/verify_basic_analysis.py --database data/workflow/air_quality.sqlite3 --snapshot data/workflow/snapshot --output-dir data/workflow/analysis
```

### 5. View the results

Open **`data/workflow/analysis/report.html`** in your web browser (double-click it
in File Explorer). It contains the English findings, seven figures, detailed
statistics, methods/limits, and links to CSVs. Keep its adjacent PNG files with it.

| File in `data/workflow/analysis/` | Purpose |
| --- | --- |
| `report.html`, `findings.md` | Generated report and automatic summary; use [analysis insights](analysis_insights.md) for the main interpretation |
| `station_summary.csv`, `monthly_summary.csv` | Overall and monthly station statistics |
| `daily_values.csv`, `trace_examples.csv` | Values and source row pointers |
| `date_summary.csv`, `paired_daily.csv` | Date alignment and paired observations |
| `correlations.csv` | Ten unique pairs, sample counts and three correlation measures |
| `event_comparison.csv` | Two selection rules, event values and other-day median baselines |
| Seven `.png` and `.svg` figures | Station map, daily heatmap, time series, distributions, monthly means, correlations, selected dates |
| `verification.json`, `provenance.json` | Checks, input/code/output hashes and versions |

The two event rules may select the same date; if so, the figure shows that date
once. Ten rule/station rows then represent five distinct station/date observations.
New CSVs use UTF-8 with a BOM so Excel displays `µg/m³` correctly. Widen date
columns if Excel shows `####`; do not edit the source snapshot to fix display issues.

## Explore the results in the interactive dashboard

The local Streamlit entry point, `dashboard/app.py`, has a **Daily / Hourly**
selector. Daily reads verified CSV exports and works straight after cloning with
the committed `docs/results/winter_75_final/` snapshot. Hourly reads an optional local
CSV or SQLite table prepared by [the hourly pipeline](hourly_pipeline.md).
The UI never downloads data or writes to the database. Use Python **3.12
(recommended) or 3.13**, plus the Streamlit and Plotly dashboard dependencies.
Python 3.14 is outside the supported range of the pinned NumPy 2.2.6 release.
From the repository root, choose your shell:

**Windows PowerShell**

```powershell
py -3.12 -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt -r requirements-dashboard.txt -e .
python -m streamlit run dashboard/app.py
```

**macOS / Linux / Git Bash**

```bash
python3.12 -m venv venv
source venv/bin/activate
python -m pip install -r requirements.txt -r requirements-dashboard.txt -e .
python -m streamlit run dashboard/app.py
```

Run `python --version` after activation and confirm Python 3.12.x. If using
3.13, select that interpreter explicitly when creating the environment. The
`venv/` directory is ignored by Git; keep it separate from an existing `.venv`
created with another Python version. Reopening a terminal requires activating
the environment again before installing or launching the app.

If an install under Python 3.14 downloads `numpy-2.2.6.tar.gz` and fails compiling
C/C++ sources, switch to the supported environment above. Do not remove version
pins to bypass the error. An unsuccessful install does not prepare the app;
wait for installation to succeed before running Streamlit. Its first-run
`Email:` prompt is optional: leave it empty and press Enter to continue.

Then open http://localhost:8501. To view your own daily run, open **Data source**
in the sidebar and set **Daily analysis output folder** to e.g.
`data/workflow/analysis`, or to an Airflow run's analysis folder.

### Preview or host the daily demo

For a shared demo, use **`dashboard/public.py`**. It reads the bundled winter
snapshot and station metadata. Visitors can filter and export daily records.
The sidebar links to the published hourly findings. The local entry point
`dashboard/app.py` also accepts custom server file paths and is for trusted use.

From the repository root with Python 3.12 in a virtual environment, run

```bash
python -m pip install -r dashboard/requirements.txt
python -m streamlit run dashboard/public.py
```

On Streamlit Community Cloud, select the branch containing the demo, set the
main file path to `dashboard/public.py` and choose Python 3.12. Leave secrets
empty. The demo needs neither an OpenAQ key nor a local database. Check that
the default view shows 450 station-days and that 100% coverage leaves 428.

### Explore the five tabs

Choose **Daily** or **Hourly** under **Data frequency**. The station, month and
date controls narrow the selection. Dates follow Chicago local time.

| Tab | Daily | Hourly |
| --- | --- | --- |
| Trends | Compare station lines. Open **Daily chart settings** to add a trailing seven-day mean. | Switch between a timeline and a 24-hour mean profile. |
| Calendar | Look for high days on the calendar. | Inspect a local date or compare hours across dates. |
| Stations | Compare distributions, paired dates, correlations and monitor locations. | Compare readings at matching UTC hours. |
| Events | Rank dates when every selected monitor reported and inspect one date. | Count simultaneous highs and measure consecutive high readings at each station. |
| Quality & export | Compare rankings under two coverage rules and download filtered daily records. | Inspect missing and filtered hours, check daily means and download readings or station-day coverage. |

### Reproduce two findings

**Daily rankings.** Keep all five stations and the full winter selected. Open
**Quality & export**. All stations met the 75% minimum on 90 dates and had full
coverage on 71 dates. CHI_SP moved from third to second, ahead of CHI_COM.
The 428 complete station-days count each monitor separately. Only 355 of those
station-days fall on the 71 dates complete at all five stations.

The ranking table uses the selected stations and dates before the coverage
slider. The slider filters displayed records and the daily CSV. It leaves the
two comparison thresholds fixed. In **Events**, the highest five-station
average at the default settings was 28.18 µg/m³ on February 15, 2026.
[Read the coverage analysis](results/coverage_sensitivity/).

**Hourly events.** With the [winter hourly data](hourly_pipeline.md), select
all five stations, keep quality checks on and open **Events**. At P90, 396 of
2,137 fully reported hours had at least one high reading. All five stations
were high in 104 of those 396 hours (26.3%). At P95, the corresponding share
was 51 of 215 (23.7%).

Each station's percentile uses its filtered readings before alignment. Values
equal to the threshold count as high. Duration uses each station separately.
Missing hours break runs, and both adjacent hours must be observed below the
threshold for a run to count as bounded. These comparisons describe timing
and cannot identify pollution sources. [Read the hourly analysis](results/hourly_temporal/).

### Interpret hourly coverage and exports

- **Missing** counts expected station-hours absent from the source. **Filtered**
  counts received hours excluded by the current checks. **Coverage** divides
  displayed station-hours by expected station-hours, accounting for 23-, 24-
  and 25-hour local days.
- Turning off quality checks can include flagged or low-coverage readings.
  Stored flags stay unchanged. The daily comparison requires at least one
  displayed reading and the selected daily coverage minimum. It uses the
  verified daily folder selected in the sidebar.
- The readings CSV includes displayed values and UTC timestamps. The coverage
  CSV includes all selected station-days, even those without readings. With
  checks off, `hours_valid` and `valid_coverage_pct` reflect displayed hours.
- Missing intervals break time series lines. Online map tiles require internet
  access.

Streamlit and Plotly stay out of the pipeline image. The offline CI workflow
also builds an extended dashboard test image and tests both views with networking
disabled, using committed daily results and synthetic hourly inputs. To run the
same dashboard checks locally after installing the UI dependencies:

```bash
python -m unittest discover -s tests -p 'test_dashboard*.py' -v
```

## Run the whole pipeline with Airflow

Steps 1–5 can also run as one Airflow DAG, `pm25_pipeline`, which calls the same
scripts in order and records how long each step takes:

```text
                ┌→ check_completeness ─────────────────────────────────────────────────┐
collect_data ───┤                                                                      ├→ summarize
                └→ load_database → clean_data → verify_cleaning → analyze → verify_analysis ┘
```

Start Airflow from the repository folder (the first build takes a few minutes):

```powershell
docker compose up --build -d
```

Open <http://localhost:8080>, select **pm25_pipeline**, click **Trigger**, choose a
`source`, and confirm:

| `source` | What it does |
| --- | --- |
| `snapshot` | Replays the committed real API responses offline; no API key needed |
| `api` (default) | Downloads the same period from OpenAQ; needs `OPENAQ_API_KEY` in `.env` |

The DAG always uses the agreed scope above (five sensors, December 1, 2025 to
February 28, 2026, 75% coverage policy); only `source` can be changed. All eight
tasks turn green when the run succeeds. Each run writes to its own folder
`data/airflow_runs/<sanitized-run-id>_<hash>/`, including `analysis/report.html` and
`pipeline_summary.json` (seconds per step and analysis-ready row count). The
**Gantt** view shows the same timings.

Stop Airflow when finished:

```powershell
docker compose down
```

The web interface is bound to `127.0.0.1` and has no login, so it is reachable
only from your own computer. Run history is kept in a Docker volume between
restarts; `docker compose down -v` also deletes it.

## Testing and reproducibility

```powershell
docker run --rm --network none -v "${PWD}/data:/app/data:ro" -v "${PWD}/tests:/app/tests:ro" chicago-air-quality python -m unittest discover -s tests -q
```

Tests create temporary databases and include deliberately wrong summaries,
duplicates, corrupted paired values/correlations/baselines, and policy-selection
checks. Simulated HTTP retry messages in the tests do not indicate live API calls.
[Analysis review and clean-environment evidence](analysis_review.md) records
what was actually checked. Generated workspaces are ignored by Git; no binary
database, `.env`, local API key or generated working directory needs to be committed.

## Compare coverage for an explicit scope

The completeness report requires the same sensors and inclusive local dates used
for the measurement export. For example, after fetching the five default sensors:

```bash
python scripts/check_completeness.py --sensors 2933 2070 2934 3277 2087664 --date-from 2024-11-01 --date-to 2026-10-31
```

Run this inside the existing Docker image by placing the command after the image
name in the documented `docker run` invocation. Mount `data` to persist results.
The report writes `completeness_by_month.csv`, `completeness_windows.csv`, and
`quality_counts.csv`. Monthly columns use sensor IDs; printed labels include names.
Absent sensors and missing months count as zero. Duplicate sensor/date records,
out-of-scope rows, and invalid coverage percentages are rejected. Partial boundary
months use only requested days as their denominator and are excluded from complete
three-month rankings. Coverage attainment is separate from concentration/flag review;
it is not certification that an observation is suitable for analysis.

Station discovery now exports the pollutant `parameter` from returned metadata.
Existing candidate CSVs are not rewritten automatically. Discovery metadata still
requires source/sensor verification before database loading; the seven-day pilot and the committed winter snapshot
provide verified metadata for their respective sensors. Use consistent sensor IDs,
units, dates, and verified metadata across collection and loading. The winter station set and period are explicit above; scientific acceptance
of the quality policy remains a team decision.


## Local outputs and version control

Keep credentials, environments, caches and generated working files local:

| Path | Purpose |
| --- | --- |
| `.env` | Personal API key; commit only the placeholder `.env.example` |
| `data/raw/` | Live downloads and debugging responses |
| `data/workflow/`, `data/repro_check/` | End-to-end runs and reproduction workspaces |
| `data/airflow_runs/` | One folder per Airflow DAG run |
| `data/database/`, `*.sqlite`, `*.sqlite3` and their sidecars | Rebuildable databases |
| `data/cleaning/`, `data/analysis/` | Generated cleaning and analysis runs |
| `logs/` | Runtime logs |
| `.venv/`, `__pycache__/`, `*.pyc` | Local environment and Python caches |

These paths are ignored by Git. Keep at least one successful workflow run for
local demonstration; ignoring an output does not require deleting it. Review
`git status` before committing and do not force-add ignored credentials or outputs.

The committed `data/samples/` snapshots are intentional source evidence used by
offline replay and tests. The curated `docs/results/` snapshot is an intentional
reviewable project result. Keep these tracked; ordinary reruns should write to
ignored working directories instead of replacing the published evidence/results.


### Published figures and reading entry points

Start with [analysis insights](analysis_insights.md) for the maintained research
interpretation. `findings.md` beside a generated report is an automatic summary,
retained for reproducibility rather than a second manually maintained narrative.
The current `docs/results/winter_75_final/` snapshot contains all seven figures in
PNG and SVG, the report, CSVs and verification evidence. Its publication
comparison records a fresh source replay and numerical agreement with the
historical snapshot. The [original five-figure snapshot](https://github.com/zhenglin0619/chicago-air-quality-analysis/tree/v1.0.0/docs/results/winter_75)
is archived in the v1.0.0 release. Ordinary reruns write to ignored local
working directories to preserve the published results.

## Automated checks

The project uses GitHub Actions to validate reproducibility, data quality,
dashboard functionality, and pipeline execution.

Both workflows run on pull requests and pushes targeting `main` or `develop`.
They can also be triggered manually.

### Offline checks

The workflow builds Docker images and executes two test stages:

| Stage | Coverage |
| --- | --- |
| Core tests | Data collection, validation, database loading, cleaning, completeness, and analysis |
| Dashboard tests | Daily and hourly views, interactive filters, data sources, and error handling |

Test containers run with networking disabled, an empty API key, and
read-only mounts for committed test inputs.

The dashboard stage sets `REQUIRE_DASHBOARD_TESTS=1` to prevent missing
dependencies, application files, or required daily exports from silently
skipping integration tests.

### Airflow DAG validation

The workflow builds the Airflow image and validates the complete
`pm25_pipeline` DAG against the saved OpenAQ snapshot.

It verifies that:

- All eight tasks are registered.
- The pipeline completes successfully without live API access.
- The final analysis-ready dataset contains 450 station-days.

### Run the full test suite locally

With the project and dashboard dependencies installed, run:

```bash
REQUIRE_DASHBOARD_TESTS=1 python -m unittest discover -s tests -v
```

## Local Python development

Use Python 3.12 (recommended) or 3.13 in an activated virtual environment. Docker already
installs the package; a host checkout needs an editable install:

```bash
python -m pip install -e .
python -m unittest discover -s tests -v
```

See [architecture](architecture.md) for package responsibilities and
[data dictionary](data_dictionary.md) for keys, units, quality states and CSV contracts.
