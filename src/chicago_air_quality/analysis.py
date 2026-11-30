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
import matplotlib.colors
import matplotlib.ticker
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from chicago_air_quality.verification.analysis import verify_exports, select_run
from chicago_air_quality.verification.cleaning import verify
from chicago_air_quality.station_comparison import correlations, plot_comparisons, findings as comparison_findings
from chicago_air_quality import figure_style as style

STATIONS = [(2933, 'CHI_COM'), (2070, 'ALSIP'), (2934, 'CHI_SP'),
            (3277, 'Cicero Liberty'), (2087664, 'SCHILPRK')]
COLORS = style.STATION_COLORS
SQL_DIR = Path(__file__).resolve().parent / 'sql/basic_analysis'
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


def label_positions(values, min_gap):
    """Spread label y-positions apart by at least ``min_gap`` while staying near their values."""
    order = np.argsort(values)
    placed = np.asarray(values, dtype=float)[order].copy()
    for _ in range(50):
        moved = False
        for k in range(1, len(placed)):
            overlap = min_gap - (placed[k] - placed[k-1])
            if overlap > 1e-9:
                placed[k-1] -= overlap/2
                placed[k] += overlap/2
                moved = True
        if not moved:
            break
    result = np.empty_like(placed)
    result[order] = placed
    return result


def peak_date(dates):
    return dates.sort_values(['five_station_mean', 'date_local'], ascending=[False, True]).iloc[0].date_local


def plot_figures(output, tables, stations_meta=None):
    daily, summary, monthly = (tables[n] for n in ('daily_values', 'station_summary', 'monthly_summary'))
    style.apply_style()
    checks = []
    names = [name for _, name in STATIONS]
    peak = pd.Timestamp(peak_date(tables['date_summary']))
    first, last = pd.Timestamp('2025-12-01'), pd.Timestamp('2026-02-28')
    guideline = style.WHO_24H_GUIDELINE

    # 1. Daily time series: one panel per station, shared scale, guideline and peak date marked.
    fig = style.new_figure(11, 10.6, 'Daily PM2.5 rose and fell together at all five monitors',
                           f'Daily mean PM2.5 (µg/m³) · {style.PERIOD_LABEL}',
                           f'Shared vertical scale. Dashed line: WHO 2021 24-hour guideline ({guideline} µg/m³), shown for context only, '
                           'not a compliance test. Hollow markers: retained days with coverage below 100%.',
                           top_in=1.05, bottom_in=.95, left_in=.75, right_in=.35)
    axes = fig.subplots(5, 1, sharex=True, sharey=True, gridspec_kw={'hspace': .28})
    ymax = float(np.ceil(daily.pm25.max()/5)*5 + 2)
    for k, (ax, (sid, name), color) in enumerate(zip(axes, STATIONS, COLORS)):
        rows = daily[daily.sensor_id == sid].sort_values('date_local')
        dates = pd.to_datetime(rows.date_local)
        ax.axvspan(peak - pd.Timedelta(hours=12), peak + pd.Timedelta(hours=12), color=style.GRID, lw=0, zorder=0)
        ax.axhline(guideline, color=style.INK_MUTED, lw=.9, ls=(0, (4, 3)), zorder=1)
        line, = ax.plot(dates, rows.pm25, color=color, linewidth=1.8, zorder=3, solid_joinstyle='round')
        np.testing.assert_allclose(line.get_ydata(), rows.pm25.to_numpy(), rtol=0, atol=0)
        np.testing.assert_array_equal(line.get_xdata(), dates.to_numpy())
        partial = rows.percent_coverage < 100
        ax.scatter(dates[partial], rows.loc[partial, 'pm25'], s=26, facecolors='white',
                   edgecolors=color, linewidths=1.4, zorder=4)
        above = int((rows.pm25 > guideline).sum())
        ax.set_title(name, loc='left', fontsize=11, pad=4)
        ax.text(1, 1.02, f'mean {rows.pm25.mean():.1f} · {above} of {len(rows)} days above {guideline}',
                transform=ax.transAxes, ha='right', va='bottom', fontsize=9, color=style.INK_SECONDARY)
        ax.set_ylim(0, ymax)
        ax.set_yticks([0, 10, 20, 30])
        style.recessive_grid(ax)
        checks.append({'chart': 'daily_timeseries', 'station': name, 'dates_and_values_matched': len(rows),
                       'days_above_who_24h_guideline': above})
    axes[0].annotate(f'{peak:%b %d}: highest five-monitor mean', xy=(peak, ymax*.97),
                     xytext=(-6, 0), textcoords='offset points', ha='right', va='top', fontsize=8.8,
                     color=style.INK_SECONDARY)
    axes[-1].xaxis.set_major_locator(mdates.MonthLocator())
    axes[-1].xaxis.set_minor_locator(mdates.WeekdayLocator(byweekday=mdates.MO))
    axes[-1].xaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(style.short_date))
    axes[-1].set_xlim(first - pd.Timedelta(days=.5), last + pd.Timedelta(days=.5))
    style.save(fig, output, 'daily_timeseries')

    # 2. Station × date heatmap: the shared episodes read as vertical stripes.
    fig = style.new_figure(11, 4.7, 'High-PM2.5 days were shared across monitors',
                           f'Daily mean PM2.5 (µg/m³) by monitor and date · {style.PERIOD_LABEL}',
                           'Each cell is one accepted station-day; no values are filled or interpolated. '
                           'Darker = higher concentration.', top_in=1.25, bottom_in=1.15, left_in=1.35, right_in=.35)
    ax = fig.subplots()
    grid = daily.pivot(index='sensor_id', columns='date_local', values='pm25').loc[[s for s, _ in STATIONS]]
    cmap = matplotlib.colors.LinearSegmentedColormap.from_list('pm25', style.SEQUENTIAL)
    vmax = float(np.ceil(daily.pm25.max()/5)*5)
    x0, x1 = mdates.date2num(first - pd.Timedelta(hours=12)), mdates.date2num(last + pd.Timedelta(hours=12))
    image = ax.imshow(grid.to_numpy(), aspect='auto', cmap=cmap, vmin=0, vmax=vmax,
                      extent=[x0, x1, len(STATIONS) - .5, -.5], interpolation='nearest')
    np.testing.assert_allclose(image.get_array(), grid.to_numpy(), rtol=0, atol=0)
    assert list(grid.columns) == sorted(daily.date_local.unique()) and grid.shape == (5, 90)
    for y in np.arange(.5, len(STATIONS) - .5):
        ax.axhline(y, color='white', lw=2)
    ax.set_yticks(range(len(STATIONS)), names)
    ax.xaxis_date()
    ax.xaxis.set_major_locator(mdates.MonthLocator())
    ax.xaxis.set_minor_locator(mdates.WeekdayLocator(byweekday=mdates.MO))
    ax.xaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(style.short_date))
    ax.tick_params(axis='y', length=0)
    for side in ('left', 'bottom'):
        ax.spines[side].set_visible(False)
    ax.annotate(f'{style.short_date(peak)}\nhighest five-monitor mean', xy=(mdates.date2num(peak), len(STATIONS) - .45),
                xytext=(0, -24), textcoords='offset points', ha='center', va='top', fontsize=8.8,
                color=style.INK_SECONDARY, linespacing=1.2, annotation_clip=False,
                arrowprops={'arrowstyle': '-|>', 'color': style.EMPHASIS, 'lw': 1.1, 'shrinkA': 0, 'shrinkB': 1})
    cax = fig.add_axes([1 - (.35 + 2.6)/11, 1 - .98/4.7, 2.6/11, .1/4.7])
    fig.text(1 - (.35 + 2.7)/11, 1 - .93/4.7, 'µg/m³', ha='right', va='center', fontsize=8.5, color=style.INK_SECONDARY)
    bar = fig.colorbar(image, cax=cax, orientation='horizontal')
    bar.outline.set_visible(False)
    bar.ax.tick_params(labelsize=8.5, length=0)
    bar.set_ticks([0, 10, 20, 30])
    checks.append({'chart': 'daily_heatmap', 'cells_matched': int(grid.size)})
    style.save(fig, output, 'daily_heatmap')

    # 3. Distributions: every day as a dot, box summary, median labeled.
    values = [daily[daily.sensor_id == sid].sort_values('date_local').pm25.to_numpy() for sid, _ in STATIONS]
    fig = style.new_figure(11, 6.2, 'SCHILPRK ran highest and ALSIP lowest on a typical day'
                           if summary.sort_values('median_pm25').location_name.tolist()[::4] == ['ALSIP', 'SCHILPRK']
                           else 'Daily PM2.5 distributions by monitor',
                           f'Daily mean PM2.5 (µg/m³), 90 days per monitor · {style.PERIOD_LABEL}',
                           'Each dot is one day. Box: 25th–75th percentile; dark line: median; whiskers reach the most extreme '
                           'day within 1.5 × IQR. Dashed line: WHO 2021 24-hour guideline. All values shown.',
                           top_in=1.0, bottom_in=.9)
    ax = fig.subplots()
    boxes = ax.boxplot(values, tick_labels=names, patch_artist=True, widths=.5, showfliers=False,
                       medianprops={'color': style.EMPHASIS, 'linewidth': 2.2},
                       whiskerprops={'color': style.INK_MUTED, 'linewidth': 1},
                       capprops={'color': style.INK_MUTED, 'linewidth': 1})
    ax.axhline(guideline, color=style.INK_MUTED, lw=.9, ls=(0, (4, 3)), zorder=1)
    ax.text(5.62, guideline, f'WHO 24-h\nguideline {guideline}', va='center', ha='left', fontsize=8.5,
            color=style.INK_SECONDARY)
    for i, ((sid, name), color, group) in enumerate(zip(STATIONS, COLORS, values)):
        boxes['boxes'][i].set(facecolor=matplotlib.colors.to_rgba(color, .16), edgecolor=color, linewidth=1.2)
        # Deterministic low-discrepancy jitter: spreads dots without tying x-position to date order.
        offsets = ((np.arange(len(group)) * 0.6180339887) % 1 - .5) * .34
        points = ax.scatter(i+1+offsets, group, s=15, color=color, alpha=.7, linewidths=0, zorder=3)
        np.testing.assert_allclose(points.get_offsets()[:, 1], group, rtol=0, atol=0)
        reference = summary.loc[summary.sensor_id == sid, 'median_pm25'].iloc[0]
        np.testing.assert_allclose(boxes['medians'][i].get_ydata(), reference, rtol=1e-12)
        ax.text(i+1.29, reference, f'{reference:.1f}', va='center', fontsize=9, weight='bold', color=style.INK)
        checks.append({'chart': 'station_distribution', 'station': name,
                       'points': len(group), 'median_matched_to_sql': float(reference)})
    ax.set_xlim(.5, 6.2)
    ax.set_ylim(0, float(np.ceil(daily.pm25.max()/5)*5))
    ax.set_ylabel('Daily mean PM2.5 (µg/m³)')
    ax.tick_params(axis='x', length=0, labelsize=10.5, labelcolor=style.INK)
    style.recessive_grid(ax)
    style.save(fig, output, 'station_distribution')

    # 4. Monthly means as a slope chart: one line per station, direct labels.
    months = ['2025-12', '2026-01', '2026-02']
    grid = monthly.pivot(index='sensor_id', columns='period', values='mean_pm25')
    january_low = bool(((grid['2026-01'] < grid['2025-12']) & (grid['2026-01'] < grid['2026-02'])).all())
    fig = style.new_figure(9, 6.2, 'Every monitor dipped in January' if january_low else 'Monthly mean PM2.5 by monitor',
                           'Mean of daily PM2.5 (µg/m³) per month · 31, 31 and 28 days per monitor',
                           'Equal weight per observed day within each station-month. Describes this one winter only; '
                           'not evidence of a recurring seasonal cycle. No uncertainty intervals.',
                           top_in=1.0, bottom_in=.85, right_in=1.9)
    ax = fig.subplots()
    x = np.arange(3)
    ends = []
    for (sid, name), color in zip(STATIONS, COLORS):
        rows = monthly[monthly.sensor_id == sid].set_index('period').loc[months]
        line, = ax.plot(x, rows.mean_pm25, color=color, lw=2, marker='o', ms=7,
                        markeredgecolor='white', markeredgewidth=1.5, zorder=3)
        np.testing.assert_allclose(line.get_ydata(), rows.mean_pm25, rtol=0, atol=0)
        ends.append(float(rows.mean_pm25.iloc[-1]))
        checks.append({'chart': 'monthly_means', 'station': name, 'points_matched': 3})
    for (sid, name), color, y, value in zip(STATIONS, COLORS, label_positions(ends, .62), ends):
        ax.plot([2.08, 2.16], [value, y], color=color, lw=1, clip_on=False)
        ax.plot(2.2, y, 's', color=color, ms=6, clip_on=False)
        ax.text(2.28, y, f'{name}  {value:.1f}', va='center', fontsize=9.5, color=style.INK, clip_on=False)
    ax.set_xticks(x, ['Dec 2025', 'Jan 2026', 'Feb 2026'])
    ax.set_xlim(-.15, 2.08)
    ax.set_ylim(0, float(np.ceil(monthly.mean_pm25.max()/2)*2 + 1))
    ax.set_ylabel('Monthly mean PM2.5 (µg/m³)')
    ax.tick_params(axis='x', length=0, labelsize=10.5, labelcolor=style.INK)
    style.recessive_grid(ax)
    style.save(fig, output, 'monthly_means')

    # 5. Station map: relative locations, without a basemap (no external tiles needed offline).
    if stations_meta is not None:
        meta = stations_meta.set_index('sensor_id').loc[[s for s, _ in STATIONS]]
        lat0 = float(meta.latitude.mean())
        kx, ky = 111.32*np.cos(np.radians(lat0)), 110.57  # km per degree lon / lat
        east = (meta.longitude - meta.longitude.mean()) * kx
        north = (meta.latitude - lat0) * ky
        means = summary.set_index('sensor_id').loc[meta.index, 'mean_pm25']
        fig = style.new_figure(7.6, 8.4, 'Where the five monitors are',
                               'Monitor locations (equal-distance projection) · label: winter mean PM2.5 (µg/m³)',
                               'No basemap drawn; Lake Michigan lies east of every monitor. '
                               'Coordinates: OpenAQ station metadata.',
                               top_in=1.0, bottom_in=.7, left_in=.5, right_in=.5)
        ax = fig.subplots()
        dots = ax.scatter(east, north, s=150, c=COLORS, edgecolors='white', linewidths=2, zorder=3)
        np.testing.assert_allclose(dots.get_offsets(), np.column_stack([east, north]), rtol=0, atol=0)
        for (sid, name), e, n, m in zip(STATIONS, east, north, means):
            ax.annotate(f'{name}\nmean {m:.1f}', (e, n), xytext=(11, 0), textcoords='offset points',
                        va='center', fontsize=9.5, color=style.INK, linespacing=1.3)
        ax.set_aspect('equal')
        pad = 4
        ax.set_xlim(east.min() - pad, east.max() + pad*2.6)
        ax.set_ylim(north.min() - pad, north.max() + pad)
        ax.set_xticks([])
        ax.set_yticks([])
        for spine in ax.spines.values():
            spine.set_visible(True)
            spine.set_color(style.GRID)
        sx, sy = east.min() - pad + 1, north.min() - pad + 1.2
        ax.plot([sx, sx + 5], [sy, sy], color=style.INK_SECONDARY, lw=2, solid_capstyle='butt')
        ax.text(sx + 2.5, sy + .45, '5 km', ha='center', va='bottom', fontsize=8.8, color=style.INK_SECONDARY)
        nx, ny = east.max() + pad*2.6 - 1.5, north.max() + pad - 3.2
        ax.annotate('N', xy=(nx, ny + 2.2), xytext=(nx, ny), ha='center', va='top', fontsize=9.5,
                    color=style.INK_SECONDARY, arrowprops={'arrowstyle': '-|>', 'color': style.INK_SECONDARY, 'lw': 1})
        checks.append({'chart': 'station_map', 'stations_matched': len(meta)})
        style.save(fig, output, 'station_map')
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
    md += 'All seven figures use verified exports; line values, medians, bars, correlation matrices and event baselines were checked. '
    md += 'All 900 paired date rows, 30 correlation coefficients and ten selected-date rows were independently verified. '
    md += 'See verification.json and provenance.json for the actual run evidence.\n\n## Limitations\n\n' + limitations
    md += '\n\n## Readiness\n\nThe scoped descriptive questions now have numerical results, figures and independent checks. '
    md += 'The project includes an Airflow DAG and a Daily/Hourly dashboard; the final presentation remains to be completed. '
    md += 'Any source or weather explanation needs additional evidence.\n'
    (output / 'findings.md').write_text(md, encoding='utf-8')
    sections = ''.join(f'<p>{html.escape(p)}</p>' for p in paragraphs)
    figures = ''.join(f'<figure><img src="{name}.png" alt="{label}" loading="lazy"><figcaption>{label}</figcaption></figure>' for name, label in
                      [('station_map', 'Monitor locations without a basemap; labels give each winter mean'),
                       ('daily_heatmap', 'Every accepted station-day as one cell: shared high days appear as vertical stripes'),
                       ('daily_timeseries', 'Daily time series on a shared scale, with the WHO 2021 24-hour guideline for context'),
                       ('station_distribution', 'Observed distributions: every retained daily value is shown'),
                       ('monthly_means', 'Monthly averages: 31, 31 and 28 daily observations per station'),
                       ('station_correlations', 'Correlation of daily levels and of day-to-day changes for each pair, ranked; axis zoomed'),
                       ('selected_dates', 'Rule-selected dates compared with each station\'s median of the other 89 days')])
    page = '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
    page += '<title>Winter PM2.5 | Basic analysis</title><style>body{font:16px/1.65 system-ui,sans-serif;color:#193144;background:#f4f7f9;margin:0}main{max-width:1120px;margin:auto;padding:36px 24px;background:white}h1{font-size:32px;line-height:1.2}h2{margin-top:36px}p{max-width:1000px}img{width:100%;height:auto;border:1px solid #e1e0d9;border-radius:6px}figure{margin:32px 0}figcaption{color:#526774;font-size:14px}table{border-collapse:collapse;width:100%;font-size:14px}td,th{padding:9px;border-bottom:1px solid #dbe3e8;text-align:right}th:first-child,td:first-child{text-align:left}.scroll{overflow:auto}.tag{color:#167D9A;font-weight:700}</style><main>'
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
        stations_meta = pd.read_csv(snapshot / 'selected_stations.csv', encoding='utf-8-sig')
        verification['plot_checks'] = plot_figures(staging, tables, stations_meta)
        verification['plot_checks'].extend(plot_comparisons(staging, STATIONS, COLORS, stations_meta))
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
        code = [Path(__file__), Path(__file__).parent / 'verification/analysis.py',
                Path(__file__).parent / 'verification/cleaning.py', Path(__file__).with_name('station_comparison.py'),
                Path(__file__).with_name('figure_style.py')] + sorted(SQL_DIR.glob('*.sql'))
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
                                         'selected_dates': 'event_comparison.csv',
                                         'daily_heatmap': 'daily_values.csv',
                                         'station_map': 'snapshot selected_stations.csv + station_summary.csv'}}
        (staging / 'provenance.json').write_text(json.dumps(provenance, indent=2)+'\n', encoding='utf-8')
        staging.rename(output)
    return verification
