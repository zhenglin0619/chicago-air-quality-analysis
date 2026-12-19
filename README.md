# Chicago Air Quality Analytics

![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![SQLite](https://img.shields.io/badge/SQL-SQLite-003B57?logo=sqlite&logoColor=white)
![Airflow](https://img.shields.io/badge/Apache_Airflow-017CEE?logo=apacheairflow&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-2496ED?logo=docker&logoColor=white)
![Streamlit](https://img.shields.io/badge/Streamlit-FF4B4B?logo=streamlit&logoColor=white)
![GitHub Actions](https://img.shields.io/badge/GitHub_Actions-2088FF?logo=githubactions&logoColor=white)

[![Offline Checks](https://github.com/zhenglin0619/chicago-air-quality-analysis/actions/workflows/offline-checks.yml/badge.svg?branch=main)](https://github.com/zhenglin0619/chicago-air-quality-analysis/actions/workflows/offline-checks.yml)
[![Airflow DAG Check](https://github.com/zhenglin0619/chicago-air-quality-analysis/actions/workflows/airflow-dag-check.yml/badge.svg?branch=main)](https://github.com/zhenglin0619/chicago-air-quality-analysis/actions/workflows/airflow-dag-check.yml)

An end-to-end data pipeline analyzing Chicago-area PM2.5 patterns
through automated ingestion, statistical analysis, and interactive visualization.

**[Live Demo](https://chicago-air-quality-analysis.streamlit.app/)** ·
[Key Findings](#key-findings) ·
[Dashboard](#dashboard-preview) ·
[Architecture](docs/architecture.md) ·
[Quick Start](#quick-start) ·
[Documentation](docs/README.md) ·
[Contributions](#project-history--contributions)

## Overview

**How much does air quality vary across Chicago, and do monitoring
stations experience pollution events at the same time?**

PM2.5 refers to fine airborne particles measuring approximately
2.5 micrometers or less in diameter.

This project analyzes **10,777 hourly measurements** and **450 daily
observations** across [five Chicago-area monitoring stations](#monitoring-stations)
during the winter of 2025–2026.

An automated pipeline integrates OpenAQ data ingestion, SQLite storage,
independent data quality validation, and interactive visualization.
The daily workflow is reproducible offline without an API key.
Hourly exploration requires separately prepared data.

## Key Findings

| Finding | Result |
| --- | --- |
| **Spatial variation** | SCHILPRK recorded approximately **40% higher** average PM2.5 concentrations than ALSIP (11.04 vs. 7.88 µg/m³). |
| **Correlation** | Daily Pearson correlations ranged from **0.929 to 0.980** across all ten monitoring station pairs. |
| **Hourly vs. daily** | CHI_SP recorded an hourly peak of **93.2 µg/m³** on February 26 and a daily peak of **34.8 µg/m³** on February 15. |
| **Sustained high PM2.5** | [Runs of at least six hours](docs/results/hourly_temporal/) made up **24.9%** of P90 runs with observed boundaries and accounted for **66.3%** of their high station-hours. |
| **Peak event** | February 15 recorded both the highest five-station daily average (28.18 µg/m³) and the largest between-station gap (13.50 µg/m³). |
| **Completeness** | All 450 expected station-days were available, with **95.1%** achieving full hourly coverage. |

### Dashboard preview

[Open the daily dashboard](https://chicago-air-quality-analysis.streamlit.app/) to explore 90 days of PM2.5 readings
from five Chicago-area monitors without an API key.
In **Events**, find the day with the highest five-station average. In **Quality & export**,
compare station rankings before and after restricting the analysis to dates with full coverage.

[![Local daily view with station filters, 450 station-days and PM2.5 trends across 90 days](docs/images/dashboard-daily.png)](https://chicago-air-quality-analysis.streamlit.app/)

The public demo shows daily data. To explore hourly readings interactively,
run the full dashboard locally with separately prepared hourly data.

[Run locally](#launch-the-interactive-dashboard) ·
[Dashboard guide](docs/running.md#explore-the-results-in-the-interactive-dashboard) ·
[View daily trends by station](docs/results/winter_75_final/daily_timeseries.png) ·
[Explore hourly peaks and duration](docs/results/hourly_temporal/)

### How sensitive are station rankings to missing hours?

Requiring full coverage at all five monitors retained **71 of 90 days**.
SCHILPRK and ALSIP stayed highest and lowest. CHI_SP and CHI_COM switched
places, although the uncertainty intervals for their mean gap included
zero under both rules.

![CHI_SP and CHI_COM switch ranks on complete dates. The difference in their mean gaps is 0.267 µg/m³.](docs/results/coverage_sensitivity/ranking_sensitivity.png)

[See the coverage analysis, bootstrap intervals and reproduction steps →](docs/results/coverage_sensitivity/)

[Explore the full analysis and visualizations →](docs/analysis_insights.md)

## Data Overview

PM2.5 refers to fine airborne particles with an aerodynamic diameter of
approximately 2.5 micrometers or smaller. Concentrations are measured in
micrograms per cubic meter (µg/m³).

The study covers five monitoring stations across the Chicago metropolitan
area, enabling comparisons of concentration levels, temporal patterns,
and pollution events across locations.

| Attribute | Description |
| --- | --- |
| Data source | AirNow via OpenAQ API v3 |
| Study period | December 1, 2025 – February 28, 2026 |
| Spatial coverage | Five Chicago-area monitoring stations |
| Daily observations | 450 station-days |
| Hourly observations | 10,777 station-hours (99.79% availability) |
| Coverage policy | 75% minimum daily coverage plus quality checks |
| Timezone | America/Chicago |

### Monitoring Stations

<p align="center">
  <img src="docs/results/winter_75_final/station_map.png"
       alt="Monitoring station locations and winter mean PM2.5 concentrations"
       width="500">
</p>

<details>
<summary><strong>View station-level statistics</strong></summary>

| Monitoring Station | Sensor ID | Mean PM2.5 (µg/m³) | Full-Coverage Days |
| --- | ---: | ---: | ---: |
| SCHILPRK | 2087664 | 11.04 | 87 |
| CHI_COM | 2933 | 9.96 | 82 |
| CHI_SP | 2934 | 9.85 | 86 |
| Cicero Liberty | 3277 | 8.86 | 90 |
| ALSIP | 2070 | 7.88 | 83 |

</details>

The committed daily snapshot includes original API responses, station
metadata, and data provenance. The hourly dataset is prepared separately
through the [hourly collection pipeline](docs/hourly_pipeline.md).

[Data Dictionary](docs/data_dictionary.md) ·
[Source Data](data/samples/2025-12-01_2026-02-28/README.md) ·
[Data Quality Methodology](docs/three_month_cleaning.md)

---

## System Architecture

An **eight-task Apache Airflow DAG** orchestrates the daily pipeline,
supporting both live OpenAQ ingestion and offline replay.

Raw observations are preserved for independent verification before
analytical results are published.

```mermaid
flowchart TD
    A["OpenAQ API"] --> C["Python Data Ingestion"]
    B["Offline Snapshot"] --> C

    C --> D[("SQLite Database")]
    C --> E["Source Evidence"]

    D --> F["SQL Quality Checks"]
    E --> G["Python Verification"]
    F --> G

    G --> H["Statistical Analysis"]

    H --> K["Verified CSV Exports"]
    K --> I["Streamlit Dashboard"]
    K --> J["HTML Report"]

    style A fill:#dbeafe,stroke:#2563eb,color:#172554
    style B fill:#dbeafe,stroke:#2563eb,color:#172554
    style C fill:#e0f2fe,stroke:#0284c7,color:#0c4a6e
    style D fill:#fef3c7,stroke:#d97706,color:#78350f
    style E fill:#fef3c7,stroke:#d97706,color:#78350f
    style F fill:#dcfce7,stroke:#16a34a,color:#14532d
    style G fill:#dcfce7,stroke:#16a34a,color:#14532d
    style H fill:#ede9fe,stroke:#7c3aed,color:#4c1d95
    style I fill:#fce7f3,stroke:#db2777,color:#831843
    style J fill:#fce7f3,stroke:#db2777,color:#831843
    style K fill:#fce7f3,stroke:#db2777,color:#831843
```

The dashboard reads verified analytical exports. Hourly exploration
uses a separate collection workflow with CSV and SQLite support.

### Technology Stack

| Layer | Technologies | Responsibilities |
| --- | --- | --- |
| Data Ingestion | Python, OpenAQ API | API collection, pagination, retry handling, and offline replay |
| Data Storage | SQLite, SQL | Relational storage, constraints, and data provenance |
| Data Quality | Python, SQL | Coverage checks, duplicate detection, and independent verification |
| Analytics | Pandas, NumPy, SQL | Statistical summaries, correlation analysis, and event comparisons |
| Visualization | Streamlit, Plotly, Matplotlib | Interactive dashboards and automated reports |
| Orchestration | Apache Airflow | Task dependencies, execution tracking, and pipeline automation |
| Infrastructure | Docker, GitHub Actions | Reproducible environments and automated regression testing |

[Explore the system architecture →](docs/architecture.md)

---

## Analytical Methodology

The analysis combines SQL-based aggregation and statistical comparisons
to investigate spatial and temporal variation in PM2.5 concentrations.

| Method | Objective |
| --- | --- |
| Descriptive statistics | Compare concentration levels and distributions across stations |
| Temporal analysis | Compare daily and monthly patterns, hourly peaks and sustained high concentrations |
| Pearson and Spearman correlation | Evaluate relationships across monitoring stations |
| First-difference analysis | Compare day-to-day changes across locations |
| Event analysis | Identify extreme concentrations and unusual spatial differences |
| Coverage sensitivity | Compare station rankings and paired mean gaps using a moving-block bootstrap |

The analysis uses aligned monitoring dates to ensure consistent
station comparisons.

[Analysis Methods](docs/basic_analysis.md) ·
[Detailed Findings](docs/analysis_insights.md) ·
[Published Results](docs/results/winter_75_final/)

## Data Quality & Testing

Data quality checks are integrated throughout the pipeline.

- Validate sensor identity, measurement units, timestamps, and source flags.
- Detect duplicate records, missing observations, and incomplete coverage.
- Independently reconcile SQL quality decisions with Python and raw API responses.
- Preserve source data through transactional database operations.
- Verify analytical outputs against independently calculated results.

### Automated Validation

| Validation | Result |
| --- | --- |
| Full regression suite | 144 tests passed (local Python 3.12 environment) |
| Dashboard integration and data tests | 26 tests passed |
| Airflow DAG execution | 8 tasks completed |
| Daily source reconciliation | 450/450 observations matched |
| Duplicate station-date records | 0 |
| Offline reproducibility | Verified |

GitHub Actions validates Docker builds, offline regression tests,
dashboard functionality, and end-to-end Airflow execution.

[Testing & CI](docs/running.md#automated-checks) ·
[Validation Records](docs/validation/)

## Quick Start

### Launch the Interactive Dashboard

The daily dashboard runs directly from the published analytical
outputs without an API key.

Use Python 3.12 and run the following commands on macOS or Linux:

```bash
git clone https://github.com/zhenglin0619/chicago-air-quality-analysis.git
cd chicago-air-quality-analysis

python3.12 -m venv venv
source venv/bin/activate

python -m pip install -r requirements.txt -r requirements-dashboard.txt -e .

python -m streamlit run dashboard/app.py
```

Open [http://localhost:8501](http://localhost:8501) in your browser.

For **Hourly** mode, [prepare a local CSV or SQLite database](docs/hourly_pipeline.md).
The [hourly report](docs/results/hourly_temporal/) includes the results and charts
for readers who want to explore the findings without downloading hourly data.

### Reproduce the Pipeline

| Workflow | Instructions |
| --- | --- |
| Offline Docker pipeline | [Run without an API key](docs/running.md#manual-docker-pipeline) |
| Apache Airflow | [Execute the complete DAG](docs/running.md#run-the-whole-pipeline-with-airflow) |
| Interactive dashboard | [Dashboard setup](docs/running.md#explore-the-results-in-the-interactive-dashboard) |
| Hourly analysis | [Explore hourly peaks, duration and overlap](docs/results/hourly_temporal/) |
| Hourly data collection | [Prepare hourly observations](docs/hourly_pipeline.md) |
| Automated tests | [Run validation checks](docs/running.md#automated-checks) |

Live data collection requires an OpenAQ API key. Docker image builds
require network access to download dependencies.

## Repository Structure

```text
chicago-air-quality-analysis/
├── .github/workflows/        # Continuous integration
├── src/chicago_air_quality/  # Core Python package
│   ├── collection/           # API ingestion and offline replay
│   ├── verification/         # Independent validation
│   └── sql/                  # SQL analysis queries
├── scripts/                  # Command-line entry points
├── dags/                     # Airflow orchestration
├── dashboard/                # Streamlit application
├── data/samples/             # Reproducible source snapshots
├── docs/                     # Technical documentation
│   ├── results/              # Published analytical outputs
│   └── validation/           # Historical validation records
├── tests/                    # Automated regression tests
├── Dockerfile                # Core pipeline environment
├── Dockerfile.airflow        # Airflow environment
└── docker-compose.yml        # Local orchestration
```

## Documentation

- [Documentation Index](docs/README.md)
- [System Architecture](docs/architecture.md)
- [Data Dictionary](docs/data_dictionary.md)
- [Database Design and Loading](docs/database_loading.md)
- [Data Preparation and Validation](docs/three_month_cleaning.md)
- [Analysis Methods](docs/basic_analysis.md)
- [Full Reproduction Guide](docs/running.md)

## Limitations

The study covers five monitoring stations over a single winter.
The 450 station-day observations represent 90 aligned calendar dates.

The observed relationships are descriptive and cannot establish
pollution sources, causal mechanisms, or citywide annual conditions.
Daily averages may obscure short-duration pollution events.

## Project History & Contributions

The [original release](https://github.com/zhenglin0619/chicago-air-quality-analysis/releases/tag/v1.0.0)
was a team project for Northwestern University’s MLDS-400 course. The team built
the OpenAQ pipeline, SQLite database, Airflow workflow and Streamlit dashboard.

**Zhenglin Wang** added [Docker builds and offline tests](https://github.com/zhenglin0619/chicago-air-quality-analysis/pull/10)
to GitHub Actions and [reorganized the pipeline](https://github.com/zhenglin0619/chicago-air-quality-analysis/pull/11)
into an installable Python package with documented data contracts.

After the course submission, Zhenglin extended the project in five releases.

| Release | Contribution |
| --- | --- |
| [v1.1.0](https://github.com/zhenglin0619/chicago-air-quality-analysis/pull/24) | Removed duplicate test data and added a regression test that regenerates the completeness export from archived OpenAQ responses. |
| [v1.2.0](docs/results/coverage_sensitivity/) | Used matched dates and a moving-block bootstrap to examine how incomplete coverage affected station rankings. Two stations switched places when the comparison narrowed from 90 to 71 dates. |
| [v1.3.0](docs/results/hourly_temporal/) | Reconciled 10,777 hourly readings against 450 station-day averages and measured how long high concentrations lasted and how often they coincided across monitors. |
| [v1.4.0](https://github.com/zhenglin0619/chicago-air-quality-analysis/pull/32) | Redesigned the Streamlit dashboard and added interactive comparisons of station rankings, simultaneous high readings and episode duration. |
| [v1.5.0](https://github.com/zhenglin0619/chicago-air-quality-analysis/releases/tag/v1.5.0) | Deployed a [public Streamlit dashboard](https://chicago-air-quality-analysis.streamlit.app/) for exploring and exporting 450 daily observations. Added an integration test to verify that the demo uses only the bundled data. |

## Data Attribution

Air quality observations were obtained from AirNow through the
[OpenAQ](https://openaq.org/) platform.

Original provider metadata, API responses, and attribution information
are preserved in the [source snapshot](data/samples/2025-12-01_2026-02-28/README.md).
