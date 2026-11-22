"""Independent Python checks against CSVs, metadata and checksummed API responses.

This module deliberately does not import the SQL cleaner or its decision helpers.
"""

import argparse
import csv
import hashlib
import json
import math
import sqlite3
import tempfile
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read_rows(path):
    with Path(path).open(encoding='utf-8-sig', newline='') as stream:
        reader = csv.DictReader(stream)
        fields = reader.fieldnames or []
        require(len(fields) == len(set(fields)), 'Duplicate CSV headers')
        rows = list(reader)
    require(all(None not in r and None not in r.values() for r in rows), 'Malformed CSV record')
    return rows


def numeric(value):
    if value in (None, ''):
        return None
    result = float(value)
    require(math.isfinite(result), 'Non-finite value in source CSV')
    return result


def seconds(text):
    if not text:
        return None
    parts = text.split(':')
    require(len(parts) == 3 and all(x.isdigit() for x in parts), 'Invalid source interval')
    h, m, s = map(int, parts)
    require(m < 60 and s < 60, 'Invalid source interval components')
    return h * 3600 + m * 60 + s


def python_decision(row, threshold):
    """Reference policy implemented directly from source CSV, independently of SQL."""
    excluded, review = set(), set()
    value = numeric(row['pm25'])
    if value is None:
        excluded.add('missing_pm25')
    elif value < 0:
        excluded.add('negative_pm25')
    pct = numeric(row['coverage_percentCoverage'])
    complete = numeric(row['coverage_percentComplete'])
    expected = numeric(row['coverage_expectedCount'])
    observed = numeric(row['coverage_observedCount'])
    exp_seconds = seconds(row['coverage_expectedInterval'])
    obs_seconds = seconds(row['coverage_observedInterval'])
    if pct is not None and 0 <= pct <= 100 and pct < threshold:
        excluded.add('below_coverage_threshold')
    flags = row['has_flags'].lower()
    require(flags in ('true', 'false', '1', '0', ''), 'Invalid source flag')
    if flags in ('true', '1'):
        review.add('source_flagged')
    elif flags == '':
        review.add('flags_unknown')
    day = date.fromisoformat(row['date_local'])
    zone = ZoneInfo('America/Chicago')
    left = datetime.fromisoformat(day.isoformat()).replace(tzinfo=zone)
    right = datetime.fromisoformat((day + timedelta(days=1)).isoformat()).replace(tzinfo=zone)
    day_seconds = right.timestamp() - left.timestamp()
    for prefix, boundary in [('period_from', left), ('period_to', right)]:
        for suffix in ('utc', 'local'):
            try:
                instant = datetime.fromisoformat(row[prefix + '_' + suffix].replace('Z', '+00:00'))
                offset = timedelta(0) if suffix == 'utc' else boundary.utcoffset()
                if instant.utcoffset() != offset or instant.timestamp() != boundary.timestamp():
                    review.add('period_boundary_unconfirmed')
            except (ValueError, KeyError):
                review.add('period_boundary_unconfirmed')
    if None in (pct, complete, expected, observed, exp_seconds, obs_seconds):
        review.add('coverage_unknown')
    inconsistent = False
    if expected is not None:
        inconsistent |= expected <= 0 or not expected.is_integer()
    if observed is not None:
        inconsistent |= observed < 0 or not observed.is_integer()
    if expected is not None and observed is not None:
        inconsistent |= observed > expected
        if expected != 0 and complete is not None:
            inconsistent |= abs(observed / expected * 100 - complete) > 1
    for number in (pct, complete):
        if number is not None:
            inconsistent |= number < 0 or number > 100
    if exp_seconds is not None:
        inconsistent |= exp_seconds <= 0 or abs(exp_seconds - day_seconds) > 1
    if obs_seconds is not None:
        inconsistent |= obs_seconds < 0
    if exp_seconds is not None and obs_seconds is not None:
        inconsistent |= obs_seconds > exp_seconds
        if exp_seconds and pct is not None:
            inconsistent |= abs(obs_seconds / exp_seconds * 100 - pct) > 1
    if inconsistent:
        review.add('coverage_inconsistent')
    minimum = numeric(row.get('summary_min'))
    maximum = numeric(row.get('summary_max'))
    if minimum is not None and minimum < 0:
        review.add('negative_contributing_value')
    if ((minimum is not None and maximum is not None and minimum > maximum) or
            (value is not None and minimum is not None and value < minimum - 0.01) or
            (value is not None and maximum is not None and value > maximum + 0.01)):
        review.add('summary_inconsistent')
    prior = set(filter(None, row.get('review_reasons', '').split(';')))
    status = row.get('coverage_status')
    if status not in (None, '', 'full'):
        prior.add('coverage_' + status)
    # Reconstruct loader warnings from source values, without calling the loader.
    if None in (observed, expected, pct):
        prior.add('coverage_unknown')
    if (observed is not None and expected is not None and
            (expected <= 0 or observed < 0 or observed > expected)) or (pct is not None and not 0 <= pct <= 100):
        prior.add('coverage_inconsistent')
    if not row['period_from_utc']:
        prior.add('missing_period_start')
    ignored = {'coverage_partial', 'missing_pm25', 'negative_pm25', 'source_flagged', 'flags_unknown'}
    if prior - ignored:
        review.add('prior_review_unresolved')
    disposition = 'excluded' if excluded else 'review' if review else 'accepted'
    return disposition, sorted(excluded | review), day_seconds / 3600


def evidence(snapshot, sensor_ids):
    """Authenticate local bytes against the saved request manifest, not against a new API call."""
    requests = json.loads((snapshot / 'requests.json').read_text(encoding='utf-8'))
    responses = {}
    for name, request in requests.items():
        require(Path(name).name == name and '/' not in name and '\\' not in name, 'Unsafe evidence filename')
        payload = (snapshot / 'raw' / (name + '.json')).read_bytes()
        require(hashlib.sha256(payload).hexdigest() == request['sha256'], f'Raw checksum mismatch: {name}')
        require(request['status'] == 200, f'Unsuccessful saved request: {name}')
        responses[name] = json.loads(payload)['results']
    daily = {}
    for sid in sensor_ids:
        pages = sorted(name for name in responses if name.startswith(f'days_{sid}_page_'))
        require(bool(pages), f'Missing raw daily response for sensor {sid}')
        for name in pages:
            require(requests[name]['url'] == f'https://api.openaq.org/v3/sensors/{sid}/days', 'Unexpected source endpoint')
            for row in responses[name]:
                key = (sid, datetime.fromisoformat(row['period']['datetimeFrom']['utc'].replace('Z', '+00:00')).astimezone(ZoneInfo('America/Chicago')).date().isoformat())
                require(key not in daily, f'Duplicate raw sensor/date: {key}')
                daily[key] = row
    return responses, daily


def verify(conn, snapshot, run_id):
    snapshot = Path(snapshot)
    conn.row_factory = sqlite3.Row
    run = conn.execute('SELECT * FROM cleaning_runs WHERE run_id=?', (run_id,)).fetchone()
    require(run is not None, 'Cleaning run not found')
    policy, scope = json.loads(run['policy_json']), json.loads(run['scope_json'])
    require(policy['version'] == 'pilot-conservative-v1', 'Unrecognized policy version')
    identity = json.dumps([policy, scope, run['source_sha256'], run['snapshot_sha256']],
                          sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode()
    require(hashlib.sha256(identity).hexdigest() == run_id, 'Cleaning run identity does not match its policy and source')
    require(hashlib.sha256((snapshot / 'daily_pm25.csv').read_bytes()).hexdigest() == run['source_sha256'], 'Source CSV hash changed')
    require(hashlib.sha256((snapshot / 'requests.json').read_bytes() + (snapshot / 'selected_stations.csv').read_bytes()).hexdigest() == run['snapshot_sha256'], 'Evidence metadata hash changed')
    source_rows = read_rows(snapshot / 'daily_pm25.csv')
    meta_rows = read_rows(snapshot / 'selected_stations.csv')
    metadata = {int(r['sensor_id']): r for r in meta_rows}
    require(len(metadata) == len(meta_rows), 'Duplicate metadata sensor')
    require(set(scope['sensors']).issubset(metadata), 'Missing selected sensor metadata')
    responses, raw_days = evidence(snapshot, scope['sensors'])
    for sid in scope['sensors']:
        meta = metadata[sid]
        sensor_payload = responses[f'sensor_{sid}']
        location_payload = responses[f"location_{meta['location_id']}"]
        require(len(sensor_payload) == len(location_payload) == 1, 'Ambiguous raw metadata')
        sensor, location = sensor_payload[0], location_payload[0]
        require(sensor['id'] == sid and location['id'] == int(meta['location_id']), 'Raw metadata IDs differ')
        require(any(s['id'] == sid and s['parameter']['name'] == 'pm25' and s['parameter']['units'] == meta['unit'] for s in location['sensors']), 'Sensor not in source location')
        require(meta['parameter'] == sensor['parameter']['name'] == 'pm25' and meta['unit'] == sensor['parameter']['units'] == 'µg/m³', 'Parameter/unit mismatch')
        require(meta['timezone'] == location['timezone'] == 'America/Chicago', 'Timezone mismatch')
        require(meta['location_name'] == location['name'], 'Location name mismatch')
        require(float(meta['latitude']) == location['coordinates']['latitude'] and float(meta['longitude']) == location['coordinates']['longitude'], 'Coordinates mismatch')
        require(meta.get('sensor_first_utc') == sensor['datetimeFirst']['utc'] and meta.get('sensor_last_utc') == sensor['datetimeLast']['utc'], 'Sensor time bounds mismatch')
        stored = conn.execute('SELECT * FROM sensors WHERE sensor_id=?', (sid,)).fetchone()
        require(stored is not None and json.loads(stored['metadata_json']) == meta, 'Database/source metadata mismatch')
        require(stored['location_id'] == location['id'] and stored['parameter'] == meta['parameter'] and stored['unit'] == meta['unit'], 'Database sensor relationship mismatch')
        loc = conn.execute('SELECT * FROM locations WHERE location_id=?', (location['id'],)).fetchone()
        require(tuple(loc) == (location['id'], location['name'], float(meta['latitude']), float(meta['longitude']), meta['timezone']), 'Database location mismatch')
    expected, seen = {}, set()
    for line, row in enumerate(source_rows, 2):
        key = (int(row['sensor_id']), row['date_local'])
        trace = f'CSV record {line}, sensor/date {key}'
        require(key not in seen, f'Duplicate {trace}')
        seen.add(key)
        require(key[0] in scope['sensors'] and scope['date_from'] <= key[1] <= scope['date_to'], f'Out-of-scope {trace}')
        require(key in raw_days, f'No raw observation for {trace}')
        meta, raw = metadata[key[0]], raw_days[key]
        require(row['location_id'] == meta['location_id'] and row['unit'] == meta['unit'] and row['timezone'] == meta['timezone'], f'Source identity mismatch: {trace}')
        require(raw['parameter']['name'] == 'pm25' and raw['parameter']['units'] == row['unit'], f'Raw measurement unit mismatch: {trace}')
        require(numeric(row['pm25']) == raw.get('value'), f'Raw concentration mismatch: {trace}')
        flag = None if not row['has_flags'] else row['has_flags'].lower() in ('true', '1')
        require(flag == (raw.get('flagInfo') or {}).get('hasFlags'), f'Raw flags mismatch: {trace}')
        for col, obj in [('period', raw['period']), ('coverage', raw.get('coverage') or {})]:
            for endpoint, target in [('datetimeFrom', 'from'), ('datetimeTo', 'to')]:
                for zone in ('utc', 'local'):
                    field = f'period_{target}_{zone}' if col == 'period' else f'coverage_{endpoint}_{zone}'
                    require((row.get(field) or None) == (obj.get(endpoint) or {}).get(zone), f'Raw timestamp mismatch {field}: {trace}')
        require((row.get('api_period_interval') or None) == raw['period'].get('interval'), f'Raw period interval mismatch: {trace}')
        for name in ('expectedCount', 'observedCount', 'percentCoverage', 'percentComplete'):
            require(numeric(row['coverage_' + name]) == (raw.get('coverage') or {}).get(name), f'Raw coverage mismatch {name}: {trace}')
        for name in ('expectedInterval', 'observedInterval'):
            require((row.get('coverage_' + name) or None) == (raw.get('coverage') or {}).get(name), f'Raw duration mismatch: {trace}')
        for name in ('min', 'max'):
            require(numeric(row.get('summary_' + name)) == (raw.get('summary') or {}).get(name), f'Raw summary mismatch: {trace}')
        stored = conn.execute('SELECT * FROM daily_measurements WHERE sensor_id=? AND date_local=?', key).fetchone()
        require(stored is not None and json.loads(stored['source_row_json']) == row, f'Database source row mismatch: {trace}')
        checks = {'pm25': numeric(row['pm25']), 'unit': row['unit'], 'period_from_utc': row['period_from_utc'] or None,
                  'observed_count': numeric(row['coverage_observedCount']), 'expected_count': numeric(row['coverage_expectedCount']),
                  'percent_coverage': numeric(row['coverage_percentCoverage']), 'has_flags': flag}
        require(all(stored[k] == v for k, v in checks.items()), f'Database typed values differ: {trace}')
        batch = conn.execute('SELECT * FROM import_batches WHERE batch_id=?', (stored['source_batch_id'],)).fetchone()
        require(batch is not None and batch['measurements_sha256'] == run['source_sha256'], f'Wrong source provenance: {trace}')
        require(batch['metadata_sha256'] == hashlib.sha256((snapshot / 'selected_stations.csv').read_bytes()).hexdigest(), f'Wrong metadata provenance: {trace}')
        expected[key] = python_decision(row, policy['min_coverage'])
        require(numeric(row['local_day_hours']) == expected[key][2], f'Wrong derived local-day duration: {trace}')
    scoped_raw = {key for key in raw_days if scope['date_from'] <= key[1] <= scope['date_to']}
    require(seen == scoped_raw, 'CSV omitted or added raw observation dates')
    placeholders = ','.join('?' for _ in scope['sensors'])
    db_keys = {tuple(r) for r in conn.execute(f'SELECT sensor_id,date_local FROM daily_measurements WHERE sensor_id IN ({placeholders}) AND date_local BETWEEN ? AND ?', (*scope['sensors'], scope['date_from'], scope['date_to']))}
    require(seen == db_keys, 'Database/source key sets differ')
    result = conn.execute('SELECT * FROM measurement_quality WHERE run_id=? ORDER BY sensor_id,date_local', (run_id,)).fetchall()
    require(len(result) == len(expected), 'Quality results do not conserve source rows')
    for row in result:
        key = (row['sensor_id'], row['date_local'])
        require(key in expected and (row['status'], json.loads(row['reasons_json']), row['local_day_hours']) == expected[key], f'SQL/Python decisions differ for {key}')
    counts = {status: sum(r['status'] == status for r in result) for status in ('accepted', 'review', 'excluded')}
    require(sum(counts.values()) == len(source_rows), 'Status accounting mismatch')
    if run['verified']:
        accepted = {(r['sensor_id'], r['date_local']): (r['pm25'], r['unit']) for r in conn.execute('SELECT * FROM analysis_measurements WHERE run_id=?', (run_id,))}
        reference = {(int(r['sensor_id']), r['date_local']): (numeric(r['pm25']), r['unit']) for r in source_rows if expected[(int(r['sensor_id']), r['date_local'])][0] == 'accepted'}
        require(accepted == reference, 'Analysis view differs from independent accepted records')
    days = [(date.fromisoformat(scope['date_from']) + timedelta(days=i)).isoformat()
            for i in range((date.fromisoformat(scope['date_to']) - date.fromisoformat(scope['date_from'])).days + 1)]
    sensors = []
    for sid in scope['sensors']:
        present = sorted(day for sensor, day in expected if sensor == sid)
        tally = Counter(status for (sensor, _), (status, _, _) in expected.items() if sensor == sid)
        sensors.append({'sensor_id': sid, 'location_name': metadata[sid]['location_name'], 'dates_present': len(present),
                        'first_date': present[0] if present else None, 'last_date': present[-1] if present else None,
                        'missing_dates': sorted(set(days) - set(present)), 'status_counts': {s: tally[s] for s in counts},
                        'null_pm25': sum(r['pm25'] == '' for r in source_rows if int(r['sensor_id']) == sid)})
    return {'run_id': run_id, 'policy': policy, 'scope': scope, 'source_rows': len(source_rows),
            'status_counts': counts, 'source_csv_sha256': run['source_sha256'],
            'raw_records_cross_checked': len(expected), 'sql_python_matches': len(result),
            'duplicate_sensor_dates': 0, 'units': sorted({r['unit'] for r in source_rows}),
            'sensors': sensors, 'review_and_exclusions': [dict(r) for r in result if r['status'] != 'accepted'],
            'note': 'Provisional pilot screening only. Accepted means eligible under these rules, not certified scientific validity.'}


def export_results(database, output_dir, report):
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    target = output_dir / report['run_id']
    # Publish a complete new directory, never a partially written set of CSVs.
    with tempfile.TemporaryDirectory(prefix='.cleaning-', dir=output_dir) as temporary, sqlite3.connect(database) as conn:
        staging = Path(temporary)
        conn.row_factory = sqlite3.Row
        for filename, query in [
            ('quality_results.csv', '''SELECT q.*, d.pm25,d.unit,d.observed_count,d.expected_count,d.percent_coverage,d.source_batch_id,d.source_row_number
               FROM measurement_quality q JOIN daily_measurements d USING(sensor_id,date_local) WHERE run_id=? ORDER BY sensor_id,date_local'''),
            ('analysis_ready.csv', 'SELECT * FROM analysis_measurements WHERE run_id=? ORDER BY sensor_id,date_local')]:
            cursor = conn.execute(query, (report['run_id'],))
            with (staging / filename).open('w', encoding='utf-8', newline='') as stream:
                writer = csv.writer(stream)
                writer.writerow([c[0] for c in cursor.description])
                writer.writerows(cursor)
        (staging / 'verification.json').write_text(json.dumps(report, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
        if target.exists():
            for filename in ('quality_results.csv', 'analysis_ready.csv'):
                require((target / filename).read_bytes() == (staging / filename).read_bytes(), 'Existing export differs; no automatic overwrite')
            original = json.loads((target / 'verification.json').read_text(encoding='utf-8'))
            repeated = dict(report)
            original.pop('repeat_run', None)
            repeated.pop('repeat_run', None)
            require(original == repeated, 'Existing report differs; no automatic overwrite')
        else:
            staging.rename(target)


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
