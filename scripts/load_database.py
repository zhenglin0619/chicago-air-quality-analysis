"""Command-line entry point; implementation lives in chicago_air_quality."""
import argparse
import json
import sqlite3
from pathlib import Path

from chicago_air_quality.database import load

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--measurements', type=Path, required=True)
    parser.add_argument('--metadata', type=Path, required=True)
    parser.add_argument('--database', type=Path, default=Path('data/database/air_quality.sqlite3'))
    parser.add_argument('--sensors', type=int, nargs='+', required=True)
    parser.add_argument('--date-from', required=True)
    parser.add_argument('--date-to', required=True)
    parser.add_argument('--source-reference', required=True, help='Non-secret source description or revision URL')
    parser.add_argument('--report', type=Path)
    args = parser.parse_args()
    paths = [p.resolve() for p in (args.measurements, args.metadata, args.database, args.report) if p is not None]
    if len(paths) != len(set(paths)):
        parser.error('Input, database, and report paths must be distinct')
    try:
        report = load(args.measurements, args.metadata, args.database, args.sensors,
                      args.date_from, args.date_to, args.source_reference)
    except (ValueError, OSError, sqlite3.Error) as exc:
        parser.exit(1, f'Import failed; no partial database changes: {exc}\n')
    output = json.dumps(report, indent=2, ensure_ascii=False) + '\n'
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(output, encoding='utf-8')
    print(output, end='')


if __name__ == '__main__':
    main()
