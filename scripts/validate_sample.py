"""Command-line entry point; implementation lives in chicago_air_quality."""
import argparse
from pathlib import Path
import sys

from chicago_air_quality.collection.sample import run

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", default="2026-11-01")
    parser.add_argument("--end", default="2026-11-07")
    parser.add_argument("--candidates", type=Path, default=Path("data/candidate_stations.csv"))
    parser.add_argument("--output-dir", type=Path, help="New directory only; existing results are never overwritten")
    parser.add_argument("--replay", type=Path, help="Rebuild from a saved run without network or API key")
    args = parser.parse_args()
    try:
        run(args)
    except (ValueError, KeyError, TypeError, OSError, RuntimeError) as exc:
        print(f"Validation stopped: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
