"""Command-line entry point; implementation lives in chicago_air_quality."""
import argparse
from pathlib import Path
import pandas as pd

from chicago_air_quality.completeness import analyze

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', default='data/daily_measurements.csv')
    parser.add_argument('--stations', default='data/candidate_stations.csv')
    parser.add_argument('--sensors', type=int, nargs='+', required=True)
    parser.add_argument('--date-from', required=True)
    parser.add_argument('--date-to', required=True)
    parser.add_argument('--min-coverage', type=float, default=75)
    parser.add_argument('--output-dir', type=Path, default=Path('data'))
    args = parser.parse_args()
    try:
        monthly, windows, quality = analyze(pd.read_csv(args.input), args.sensors,
            args.date_from, args.date_to, args.min_coverage)
        names = pd.read_csv(args.stations)[['sensor_id', 'location_name']].drop_duplicates()
        if names.sensor_id.duplicated().any():
            raise ValueError('Conflicting station names for a sensor')
        labels = names.set_index('sensor_id').location_name.to_dict()
        print(monthly.rename(columns={s: f'{labels.get(s, "Unknown")} ({s})' for s in args.sensors}).to_string())
        print('Coverage attainment only; not analysis validity. Quality counts:')
        print(quality.to_string())
        print(windows.head(10).to_string(index=False) if len(windows) else 'No complete three-month window available.')
        args.output_dir.mkdir(parents=True, exist_ok=True)
        monthly.to_csv(args.output_dir / 'completeness_by_month.csv')
        windows.to_csv(args.output_dir / 'completeness_windows.csv', index=False)
        quality.to_csv(args.output_dir / 'quality_counts.csv')
    except (ValueError, KeyError, OSError) as exc:
        parser.exit(1, f'Completeness check failed: {exc}\n')


if __name__ == '__main__':
    main()
