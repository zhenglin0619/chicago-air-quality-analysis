# Seven-day PM2.5 availability pilot

This is a small, real API snapshot for November 1–7, 2026, in America/Chicago,
retrieved on November 13, 2026 UTC. It establishes data availability for three
candidate stations; it is not the final project analysis.

**Role: regression-test evidence.** Retained for cleaning and replay tests,
including the 25-hour daylight-saving transition. It is not the winter research
dataset. Do not remove or edit evidence files without updating dependent tests
and provenance.

## Verified selection

| Station | Location ID | Sensor ID | Latitude | Longitude | Sensor's earliest UTC observation |
|---|---:|---:|---:|---:|---|
| CHI_COM | 424 | 2933 | 41.7547 | -87.7136 | 2016-03-06T20:00:00Z |
| CHI_SP | 1657 | 2934 | 41.9136 | -87.7239 | 2016-03-11T16:00:00Z |
| CHI_WASH | 3368525 | 12023512 | 41.6878 | -87.5389 | 2025-01-14T18:00:00Z |

All three live locations list the selected sensor, report PM2.5 in µg/m³,
use America/Chicago, and are stationary AirNow reference-monitor locations.
Their coordinates are geographically distinct, not just different names or IDs.
All three sensor-level latest timestamps were 2026-11-13T23:00:00Z at retrieval.
Date bounds alone do not establish continuous availability.

## Observed results

| Station | Distinct dates | Missing dates | Duplicate dates | Dates passing basic checks |
|---|---:|---|---|---:|
| CHI_COM | 7 | None | None | 6 |
| CHI_SP | 7 | None | None | 5 |
| CHI_WASH | 7 | None | None | 6 |

All 21 daily values have the same unit, µg/m³. No daily value is null, negative,
or non-finite. No returned daily record has an API flag or a negative
contributing minimum. Daily means range from 1.65 to 11.2 µg/m³ in this small
sample; this is a descriptive range, not evidence about typical city air quality.

Examples copied from `daily_pm25.csv` (values retained at API precision):

| Station | Local date | PM2.5 (µg/m³) | API observed/expected hours | API percent complete | Review |
|---|---|---:|---|---:|---|
| CHI_COM | 2026-11-01 | 11.2 | 24/24 | 100 | Actual local day spans 25 hours |
| CHI_COM | 2026-11-02 | 6.49 | 24/24 | 100 | Passes basic checks |
| CHI_SP | 2026-11-03 | 5.48 | 18/24 | 75 | Partial coverage |
| CHI_WASH | 2026-11-07 | 6.28 | 24/24 | 100 | Passes basic checks |

### Daylight-saving transition

For each sensor, November 1's period starts at `2026-11-01T00:00:00-05:00`
(`05:00Z`) and ends at `2026-11-02T00:00:00-06:00` (`06:00Z`). That is **25
elapsed hours**. The API nevertheless returns `period.interval=24:00:00`,
24 expected/observed hours, and 100% coverage. All three November 1 rows are
therefore marked `coverage_inconsistent`. The API fields are preserved unchanged.

This pilot has not fetched the underlying hourly observations, so it cannot
determine whether this is only an aggregation convention or a missing/repeated
hour. Do not relabel these rows as complete, recalculate their means, or assume
that the published daily values are necessarily wrong without further checks.

### Partial day

CHI_SP on November 3 has 18 observed hours out of 24 (75% complete). The daily
mean exists, but it is based on less temporal coverage than a full day. The
pilot uses a conservative 100% completeness screen, not an official regulatory
threshold. A later analysis must explicitly decide how to handle partial days.

### Candidate decision

CHI_COM and CHI_WASH are useful candidates for the next investigation, with six
ordinary days passing the pilot checks. CHI_SP remains a candidate with one
additional partial day to investigate. All three need DST-day review before
treating the full seven-day interval as complete. This one week does not prove
that a common three-month interval will have adequate coverage.

## Reproduction and provenance

See the [reproduction guide](../../../docs/running.md) for environment
setup and testing instructions.

To regenerate the seven-day pilot offline, run the following command
from the repository root using a fresh output directory:

```bash
python scripts/validate_sample.py \
  --replay data/samples/2026-11-01_2026-11-07 \
  --output-dir data/raw/pilot_replay
```

The committed snapshot includes nine original response files, their request
parameters/retrieval times/SHA-256 hashes, the input selection, and derived CSV
and JSON files. No API key, request authentication header, or `.env` is included.
Offline replay checks hashes and regenerates the three derived files into a new
directory. It does not modify this snapshot or contact OpenAQ.

`selected_stations.csv` stores verified station and sensor metadata.
`daily_pm25.csv` stores the actual daily records, original coverage fields,
UTC/local boundaries, API flags, and review reasons. `validation.json` reports
missing/duplicate dates and checks by sensor. A missing record is not a zero.
Sensor metadata's lifetime coverage percentages are not used as daily
completeness evidence; those summary fields can exceed 100 in the source.

The source is OpenAQ API v3, with provider **AirNow**. The retrieved location
metadata reports the license **US Public Domain**, attribution name
**Unknown Governmental Organization**, and no attribution URL. These fields
are preserved in each `raw/location_*.json`; no more specific owner is inferred.

Technical references: [OpenAQ daily aggregation](https://docs.openaq.org/resources/measurements),
[time-ending convention](https://docs.openaq.org/using-the-api/dates-datetimes),
and [sensor fields](https://docs.openaq.org/resources/sensors).

## Scope and remaining work

This change adds a small-sample collection/check script, focused regression
tests, reproducible evidence, and run instructions. Existing discovery remains
unchanged. Database loading, DAG orchestration, three-month collection, EDA,
and presentation preparation are not part of this pilot.
