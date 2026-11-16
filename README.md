# Chicago Air Quality Analysis

Exploring spatial and temporal patterns of PM2.5 across Chicago monitoring stations using OpenAQ API, Python, and SQL.

## Run the station discovery script

The station discovery step finds Chicago-area PM2.5 sensors using the OpenAQ API and saves a candidate-station CSV. Daily-fetch and completeness scripts are also available. For the new, limited database step, see [basic checks and SQLite loading](docs/database_loading.md), including an offline seven-day example and Docker commands. Further cleaning, orchestration, and analysis remain future work.

### 1. Install the prerequisites

- [Git](https://git-scm.com/downloads) and [Docker Desktop](https://www.docker.com/products/docker-desktop/)
- Your own OpenAQ API key from [OpenAQ](https://explore.openaq.org/register)

Docker installs the Python environment and dependencies for you; you do not need to install Python separately. On Windows, use Git Bash for the commands below. On macOS or Linux, use your terminal.

### 2. Download the project

```bash
git clone git@github.com:zhenglin0619/chicago-air-quality-analysis.git
cd chicago-air-quality-analysis
```

### 3. Configure your API key

```bash
cp .env.example .env
```

Open `.env` in a text editor and replace `your_key_here` with your own key:

```dotenv
OPENAQ_API_KEY=your_key_here
```

Save the file. Each teammate should use their own key. `.env` is ignored by Git; do not commit it or share your key.

### 4. Build the Docker image

Run this from the project directory containing `Dockerfile`:

```bash
docker build -t chicago-air-quality .
```

The first build can take a few minutes while Docker downloads Python and installs dependencies.

### 5. Run the script

```bash
docker run --rm --env-file .env -v "$(pwd)/data:/app/data" -v "$(pwd)/logs:/app/logs" chicago-air-quality
```

The script prints progress such as `Page 1: fetched ... locations` and exits when finished. The `-v` options save results to your computer, so they remain after `--rm` removes the finished container.

### 6. Check the results

| Output | Contents |
|---|---|
| `data/candidate_stations.csv` | One row per matching PM2.5 sensor, with station information, coordinates, units, and available date bounds |
| `data/raw/stations_<timestamp>_page_<page>.json` | Original API responses for each page |
| `logs/stations.log` | Appended progress log |

Each run overwrites `candidate_stations.csv`, creates timestamped raw response files, and appends to the log. Results can change as the source data changes. The CSV contains sensor metadata, not daily PM2.5 measurements.

### Optional: change the search area

The default bounding box is `-87.95,41.64,-87.50,42.03`. Coordinates are ordered west, south, east, north. To use another area, supply the script command after the image name:

```bash
docker run --rm \
  --env-file .env \
  -e PYTHONUNBUFFERED=1 \
  -v "$(pwd)/data:/app/data" \
  -v "$(pwd)/logs:/app/logs" \
  chicago-air-quality \
  python scripts/discover_stations.py --bbox="-87.95,41.64,-87.50,42.03"
```

### Troubleshooting

- **Cannot connect to the Docker daemon:** Start Docker Desktop and wait until it is ready, then retry.
- **`.env` not found:** Run commands from the project directory and complete step 3.
- **API authentication error or `KeyError: 'results'`:** Check your API key and the latest file in `data/raw/`. The script currently expects a successful API response; an API error can cause this traceback.
- **No CSV after an error:** Resolve the error and rerun. The CSV is written only after all pages have been processed.
- **Results disappear after the run:** Include both `-v` options shown above so output is saved outside the container.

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
