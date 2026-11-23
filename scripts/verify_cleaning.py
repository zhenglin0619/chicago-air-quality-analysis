"""Command-line entry point; implementation lives in chicago_air_quality."""
import argparse
import json
import sqlite3
from pathlib import Path

from chicago_air_quality.verification.cleaning import verify

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database', type=Path, required=True)
    parser.add_argument('--snapshot', type=Path, required=True)
    parser.add_argument('--run-id', required=True)
    args = parser.parse_args()
    try:
        with sqlite3.connect(args.database.resolve().as_uri() + '?mode=ro', uri=True) as conn:
            result = verify(conn, args.snapshot, args.run_id)
    except (ValueError, OSError, sqlite3.Error, KeyError) as exc:
        parser.exit(1, f'Cross-check failed: {exc}\n')
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == '__main__':
    main()
