# Chicago Air Quality Analysis

Exploring spatial and temporal patterns of PM2.5 across Chicago monitoring stations using OpenAQ API, Python, and SQL.

## Run the station discovery script

For the five-station December 2025-February 2026 dataset, see [three-month cleaning and independent verification](docs/three_month_cleaning.md). The committed 450-record snapshot can be loaded and checked offline. The primary 75% coverage policy retains 450 records; the 100% comparison retains 428. Both preserve original observations and source evidence. The [seven-day pilot](docs/data_cleaning.md) remains available as a smaller example.

The station discovery step finds Chicago-area PM2.5 sensors using the OpenAQ API and saves a candidate-station CSV. Daily-fetch and completeness scripts are also available. A separate [seven-day pilot](#validate-a-seven-day-pm25-sample) checks actual daily measurements for three stations. For database loading, see [basic checks and SQLite loading](docs/database_loading.md), including an offline seven-day example and Docker commands. Full-period collection, further cleaning, DAG orchestration, and exploratory analysis remain future work.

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

## Validate a seven-day PM2.5 sample

This pilot verifies CHI_COM (sensor 2933), CHI_SP (2934), and CHI_WASH
(12023512) for **November 1–7, 2026, inclusive, in America/Chicago**.
It verifies live location membership, coordinates, provider, pollutant, units,
and sensor-level date bounds before requesting daily values. It does not
infer continuous coverage from location or sensor date bounds.

After configuring `.env`, rebuild and run from the repository root.
These one-line commands work in PowerShell and Bash:

```bash
docker build -t chicago-air-quality .
docker run --rm --env-file .env -v "${PWD}/data:/app/data" chicago-air-quality python scripts/validate_sample.py
```

Each run writes a new timestamped directory under `data/raw/sample_validation/`.
The original station-discovery script and `candidate_stations.csv` are not changed.
An optional `--output-dir` must name a directory that does not already exist.
`--start` and `--end` accept inclusive local dates, limited to seven days;
the script never expands the date range or substitutes stations automatically.

| File in each run | Contents |
|---|---|
| `raw/*.json` | Original API response bytes for locations, sensors, and daily pages |
| `requests.json` | Request URLs, query parameters, status, retrieval times, and SHA-256 hashes; no authentication headers |
| `manifest.json` | Date range, selection input, time zone, run mode, and completeness rule |
| `selected_stations.csv` | Verified identities, coordinates, and **sensor-level** date bounds |
| `daily_pm25.csv` | Returned daily values, original coverage fields, flags, and review reasons |
| `validation.json` | Per-sensor missing/duplicate dates, units, and dates passing basic checks |

The [committed pilot snapshot and findings](data/samples/2026-11-01_2026-11-07/README.md)
contain 21 daily records. Reproduce its derived files **without a key or network**:

```bash
docker run --rm --network none -v "${PWD}/data:/app/data" chicago-air-quality python scripts/validate_sample.py --replay data/samples/2026-11-01_2026-11-07
```

Replay validates response hashes and request parameters, then writes a new run
directory. It uses the saved candidate selection, not today's discovery CSV.
This supports reproduction of the snapshot even if the upstream API changes;
new live runs can legitimately return different values.

Run the focused offline tests:

```bash
docker run --rm --network none -v "${PWD}/tests:/app/tests:ro" chicago-air-quality python -m unittest discover -s tests -v
```

The script uses the OpenAQ `/v3/sensors/{sensor_id}/days` endpoint. This is the
API's mean of hourly means, using time-ending hourly observations from 01:00
through the following midnight in local time. Dates come from the returned
period start converted with `America/Chicago`, not the UTC date or period end.
The API's `value` is retained as returned; it is not replaced with `summary.avg`.

For this pilot, `full` coverage conservatively requires observed and expected
counts to match the actual local day's hours and both reported percentages to
equal 100. This is an exploratory completeness check, not a regulatory rule.
Missing coverage is `unknown`; mismatched counts or impossible percentages
are `inconsistent`. Negative values, negative contributing minima, API flags,
unit/parameter mismatches, invalid periods, and duplicate dates require review.
Missing daily records remain absent; null values remain blank in CSV. Nothing
is filled with zero, interpolated, or silently deduplicated.

**Known issues in this snapshot:** November 1 spans 25 elapsed hours, while the
API reports 24 expected/observed hours and 100% coverage for all three sensors.
Those three rows require DST review. CHI_SP on November 3 has 18/24 hours (75%).
All dates have records, but only 17 of 21 records pass the pilot's basic checks.

Requests have 10-second connect and 45-second read timeouts, at least two seconds
between request starts, and at most four attempts. Only timeouts, connection
errors, HTTP 408/429, and selected 5xx responses retry. Authentication failures
stop immediately. Server wait headers are respected; waits over 120 seconds,
or a 429 without reset guidance, stop the run rather than retry early.
Failed runs retain diagnostic responses but do not produce a success summary.

References: [daily measurements and coverage](https://docs.openaq.org/resources/measurements),
[daily endpoint](https://docs.openaq.org/api/operations/sensor_daily_get_v3_sensors__sensors_id__days_get),
[time conventions](https://docs.openaq.org/using-the-api/dates-datetimes),
[sensor metadata](https://docs.openaq.org/resources/sensors), and
[rate limits](https://docs.openaq.org/using-the-api/rate-limits).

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
requires source/sensor verification before database loading; the seven-day pilot
provides verified metadata for its three sensors only. Use consistent sensor IDs,
units, dates, and verified metadata across collection and loading. The team still
needs to choose the final station set, analysis period, and quality policy.
