# Chicago Air Quality Analysis

Exploring spatial and temporal patterns of PM2.5 across Chicago monitoring stations using OpenAQ API, Python, and SQL.

## Project Overview

Air quality can vary across locations and over time within the same city. This project investigates whether PM2.5 concentrations at selected Chicago monitoring stations rise and fall together, and identifies periods when individual stations show different patterns.

This project is being developed as a university final project focused on API data collection, relational databases, and exploratory data analysis.

## Research Questions

- How do daily PM2.5 concentrations vary across selected monitoring stations?
- How strongly are changes in PM2.5 correlated between stations?
- Which dates show widespread increases versus station-specific spikes?
- How do missing observations affect comparisons?

## Data Source and Scope

Data will be collected through the [OpenAQ API](https://docs.openaq.org/).

Planned scope:

- **Location:** Chicago, Illinois
- **Pollutant:** PM2.5
- **Stations:** Approximately 3–5 stations with comparable measurements
- **Period:** A shared three-month period, selected after checking data availability
- **Frequency:** Daily averages

## Planned Workflow

1. Identify monitoring locations and their PM2.5 sensors.
2. Check overlapping dates, measurement units, and data completeness.
3. Retrieve and save API responses.
4. Clean and organize the data using Python.
5. Store the data in a relational database.
6. Use SQL to join tables, summarize measurements, and align station records by date.
7. Analyze patterns and create visualizations in Python.

## Database Design

The initial database will contain three main tables:

| Table | Description |
|---|---|
| `locations` | Monitoring locations and geographic information |
| `sensors` | Sensor identifiers, pollutants, units, and location relationships |
| `daily_measurements` | Daily PM2.5 values and available coverage information |

## Planned Visualizations

- Map of selected monitoring stations
- Time-series chart of daily PM2.5 concentrations
- Heatmap of concentrations by station and date
- Box plots comparing station distributions
- Correlation matrix across stations
- Detailed comparison of selected pollution events

## Tools

- **Python:** API requests, data cleaning, analysis, and visualization
- **SQL:** Data storage, joins, aggregation, and time-based comparisons
- **Git and GitHub:** Version control and team collaboration

Specific libraries and the database system will be documented as implementation progresses.

## Interpretation and Limitations

- Selected stations do not represent every neighborhood in Chicago.
- Comparisons will use consistent pollutants, units, dates, and aggregation periods.
- Missing or incomplete measurements will be assessed before analysis.
- Daily averages may hide short-lived pollution peaks.
- Correlated changes do not establish a shared pollution source or a causal relationship.
- PM2.5 concentrations will not be treated as interchangeable with Air Quality Index (AQI) values.

## Data Attribution and License

Data are accessed through OpenAQ. Original providers and applicable attribution requirements will be documented once the stations are selected.

Any repository code license applies only to original project code. Third-party data remain subject to their respective terms and licenses.