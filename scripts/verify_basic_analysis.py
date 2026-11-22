"""Independently verify SQL analysis exports using source CSV and Python statistics.

This module does not import the analysis generator or its SQL queries.
Cleaning eligibility and raw evidence are independently rechecked by verify_cleaning.
"""

import argparse
import csv
import json
import math
import sqlite3
import statistics
from collections import Counter, defaultdict
from datetime import date, timedelta
from decimal import Decimal
from itertools import combinations
from pathlib import Path

from verify_cleaning import verify, python_decision


def read_csv(path):
    with Path(path).open(encoding='utf-8-sig', newline='') as stream:
        return list(csv.DictReader(stream))


def check(condition, message):
    if not condition:
        raise ValueError(message)


def close(actual, expected, label):
    check(math.isclose(float(actual), float(expected), rel_tol=1e-11, abs_tol=1e-10),
          f'Numeric cross-check failed: {label}: {actual} != {expected}')


def select_run(conn, requested=None):
    if requested:
        return requested
    matches = []
    for run_id, policy, scope in conn.execute('SELECT run_id,policy_json,scope_json FROM cleaning_runs WHERE verified=1'):
        policy, scope = json.loads(policy), json.loads(scope)
        if (policy['min_coverage'] == 75 and set(scope['sensors']) == {2070,2933,2934,3277,2087664}
                and scope['date_from'] == '2025-12-01' and scope['date_to'] == '2026-02-28'):
            matches.append(run_id)
    check(len(matches) == 1, 'Expected exactly one verified winter 75% run; provide --run-id explicitly')
    return matches[0]


def average_ranks(values):
    # Independent tied-rank implementation; does not use pandas or NumPy.
    positions = defaultdict(list)
    for rank, value in enumerate(sorted(values), 1):
        positions[value].append(rank)
    return [statistics.mean(positions[v]) for v in values]


def verify_comparisons(accepted, output):
    values = {(int(r['sensor_id']), r['date_local']): float(r['pm25']) for r in accepted}
    source = {(int(r['sensor_id']), r['date_local']): r for r in accepted}
    sensors = sorted({key[0] for key in values})
    dates = sorted({key[1] for key in values})
    pairs = list(combinations(sensors, 2))
    exported = read_csv(output / 'paired_daily.csv')
    expected_keys = {(a,b,d) for a,b in pairs for d in dates}
    check(len(exported) == 900 and {(int(r['sensor_a']), int(r['sensor_b']), r['date_local'])
                                   for r in exported} == expected_keys, 'Incorrect paired date keys')
    for row in exported:
        d = row['date_local']
        prior = (date.fromisoformat(d)-timedelta(days=1)).isoformat()
        for suffix in ('a', 'b'):
            sid = int(row['sensor_'+suffix])
            check(row['station_'+suffix] == source[sid,d]['location_name'], 'Incorrect paired station name')
            close(row['value_'+suffix], values[sid,d], 'Paired daily value')
            if (sid,prior) in values:
                close(row['change_'+suffix], values[sid,d]-values[sid,prior], 'Consecutive-day difference')
            else:
                check(row['change_'+suffix] == '', 'Missing previous day must not be filled')
    correlations = read_csv(output / 'correlations.csv')
    check(len(correlations) == 10 and {(int(r['sensor_a']),int(r['sensor_b'])) for r in correlations}
          == set(pairs), 'Incorrect correlation pairs')
    for row in correlations:
        a, b = int(row['sensor_a']), int(row['sensor_b'])
        check(row['station_a'] == source[a,dates[0]]['location_name'] and
              row['station_b'] == source[b,dates[0]]['location_name'], 'Correlation station labels differ')
        x, y = [values[a,d] for d in dates], [values[b,d] for d in dates]
        check(int(row['n_dates']) == 90 and int(row['n_consecutive_changes']) == 89, 'Incorrect correlation support')
        close(row['pearson_levels'], statistics.correlation(x,y), 'Pearson levels')
        close(row['spearman_levels'], statistics.correlation(average_ranks(x),average_ranks(y)), 'Spearman ranks')
        dx = [x[i]-x[i-1] for i in range(1,len(x))]
        dy = [y[i]-y[i-1] for i in range(1,len(y))]
        close(row['pearson_changes'], statistics.correlation(dx,dy), 'Pearson changes')
    means = {d: statistics.mean([values[s,d] for s in sensors]) for d in dates}
    spreads = {d: max(values[s,d] for s in sensors)-min(values[s,d] for s in sensors) for d in dates}
    chosen = {'highest_five_station_mean': sorted(dates, key=lambda d: (-means[d],d))[0],
              'largest_between_station_range': sorted(dates, key=lambda d: (-spreads[d],d))[0]}
    events = read_csv(output / 'event_comparison.csv')
    check(len(events) == 10 and {(r['criterion'],int(r['sensor_id'])) for r in events} ==
          {(c,s) for c in chosen for s in sensors}, 'Incorrect selected-date rows')
    for row in events:
        sid, d = int(row['sensor_id']), row['date_local']
        check(d == chosen[row['criterion']], 'Date selection does not follow the stated rule')
        src = source[sid,d]
        check(row['location_name'] == src['location_name'] and row['unit'] == src['unit'], 'Event labels differ')
        baseline = statistics.median([values[sid,t] for t in dates if t != d])
        check(int(row['baseline_days']) == 89, 'Event included in its own baseline')
        for field, value in [('pm25', values[sid,d]), ('baseline_median',baseline),
                             ('difference_from_baseline', values[sid,d]-baseline),
                             ('percent_coverage',float(src['coverage_percentCoverage'])),
                             ('observed_count',float(src['coverage_observedCount'])),
                             ('expected_count',float(src['coverage_expectedCount']))]:
            close(row[field],value,field)
        if baseline == 0:
            check(row['ratio_to_baseline'] == '', 'Zero baseline ratio must be NULL')
        else:
            close(row['ratio_to_baseline'],values[sid,d]/baseline,'Event baseline ratio')
    return {'paired_daily_rows_matched': 900, 'correlation_pairs_matched': 10,
            'correlation_coefficients_matched': 30, 'event_rows_matched': 10,
            'selected_dates': chosen}


def verify_exports(conn, snapshot, run_id, output):
    snapshot, output = Path(snapshot), Path(output)
    report = verify(conn, snapshot, run_id)
    check(report['policy']['min_coverage'] == 75, 'Only the agreed 75% run is supported')
    expected_sensors = {2070, 2933, 2934, 3277, 2087664}
    check(set(report['scope']['sensors']) == expected_sensors, 'Unexpected sensor scope')
    check(report['scope']['date_from'] == '2025-12-01' and
          report['scope']['date_to'] == '2026-02-28', 'Unexpected date scope')
    source = read_csv(snapshot / 'daily_pm25.csv')
    accepted = [r for r in source if python_decision(r, 75)[0] == 'accepted']
    expected = {(r['sensor_id'], r['date_local']): r for r in accepted}
    calendar = {(str(s), (date(2025, 12, 1)+timedelta(days=i)).isoformat())
                for s in expected_sensors for i in range(90)}
    check(len(expected) == len(accepted) == 450 and set(expected) == calendar,
          'The source does not contain the agreed complete 450-row analysis grid')
    daily = read_csv(output / 'daily_values.csv')
    check(len(daily) == 450 and {(r['sensor_id'], r['date_local']) for r in daily} == calendar,
          'Missing, duplicated, or extra analysis rows')
    for row in daily:
        src = expected[row['sensor_id'], row['date_local']]
        check(row['run_id'] == run_id, 'Mixed cleaning runs')
        for field in ('location_id', 'location_name', 'unit'):
            check(row[field] == src[field], f'Incorrect {field}')
        for field, source_field in [('pm25', 'pm25'), ('observed_count', 'coverage_observedCount'),
                                    ('expected_count', 'coverage_expectedCount'),
                                    ('percent_coverage', 'coverage_percentCoverage')]:
            close(row[field], src[source_field], field)
        stored = conn.execute('SELECT source_batch_id, source_row_number FROM daily_measurements '
                              'WHERE sensor_id=? AND date_local=?',
                              (row['sensor_id'], row['date_local'])).fetchone()
        check(row['source_batch_id'] == stored[0] and int(row['source_row_number']) == stored[1],
              'Source lineage differs from verified database')
    groups = defaultdict(list)
    dates = defaultdict(list)
    for row in accepted:
        for period in ('ALL', row['date_local'][:7]):
            groups[row['sensor_id'], period].append(row)
        dates[row['date_local']].append(Decimal(row['pm25']))
    summaries = read_csv(output / 'station_summary.csv') + read_csv(output / 'monthly_summary.csv')
    check(len(summaries) == len(groups) and
          {(r['sensor_id'], r['period']) for r in summaries} == set(groups), 'Incorrect summary groups')
    for row in summaries:
        rows = groups[row['sensor_id'], row['period']]
        values = [Decimal(r['pm25']) for r in rows]
        coverages = [Decimal(r['coverage_percentCoverage']) for r in rows]
        for field in ('location_id', 'location_name', 'unit'):
            check(row[field] == rows[0][field], f'Summary metadata mismatch: {field}')
        check(int(row['n_days']) == len(rows), 'Incorrect group count')
        check(row['first_date'] == min(r['date_local'] for r in rows) and
              row['last_date'] == max(r['date_local'] for r in rows), 'Incorrect group date bounds')
        reference = {'sum_pm25': sum(values), 'mean_pm25': statistics.mean(values),
                     'median_pm25': statistics.median(values), 'min_pm25': min(values),
                     'max_pm25': max(values), 'min_coverage_pct': min(coverages),
                     'partial_days': sum(v < 100 for v in coverages)}
        for field, value in reference.items():
            close(row[field], value, f'{row["sensor_id"]}/{row["period"]}/{field}')
    for sid in expected_sensors:
        rows = [r for r in summaries if int(r['sensor_id']) == sid]
        overall = next(r for r in rows if r['period'] == 'ALL')
        months = [r for r in rows if r['period'] != 'ALL']
        check(sorted(int(r['n_days']) for r in months) == [28, 31, 31], 'Incorrect month day counts')
        close(sum(float(r['mean_pm25'])*int(r['n_days']) for r in months) / 90,
              overall['mean_pm25'], 'Day-weighted monthly reconciliation')
    daily_summary = read_csv(output / 'date_summary.csv')
    check(len(daily_summary) == 90 and {r['date_local'] for r in daily_summary} == set(dates),
          'Incorrect aligned date set')
    for row in daily_summary:
        values = dates[row['date_local']]
        check(int(row['n_stations']) == len(values) == 5, 'Unequal daily station support')
        for field, value in [('five_station_mean', statistics.mean(values)),
                             ('min_station_pm25', min(values)), ('max_station_pm25', max(values)),
                             ('station_range', max(values)-min(values))]:
            close(row[field], value, field)
    comparisons = verify_comparisons(accepted, output)
    return {'status': 'passed', 'run_id': run_id, 'min_coverage_threshold': 75,
            'comparison_checks': comparisons,
            'raw_records_rechecked': report['raw_records_cross_checked'],
            'daily_rows_matched': len(daily), 'summary_groups_matched': len(summaries),
            'aligned_dates_matched': len(daily_summary), 'missing_or_duplicate_keys': 0,
            'minimum_reported_coverage_pct': float(min(Decimal(r['coverage_percentCoverage']) for r in accepted)),
            'partial_days': sum(Decimal(r['coverage_percentCoverage']) < 100 for r in accepted),
            'partial_observation_counts': dict(sorted(Counter(
                f'{r["coverage_observedCount"]}/{r["coverage_expectedCount"]}'
                for r in accepted if Decimal(r['coverage_percentCoverage']) < 100).items())),
            'units': sorted({r['unit'] for r in accepted}),
            'method': 'Recheck saved API evidence and cleaning decisions; independently aggregate source CSV '
                      'using Decimal and statistics; compare every SQL export row and group.',
            'numeric_relative_tolerance': 1e-11, 'numeric_absolute_tolerance': 1e-10}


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
