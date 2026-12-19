# Documentation guide

[Project overview](../README.md) · [Architecture](architecture.md) · [Run the project](running.md)

The main project studies daily PM2.5 at five Chicago-area monitors over
December 1, 2025–February 28, 2026. Start with the purpose and findings, then
follow the methods or execution path you need.

## Start here

| Document | What it explains |
| --- | --- |
| [Project overview](../README.md) | Purpose, research questions, scope, workflow and repository layout |
| [Analysis insights](analysis_insights.md) | Maintained interpretation with figures, evidence and limitations |
| [Architecture](architecture.md) | Package responsibilities, data flow, SQLite layers and Airflow tasks |
| [Run and reproduce](running.md) | Docker pipeline, Streamlit, Airflow, local development and checks |
| [Current results](results/winter_75_final/) | HTML report, seven PNGs and SVGs, CSVs, verification and publication comparison |
| [Historical results](https://github.com/zhenglin0619/chicago-air-quality-analysis/tree/v1.0.0/docs/results/winter_75) | Original analysis results and verification evidence archived in v1.0.0 |

GitHub displays HTML source. To view the saved `report.html` as a page,
download the result directory and open it locally with its adjacent images.

## Methods and evidence

| Document | What it explains |
| --- | --- |
| [Three-month collection and cleaning](three_month_cleaning.md) | Winter scope, saved-source replay, 75% policy and independent checks |
| [Optional hourly pipeline](hourly_pipeline.md) | Dependencies, live downloads, hourly quality rules and transactional SQLite imports |
| [Data dictionary](data_dictionary.md) | Database fields, keys, units, quality states and input CSV contracts |
| [Database loading](database_loading.md) | Import behavior, structural checks and a seven-day loading example |
| [Analysis methods](basic_analysis.md) | SQL summaries, correlations, selected dates, figures and verification |
| [Analysis review](analysis_review.md) | Historical accuracy, layout and clean-environment checks |
| [Reproduction record](analysis_reproduction.json) | Machine-readable evidence for the reviewed five-figure run |

The current result snapshot was rebuilt with seven figures, including the station
map and daily heatmap. Its publication comparison checks all eight CSV exports
against the historical snapshot. The earlier reproduction records retain the
original five-figure run and Docker checks; they do not describe the new run.

## Supporting and earlier workflows

| Document | Scope |
| --- | --- |
| [Station discovery](station_discovery.md) | Optional metadata discovery; not needed for winter snapshot replay |
| [Seven-day source snapshot](../data/samples/2026-11-01_2026-11-07/README.md) | Earlier November 1–7, 2026 pilot evidence |
| [Pilot cleaning](data_cleaning.md) | Original seven-day cleaning and independent verification |
| [Winter source snapshot](../data/samples/2025-12-01_2026-02-28/README.md) | Main analysis inputs, original responses, provider metadata and attribution |

The pilot has a different date range and sensor set. Use the winter workflow
in [running.md](running.md) to reproduce the main analysis.
