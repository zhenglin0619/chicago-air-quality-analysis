# Documentation

[Project Overview](../README.md) · [Key Findings](analysis_insights.md) · [Run the Project](running.md) · [Architecture](architecture.md)

This project analyzes daily PM2.5 concentrations across five Chicago-area
monitoring stations from December 1, 2025, through February 28, 2026.

The documentation covers data collection, quality assurance, database
design, exploratory analysis, workflow orchestration, and interactive
visualization.

## Getting Started

| Document | Description |
| --- | --- |
| [Project Overview](../README.md) | Research objectives, project scope, and technology stack |
| [Hourly PM2.5](results/hourly_temporal/) | Time of day, peak size, duration and simultaneous high readings |
| [Coverage Sensitivity](results/coverage_sensitivity/) | Matched dates, station rankings and moving-block bootstrap intervals |
| [Analysis Findings](analysis_insights.md) | Key findings, visualizations, and interpretation |
| [Run and Reproduce](running.md) | Docker, Airflow, Streamlit, and local development instructions |
| [System Architecture](architecture.md) | Pipeline architecture, package responsibilities, and task dependencies |
| [Published Results](results/winter_75_final/) | Verified analytical outputs, figures, and HTML report |

To view the published HTML report, download the results directory
and open `report.html` locally alongside its image files.

## Technical Documentation

| Component | Documentation | Description |
| --- | --- | --- |
| Data Collection | [Station Discovery](station_discovery.md) | Monitoring station discovery and metadata retrieval |
| Data Preparation | [Winter Data Preparation](three_month_cleaning.md) | Collection scope, coverage policies, and independent validation |
| Data Quality | [Cleaning Methodology](data_cleaning.md) | Quality rules, source reconciliation, and pilot validation |
| Database | [Database Loading](database_loading.md) | SQLite ingestion, constraints, and transactional integrity |
| Data Model | [Data Dictionary](data_dictionary.md) | Schema definitions, measurement units, keys, and data contracts |
| Analysis | [Analysis Methods](basic_analysis.md) | SQL aggregation, statistical comparisons, and visualization methodology |
| Hourly Data | [Hourly Pipeline](hourly_pipeline.md) | Hourly collection, quality checks, and database integration |

## Validation and Reproducibility

The pipeline preserves source evidence and independently verifies
quality decisions and analytical results.

### Published Analysis

| Record | Description |
| --- | --- |
| [Analysis Verification](results/winter_75_final/verification.json) | Validation of published analytical outputs and figures |
| [Data Provenance](results/winter_75_final/provenance.json) | Input, implementation, and generated-output checksums |
| [Publication Comparison](results/winter_75_final/publication_comparison.json) | Numerical comparison against the original analysis |
| [Analysis Review](analysis_review.md) | Historical methodology review and reproducibility assessment |

### Historical Validation Records

| Record | Description |
| --- | --- |
| [Database Validation](validation/database_validation.json) | Database ingestion and integrity verification |
| [Cleaning Validation](validation/cleaning_validation.json) | Pilot data quality checks and independent verification |
| [Winter Validation](validation/three_month_validation.json) | Three-month collection, cleaning, and coverage comparisons |
| [Analysis Reproduction](validation/analysis_reproduction.json) | Reproduction evidence for the original five-figure analysis |

Historical records preserve the results and implementation details
of their respective validation runs.

## Data Sources and Historical Records

| Resource | Description |
| --- | --- |
| [Winter Source Snapshot](../data/samples/2025-12-01_2026-02-28/README.md) | Primary research dataset, API responses, and station metadata |
| [Seven-Day Pilot](../data/samples/2026-11-01_2026-11-07/README.md) | Regression testing and daylight saving time validation |
| [Original Analysis Results](https://github.com/zhenglin0619/chicago-air-quality-analysis/tree/v1.0.0/docs/results/winter_75) | Archived five-figure analysis |
| [Original Release](https://github.com/zhenglin0619/chicago-air-quality-analysis/releases/tag/v1.0.0) | Original collaborative project release |

The seven-day pilot uses a separate monitoring period and sensor set.
Use the winter source snapshot to reproduce the primary analysis.

All monitoring observations originate from AirNow through OpenAQ.
Source metadata and attribution are retained with the corresponding
data snapshots.
