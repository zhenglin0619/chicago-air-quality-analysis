# Five-station winter snapshot

**Role: primary research evidence.** This is the committed input for the final
winter analysis, offline workflow and integration tests. Generated databases and
working outputs belong outside this snapshot.

Source: AirNow observations accessed through OpenAQ v3. The 15 original API
responses and their request hashes are retained in `raw/` and `requests.json`.
These are real API data, not synthetic examples. Individual location responses
include provider and license metadata. No credentials are included.

Scope: December 1, 2025-February 28, 2026, inclusive America/Chicago dates.
Sensors: 2933, 2070, 2934, 3277, 2087664. Each has 90 daily records; total 450.

- `daily_pm25.csv`: evidence-rich normalized export for database loading and
  independent cleaning verification.
- `daily_measurements.csv`: the same observations in PR #2's export layout,
  usable by PR #5's completeness calculation.
- `selected_stations.csv`: verified metadata and sensor-specific time bounds.
- `manifest.json`, `requests.json`, `raw/`: collection scope and provenance.
- `validation.json`: the original conservative collection diagnostics, with
  22 partial-coverage observations flagged. This is distinct from applying the
  subsequent 75% cleaning threshold.

The primary 75% policy accepts 450 records after additional quality checks; the
100% comparison accepts 428. Twenty-one records have 23/24 reported observations
and one has 22/24. API coverage percentages are rounded to 96% and 92% respectively.
Partial coverage is preserved, not filled or relabeled as complete.

The files are unchanged copies of the original local collection. Git attributes
preserve their bytes for checksum verification. See
[three-month instructions](../../../docs/three_month_cleaning.md) to recreate the
database and analysis subset without network access or an API key.
