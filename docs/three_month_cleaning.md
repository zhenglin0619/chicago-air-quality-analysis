# Three-month cleaning and independent validation

This change prepares the five-station, 90-day dataset for later analysis. It
includes a checksummed API snapshot, a bounded collector, SQL quality decisions,
independent Python verification and offline reproduction instructions. PR #5's
exact completeness implementation was run separately; it is not merged or copied
into the project scripts. No exploratory analysis or DAG is implemented.

## Agreed scope and team references

- Selected scope: **December 1, 2025 through February 28, 2026**, inclusive
  Chicago local dates: 90 days.
- Sensors: CHI_COM (2933), ALSIP (2070), CHI_SP (2934), Cicero Liberty (3277),
  and SCHILPRK (2087664). Metadata, location membership, units, coordinates and
  sensor-specific bounds were checked against fresh API responses.
- This matches the winter candidate and five-station set proposed in
  [PR #2](https://github.com/zhenglin0619/chicago-air-quality-analysis/pull/2).
- Completeness was checked with the implementation from
  [PR #5](https://github.com/zhenglin0619/chicago-air-quality-analysis/pull/5),
  commit `de99b286805bf5ff22b5d188b92638be60e10946`.

PR #5 does not itself select a final period. It requires explicit sensors/dates,
includes absent sensors and months in the denominator, rejects duplicates and
out-of-scope records, and separates coverage attainment from scientific validity.
These distinctions are preserved here.

## Policy choice and rationale

The primary run uses the teammate's **75% coverage threshold**, plus the independent
concentration, flag, interval, local-time, metadata and source checks described in
[the cleaning policy](data_cleaning.md). A separate 100% run was also evaluated;
neither overwrites the other.

The rule implementation retains the historical version name `pilot-conservative-v1`.
The explicit run scope is now 90 days and five sensors; that version name does not
limit the run to seven days. The seven-day demonstration remains unchanged.

The 75% run retains all 450 observations. The 100% run retains 428 and excludes 22
solely for partial coverage. Of those 22, 21 have 23/24 reported observations and
one has 22/24. Their API coverage percentages are rounded to 96% and 92% respectively.
Other implemented quality checks passed. We therefore recommend retaining these
near-complete days under the existing team threshold rather than requiring 100%
for this dataset. The decision is based on coverage and quality, not pollution
trends, correlations or preferred research findings. No exploratory analysis was run.

This is not a claim that 75% is universally optimal. No observations in this run
have reported coverage between 75% and 92%, so it cannot establish the adequacy of
that lower interval. Hourly completeness and daily record availability remain
different quantities. Partial-coverage metadata remains available for later
sensitivity work; acceptance does not mean all hourly observations are present.

## Verified results

| Station | Dates present | Missing dates | Accepted at 75% | Accepted at 100% |
| --- | ---: | ---: | ---: | ---: |
| CHI_COM | 90 | 0 | 90 | 82 |
| ALSIP | 90 | 0 | 90 | 83 |
| CHI_SP | 90 | 0 | 90 | 86 |
| Cicero Liberty | 90 | 0 | 90 | 90 |
| SCHILPRK | 90 | 0 | 90 | 87 |
| Total | 450 | 0 | 450 | 428 |

There are no duplicate sensor/date keys, missing concentrations, negative daily
concentrations, unknown/source flags, inconsistent units, or unresolved quality
review cases under the implemented checks. This winter period has no DST switch.
All original concentrations were preserved. Cleaning did not require inventing
replacements or forcing records to be removed.

PR #5 reports 100% of days meeting the 75% threshold in each station/month.
At a 100% threshold, its three-month worst-station score is 91.1% and average
95.1%, consistent with 82/90 at CHI_COM and 428/450 overall. All 30
sensor-month-threshold cells were independently reconciled to the source CSV.

Both cleaning runs passed SQL versus independently implemented Python decisions
and all 450 raw-response checks. Their source tables remained unchanged; repeat
runs produced identical CSV bytes. Offline collection replay reproduced both
measurement CSV layouts, selected metadata, validation JSON and request provenance
byte-for-byte. The repository suite includes a full 450-record offline integration
test in addition to the 40 existing tests. The five tests from PR #5 also passed
during the separate completeness comparison.
See [machine-readable results](three_month_validation.json).

As a separate omission check, the unmodified PR #2 script was rerun with its
original two-year defaults. It downloaded 3,536 records; the selected winter
subset contained exactly 450. All 11 exported fields matched the earlier
three-month download, and the primary cleaned keys/values matched too. See
[comparison results](pr2_download_comparison.json). The complete two-year download
remains local; only the selected three-month evidence is committed.

## Committed evidence and generated files

- Evidence: `data/samples/2025-12-01_2026-02-28/` (15 original API
  responses, request hashes, metadata and two CSV export layouts).
- Database: `data/database/three_month_2025-12_2026-02.sqlite3`.
- Primary cleaned CSV:
  `data/cleaning/three_month/a118477d77a28f00e719c91db1975a0e4e847a15ecf45f0822b22853f408b97c/analysis_ready.csv`.
- Strict comparison CSV:
  `data/cleaning/three_month/6f516a2e0d6b0059c8254c47dc38aaf669d839b87a66a57c61f94c1d44dbc50a/analysis_ready.csv`.
- Each output directory also has all-record quality dispositions and verification JSON.
- PR #5 outputs: `data/cleaning/three_month/pr5_75/` and `pr5_100/`.
- Local reference code: `data/raw/pr5_reference/`, with the recorded source commit.

The 450-record source snapshot is committed with byte preservation. Generated
databases, cleaned CSVs, live downloads and local PR reference copies remain
ignored. Recreate them with the commands below; no binary database is needed in Git.
CSV files use UTF-8. In Excel, import them using UTF-8 so the unit `µg/m³`
displays correctly; do not save a re-encoded copy over the checksummed evidence.
Widen date columns if the spreadsheet application displays `####`.

## Reproduce in PowerShell

Run from the project directory with Docker Desktop running. The committed
snapshot makes the following import and cleaning steps fully offline, without an
API key. Existing evidence and conflicting database records are not overwritten.

```powershell
docker build -t chicago-air-quality .

docker run --rm --network none -v "${PWD}/data:/app/data" chicago-air-quality python scripts/load_database.py --measurements data/samples/2025-12-01_2026-02-28/daily_pm25.csv --metadata data/samples/2025-12-01_2026-02-28/selected_stations.csv --database data/database/three_month_2025-12_2026-02.sqlite3 --sensors 2933 2070 2934 3277 2087664 --date-from 2025-12-01 --date-to 2026-02-28 --source-reference confirmed-three-month-openaq-snapshot

docker run --rm --network none -v "${PWD}/data:/app/data" chicago-air-quality python scripts/clean_measurements.py --database data/database/three_month_2025-12_2026-02.sqlite3 --snapshot data/samples/2025-12-01_2026-02-28 --sensors 2933 2070 2934 3277 2087664 --date-from 2025-12-01 --date-to 2026-02-28 --min-coverage 75 --output-dir data/cleaning/three_month
```

Repeat the last command with `--min-coverage 100` for the strict comparison.
`collect_three_months.py --replay <saved-snapshot> --output-dir <new-directory>`
with the same explicit sensors/start/end replays locally; use `--network none`
and omit `--env-file` for that Docker invocation. Run IDs change when inputs or
metadata change; read the returned run ID rather than assuming a future download
has the same identifier shown above.

To make a fresh live collection, use your own key and a new output directory:

```powershell
docker run --rm --env-file .env -v "${PWD}/data:/app/data" chicago-air-quality python scripts/collect_three_months.py --start 2025-12-01 --end 2026-02-28 --sensors 2933 2070 2934 3277 2087664 --output-dir data/raw/three_month_validation/new_run
```

## Reproduce the Completeness Check

The completeness check uses a measurement export generated
from the saved API responses. This export is created on demand
and does not need to be stored separately in version control.

### 1. Regenerate measurement exports

From the repository root, run the following command with a fresh
output directory:

```powershell
docker run --rm --network none -v "${PWD}/data:/app/data" chicago-air-quality python scripts/collect_three_months.py --start 2025-12-01 --end 2026-02-28 --sensors 2933 2070 2934 3277 2087664 --replay data/samples/2025-12-01_2026-02-28 --output-dir data/raw/winter_replay
```

### 2. Run the completeness check

```powershell
docker run --rm --network none -v "${PWD}/data:/app/data" chicago-air-quality python scripts/check_completeness.py --input data/raw/winter_replay/daily_measurements.csv --stations data/raw/winter_replay/selected_stations.csv --sensors 2933 2070 2934 3277 2087664 --date-from 2025-12-01 --date-to 2026-02-28 --min-coverage 75 --output-dir data/cleaning/winter_completeness_75
```

For a stricter comparison, repeat the second command with
`--min-coverage 100` and a separate output directory.

Both commands operate offline using the saved source evidence.
Generated outputs remain in Git-ignored working directories.

## Coverage Policy

The primary analysis uses a 75% minimum coverage threshold
together with additional quality checks. A separate 100%
coverage policy supports sensitivity analysis.

Historical validation records and the original implementation
are preserved in the [v1.0.0 release](https://github.com/zhenglin0619/chicago-air-quality-analysis/releases/tag/v1.0.0).
