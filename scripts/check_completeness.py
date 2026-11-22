"""Report coverage attainment, not scientific validity, for an explicit scope."""
import argparse
from pathlib import Path

import pandas as pd


def analyze(df, sensors, date_from, date_to, threshold=75):
    if not 0 <= threshold <= 100:
        raise ValueError('Coverage threshold must be between 0 and 100')
    if not sensors or len(set(sensors)) != len(sensors) or any(s <= 0 for s in sensors):
        raise ValueError('Specify distinct positive sensor IDs')
    start, end = pd.Timestamp(date_from), pd.Timestamp(date_to)
    if start != start.normalize() or end != end.normalize() or start > end:
        raise ValueError('Specify an ordered range of calendar dates')
    df = df.copy()
    df['date'] = pd.to_datetime(df['date'], errors='raise')
    if df['date'].isna().any() or (df['date'] != df['date'].dt.normalize()).any():
        raise ValueError('Missing or non-calendar dates')
    if (~df.sensor_id.isin(sensors)).any() or (~df.date.between(start, end)).any():
        raise ValueError('Input rows outside explicit sensor/date scope')
    if df.duplicated(['sensor_id', 'date']).any():
        raise ValueError('Duplicate sensor/date records; resolve upstream')
    coverage = pd.to_numeric(df['percent_coverage'], errors='raise')
    if (coverage.notna() & ~coverage.between(0, 100)).any():
        raise ValueError('Coverage percentages must be between 0 and 100')
    df['month'] = df.date.dt.to_period('M')
    months = pd.period_range(start, end, freq='M')
    expected = pd.Series(pd.date_range(start, end).to_period('M')).value_counts().reindex(months)
    counts = (df[coverage >= threshold].groupby(['month', 'sensor_id']).size()
              .unstack('sensor_id').reindex(index=months, columns=sensors).fillna(0))
    counts.index.name = 'month'
    monthly = counts.div(expected, axis=0).mul(100).round(1)
    # Partial boundary months must not participate in full three-month rankings.
    complete = expected.eq(pd.Series(months.days_in_month, index=months))
    scores = counts.rolling(3).sum().div(expected.rolling(3).sum(), axis=0).mul(100)
    scores = scores[complete.rolling(3).sum().eq(3)]
    windows = pd.DataFrame({'start_month': (scores.index - 2).astype(str),
                            'end_month': scores.index.astype(str),
                            'worst_station_pct': scores.min(axis=1).round(1).to_numpy(),
                            'average_pct': scores.mean(axis=1).round(1).to_numpy()})
    windows = windows.sort_values(['worst_station_pct', 'average_pct'], ascending=False)
    values = pd.to_numeric(df['value'], errors='raise')
    flags = df['has_flags'].astype('string').str.lower()
    if (~flags.isin(['true', 'false', '1', '0']) & flags.notna()).any():
        raise ValueError('Unrecognized has_flags value')
    quality = df[['sensor_id']].assign(missing_value=values.isna(), negative_value=values.lt(0),
        source_flagged=flags.isin(['true', '1']), flags_unknown=flags.isna(), coverage_unknown=coverage.isna())
    quality = quality.groupby('sensor_id').sum().reindex(sensors, fill_value=0)
    return monthly, windows, quality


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
