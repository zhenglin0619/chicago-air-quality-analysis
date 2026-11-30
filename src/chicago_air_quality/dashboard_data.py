"""Data preparation for the Streamlit dashboard (pandas only, so it is testable without Streamlit).

The dashboard reads the verified CSV exports written by ``scripts/analyze_basic.py``; it never
opens the database. Filters only *hide* accepted station-days. They do not re-run cleaning, so
"minimum coverage 100%" here means "hide retained partial-coverage days", not the 100% cleaning run.
"""

from itertools import combinations
from pathlib import Path

import numpy as np
import pandas as pd

STATION_ORDER = ['CHI_COM', 'ALSIP', 'CHI_SP', 'Cicero Liberty', 'SCHILPRK']
DEFAULT_RESULTS = Path('docs/results/winter_75_final')
DEFAULT_STATIONS = Path('data/samples/2025-12-01_2026-02-28/selected_stations.csv')


def load_daily(results_dir):
    daily = pd.read_csv(Path(results_dir) / 'daily_values.csv', encoding='utf-8-sig')
    daily['date'] = pd.to_datetime(daily.date_local)
    return daily[['sensor_id', 'location_name', 'date', 'date_local', 'pm25', 'unit',
                  'observed_count', 'expected_count', 'percent_coverage']]


def load_stations(path):
    stations = pd.read_csv(path, encoding='utf-8-sig')
    return stations[['sensor_id', 'location_name', 'latitude', 'longitude', 'provider']]


def filter_daily(daily, stations, start, end, min_coverage):
    keep = (daily.location_name.isin(stations) & (daily.date >= pd.Timestamp(start)) &
            (daily.date <= pd.Timestamp(end)) & (daily.percent_coverage >= min_coverage))
    return daily[keep].sort_values(['location_name', 'date']).reset_index(drop=True)


def station_summary(daily, guideline):
    grouped = daily.groupby('location_name').pm25
    summary = pd.DataFrame({'days': grouped.size(), 'mean': grouped.mean(), 'median': grouped.median(),
                            'min': grouped.min(), 'max': grouped.max(),
                            'days_above_guideline': daily.assign(a=daily.pm25 > guideline)
                            .groupby('location_name').a.sum().astype(int)})
    order = [s for s in STATION_ORDER if s in summary.index]
    return summary.loc[order].reset_index()


def monthly_means(daily):
    monthly = (daily.assign(month=daily.date.dt.to_period('M').dt.to_timestamp())
               .groupby(['location_name', 'month']).pm25.agg(['mean', 'size']).reset_index())
    return monthly.rename(columns={'mean': 'mean_pm25', 'size': 'days'})


def with_time_gaps(frame, time_column, frequency):
    """Add display-only NaN rows so line charts break at missing calendar intervals."""
    groups = []
    for name, group in frame.groupby('location_name', sort=False):
        group = group.set_index(time_column).sort_index()
        timeline = pd.date_range(group.index.min(), group.index.max(), freq=frequency,
                                 name=time_column)
        expanded = group.reindex(timeline)
        expanded['location_name'] = name
        groups.append(expanded.reset_index())
    return pd.concat(groups, ignore_index=True) if groups else frame.copy()


def _consecutive_changes(series):
    """Today minus yesterday, only where yesterday is exactly one calendar day earlier."""
    full = series.reindex(pd.date_range(series.index.min(), series.index.max(), freq='D'))
    return full.diff().reindex(series.index)


def pair_correlations(daily, min_pairs=3):
    """Pearson r for each station pair, on daily levels and on consecutive-day changes.

    Pairs use only dates both stations have. A coefficient is NaN when fewer than ``min_pairs``
    paired values exist or either side is constant, instead of reporting a misleading number.
    """
    wide = daily.pivot(index='date', columns='location_name', values='pm25').sort_index()
    changes = pd.DataFrame({c: _consecutive_changes(wide[c].dropna()) for c in wide.columns})
    rows = []
    names = [s for s in STATION_ORDER if s in wide.columns]
    for a, b in combinations(names, 2):
        row = {'station_a': a, 'station_b': b}
        for label, frame in (('levels', wide), ('changes', changes)):
            pair = frame[[a, b]].dropna()
            ok = len(pair) >= min_pairs and pair[a].nunique() > 1 and pair[b].nunique() > 1
            row[f'r_{label}'] = float(np.corrcoef(pair[a], pair[b])[0, 1]) if ok else np.nan
            row[f'n_{label}'] = len(pair)
        rows.append(row)
    result = pd.DataFrame(rows)
    if not result.empty:
        result['pair'] = result.station_a + ' – ' + result.station_b
    return result


def day_comparison(daily, day):
    """Each station's value on ``day`` vs. its median over the other shown days."""
    day = pd.Timestamp(day)
    rows = []
    for name, group in daily.groupby('location_name'):
        today = group[group.date == day]
        others = group[group.date != day]
        if today.empty or others.empty:
            continue
        median = float(others.pm25.median())
        value = float(today.pm25.iloc[0])
        rows.append({'location_name': name, 'pm25': value, 'baseline_median': median,
                     'ratio': value/median if median else np.nan,
                     'coverage': float(today.percent_coverage.iloc[0]), 'baseline_days': len(others)})
    result = pd.DataFrame(rows)
    if result.empty:
        return result
    order = [s for s in STATION_ORDER if s in set(result.location_name)]
    return result.set_index('location_name').loc[order].reset_index()


def peak_day(daily):
    """Date with the highest mean across shown stations (only dates where all shown stations report)."""
    n = daily.location_name.nunique()
    by_date = daily.groupby('date').pm25.agg(['mean', 'size'])
    complete = by_date[by_date['size'] == n]
    if complete.empty:
        return None
    return complete.sort_values('mean', ascending=False, kind='stable').index[0]
