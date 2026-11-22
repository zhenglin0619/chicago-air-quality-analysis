"""Read-only, independently checked descriptive analysis of the agreed winter sample."""

import argparse
import csv
import hashlib
import html
import json
import sqlite3
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from verify_basic_analysis import verify_exports, select_run
from verify_cleaning import verify
from station_comparison import correlations, plot_comparisons, findings as comparison_findings

STATIONS = [(2933, 'CHI_COM'), (2070, 'ALSIP'), (2934, 'CHI_SP'),
            (3277, 'Cicero Liberty'), (2087664, 'SCHILPRK')]
COLORS = ['#167D9A', '#D47426', '#7B5BA7', '#2A8560', '#B6496B']
SQL_DIR = Path(__file__).resolve().parents[1] / 'sql/basic_analysis'
PERIOD_LABEL = 'December 1, 2025 - February 28, 2026 | America/Chicago'


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def export_query(conn, filename, target, predicate=None):
    cursor = conn.execute((SQL_DIR / filename).read_text(encoding='utf-8'))
    fields = [c[0] for c in cursor.description]
    rows = [dict(zip(fields, row)) for row in cursor]
    if predicate:
        rows = [r for r in rows if predicate(r)]
    with target.open('w', encoding='utf-8-sig', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def read_exports(directory):
    return {name: pd.read_csv(directory / f'{name}.csv') for name in
            ('daily_values', 'station_summary', 'monthly_summary', 'date_summary')}


def plot_figures(output, tables):
    daily, summary, monthly = (tables[n] for n in ('daily_values', 'station_summary', 'monthly_summary'))
    plt.rcParams.update({'font.family': 'DejaVu Sans', 'font.size': 11,
                         'axes.spines.top': False, 'axes.spines.right': False,
                         'axes.titleweight': 'bold', 'savefig.facecolor': 'white'})
    checks = []
    def save(fig, name):
        fig.savefig(output / f'{name}.png', dpi=160, bbox_inches='tight')
        fig.savefig(output / f'{name}.svg', bbox_inches='tight')
        plt.close(fig)

    fig, axes = plt.subplots(5, 1, figsize=(11, 10), sharex=True, sharey=True)
    fig.suptitle('Daily PM2.5 at five Chicago-area monitors', x=.09, ha='left', fontsize=19, y=.985)
    fig.text(.09, .95, PERIOD_LABEL, color='#555555')
    ymax = float(daily.pm25.max())*1.12
    for ax, (sid, name), color in zip(axes, STATIONS, COLORS):
        rows = daily[daily.sensor_id == sid].sort_values('date_local')
        dates = pd.to_datetime(rows.date_local)
        line, = ax.plot(dates, rows.pm25, color=color, linewidth=1.65)
        np.testing.assert_allclose(line.get_ydata(), rows.pm25.to_numpy(), rtol=0, atol=0)
        np.testing.assert_array_equal(line.get_xdata(), dates.to_numpy())
        partial = rows.percent_coverage < 100
        ax.scatter(dates[partial], rows.loc[partial, 'pm25'], s=24,
                   facecolors='white', edgecolors=color, zorder=3)
        ax.text(.01, .86, f'{name} | n={len(rows)}', transform=ax.transAxes,
                color=color, weight='bold', bbox={'facecolor': 'white', 'edgecolor': 'none', 'alpha': .85})
        ax.set_ylim(0, ymax)
        ax.grid(axis='y', alpha=.18)
        checks.append({'chart': 'daily_timeseries', 'station': name, 'dates_and_values_matched': len(rows)})
    axes[-1].xaxis.set_major_locator(mdates.WeekdayLocator(byweekday=mdates.MO, interval=2))
    axes[-1].xaxis.set_major_formatter(mdates.DateFormatter('%b %d'))
    axes[-1].set_xlim(pd.Timestamp('2025-12-01'), pd.Timestamp('2026-02-28'))
    axes[-1].set_xlabel('Local date')
    fig.supylabel('Daily mean PM2.5 (µg/m³)', x=.015)
    fig.text(.09, .02, 'Shared vertical scale. Hollow markers: coverage below 100%; all retained days pass the selected 75% quality policy.', fontsize=9)
    fig.subplots_adjust(left=.09, right=.98, top=.915, bottom=.09, hspace=.15)
    save(fig, 'daily_timeseries')

    values = [daily[daily.sensor_id == sid].sort_values('date_local').pm25.to_numpy() for sid, _ in STATIONS]
    fig, ax = plt.subplots(figsize=(11, 6))
    boxes = ax.boxplot(values, tick_labels=[name for _, name in STATIONS], patch_artist=True,
                       widths=.48, showfliers=False, medianprops={'color': '#172A3A', 'linewidth': 2})
    for i, ((sid, name), color, group) in enumerate(zip(STATIONS, COLORS, values)):
        boxes['boxes'][i].set(facecolor=color, alpha=.3, edgecolor=color)
        # Fixed offsets avoid random differences between repeated renders.
        offsets = np.linspace(-.16, .16, len(group))
        points = ax.scatter(i+1+offsets, group, s=16, color=color, alpha=.55, zorder=3)
        np.testing.assert_allclose(points.get_offsets()[:, 1], group, rtol=0, atol=0)
        reference = summary.loc[summary.sensor_id == sid, 'median_pm25'].iloc[0]
        np.testing.assert_allclose(boxes['medians'][i].get_ydata(), reference, rtol=1e-12)
        checks.append({'chart': 'station_distribution', 'station': name,
                       'points': len(group), 'median_matched_to_sql': float(reference)})
    ax.set(title='Daily concentration distributions | 90 days per station', ylabel='Daily mean PM2.5 (µg/m³)')
    ax.set_ylim(bottom=0)
    ax.grid(axis='y', alpha=.18)
    fig.text(.09, .02, 'Each dot is a day. Box: 25th-75th percentiles; line: median; whiskers: extreme values within 1.5 × IQR. All values shown.', fontsize=9)
    fig.text(.09, .945, PERIOD_LABEL, fontsize=10, color='#555555')
    fig.subplots_adjust(left=.09, right=.98, top=.86, bottom=.13)
    save(fig, 'station_distribution')

    fig, ax = plt.subplots(figsize=(11, 6))
    months = ['2025-12', '2026-01', '2026-02']
    for i, ((sid, name), color) in enumerate(zip(STATIONS, COLORS)):
        rows = monthly[monthly.sensor_id == sid].set_index('period').loc[months]
        bars = ax.bar(np.arange(3)+(i-2)*.155, rows.mean_pm25, width=.145, color=color, label=name)
        np.testing.assert_allclose([b.get_height() for b in bars], rows.mean_pm25, rtol=0, atol=0)
        checks.append({'chart': 'monthly_means', 'station': name, 'bar_heights_matched': 3})
    ax.set_xticks(np.arange(3), ['Dec 2025\n31 days / station', 'Jan 2026\n31 days / station', 'Feb 2026\n28 days / station'])
    ax.set(title='Monthly mean PM2.5 by station', ylabel='Mean of daily PM2.5 (µg/m³)')
    ax.set_ylim(bottom=0)
    ax.legend(ncol=3, frameon=False, loc='upper left')
    ax.margins(y=.25)
    ax.grid(axis='y', alpha=.18)
    ax.set_axisbelow(True)
    fig.text(.09, .02, 'Equal weight per observed day within each station-month. Descriptive means; no uncertainty intervals or significance tests.', fontsize=9)
    fig.text(.09, .945, PERIOD_LABEL, fontsize=10, color='#555555')
    fig.subplots_adjust(left=.09, right=.98, top=.86, bottom=.16)
    save(fig, 'monthly_means')
    return checks


def write_report(output, tables, verification):
    overall = tables['station_summary'].sort_values('mean_pm25', ascending=False)
    monthly = tables['monthly_summary']
    dates = tables['date_summary']
    high, low = overall.iloc[0], overall.iloc[-1]
    peak = dates.sort_values(['five_station_mean', 'date_local'], ascending=[False, True]).iloc[0]
    peak_rows = tables['daily_values'][tables['daily_values'].date_local == peak.date_local]
    paragraphs = [
        'This first-stage descriptive analysis uses five monitors and 90 local dates, with 450 accepted station-days. '
        'The 75% coverage rule is combined with all existing source, flag, concentration, unit and time-boundary checks. '
        'All selected records passed those checks; this is not regulatory certification.',
        f'{high.location_name} has the highest three-month daily mean ({high.mean_pm25:.2f} µg/m³); '
        f'{low.location_name} has the lowest ({low.mean_pm25:.2f} µg/m³). '
        f'The difference is {high.mean_pm25-low.mean_pm25:.2f} µg/m³. '
        'The median and distribution plot show whether a mean is influenced by higher-value days; neither a ranking nor a maximum explains a pollution source.',
    ]
    for month in sorted(monthly.period.unique()):
        rows = monthly[monthly.period == month].sort_values('mean_pm25', ascending=False)
        paragraphs.append(f'In {month}, station monthly means range from {rows.iloc[-1].mean_pm25:.2f} '
                          f'({rows.iloc[-1].location_name}) to {rows.iloc[0].mean_pm25:.2f} µg/m³ '
                          f'({rows.iloc[0].location_name}); each station contributes {int(rows.iloc[0].n_days)} days.')
    month_grid = monthly.pivot(index='sensor_id', columns='period', values='mean_pm25')
    if ((month_grid['2026-01'] < month_grid['2025-12']) &
            (month_grid['2026-01'] < month_grid['2026-02'])).all():
        paragraphs.append('All five stations have a lower monthly mean in January than in both December and February. '
                          'This shared monthly pattern describes this sample only; it does not establish a recurring seasonal cycle.')
    if (overall.mean_pm25 > overall.median_pm25).all():
        median_order = overall.sort_values('median_pm25')
        paragraphs.append('Every station has a mean above its median, consistent with the upper tails visible in the distribution plot. '
                          f'{median_order.iloc[-1].location_name} has the highest median and {median_order.iloc[0].location_name} the lowest median in this sample. '
                          'The difference in typical levels is therefore visible beyond the single largest observation.')
    paragraphs.append(f'The largest equally weighted five-monitor daily mean occurs on {peak.date_local}: '
                      f'{peak.five_station_mean:.2f} µg/m³. The five station values span '
                      f'{peak.min_station_pm25:.2f}-{peak.max_station_pm25:.2f} µg/m³. '
                      'This date is selected by a stated numeric rule, not a visual choice. '
                      'It is a candidate for later examination, not evidence of a common pollution source or a citywide average.')
    partial_detail = '; '.join(f'{count} with {ratio} reported observations'
                              for ratio, count in verification['partial_observation_counts'].items())
    paragraphs.append(f'The minimum reported coverage is {verification["minimum_reported_coverage_pct"]:.0f}%. '
                      f'{verification["partial_days"]} retained station-days have partial coverage: {partial_detail}. '
                      'This phase does not compare findings with the 100% policy, so sensitivity to that policy is not established.')
    limitations = ('These are five Chicago-area monitors over one winter period, not a representative citywide or annual sample. '
                   'The 450 station-days cover only 90 aligned dates and are not 450 independent time observations. '
                   'Monthly differences do not establish seasonality. Daily values can hide short peaks. '
                   'Correlations are descriptive: adjacent days may be dependent, and shared timing does not identify a source. '
                   'No significance tests, causal attribution or forecasting are performed. Selected extreme dates are not representative days.')
    extra_paragraphs, corr, events = comparison_findings(output)
    paragraphs.extend(extra_paragraphs)
    columns = ['location_name', 'n_days', 'mean_pm25', 'median_pm25', 'min_pm25', 'max_pm25', 'partial_days']
    display = overall[columns]
    readable = {'location_name':'Station', 'n_days':'Days', 'mean_pm25':'Mean',
                'median_pm25':'Median', 'min_pm25':'Minimum', 'max_pm25':'Maximum',
                'partial_days':'Partial-coverage days', 'period':'Month', 'date_local':'Local date',
                'pm25':'PM2.5', 'percent_coverage':'Coverage (%)', 'station_a':'Station A',
                'station_b':'Station B', 'n_dates':'Paired days',
                'n_consecutive_changes':'Paired changes', 'pearson_levels':'Daily Pearson',
                'spearman_levels':'Daily Spearman', 'pearson_changes':'Change Pearson',
                'baseline_median':'Other-day median', 'difference_from_baseline':'Difference',
                'ratio_to_baseline':'Ratio to median'}
    md = '# Winter PM2.5 exploratory analysis\n\n' + '\n\n'.join(paragraphs)
    md += '\n\n## Station statistics\n\n| ' + ' | '.join(columns) + ' |\n|' + '|'.join(['---']*len(columns)) + '|\n'
    for row in display.itertuples(index=False, name=None):
        md += '| ' + ' | '.join(f'{v:.2f}' if isinstance(v, float) else str(v) for v in row) + ' |\n'
    md += '\n## Verification\n\nAll 450 source records, 20 station/period groups and 90 aligned dates were independently checked. '
    md += 'Source CSV statistics were calculated with Decimal and Python statistics, independently of SQL aggregation. '
    md += 'All five figures use verified exports; line values, medians, bars, correlation matrices and event baselines were checked. '
    md += 'All 900 paired date rows, 30 correlation coefficients and ten selected-date rows were independently verified. '
    md += 'See verification.json and provenance.json for the actual run evidence.\n\n## Limitations\n\n' + limitations
    md += '\n\n## Readiness\n\nThe scoped descriptive questions now have numerical results, figures and independent checks. '
    md += 'The course project still needs a DAG and final presentation. Any source or weather explanation needs additional evidence.\n'
    (output / 'findings.md').write_text(md, encoding='utf-8')
    sections = ''.join(f'<p>{html.escape(p)}</p>' for p in paragraphs)
    figures = ''.join(f'<figure><img src="{name}.png" alt="{label}"><figcaption>{label}</figcaption></figure>' for name, label in
                      [('daily_timeseries', 'Daily time series: shared scale and aligned local dates'),
                       ('station_distribution', 'Observed distributions: every retained daily value is shown'),
                       ('monthly_means', 'Monthly averages: 31, 31 and 28 daily observations per station'),
                       ('station_correlations', 'Concentration levels versus consecutive-day changes; color scale fixed from -1 to +1'),
                       ('selected_dates', 'Rule-selected dates compared with each station\'s median of the other 89 days')])
    page = '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
    page += '<title>Winter PM2.5 | Basic analysis</title><style>body{font:16px/1.65 system-ui,sans-serif;color:#193144;background:#f4f7f9;margin:0}main{max-width:1120px;margin:auto;padding:36px 24px;background:white}h1{font-size:32px;line-height:1.2}h2{margin-top:36px}p{max-width:1000px}img{width:100%;height:auto}figure{margin:32px 0}figcaption{color:#526774;font-size:14px}table{border-collapse:collapse;width:100%;font-size:14px}td,th{padding:9px;border-bottom:1px solid #dbe3e8;text-align:right}th:first-child,td:first-child{text-align:left}.scroll{overflow:auto}.tag{color:#167D9A;font-weight:700}</style><main>'
    page += '<div class="tag">75% COVERAGE POLICY · DESCRIPTIVE ANALYSIS</div><h1>PM2.5 across five Chicago-area monitors</h1>'
    brief = [f'{high.location_name} has the highest mean ({high.mean_pm25:.2f} µg/m³); {low.location_name} has the lowest ({low.mean_pm25:.2f} µg/m³).',
             'All five station means are lower in January than in December and February.' if
             ((month_grid['2026-01'] < month_grid['2025-12']) & (month_grid['2026-01'] < month_grid['2026-02'])).all()
             else 'Monthly patterns vary between stations; see the month-by-month comparison.',
             f'Daily Pearson correlations span {corr.pearson_levels.min():.3f}-{corr.pearson_levels.max():.3f}; '
             f'correlations of day-to-day changes span {corr.pearson_changes.min():.3f}-{corr.pearson_changes.max():.3f}.',
             ('Both date-selection rules identify the same day: ' if events.date_local.nunique() == 1 else
              'The two date-selection rules identify these dates: ')+', '.join(sorted(events.date_local.unique()))+'.',
             'These results describe this sample. They do not identify pollution causes or establish citywide or annual conditions.']
    page += f'<p>{PERIOD_LABEL}</p><p><a href="#findings">Findings</a> · <a href="#figures">Figures</a> · <a href="#details">Detailed tables</a> · <a href="#verification">Verification</a></p><h2 id="findings">At a glance</h2><ul>'
    page += ''.join('<li>'+html.escape(p)+'</li>' for p in brief)+'</ul><details><summary>Read detailed findings and interpretation</summary>'+sections+'</details><h2>Station statistics</h2><p>Concentrations in µg/m³.</p><div class="scroll">'
    page += display.rename(columns=readable).to_html(index=False, float_format=lambda v: f'{v:.2f}', border=0)+'</div>'
    page += '<h2 id="figures">Figures</h2>'+figures+'<h2 id="details">Monthly statistics</h2><div class="scroll">'
    page += monthly[['location_name', 'period', 'n_days', 'mean_pm25', 'median_pm25', 'max_pm25']].rename(columns=readable).to_html(index=False, float_format=lambda v: f'{v:.2f}', border=0)+'</div>'
    page += '<h2>Highest five-monitor mean date</h2><div class="scroll">'+peak_rows[['location_name', 'date_local', 'pm25', 'percent_coverage']].rename(columns=readable).to_html(index=False, border=0)+'</div>'
    page += '<h2>Pairwise associations</h2><p>Pearson: linear association. Spearman: association of ranks, with ties assigned average ranks. Changes: today minus yesterday. Coefficients are descriptive, without p-values.</p><div class="scroll">'
    page += corr.drop(columns=['sensor_a','sensor_b']).rename(columns=readable).to_html(index=False,float_format=lambda v:f'{v:.3f}',border=0)+'</div>'
    page += '<h2>Selected dates versus typical station levels</h2><p>Baseline: median of the other 89 days for the same station. Difference is in µg/m³; ratio is dimensionless. Selection: highest five-monitor mean and largest max-minus-min gap, earliest date for ties.</p><div class="scroll">'
    page += events.drop_duplicates(['sensor_id','date_local'])[['location_name','date_local','pm25','percent_coverage','baseline_median','difference_from_baseline','ratio_to_baseline']].rename(columns=readable).to_html(index=False,float_format=lambda v:f'{v:.2f}',border=0)+'</div>'
    page += '<h2 id="verification">Verification</h2><p>450 raw/source/database records, 20 summary groups, 90 aligned dates, 900 paired rows, 30 correlation coefficients and ten selected-date rows cross-checked. '
    page += 'Charts use the verified exports. Database and snapshot file hashes remain unchanged.</p>'
    page += '<h2>Limitations</h2><p>'+html.escape(limitations)+'</p>'
    page += '<p>Data: OpenAQ / AirNow. Original provider metadata and licensing are retained in the project snapshot.</p>'
    page += '<p><a href="station_summary.csv">Station CSV</a> · <a href="monthly_summary.csv">Monthly CSV</a> · <a href="daily_values.csv">Daily CSV</a> · <a href="correlations.csv">Correlation CSV</a> · <a href="event_comparison.csv">Selected dates CSV</a> · <a href="verification.json">Verification</a> · <a href="provenance.json">Provenance</a></p></main></html>'
    (output / 'report.html').write_text(page, encoding='utf-8')


def run(database, snapshot, run_id, output):
    database, snapshot, output = Path(database).resolve(), Path(snapshot).resolve(), Path(output).resolve()
    if output.exists():
        raise ValueError('Output already exists; choose a new directory to preserve earlier results')
    source_paths = [database] + sorted(p for p in snapshot.rglob('*') if p.is_file())
    before = {str(p): digest(p) for p in source_paths}
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.basic-analysis-', dir=output.parent) as temp:
        staging = Path(temp)
        with sqlite3.connect(database.as_uri()+'?mode=ro', uri=True) as conn:
            run_id = select_run(conn, run_id)
            evidence = verify(conn, snapshot, run_id)
            if evidence['policy']['min_coverage'] != 75:
                raise ValueError('Select the agreed 75% cleaning run, not a comparison run')
            conn.execute('CREATE TEMP TABLE analysis_parameters (run_id TEXT NOT NULL)')
            conn.execute('INSERT INTO analysis_parameters VALUES (?)', (run_id,))
            conn.executescript((SQL_DIR / 'scope.sql').read_text(encoding='utf-8'))
            conn.execute('PRAGMA query_only=ON')
            export_query(conn, 'daily.sql', staging / 'daily_values.csv')
            export_query(conn, 'summary.sql', staging / 'station_summary.csv', lambda r: r['period'] == 'ALL')
            export_query(conn, 'summary.sql', staging / 'monthly_summary.csv', lambda r: r['period'] != 'ALL')
            export_query(conn, 'dates.sql', staging / 'date_summary.csv')
            export_query(conn, 'pairs.sql', staging / 'paired_daily.csv')
            export_query(conn, 'events.sql', staging / 'event_comparison.csv')
            correlations(pd.read_csv(staging / 'paired_daily.csv')).to_csv(
                staging / 'correlations.csv', index=False, encoding='utf-8-sig')
            verification = verify_exports(conn, snapshot, run_id, staging)
        tables = read_exports(staging)
        verification['plot_checks'] = plot_figures(staging, tables)
        verification['plot_checks'].extend(plot_comparisons(staging, STATIONS, COLORS))
        # Provide concrete source row pointers for the first date and each station maximum.
        examples = []
        for sid, _ in STATIONS:
            rows = tables['daily_values'][tables['daily_values'].sensor_id == sid]
            examples.extend([rows.iloc[0], rows.loc[rows.pm25.idxmax()]])
        pd.DataFrame(examples).drop_duplicates(['sensor_id', 'date_local']).to_csv(
            staging / 'trace_examples.csv', index=False, encoding='utf-8-sig')
        if before != {str(p): digest(p) for p in source_paths}:
            raise ValueError('An input file changed during analysis')
        verification['database_and_snapshot_unchanged'] = True
        write_report(staging, tables, verification)
        (staging / 'verification.json').write_text(json.dumps(verification, indent=2)+'\n', encoding='utf-8')
        code = [Path(__file__), Path(__file__).with_name('verify_basic_analysis.py'),
                Path(__file__).with_name('verify_cleaning.py'), Path(__file__).with_name('station_comparison.py')] + sorted(SQL_DIR.glob('*.sql'))
        provenance = {'run_id': run_id, 'created_utc': datetime.now(timezone.utc).isoformat(),
                      'scope': evidence['scope'], 'policy': evidence['policy'],
                      'database_sha256': digest(database),
                      'snapshot_sha256': {str(p.relative_to(snapshot)): digest(p) for p in source_paths[1:]},
                      'code_sha256': {str(p.relative_to(SQL_DIR.parents[1])): digest(p) for p in code},
                      'versions': {'python_sqlite': sqlite3.sqlite_version, 'pandas': pd.__version__,
                                   'numpy': np.__version__, 'matplotlib': matplotlib.__version__},
                      'output_sha256': {p.name: digest(p) for p in sorted(staging.iterdir()) if p.is_file()},
                      'figure_sources': {'daily_timeseries': 'daily_values.csv',
                                         'station_distribution': 'daily_values.csv',
                                         'monthly_means': 'monthly_summary.csv',
                                         'station_correlations': 'correlations.csv',
                                         'selected_dates': 'event_comparison.csv'}}
        (staging / 'provenance.json').write_text(json.dumps(provenance, indent=2)+'\n', encoding='utf-8')
        staging.rename(output)
    return verification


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
