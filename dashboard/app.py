"""Interactive Streamlit dashboard for the winter PM2.5 analysis.

Run from the repository root:
    streamlit run dashboard/app.py

It reads the verified CSV exports (default: the committed docs/results/winter_75 snapshot) and
never writes anything. Filters hide accepted station-days; they do not re-run cleaning.
"""

from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

from chicago_air_quality import dashboard_data as dd
from chicago_air_quality.figure_style import STATION_COLORS, WHO_24H_GUIDELINE

ROOT = Path(__file__).resolve().parents[1]
COLOR = alt.Scale(domain=dd.STATION_ORDER, range=STATION_COLORS)
GUIDE = WHO_24H_GUIDELINE

st.set_page_config(page_title='Chicago PM2.5 dashboard', page_icon='🌫️', layout='wide')


@st.cache_data
def load(results_dir, stations_file):
    return dd.load_daily(results_dir), dd.load_stations(stations_file)


def resolve(text):
    path = Path(text).expanduser()
    return path if path.is_absolute() else ROOT / path


# ---------- Sidebar: data source and filters (one place scopes every chart) ----------
with st.sidebar:
    st.header('Filters')
    with st.expander('Data source', expanded=False):
        results_text = st.text_input('Analysis output folder', str(dd.DEFAULT_RESULTS),
                                     help='Folder with daily_values.csv from scripts/analyze_basic.py, '
                                          'e.g. data/workflow/analysis for your own run.')
        stations_text = st.text_input('Station metadata CSV', str(dd.DEFAULT_STATIONS))
    results_dir, stations_file = resolve(results_text), resolve(stations_text)
    if not (results_dir / 'daily_values.csv').exists() or not stations_file.exists():
        st.error(f'Could not find `daily_values.csv` in `{results_dir}` or the station file `{stations_file}`.')
        st.stop()
    daily_all, stations_all = load(str(results_dir), str(stations_file))

    available = [s for s in dd.STATION_ORDER if s in set(daily_all.location_name)]
    chosen = st.multiselect('Stations', available, default=available)
    first, last = daily_all.date.min().date(), daily_all.date.max().date()
    start, end = st.slider('Date range', min_value=first, max_value=last, value=(first, last),
                           format='MMM D, YYYY')
    min_cov = st.slider('Hide days with hourly coverage below (%)', 75, 100, 75,
                        help='All shown days already passed the 75% cleaning policy. Raising this hides '
                             'partial-coverage days so you can see whether they change a comparison. '
                             'It does not re-run the 100% cleaning policy.')
    st.caption(f'Dashed lines mark the WHO 2021 24-hour guideline ({GUIDE} µg/m³), for context only.')

if not chosen:
    st.info('Select at least one station in the sidebar.')
    st.stop()

daily = dd.filter_daily(daily_all, chosen, start, end, min_cov)
if daily.empty:
    st.warning('No station-days match these filters.')
    st.stop()
hidden = len(daily_all[daily_all.location_name.isin(chosen) & daily_all.date.between(
    pd.Timestamp(start), pd.Timestamp(end))]) - len(daily)

# ---------- Header and headline numbers ----------
st.title('PM2.5 across Chicago-area monitors')
st.caption(f'Daily mean PM2.5 (µg/m³) · {start:%b %d, %Y} – {end:%b %d, %Y} · OpenAQ / AirNow · '
           f'source: `{results_text}`' + (f' · {hidden} partial-coverage days hidden' if hidden else ''))

summary = dd.station_summary(daily, GUIDE)
peak = dd.peak_day(daily)
cols = st.columns(4)
cols[0].metric('Station-days', f'{len(daily):,}', help=f'{len(chosen)} stations × up to '
               f'{daily.date.nunique()} dates')
cols[1].metric('Mean µg/m³', f'{daily.pm25.mean():.1f}', help='Mean of all shown daily values')
cols[2].metric(f'Days > {GUIDE} µg/m³', f'{int((daily.pm25 > GUIDE).sum())}',
               help='Station-days above the WHO 2021 24-hour guideline; context only, not a compliance test.')
cols[3].metric('Peak day', f'{peak:%b %d}' if peak is not None else '—',
               help='Date with the highest mean across the shown stations, among dates where all report.')

tab_trend, tab_compare, tab_corr, tab_day, tab_data = st.tabs(
    ['Trends', 'Compare stations', 'Do they move together?', 'Day explorer', 'Data'])

station_color = alt.Color('location_name:N', scale=COLOR, title='Station',
                          legend=alt.Legend(orient='top'))

# ---------- Trends: map, time series with crosshair, heatmap ----------
with tab_trend:
    left, right = st.columns([1.25, 2.4])
    with left:
        st.subheader('Where the monitors are')
        where = stations_all[stations_all.location_name.isin(chosen)].merge(
            summary[['location_name', 'mean']], on='location_name')
        geo = alt.Chart(where).encode(
            longitude='longitude:Q', latitude='latitude:Q',
            tooltip=[alt.Tooltip('location_name:N', title='Station'), alt.Tooltip('mean:Q', title='Mean µg/m³', format='.1f'),
                     alt.Tooltip('latitude:Q', format='.4f'), alt.Tooltip('longitude:Q', format='.4f')])
        points = geo.mark_circle(size=260, opacity=1, stroke='white', strokeWidth=2).encode(
            color=alt.Color('location_name:N', scale=COLOR, legend=None))
        names = geo.mark_text(align='left', dx=12, fontSize=12).encode(text='location_name:N')
        st.altair_chart((points + names).project(type='mercator').properties(height=380), width='stretch')
        st.caption('Relative positions, no basemap (works offline). Lake Michigan lies east of every monitor.')
        st.caption(' · '.join(f'{r.location_name}: mean {r.mean:.1f}' for r in where.itertuples()))
    with right:
        st.subheader('Daily PM2.5')
        hover = alt.selection_point(fields=['date'], nearest=True, on='pointerover', empty=False, clear='pointerout')
        base = alt.Chart(daily).encode(x=alt.X('date:T', title=None, axis=alt.Axis(format='%b %d')))
        lines = base.mark_line(strokeWidth=2).encode(
            y=alt.Y('pm25:Q', title='Daily mean PM2.5 (µg/m³)'), color=station_color)
        wide = daily.pivot(index='date', columns='location_name', values='pm25').reset_index()
        tooltip = [alt.Tooltip('date:T', title='Date', format='%a %b %d, %Y')] + [
            alt.Tooltip(f'{s}:Q', format='.1f') for s in dd.STATION_ORDER if s in wide.columns]
        rule = alt.Chart(wide).mark_rule(color='#898781').encode(
            x='date:T', opacity=alt.condition(hover, alt.value(.6), alt.value(0)), tooltip=tooltip
        ).add_params(hover)
        dots = lines.mark_point(filled=True, size=55).encode(
            opacity=alt.condition(hover, alt.value(1), alt.value(0)))
        guide = alt.Chart(pd.DataFrame({'y': [GUIDE]})).mark_rule(strokeDash=[4, 3], color='#898781').encode(y='y:Q')
        st.altair_chart((guide + lines + dots + rule).properties(height=380), width='stretch')

    st.subheader('Every station-day at a glance')
    st.caption('Darker = higher. Shared high days show up as vertical stripes across monitors.')
    heat = alt.Chart(daily).mark_rect().encode(
        x=alt.X('yearmonthdate(date):O', title=None,
                axis=alt.Axis(format='%b %d', labelAngle=0, labelOverlap=True)),
        y=alt.Y('location_name:N', sort=dd.STATION_ORDER, title=None),
        color=alt.Color('pm25:Q', scale=alt.Scale(scheme='blues', domainMin=0), title='µg/m³'),
        tooltip=[alt.Tooltip('location_name:N', title='Station'),
                 alt.Tooltip('date:T', title='Date', format='%a %b %d, %Y'),
                 alt.Tooltip('pm25:Q', title='PM2.5', format='.1f'),
                 alt.Tooltip('percent_coverage:Q', title='Coverage %', format='.0f')])
    st.altair_chart(heat.properties(height=36*len(chosen) + 40), width='stretch')

# ---------- Compare stations: distributions and monthly means ----------
with tab_compare:
    left, right = st.columns(2)
    with left:
        st.subheader('Distribution of daily values')
        box = alt.Chart(daily).mark_boxplot(extent=1.5, size=38, median={'color': '#172a3a'}).encode(
            x=alt.X('location_name:N', sort=dd.STATION_ORDER, title=None, axis=alt.Axis(labelAngle=0)),
            y=alt.Y('pm25:Q', title='Daily mean PM2.5 (µg/m³)'), color=alt.Color('location_name:N', scale=COLOR, legend=None))
        guide = alt.Chart(pd.DataFrame({'y': [GUIDE]})).mark_rule(strokeDash=[4, 3], color='#898781').encode(y='y:Q')
        st.altair_chart((box + guide).properties(height=380), width='stretch')
        st.caption('Box: 25th–75th percentile; line: median; whiskers: 1.5 × IQR; dots beyond: individual days.')
    with right:
        st.subheader('Monthly mean')
        monthly = dd.monthly_means(daily)
        slope = alt.Chart(monthly).mark_line(point=alt.OverlayMarkDef(size=70, filled=True), strokeWidth=2).encode(
            x=alt.X('month:O', timeUnit='yearmonth', title=None, axis=alt.Axis(format='%b %Y', labelAngle=0)),
            y=alt.Y('mean_pm25:Q', title='Mean of daily PM2.5 (µg/m³)', scale=alt.Scale(domainMin=0)),
            color=alt.Color('location_name:N', scale=COLOR, title=None, legend=alt.Legend(orient='top', columns=3)),
            tooltip=[alt.Tooltip('location_name:N', title='Station'),
                     alt.Tooltip('month:T', title='Month', format='%B %Y'),
                     alt.Tooltip('mean_pm25:Q', title='Mean', format='.2f'),
                     alt.Tooltip('days:Q', title='Days')])
        st.altair_chart(slope.properties(height=380), width='stretch')
        st.caption('Equal weight per shown day. Partial months appear if the date range cuts a month.')

    st.subheader('Station statistics')
    st.dataframe(summary.rename(columns={'location_name': 'Station', 'days': 'Days', 'mean': 'Mean',
                                         'median': 'Median', 'min': 'Min', 'max': 'Max',
                                         'days_above_guideline': f'Days > {GUIDE}'}),
                 hide_index=True, width='stretch',
                 column_config={c: st.column_config.NumberColumn(format='%.2f')
                                for c in ['Mean', 'Median', 'Min', 'Max']})

# ---------- Correlations, recomputed for the current filter ----------
with tab_corr:
    st.subheader('Pearson r for each pair of stations')
    corr = dd.pair_correlations(daily)
    if corr.empty:
        st.info('Select at least two stations to compare pairs.')
    else:
        long = pd.concat([
            corr.assign(metric='Daily levels', r=corr.r_levels, n=corr.n_levels),
            corr.assign(metric='Day-to-day changes', r=corr.r_changes, n=corr.n_changes)]).dropna(subset=['r'])
        order = corr.sort_values('r_levels', ascending=False).pair.tolist()
        low = max(-1.0, float(long.r.min()) - .02) if not long.empty else 0
        zoom = alt.Scale(domain=[low, 1], zero=False, nice=False)
        dots = alt.Chart(long).mark_point(size=110, strokeWidth=2).encode(
            x=alt.X('r:Q', title='Pearson r (axis zoomed to the data)', scale=zoom),
            y=alt.Y('pair:N', sort=order, title=None, axis=alt.Axis(labelLimit=320, labelFontSize=12)),
            shape=alt.Shape('metric:N', title=None, legend=alt.Legend(orient='top')),
            fill=alt.Fill('metric:N', scale=alt.Scale(domain=['Daily levels', 'Day-to-day changes'],
                                                       range=['#172a3a', 'white']), legend=None),
            color=alt.value('#172a3a'),
            tooltip=['pair:N', 'metric:N', alt.Tooltip('r:Q', format='.3f'), alt.Tooltip('n:Q', title='Paired values')])
        links = alt.Chart(corr.dropna(subset=['r_levels', 'r_changes'])).mark_rule(color='#c3c2b7', strokeWidth=2).encode(
            x=alt.X('r_levels:Q', scale=zoom), x2='r_changes:Q', y=alt.Y('pair:N', sort=order))
        st.altair_chart((links + dots).properties(height=40*len(corr) + 60), width='stretch')
        st.caption('Recomputed for the current filter, using only dates both stations report. Changes are '
                   'today minus yesterday and need consecutive days. Descriptive only: no significance tests, '
                   'and moving together does not identify a shared source.')

# ---------- Day explorer ----------
with tab_day:
    st.subheader('How unusual was a given day?')
    dates = sorted(daily.date.dt.date.unique())
    default = peak.date() if peak is not None else dates[-1]
    day = st.select_slider('Date', options=dates, value=default, format_func=lambda d: f'{d:%a %b %d, %Y}')
    compare = dd.day_comparison(daily, day)
    if compare.empty:
        st.info('No station reports this date with the current filters.')
    else:
        bars = alt.Chart(compare).mark_bar(cornerRadiusTopLeft=4, cornerRadiusTopRight=4, size=46).encode(
            x=alt.X('location_name:N', sort=dd.STATION_ORDER, title=None, axis=alt.Axis(labelAngle=0)),
            y=alt.Y('pm25:Q', title='Daily mean PM2.5 (µg/m³)'),
            color=alt.Color('location_name:N', scale=COLOR, legend=None),
            tooltip=[alt.Tooltip('location_name:N', title='Station'), alt.Tooltip('pm25:Q', title='This day', format='.1f'),
                     alt.Tooltip('baseline_median:Q', title='Median of other days', format='.2f'),
                     alt.Tooltip('ratio:Q', title='Ratio', format='.2f'), alt.Tooltip('coverage:Q', title='Coverage %')])
        ticks = alt.Chart(compare).mark_tick(color='#172a3a', thickness=3, size=54).encode(
            x=alt.X('location_name:N', sort=dd.STATION_ORDER), y='baseline_median:Q')
        labels = alt.Chart(compare.assign(ratio_label=compare.ratio.map(lambda r: f'{r:.1f}×'))).mark_text(
            dy=-8, fontSize=12, color='#52514e').encode(
            x=alt.X('location_name:N', sort=dd.STATION_ORDER), y='pm25:Q', text='ratio_label:N')
        st.altair_chart((bars + ticks + labels).properties(height=380), width='stretch')
        st.caption('Bars: value on the selected day. Dark tick: that station\'s median over the other shown days. '
                   'Number above each bar: value ÷ that median.')

# ---------- Data ----------
with tab_data:
    st.subheader('Station-days behind every chart')
    table = daily.drop(columns=['date']).rename(columns={'location_name': 'Station', 'date_local': 'Date',
                                                        'pm25': 'PM2.5', 'percent_coverage': 'Coverage %'})
    st.dataframe(table, hide_index=True, width='stretch')
    st.download_button('Download filtered CSV', table.to_csv(index=False).encode('utf-8-sig'),
                       file_name='pm25_filtered.csv', mime='text/csv')
