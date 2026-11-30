"""Command-line entry point; implementation lives in chicago_air_quality."""
import argparse
import json
import sqlite3
from pathlib import Path

from chicago_air_quality.verification.analysis import select_run, verify_exports

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('database', 'snapshot', 'output-dir'):
        parser.add_argument('--'+name, type=Path, required=True)
    parser.add_argument('--run-id', help='Default: uniquely matching verified winter 75% run')
    args = parser.parse_args()
    with sqlite3.connect(args.database.resolve().as_uri()+'?mode=ro', uri=True) as conn:
        result = verify_exports(conn, args.snapshot, select_run(conn, args.run_id), args.output_dir)
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
