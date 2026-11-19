# Real database-loading fixture

These two CSV files are byte-for-byte copies from the previously collected
OpenAQ sample at commit
[`ced61d7ef035794b026d5e6ecc0fe36fd6c5d909`](https://github.com/zhenglin0619/chicago-air-quality-analysis/tree/ced61d7ef035794b026d5e6ecc0fe36fd6c5d909/data/samples/2026-11-01_2026-11-07).
That snapshot includes the original API responses, requests, and validation report.
The provider is AirNow, accessed through OpenAQ; the measurements are not synthetic.

| File | SHA-256 |
| --- | --- |
| `daily_pm25.csv` | `48486539ca00f75cf82f8f74317e93f3c0c2f8991a9a070f64319f7463662c8c` |
| `selected_stations.csv` | `9b323c5cc52dcc3ef3abe2e0a3992fc1c909d90c6dc3246655eba447e17a796f` |

Scope: sensors 2933 (CHI_COM), 2934 (CHI_SP), and 12023512 (CHI_WASH),
November 1-7, 2026 in America/Chicago. There are 21 daily records. The sample
contains known partial/DST coverage review cases; it is not a cleaned dataset.
Tests make temporary, explicitly synthetic mutations to check error handling.
Those mutations are never written back to these fixture files.

The copies keep this database PR runnable independently of the earlier sample
PR, which was still open when this work started. They are not a new API download
or a proposal to use this week as the final research period.
