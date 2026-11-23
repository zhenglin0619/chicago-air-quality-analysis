"""Command-line entry point; implementation lives in chicago_air_quality."""
import argparse
import json
import sqlite3
from pathlib import Path

from chicago_air_quality.quality import clean
from chicago_air_quality.verification.cleaning import export_results

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database', type=Path, required=True)
    parser.add_argument('--snapshot', type=Path, required=True)
    parser.add_argument('--sensors', type=int, nargs='+', required=True)
    parser.add_argument('--date-from', required=True)
    parser.add_argument('--date-to', required=True)
    parser.add_argument('--min-coverage', type=float, default=100)
    parser.add_argument('--output-dir', type=Path, default=Path('data/cleaning'))
    args = parser.parse_args()
    safe_output = False
    try:
        # Never write exports over the evidence or source database.
        target = args.output_dir.resolve()
        if target == args.snapshot.resolve() or args.snapshot.resolve() in target.parents or target == args.database.resolve().parent:
            raise ValueError('Choose an output directory separate from source evidence and database')
        safe_output = True
        report = clean(args.database, args.snapshot, args.sensors, args.date_from, args.date_to, args.min_coverage)
        export_results(args.database, args.output_dir, report)
    except (ValueError, OSError, sqlite3.Error, KeyError) as exc:
        if safe_output:
            args.output_dir.mkdir(parents=True, exist_ok=True)
            failure = {'status': 'failed', 'database': str(args.database), 'snapshot': str(args.snapshot),
                       'sensors': args.sensors, 'date_from': args.date_from, 'date_to': args.date_to,
                       'error': str(exc), 'note': 'Cleaning transactions roll back on verification failure. An export failure can occur after a successful database commit.'}
            (args.output_dir / 'failure.json').write_text(json.dumps(failure, indent=2) + '\n', encoding='utf-8')
        parser.exit(1, f'Cleaning failed: {exc}\n')
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == '__main__':
    main()
