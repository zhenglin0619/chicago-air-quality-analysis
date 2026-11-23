"""Command-line entry point; implementation lives in chicago_air_quality."""
import argparse
import json
from pathlib import Path

from chicago_air_quality.analysis import run

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database', type=Path, default=Path('data/database/three_month_2025-12_2026-02.sqlite3'))
    parser.add_argument('--snapshot', type=Path, default=Path('data/samples/2025-12-01_2026-02-28'))
    parser.add_argument('--run-id', help='Default: uniquely matching verified winter 75% run')
    parser.add_argument('--output-dir', type=Path, default=Path('data/analysis/winter_75'))
    args = parser.parse_args()
    report = run(args.database, args.snapshot, args.run_id, args.output_dir)
    print(json.dumps({'output': str(args.output_dir), 'status': report['status'],
                      'verified_rows': report['daily_rows_matched']}, indent=2))


if __name__ == '__main__':
    main()
