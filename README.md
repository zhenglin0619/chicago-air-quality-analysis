# Chicago Air Quality Analysis

An end-to-end data pipeline for analyzing spatial and temporal patterns
in PM2.5 concentrations across Chicago-area monitoring stations.

The project integrates OpenAQ data collection, automated data quality
validation, SQLite storage, SQL-based analysis, Apache Airflow orchestration,
and an interactive Streamlit dashboard.

**Start here:** [Findings](docs/analysis_insights.md) ·
[Architecture](docs/architecture.md) ·
[Run the project](docs/running.md) ·
[All documentation](docs/README.md)

## Research questions

- How do concentration levels and distributions differ between monitors?
- How do monthly means differ within this winter period?
- Do monitors rise and fall together, in both daily levels and day-to-day changes?
- Which dates have the highest five-monitor mean or largest between-monitor gap,
  and how do those observations compare with each monitor's typical level?

## Study at a glance

| Item | Scope |
| --- | --- |
| Pollutant | Daily PM2.5 concentration in **µg/m³**, not AQI |
| Monitors | CHI_COM, ALSIP, CHI_SP, Cicero Liberty, SCHILPRK |
| Period | December 1, 2025–February 28, 2026, inclusive local dates in `America/Chicago` |
| Saved sample | Five monitors × 90 dates = **450 daily observations** |
| Quality policy | **75% minimum coverage plus all other source, flag, unit, concentration and time checks** |
| Actual saved coverage | Minimum reported coverage **92%**; 22 retained station-days have partial coverage |
| Data source | AirNow observations accessed through OpenAQ; original responses and metadata retained |

Station discovery and the earlier seven-day pilot remain available as supporting
workflows. The main analysis uses the fixed five-monitor winter scope above.

## How the project fits together

```mermaid
flowchart TD
    API["OpenAQ API"] --> Collect["Collect and preserve source evidence"]
    Snapshot["Saved real API snapshot"] --> Collect
    Collect --> Raw["Measurement CSVs + station metadata"]
    Raw --> Database["SQLite: original observations + provenance"]
    Database --> Quality["Quality decisions + independent verification"]
    Quality --> Analysis["SQL summaries + Python analysis"]
    Analysis --> Results["Verified result CSVs"]
    Results --> Report["HTML report + figures"]
    Results --> Dashboard["Streamlit dashboard"]
    Airflow["Airflow DAG: task order + timings"] -.-> Collect
    Airflow -.-> Quality
    Airflow -.-> Analysis
```

**Data flow:** collect → load → clean and verify → analyze and verify → view.
Airflow runs the existing daily commands. The dashboard reads daily result CSVs
and optional hourly CSVs or SQLite tables through one Daily/Hourly selector.
See [architecture](docs/architecture.md) for module responsibilities, the database
layers, and the eight-task DAG.

## Choose where to start

| If you want to… | Start here |
| --- | --- |
| Understand the findings without running code | [Analysis insights and figures](docs/analysis_insights.md) |
| Inspect the current report, CSVs and verification evidence | [Seven-figure result snapshot](docs/results/winter_75_final/) |
| Explore stations, dates and coverage interactively | [Streamlit dashboard setup](docs/running.md#explore-the-results-in-the-interactive-dashboard) |
| Reproduce the analysis without an API key | [Manual Docker pipeline](docs/running.md#manual-docker-pipeline) |
| Run the pipeline with task dependencies and timings | [Airflow setup](docs/running.md#run-the-whole-pipeline-with-airflow) |
| Understand the code or contribute | [Architecture](docs/architecture.md) and [data dictionary](docs/data_dictionary.md) |
| Check the implementation | [Tests and CI](docs/running.md#testing-and-reproducibility) |

Use **`main`** for the published implementation and the workflow below.
The **`develop`** branch is used to integrate ongoing project changes.

```bash
git clone --branch main https://github.com/zhenglin0619/chicago-air-quality-analysis.git
cd chicago-air-quality-analysis
```

The default Docker workflow replays committed real API responses without a key.
Docker image builds download dependencies. Live collection is an optional
alternative requiring your own OpenAQ API key. Follow the
[run and reproduction guide](docs/running.md) for the supported commands.

## Repository layout

```text
chicago-air-quality-analysis/
├── src/chicago_air_quality/   # Reusable collection, database, quality and analysis code
│   ├── collection/            # Station discovery and measurement collection
│   ├── verification/          # Independent source-based checks
│   └── sql/basic_analysis/    # Installed SQL query resources
├── scripts/                   # Command-line entry points into the package
├── dags/                      # Airflow pipeline orchestration
├── dashboard/                 # Streamlit app
├── data/samples/              # Committed API snapshots for replay and tests
├── docs/                      # Methods, architecture and run instructions
│   └── results/               # Verified analysis results and visualizations
├── tests/                     # Offline regression tests and fixtures
├── Dockerfile                 # Pipeline environment
├── Dockerfile.airflow         # Airflow environment
└── docker-compose.yml         # Local Airflow service
```

Generated databases, logs and working outputs stay in ignored local directories.
The committed source snapshots and curated results are intentional project
evidence. See [local outputs and version control](docs/running.md#local-outputs-and-version-control).

## Implementation status

| Component | Current state |
| --- | --- |
| Collection and data preparation | Saved winter snapshot, offline replay, optional live fetch, SQLite loading, quality decisions and independent checks implemented |
| Exploratory analysis | Station/monthly summaries, correlations, selected-date comparisons and seven generated figures implemented |
| Orchestration | Eight-task Airflow DAG implemented |
| Interactive exploration | Integrated Daily/Hourly Streamlit dashboard; daily exports work immediately, hourly CSV/SQLite inputs are prepared separately |
| Automated checks | GitHub Actions workflows for offline regression tests, dashboard integration tests, and Airflow DAG validation |

**Current results:** [the seven-figure snapshot](docs/results/winter_75_final/)
contains the report, all seven PNG and SVG figures, CSVs and verification evidence.
It was regenerated from saved real API responses in a fresh database; all eight
CSV exports match the historical scientific values within the stated numerical
tolerance. Import batch references differ, and 11 correlation values have only
floating-point representation differences. See its
[publication comparison](docs/results/winter_75_final/publication_comparison.json).
The [original five-figure snapshot](https://github.com/zhenglin0619/chicago-air-quality-analysis/tree/v1.0.0/docs/results/winter_75)
is archived in the v1.0.0 release. The Daily dashboard defaults to the current snapshot.
[Analysis insights](docs/analysis_insights.md) is the maintained interpretation;
`findings.md` beside a generated report is its automatic summary.

## Interpretation and limits

Five monitors and one winter do not represent every Chicago neighborhood or a
full year. There are **90 aligned dates**, not 450 independent temporal samples.
Correlations do not identify pollution sources or causes; serial dependence is
not modeled and no inferential p-values are reported. Selected extreme dates
are not representative days, and concentrations are not AQI values.

The 100% coverage policy remains a separate preparation comparison; its effect
on the analysis findings has not been assessed. See
[analysis methods](docs/basic_analysis.md) and the
[review and reproduction record](docs/analysis_review.md).

## Methods and source evidence

Use the [documentation index](docs/README.md) to find collection, cleaning,
database and analysis details. The earlier
[seven-day pilot](docs/data_cleaning.md) is a separate historical example.

Data attribution, provider metadata and licensing are retained in the
[saved source snapshot](data/samples/2025-12-01_2026-02-28/README.md).
A repository code license does not replace third-party data terms.
