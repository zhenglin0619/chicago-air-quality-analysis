# Code architecture

Business logic lives in the installable `chicago_air_quality` package under `src/`.
The existing `scripts/*.py` commands retain their flags, default paths and output
formats; they parse arguments and call package functions. Install the project
before running them directly (`python -m pip install -e .` for development).
Docker installs the package automatically. Input and output paths remain explicit
or relative to the working directory, while SQL resources resolve within the package.

| Module | Responsibility |
| --- | --- |
| `api.py` | HTTP safeguards and evidence-aware request/replay client |
| `collection/` | Station discovery, measurements, seven-day sample and winter collection |
| `database.py` | Structural validation, provenance and transactional imports |
| `completeness.py` | Explicit-scope coverage summaries |
| `quality.py` | Versioned SQL quality decisions |
| `analysis.py`, `station_comparison.py` | Descriptive exports, charts and reports |
| `verification/` | Independent source-based cleaning and analysis checks |
| `sql/basic_analysis/` inside the package | Canonical installed SQL resources |

Dependencies flow from command-line entries into the package. Package modules
never import executable scripts. Verification does not import the decision rules
or analysis calculations it checks. The two existing request policies remain
unchanged; consolidating behavior is outside this structural migration.

DAG integration can continue invoking the existing script commands, or import
package functions after installation. It should not copy business logic into tasks.
Tests import the installed package without changing `sys.path`.

The curated `docs/results/` snapshot retains its historical code hashes. New runs
record the new package paths and hashes; numerical results should remain unchanged.
