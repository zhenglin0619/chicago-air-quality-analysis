"""Collect one explicitly selected three-calendar-month snapshot, preserving API evidence."""

import argparse
from datetime import date, timedelta
import json
from pathlib import Path

from fetch_measurements import FIELDS, parse_day
from validate_sample import run, write_csv


def validate_scope(start, end, sensors):
    first, last = date.fromisoformat(start), date.fromisoformat(end)
    if first.isoformat() != start or last.isoformat() != end:
        raise ValueError('Use YYYY-MM-DD dates')
    month_index = first.year * 12 + first.month - 1 + 3
    after = date(month_index // 12, month_index % 12 + 1, 1)
    if first.day != 1 or last != after - timedelta(days=1):
        raise ValueError('Select exactly three complete consecutive calendar months')
    if not 1 <= len(sensors) <= 5 or len(set(sensors)) != len(sensors) or any(s <= 0 for s in sensors):
        raise ValueError('Select one to five distinct positive sensor IDs')


def collect(args):
    validate_scope(args.start, args.end, args.sensors)
    output = run(args, sensors=tuple(args.sensors), max_days=93,
                 output_root='data/raw/three_month_validation', strict_scope=True)
    # Reuse the teammate's exporter layout so PR #5 can evaluate the exact same evidence.
    requests = json.loads((output / 'requests.json').read_text(encoding='utf-8'))
    rows = []
    for sensor in args.sensors:
        for name in sorted(requests):
            if name.startswith(f'days_{sensor}_page_'):
                payload = json.loads((output / 'raw' / (name + '.json')).read_text(encoding='utf-8'))
                rows.extend(parse_day(sensor, day) for day in payload['results'])
    rows.sort(key=lambda r: (r['sensor_id'], r['date']))
    keys = [(r['sensor_id'], r['date']) for r in rows]
    if len(keys) != len(set(keys)):
        raise ValueError('Duplicate sensor/date returned; retain raw evidence and resolve before loading')
    write_csv(output / 'daily_measurements.csv', rows, FIELDS)
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--start', required=True)
    parser.add_argument('--end', required=True)
    parser.add_argument('--sensors', type=int, nargs='+', required=True)
    parser.add_argument('--candidates', type=Path, default=Path('data/candidate_stations.csv'))
    parser.add_argument('--output-dir', type=Path)
    parser.add_argument('--replay', type=Path)
    args = parser.parse_args()
    try:
        collect(args)
    except (ValueError, OSError, RuntimeError, KeyError, TypeError) as exc:
        parser.exit(1, f'Three-month collection stopped: {exc}\n')


if __name__ == '__main__':
    main()
