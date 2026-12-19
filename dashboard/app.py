"""Chicago PM2.5 — consolidated Daily + Hourly Streamlit dashboard.

One dashboard implementation file. The team's *existing* source modules
(dashboard_data.py and figure_style.py) and the repository's verified data
are still used; the old add-on dashboard_gallery.py/dashboard_plus.py and
pages/1_Hourly_Explorer.py are NOT required by this dashboard.

Run from the repository root:
  python -m streamlit run dashboard/app.py

Data are read-only. Hourly data must be collected by the separate data pipeline.
"""
from __future__ import annotations

import calendar
import json
import sqlite3
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

# Existing modules that belong to the TEAM project, not our add-on dashboard.
from chicago_air_quality import dashboard_data as dd
from chicago_air_quality import hourly_analysis as ha
from chicago_air_quality.figure_style import WHO_24H_GUIDELINE

ROOT = Path(__file__).resolve().parents[1]
ORDER = dd.STATION_ORDER
# Five distinct station colors from the original dashboard (consistent across both tabs).
STATION_SERIES_COLORS = ["#1B77B0", "#0B9A75", "#F0A33A", "#AF76C5", "#CE5163"]
PALETTE = dict(zip(ORDER, STATION_SERIES_COLORS))
# Original light-to-dark blue concentration scale across all heatmaps.
BLUE_SCALE = [
    [0.00, "#edf5fb"], [0.18, "#c6e2f5"], [0.42, "#82bada"],
    [0.68, "#347aab"], [1.00, "#113f68"],
]
COVERAGE_SCALE = [
    [0.00, "#eef1f4"], [0.30, "#cce3f2"],
    [0.65, "#82bada"], [1.00, "#103f63"],
]
# Negative correlation -> neutral -> positive correlation; warm/cool diverging ramp.
CORRELATION_SCALE = [
    [0.00, "#b45439"], [0.25, "#f2cdbf"], [0.50, "#fbfcfd"],
    [0.75, "#b5d7eb"], [1.00, "#1B77B0"],
]

GUIDELINE = WHO_24H_GUIDELINE
TZ = ZoneInfo("America/Chicago")
STATION_STYLE = dict(color_discrete_map=PALETTE, category_orders={"location_name": ORDER})
HOURLY_LABELS = {"location_name": "Station", "pm25": "Hourly PM2.5 (µg/m³)"}
# Defaults apply to charts that do not specify a per-station map.
px.defaults.color_discrete_sequence = STATION_SERIES_COLORS
px.defaults.color_continuous_scale = BLUE_SCALE
WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]

# ---------------------------------------------------------------------------
# Inline helpers formerly stored in dashboard_plus.py
# ---------------------------------------------------------------------------
def rolling_calendar_mean(daily: pd.DataFrame, window: int = 7, min_periods: int = 3) -> pd.DataFrame:
    """Trailing N-*calendar*-day mean, keeping gaps as missing rather than filling data."""
    output = []
    for station, rows in daily.groupby('location_name', sort=False):
        rows = rows.sort_values('date').copy()
        timeline = pd.date_range(rows['date'].min(), rows['date'].max(), freq='D')
        observed = rows.set_index('date')['pm25'].reindex(timeline)
        moving = observed.rolling(window, min_periods=min_periods).mean()
        rows['moving_mean'] = moving.reindex(rows['date']).to_numpy()
        output.append(rows)
    if not output:
        return daily.assign(moving_mean=pd.Series(dtype=float))
    return pd.concat(output, ignore_index=True)


def event_ranking(daily: pd.DataFrame) -> pd.DataFrame:
    """Rank dates that contain every *selected* station, not a citywide exposure."""
    if daily.empty:
        return pd.DataFrame(columns=['date', 'mean_pm25', 'min_pm25', 'max_pm25', 'spread', 'stations'])
    n = daily['location_name'].nunique()
    grouped = (daily.groupby('date', as_index=False)
               .agg(mean_pm25=('pm25','mean'), min_pm25=('pm25','min'),
                    max_pm25=('pm25','max'), stations=('location_name','nunique')))
    grouped = grouped[grouped['stations'] == n].copy()
    grouped['spread'] = grouped['max_pm25'] - grouped['min_pm25']
    return grouped.sort_values(['mean_pm25', 'date'], ascending=[False, True]).reset_index(drop=True)


def coverage_sensitivity(daily: pd.DataFrame, thresholds=(75, 90, 95, 100)) -> pd.DataFrame:
    """Visual sensitivity: hide retained days below a higher threshold, NOT re-clean."""
    rows = []
    for t in thresholds:
        retained = daily[daily['percent_coverage'] >= t]
        rows.append({'coverage_threshold': float(t), 'station_days': int(len(retained)),
                     'hidden': int(len(daily)-len(retained)),
                     'mean_pm25': float(retained['pm25'].mean()) if len(retained) else np.nan})
    return pd.DataFrame(rows)


def paired_stations(daily: pd.DataFrame, station_a: str, station_b: str) -> pd.DataFrame:
    """Only aligned Chicago-local dates; no interpolation of absent values."""
    if station_a == station_b:
        raise ValueError('Stations must be different')
    p = daily[daily['location_name'].isin([station_a, station_b])].pivot(
        index='date', columns='location_name', values='pm25')
    return p[[station_a, station_b]].dropna().reset_index()


def calendar_grid(daily: pd.DataFrame, station: str, month: str, metric: str = 'pm25') -> pd.DataFrame:
    """Produce a Mon–Sun calendar for a monitoring station and YYYY-MM month.

    Outside-of-month days and unavailable measurements remain NaN.  A selected
    date subset never fills missing values from another month or station.
    """
    if metric not in {'pm25', 'percent_coverage'}:
        raise ValueError('Unsupported calendar metric')
    first = pd.Period(month, freq='M').start_time
    last = pd.Period(month, freq='M').end_time.normalize()
    start = first - pd.Timedelta(days=int(first.weekday()))
    stop = last + pd.Timedelta(days=6 - int(last.weekday()))
    frame = daily.loc[daily.location_name == station, ['date', metric]].copy()
    if frame['date'].duplicated().any():
        raise ValueError('Duplicate station/day records')
    values = frame.set_index('date')[metric]
    result = []
    for day in pd.date_range(start, stop, freq='D'):
        in_month = first <= day <= last
        result.append({
            'date': day, 'weekday': int(day.weekday()),
            'week': int((day - start).days // 7),
            'day_label': str(day.day) if in_month else '',
            'in_month': bool(in_month),
            metric: float(values.loc[day]) if in_month and day in values.index and pd.notna(values.loc[day]) else np.nan,
        })
    return pd.DataFrame(result)


def station_daily_difference(daily: pd.DataFrame, a: str, b: str) -> pd.DataFrame:
    """Calendar-aligned A minus B values; no interpolation or gap filling."""
    aligned = paired_stations(daily, a, b)
    aligned['difference'] = aligned[a] - aligned[b]
    return aligned


def weekday_profile(daily: pd.DataFrame) -> pd.DataFrame:
    """Descriptive weekday averages, no claim of recurring seasonality."""
    if daily.empty:
        return pd.DataFrame(columns=['location_name','weekday','mean_pm25','days'])
    return (daily.assign(weekday=daily.date.dt.dayofweek)
            .groupby(['location_name','weekday'], as_index=False)
            .agg(mean_pm25=('pm25','mean'), days=('pm25','size')))

extra = SimpleNamespace(
    rolling_calendar_mean=rolling_calendar_mean,
    event_ranking=event_ranking,
    coverage_sensitivity=coverage_sensitivity,
    paired_stations=paired_stations,
    calendar_grid=calendar_grid,
    station_daily_difference=station_daily_difference,
    weekday_profile=weekday_profile,
)

# ---------------------------------------------------------------------------
# Inline helpers formerly stored in dashboard_gallery.py
# ---------------------------------------------------------------------------
CHART_TYPES = [
    "Daily line chart",
    "Daily area chart",
    "Daily bar chart",
    "Scatter plot",
    "Monthly average bars",
    "Box plot",
    "Violin plot",
    "Histogram",
    "Station-date heatmap",
    "Correlation heatmap",
    "Coverage by date",
]


def _add_reference(fig, reference):
    if reference is not None:
        fig.add_hline(y=reference, line_dash="dash", line_color="#64748b",
                      annotation_text=f"WHO 2021 24h guideline: {reference} µg/m³")
    return fig


def create_chart(
    data: pd.DataFrame,
    chart_type: str,
    palette: dict,
    *,
    min_coverage: int = 75,
    moving_average: bool = False,
    reference: float | None = None,
):
    """Return (Plotly Figure | None, optional explanatory message)."""
    if chart_type not in CHART_TYPES:
        raise ValueError(f"Unsupported chart type: {chart_type}")
    if data.empty:
        return None, "No records match the current filters."

    data = data.sort_values(["location_name", "date"]).copy()
    ordered = list(dict.fromkeys(data.location_name.tolist()))
    colors = {k: v for k, v in palette.items() if k in ordered}
    labels = {
        "date": "Chicago local date", "pm25": "Daily PM2.5 (µg/m³)",
        "location_name": "Monitoring station", "percent_coverage": "Coverage (%)",
        "month_label": "Month",
    }
    opts = dict(color="location_name", color_discrete_map=colors, labels=labels)

    if chart_type == "Daily line chart":
        fig = px.line(dd.with_time_gaps(data, 'date', 'D'), x="date", y="pm25", markers=True,
                      hover_data={"percent_coverage": ":.1f"}, **opts)
        if moving_average:
            for name, group in data.groupby("location_name", sort=False):
                # Reindex at *calendar-day* frequency: no forward fill across missing dates.
                s = group.set_index("date").sort_index()["pm25"]
                ma = s.rolling("7D", min_periods=1).mean()
                ma = ma.reindex(pd.date_range(ma.index.min(), ma.index.max(), freq='D'))
                fig.add_trace(go.Scatter(x=ma.index, y=ma.values, mode="lines",
                    line=dict(color=palette.get(name, "#64748b"), dash="dot", width=2),
                    name=f"{name} · 7-day mean"))
        _add_reference(fig, reference)

    elif chart_type == "Daily area chart":
        fig = px.line(dd.with_time_gaps(data, 'date', 'D'), x="date", y="pm25", hover_data={"percent_coverage": ":.1f"}, **opts)
        # Independent areas: never stack concentrations from distinct stations.
        fig.update_traces(fill="tozeroy", opacity=0.42)
        _add_reference(fig, reference)

    elif chart_type == "Daily bar chart":
        fig = px.bar(data, x="date", y="pm25", barmode="group", **opts)
        _add_reference(fig, reference)

    elif chart_type == "Scatter plot":
        # Explicit point size, not coverage-weighted, to avoid implying sampling mass.
        fig = px.scatter(data, x="date", y="pm25", hover_data={"percent_coverage": ":.1f"}, **opts)
        fig.update_traces(marker=dict(size=8, opacity=.8))
        _add_reference(fig, reference)

    elif chart_type == "Monthly average bars":
        d = data.assign(month_label=data.date.dt.strftime("%Y-%m"))
        monthly = d.groupby(["month_label", "location_name"], as_index=False).agg(
            pm25=("pm25", "mean"), days=("pm25", "size"))
        fig = px.bar(monthly, x="month_label", y="pm25", barmode="group",
                     hover_data=["days"], **opts)
        _add_reference(fig, reference)

    elif chart_type == "Box plot":
        fig = px.box(data, x="location_name", y="pm25", points="outliers", **opts)
        _add_reference(fig, reference)

    elif chart_type == "Violin plot":
        fig = px.violin(data, x="location_name", y="pm25", box=True, points="outliers", **opts)
        _add_reference(fig, reference)

    elif chart_type == "Histogram":
        fig = px.histogram(data, x="pm25", nbins=20, barmode="overlay", opacity=.7, **opts)
        fig.update_layout(yaxis_title="Number of station-days")

    elif chart_type == "Station-date heatmap":
        matrix = data.pivot_table(index="location_name", columns="date", values="pm25")
        fig = go.Figure(go.Heatmap(z=matrix.to_numpy(), x=matrix.columns, y=matrix.index,
                                   colorscale=BLUE_SCALE, zmin=0,
                                   colorbar=dict(title="µg/m³"),
                                   hovertemplate="%{y}<br>%{x|%b %d, %Y}<br>PM2.5 %{z:.2f} µg/m³<extra></extra>"))
        fig.update_layout(xaxis_title="Chicago local date", yaxis_title="Monitoring station",
                          yaxis_autorange="reversed")

    elif chart_type == "Correlation heatmap":
        wide = data.pivot_table(index="date", columns="location_name", values="pm25")
        if wide.shape[1] < 2:
            return None, "Choose at least two stations to calculate correlations."
        corr = wide.corr(min_periods=3)
        fig = go.Figure(go.Heatmap(z=corr.to_numpy(), x=corr.columns, y=corr.index,
                                   zmin=-1, zmax=1, zmid=0, colorscale=CORRELATION_SCALE,
                                   text=corr.round(2).astype(str).to_numpy(), texttemplate="%{text}",
                                   hovertemplate="%{y} vs %{x}: r=%{z:.3f}<extra></extra>"))
        fig.update_layout(yaxis_autorange="reversed")
        return fig, "Pearson r uses paired local dates; it does not demonstrate causation."

    else:  # Coverage by date
        fig = px.line(data, x="date", y="percent_coverage", markers=True, **opts)
        fig.add_hline(y=min_coverage, line_dash="dash", line_color="#55667a",
                      annotation_text=f"Displayed minimum: {min_coverage}%")
        fig.update_yaxes(range=[0, 105])

    fig.update_layout(legend_title_text="Monitoring station", plot_bgcolor="#ffffff",
                      paper_bgcolor="rgba(0,0,0,0)", font=dict(color="#24384c"))
    return fig, None

gallery = SimpleNamespace(CHART_TYPES=CHART_TYPES, create_chart=create_chart)

# ---------------------------------------------------------------------------
# Daily view helpers
# ---------------------------------------------------------------------------
@st.cache_data(show_spinner=False)
def load_data(result_path, station_path):
    daily = dd.load_daily(result_path)
    meta = dd.load_stations(station_path)
    required = {'date', 'location_name', 'pm25', 'percent_coverage', 'sensor_id'}
    missing = required - set(daily.columns)
    if missing:
        raise ValueError(f'Missing fields: {sorted(missing)}')
    if daily.duplicated(['sensor_id','date']).any():
        raise ValueError('Source has duplicate sensor/date rows; check analysis export')
    return daily, meta

def path_from_repo(value):
    p = Path(value).expanduser()
    return p if p.is_absolute() else ROOT / p

def pretty_fig(fig, height=440):
    fig.update_layout(height=height, margin=dict(l=12,r=12,t=45,b=18),
                      paper_bgcolor='rgba(0,0,0,0)', plot_bgcolor='#ffffff',
                      font=dict(family='Arial', size=12, color='#24384c'),
                      legend=dict(orientation="h", y=1.02, yanchor="bottom", x=0, title_text=""),
                      hovermode='x unified')
    fig.update_xaxes(showgrid=False, linecolor='#c9d4e0')
    fig.update_yaxes(showgrid=True, gridcolor='#e9eef4', zeroline=False, linecolor='#c9d4e0')
    return fig

def daily_plot(data, mode, moving, show_guide):
    fig = go.Figure()
    frame = extra.rolling_calendar_mean(data) if moving else data
    if mode != 'Daily bars':
        frame = dd.with_time_gaps(frame, 'date', 'D')
    for s in [s for s in ORDER if s in set(frame.location_name)]:
        a = frame[frame.location_name==s].sort_values('date')
        common = dict(name=s, legendgroup=s, marker_color=PALETTE[s],
                      customdata=a[['percent_coverage']].to_numpy())
        hover = ("%{x|%b %d, %Y}<br>PM2.5: %{y:.2f} µg/m³"
                 "<br>Coverage: %{customdata[0]:.0f}%<extra>%{fullData.name}</extra>")
        if mode=='Daily bars':
            fig.add_trace(go.Bar(x=a.date, y=a.pm25, hovertemplate=hover, **common))
        elif mode=='Daily area (independent)':
            fig.add_trace(go.Scatter(x=a.date, y=a.pm25, mode='lines',
                         fill='tozeroy', opacity=.37, hovertemplate=hover,
                         line=dict(color=PALETTE[s]), name=s, legendgroup=s,
                         customdata=a[['percent_coverage']].to_numpy()))
        elif mode=='Area (stacked comparison)':
            fig.add_trace(go.Scatter(x=a.date, y=a.pm25, mode='lines',
                         stackgroup='one', hovertemplate=hover, line=dict(color=PALETTE[s]),
                         name=s, legendgroup=s))
        else:
            fig.add_trace(go.Scatter(x=a.date, y=a.pm25, mode='lines+markers' if mode=='Dots + line' else 'lines',
                hovertemplate=hover, line=dict(color=PALETTE[s],width=2.5),
                marker=dict(size=5),name=s,legendgroup=s,customdata=a[['percent_coverage']].to_numpy()))
            if moving:
                fig.add_trace(go.Scatter(x=a.date,y=a.moving_mean,name=f'{s} · 7-day',legendgroup=s,
                    showlegend=False, connectgaps=False,
                    line=dict(color=PALETTE[s],dash='dot',width=2),opacity=.80,
                    hovertemplate='%{fullData.name}: %{y:.2f} µg/m³<extra></extra>'))
    if show_guide and mode != 'Area (stacked comparison)':
        fig.add_hline(y=GUIDELINE, line_dash='dash', line_color='#64748b')
    fig.update_layout(barmode='group', yaxis_title='Daily PM2.5 (µg/m³)', xaxis_title='', legend_title='')
    return pretty_fig(fig, 485)

def heatmap_by_date(data):
    pivot = data.pivot(index='location_name', columns='date', values='pm25').reindex(
        [s for s in ORDER if s in set(data.location_name)])
    fig=go.Figure(go.Heatmap(z=pivot.to_numpy(),x=[d.strftime('%b %d') for d in pivot.columns],
        y=pivot.index.tolist(),colorscale=BLUE_SCALE, zmin=0, colorbar=dict(title='µg/m³'),
        hovertemplate='Station: %{y}<br>Date: %{x}<br>PM2.5: %{z:.2f} µg/m³<extra></extra>'))
    fig.update_layout(xaxis_title='Chicago local date', yaxis_title='', yaxis_autorange='reversed')
    return pretty_fig(fig, max(285, len(pivot)*48+110))


def calendar_figure(data, station, months, metric='pm25'):
    """Spacious Mon–Sun calendar panels with each month heading ABOVE its weekdays.

    Plotly's automatic subplot titles sit too close to top-side weekday labels;
    instead, reserve a fixed pixel-height heading area between monthly panels.
    """
    from plotly.subplots import make_subplots

    n_months = len(months)
    if n_months == 0:
        return go.Figure()

    # Keep calendar cells readable while reserving ~110 px between months.
    plot_height = max(465, n_months * 340 + 120)
    margin_top, margin_bottom = 110, 30
    inner_height = plot_height - margin_top - margin_bottom
    gap_pixels = 110
    title_offset_pixels = 59  # month/year clearly ABOVE the Mon–Sun labels
    spacing = gap_pixels / inner_height if n_months > 1 else 0

    fig = make_subplots(
        rows=n_months, cols=1,
        vertical_spacing=spacing,
        # Do not use subplot_titles: those overlap the weekday labels.
    )
    grids = [extra.calendar_grid(data, station, month, metric) for month in months]
    available = data.loc[data.location_name == station, metric].dropna()
    vmax = float(available.max()) if len(available) else 1.0
    if vmax <= 0:
        vmax = 1.0
    color_scale = (
        BLUE_SCALE
        if metric == 'pm25' else
        COVERAGE_SCALE
    )
    for index, (month, grid) in enumerate(zip(months, grids), start=1):
        pivot = grid.pivot(index='week', columns='weekday', values=metric).reindex(columns=range(7))
        labels = (grid.pivot(index='week', columns='weekday', values='day_label')
                  .reindex(columns=range(7)).fillna(''))
        dates = grid.pivot(index='week', columns='weekday', values='date').reindex(columns=range(7))
        dates_fmt = dates.apply(lambda col: col.dt.strftime('%b %d, %Y')).to_numpy()

        fig.add_trace(go.Heatmap(
            z=pivot.to_numpy(), x=['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'],
            y=[f'Week {week + 1}' for week in pivot.index], text=labels.to_numpy(),
            customdata=dates_fmt, texttemplate='%{text}', textfont=dict(size=14),
            zmin=0 if metric == 'pm25' else 75,
            zmax=vmax if metric == 'pm25' else 100,
            colorscale=color_scale, xgap=5, ygap=5,
            showscale=index == 1,
            colorbar=dict(title='µg/m³' if metric == 'pm25' else '%', len=.80),
            hovertemplate='Date: %{customdata}<br>' +
                          ('Daily PM2.5: ' if metric == 'pm25' else 'Coverage: ') +
                          '%{z:.2f}' + (' µg/m³' if metric == 'pm25' else '%') +
                          '<extra></extra>',
        ), row=index, col=1)

        fig.update_xaxes(side='top', tickfont=dict(size=12),
                         showgrid=False, ticks='', fixedrange=True, row=index, col=1)
        fig.update_yaxes(autorange='reversed', showgrid=False,
                         fixedrange=True, row=index, col=1)

        # Position month/year in the reserved whitespace above the weekday row.
        yaxis_name = 'yaxis' if index == 1 else f'yaxis{index}'
        top_of_panel = fig.layout[yaxis_name].domain[1]
        fig.add_annotation(
            x=.5, y=top_of_panel + title_offset_pixels / inner_height,
            xref='paper', yref='paper',
            text=pd.Period(month, freq='M').strftime('%B %Y'),
            showarrow=False, xanchor='center', yanchor='middle',
            font=dict(family='Arial', size=18, color='#24384c'),
        )

    fig.update_layout(
        height=plot_height,
        margin=dict(l=25, r=20, t=margin_top, b=margin_bottom),
        paper_bgcolor='rgba(0,0,0,0)', plot_bgcolor='#e8edf2',
        font=dict(family='Arial', color='#24384c'),
        coloraxis_showscale=False,
    )
    return fig

# ---------------------------------------------------------------------------
# Hourly view helpers
# ---------------------------------------------------------------------------
def style(fig, height=430):
    fig.update_layout(
        height=height, margin=dict(l=15,r=12,t=36,b=28),
        template="plotly_white", paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="#ffffff",
        legend=dict(orientation="h",y=1.02,yanchor="bottom",x=0,title_text=""),
        font=dict(family="Arial",size=12,color="#24384c"), hovermode="closest",
    )
    fig.update_yaxes(gridcolor="#e9eef4")
    fig.update_xaxes(gridcolor="#eff2f6")
    return fig


def _prepare_hourly(frame: pd.DataFrame) -> pd.DataFrame:
    required = {"sensor_id", "location_name", "datetime_utc", "pm25", "unit"}
    if missing := required - set(frame.columns):
        raise ValueError(f"Hourly CSV is missing required columns: {sorted(missing)}")
    frame["datetime_utc"] = pd.to_datetime(frame["datetime_utc"],utc=True,errors="coerce")
    if frame.datetime_utc.isna().any():
        raise ValueError("Some hourly timestamps cannot be parsed")
    if frame.duplicated(["sensor_id","datetime_utc"]).any():
        raise ValueError("Duplicated sensor-hour rows. Inspect the API collector before plotting")
    frame["pm25"] = pd.to_numeric(frame.pm25, errors="coerce")
    if not frame.unit.isin(["µg/m³", "μg/m³", "ug/m3", "µg/m3", "μg/m3"]).all():
        raise ValueError("Hourly data must use PM2.5 mass concentration units (µg/m³)")
    local = frame.datetime_utc.dt.tz_convert("America/Chicago")
    frame["date_local"] = local.dt.date
    frame["hour_local"] = local.dt.hour
    frame["month"] = local.dt.strftime("%Y-%m")
    frame["weekday"] = pd.Categorical(local.dt.day_name(),categories=WEEKDAYS,ordered=True)
    frame["local_label"] = local.dt.strftime("%Y-%m-%d %H:%M %Z (%z)")
    frame["wall_time"] = local.dt.tz_localize(None)
    # Old files without quality evidence must not silently become valid.
    if "quality_status" not in frame:
        frame["quality_status"] = "unknown"
    frame["quality_status"] = frame["quality_status"].fillna("unknown")
    frame.loc[~np.isfinite(frame.pm25) | frame.pm25.lt(0), "quality_status"] = "invalid_value"
    return frame.sort_values(["location_name","datetime_utc"])


@st.cache_data(show_spinner=False)
def load_hourly(filepath: str, stamp_ns: int) -> pd.DataFrame:
    del stamp_ns
    return _prepare_hourly(pd.read_csv(filepath, encoding="utf-8-sig"))


@st.cache_data(show_spinner=False)
def load_hourly_sqlite(filepath: str, stamp_ns: int) -> pd.DataFrame:
    del stamp_ns
    con = sqlite3.connect(f"file:{Path(filepath).resolve()}?mode=ro", uri=True)
    try:
        frame = pd.read_sql_query("""SELECT sensor_id, location_name, datetime_utc,
            interval_end_utc, date_local, hour_local, pm25, unit, has_flags,
            observed_count, expected_count, percent_coverage, quality_status
            FROM hourly_measurements ORDER BY datetime_utc, sensor_id""", con)
    finally:
        con.close()
    return _prepare_hourly(frame)


@st.cache_data(show_spinner=False)
def load_daily(results_dir):
    daily_path = Path(results_dir) / 'daily_values.csv'
    if not daily_path.is_file():
        return pd.DataFrame()
    d = pd.read_csv(daily_path,encoding="utf-8-sig")
    d["date_local"] = pd.to_datetime(d["date_local"]).dt.date
    d["pm25"] = pd.to_numeric(d["pm25"],errors="coerce")
    return d


def day_expected_hours(day: date) -> int:
    """Local day may have 23/25 hours around Chicago daylight-saving changes."""
    next_day = day + timedelta(days=1)
    start = datetime(day.year,day.month,day.day,tzinfo=TZ).astimezone(timezone.utc)
    end = datetime(next_day.year,next_day.month,next_day.day,tzinfo=TZ).astimezone(timezone.utc)
    return int((end-start).total_seconds() / 3600)


def coverage_table(all_rows, clean_rows, stations, from_day, to_day) -> pd.DataFrame:
    """All station-days in the selected window, including fully missing days."""
    days = pd.date_range(from_day,to_day,freq="D").date
    idx = pd.MultiIndex.from_product([stations,days],names=["location_name","date_local"])
    all_counts = (all_rows.groupby(["location_name","date_local"])["datetime_utc"].nunique()
                  .reindex(idx,fill_value=0))
    clean_counts = (clean_rows.groupby(["location_name","date_local"])["datetime_utc"].nunique()
                    .reindex(idx,fill_value=0))
    out = pd.DataFrame({"hours_received":all_counts, "hours_valid":clean_counts}).reset_index()
    out["hours_expected"] = out["date_local"].map(day_expected_hours)
    out["valid_coverage_pct"] = 100*out["hours_valid"]/out["hours_expected"]
    return out


def monthly_calendar(data: pd.DataFrame, station: str, month: str, field: str = "pm25"):
    yr, mo = map(int,month.split("-"))
    sub = data[(data.location_name == station) & (data.month == month)]
    by_date = sub.groupby("date_local").pm25.mean().to_dict()
    weeks = calendar.monthcalendar(yr,mo)
    values = [[by_date.get(date(yr,mo,num)) if num else None for num in week] for week in weeks]
    labels = [[str(num) if num else "" for num in week] for week in weeks]
    dates = [[date(yr,mo,num).isoformat() if num else "" for num in week] for week in weeks]
    fig = go.Figure(go.Heatmap(
        z=values,x=["Mon","Tue","Wed","Thu","Fri","Sat","Sun"],
        y=[f"Week {i+1}" for i in range(len(weeks))],text=labels,customdata=dates,
        texttemplate="%{text}",textfont=dict(size=15),xgap=5,ygap=5,
        colorscale=BLUE_SCALE, zmin=0,hoverongaps=False,
        colorbar=dict(title="µg/m³"),
        hovertemplate="%{customdata}<br>Mean hourly PM2.5: %{z:.2f} µg/m³<extra></extra>",
    ))
    fig.update_xaxes(side="top",fixedrange=True)
    fig.update_yaxes(autorange="reversed",fixedrange=True)
    return style(fig,390)


def hourly_pivot_heatmap(data, station, view):
    d = data[data.location_name == station]
    if view == "Date × hour":
        pivot = d.pivot_table(index="date_local",columns="hour_local",values="pm25",aggfunc="mean")
        pivot = pivot.reindex(columns=range(24))
        y = [str(x) for x in pivot.index]
        title = "Date"
        height = min(900,max(350,18*len(pivot)+100))
    else:
        pivot = d.pivot_table(index="weekday",columns="hour_local",values="pm25",aggfunc="mean",observed=False)
        pivot = pivot.reindex(index=WEEKDAYS,columns=range(24))
        y = WEEKDAYS
        title = "Day of week"
        height = 450
    fig=go.Figure(go.Heatmap(
        x=list(range(24)), y=y, z=pivot.to_numpy(), colorscale=BLUE_SCALE, zmin=0,
        hoverongaps=False,colorbar=dict(title="µg/m³"),
        hovertemplate="%{y} · %{x}:00 Chicago time<br>PM2.5: %{z:.2f} µg/m³<extra></extra>",
    ))
    fig.update_layout(xaxis_title="Chicago local hour (0–23)",yaxis_title=title)
    fig.update_xaxes(dtick=1)
    return style(fig,height)


def wide_hourly(data):
    return data.pivot(index="datetime_utc",columns="location_name",values="pm25").sort_index()


def corr_pairs(wide, min_pairs=24):
    names=list(wide.columns)
    result=pd.DataFrame(np.nan,index=names,columns=names)
    nobs=pd.DataFrame(0,index=names,columns=names,dtype=int)
    for a in names:
        for b in names:
            pair=wide[[a,b]].dropna() if a!=b else wide[[a]].dropna()
            nobs.loc[a,b]=len(pair)
            if len(pair)>=min_pairs and pair[a].nunique()>1 and (a==b or pair[b].nunique()>1):
                result.loc[a,b]=float(pair[a].corr(pair[b])) if a!=b else 1.0
    return result,nobs


def lagged_correlation(wide,a,b,max_lag=6):
    # Reindex to actual consecutive UTC hours BEFORE shifting to prevent missing-hour distortions.
    full=wide[[a,b]].asfreq("h")
    rows=[]
    for lag in range(-max_lag,max_lag+1):
        pair=pd.concat([full[a],full[b].shift(lag)],axis=1).dropna()
        if len(pair)<24 or pair.iloc[:,0].nunique()<2 or pair.iloc[:,1].nunique()<2:
            r=np.nan
        else:
            r=float(pair.iloc[:,0].corr(pair.iloc[:,1]))
        rows.append({"lag_hours":lag,"pearson_r":r,"paired_hours":len(pair)})
    return pd.DataFrame(rows)


def hourly_events(valid, stations):
    st.subheader("How often did stations record high PM2.5 together?")
    q = st.slider("Station percentile", 80, 99, 90, key="event_percentile")
    st.caption(f"Each station uses its own P{q} from the filtered readings. "
               "Values at or above that level count as high. Ties count too.")
    sites = valid[["sensor_id", "location_name"]].drop_duplicates()
    if sites.isna().any().any() or sites.sensor_id.duplicated().any() or sites.location_name.duplicated().any():
        st.warning("Event comparisons require one distinct sensor per station.")
        return
    flagged = ha.flag_readings(valid, q / 100)
    flags = flagged.pivot(index="datetime_utc", columns="location_name", values="high")
    aligned = flags.reindex(columns=stations).dropna().astype(bool)
    counts = ha.synchrony_counts(aligned)
    total = len(aligned)
    any_high = int(counts.hours.iloc[1:].sum())
    shared = int(counts.hours.iloc[-1])
    cols = st.columns(3 if len(stations) > 1 else 2)
    cols[0].metric("Fully reported hours", f"{total:,}")
    cols[1].metric("Hours with any station high", f"{any_high:,}")
    if len(stations) > 1:
        cols[2].metric("Hours with all stations high", f"{shared:,}" if total else "—")
    if not total:
        st.info("No hour has readings from every selected station. Try fewer stations or a wider date range.")
    elif not any_high:
        st.info("No station reached its threshold during fully reported hours.")
    elif len(stations) > 1:
        st.write(f"All {len(stations)} stations were high in **{shared / any_high:.1%}** "
                 f"of the {any_high:,} fully reported hours with at least one high reading.")
        bars = counts.iloc[1:]
        fig = go.Figure(go.Bar(x=bars.index, y=bars.hours, text=bars.hours, textposition="outside",
            marker_color=["#137a77" if n == len(stations) else "#316b93" for n in bars.index],
            hovertemplate="%{x} high · %{y} hours<extra></extra>"))
        fig.update_xaxes(title="Stations high at the same time", dtick=1)
        fig.update_yaxes(title="Hours", range=[0, bars.hours.max() * 1.22])
        st.plotly_chart(style(fig, 310), width="stretch")
    else:
        st.caption("Select more stations to compare simultaneous highs.")

    st.subheader("How long did high readings last?")
    st.caption("Each station contributes its own consecutive hours, even when others are missing. "
               "Gaps break a run. Only runs with a reading below the threshold on both sides count here.")
    runs = ha.runs_from_flags(flagged)
    bounded = runs.loc[runs.bounded].sort_values(["hours", "peak"], ascending=False)
    if bounded.empty:
        st.info("No run has both boundaries observed in this selection.")
    else:
        long = bounded.hours.ge(6)
        share = bounded.loc[long, "hours"].sum() / bounded.hours.sum()
        a, b, c = st.columns(3)
        a.metric("Bounded runs", len(bounded))
        b.metric("Longest run", f"{bounded.hours.max()} h")
        c.metric("High station-hours in runs ≥6 h", f"{share:.1%}",
                 help="Share of all station-hours in bounded runs. Each monitor contributes separately.")
        with st.expander("Station runs by duration"):
            table = bounded[["location_name", "start_utc", "end_utc", "hours", "peak"]].copy()
            for col in ["start_utc", "end_utc"]:
                table[col] = table[col].dt.tz_convert("America/Chicago").dt.strftime("%Y-%m-%d %H:%M %Z")
            table.columns = ["Station", "Start", "End (exclusive)", "Hours", "Peak (µg/m³)"]
            st.dataframe(table, hide_index=True, width="stretch")

    with st.expander("Hourly details and station thresholds"):
        thresholds = flagged.groupby("location_name").threshold.first()
        st.dataframe(thresholds.rename_axis("Station").rename(f"P{q} (µg/m³)").reset_index(),
                     hide_index=True, width="stretch")
        minimum = st.number_input("Minimum reporting stations for this table", 1, len(stations), len(stations))
        events = flagged.groupby("datetime_utc").agg(
            Reporting=("location_name", "nunique"), High=("high", "sum"),
            Average=("pm25", "mean"), Highest=("pm25", "max"))
        events = events.loc[(events.Reporting >= minimum) & (events.High > 0)]
        if events.empty:
            st.info("No high hours meet this reporting minimum.")
        else:
            events = events.sort_values(["High", "Average"], ascending=False).round(2)
            events.index = events.index.tz_convert("America/Chicago").strftime("%Y-%m-%d %H:%M %Z")
            st.caption("Average and highest PM2.5 (µg/m³) include all reporting stations in each hour.")
            st.dataframe(events.rename_axis("Chicago time").reset_index(), hide_index=True, width="stretch")


# ---------------------------------------------------------------------------
# One unified user-facing Daily / Hourly selector; no Streamlit pages required.
# ---------------------------------------------------------------------------
# Only the dedicated launcher sets this flag. Widget state cannot change it.
PUBLIC_DEMO = globals().get("PUBLIC_DEMO", False)
page_title = "Chicago Air Quality | Daily PM2.5" if PUBLIC_DEMO else "Chicago Air Quality | Daily & Hourly"
st.set_page_config(page_title=page_title, page_icon="🌫️",
                   layout="wide", initial_sidebar_state="expanded")
# UI theme is local to this dashboard; no changes to the team's Streamlit configuration.
st.markdown("""
<style>
:root {
  --blue-deep: #1B77B0;
  --blue-main: #347aab;
  --blue-soft: #e7f0f8;
  --blue-ink: #24384c;
}
[data-testid="stAppViewContainer"], .stApp {
  background: #ffffff;
  color: var(--blue-ink);
}
[data-testid="stSidebar"] {
  background: linear-gradient(180deg, #f5f9fc 0%, #f9fbfd 85%);
  border-right: 1px solid #dbe7ef;
}
[data-testid="stSidebar"] h1,
[data-testid="stSidebar"] h2,
[data-testid="stSidebar"] h3 { color: #113f68; }
[data-testid="stMainBlockContainer"] { padding-top: 4rem; }
.hero {
  background: linear-gradient(110deg, #103f63, #126b80);
  padding: .85rem 1.25rem;
  border-radius: 14px;
}
.hero h1 { margin: 0; padding: 0 0 .3rem; color: white; font-size: 1.55rem; }
.hero p { margin: 0; color: #edf5fb; font-size: .98rem; }
[data-testid="stMetric"] {
  background: linear-gradient(135deg, #f8fbfe, #edf5fb);
  border: 1px solid #d9e7f2;
  border-radius: 14px;
  padding: .6rem .85rem;
  box-shadow: 0 2px 8px rgba(27,119,176,.035);
}
[data-testid="stMetricLabel"] { color: #617385; }
[data-testid="stMetricValue"] { color: #103f63; }
.stTabs [data-baseweb="tab-list"] {
  gap: .3rem;
  border-bottom: 1px solid #dbe7ef;
}
.stTabs [data-baseweb="tab"] {
  color: #55667a;
  border-radius: 8px 8px 0 0;
  padding: .5rem .65rem;
}
.stTabs [aria-selected="true"] {
  color: #145f95 !important;
  background-color: #eaf4fb;
  font-weight: 650;
}
.stTabs [data-baseweb="tab-highlight"] { background-color: #1B77B0; }
[data-testid="stSidebar"] [data-baseweb="select"] > div,
[data-testid="stSidebar"] [data-baseweb="input"] > div {
  border-color: #c9d4e0;
  border-radius: 9px;
}
[data-testid="stSidebar"] [data-baseweb="tag"] {
  background-color: #286d9e !important;
  color: white !important;
}
[data-testid="stSidebar"] [data-baseweb="tag"] span { color: white !important; }
[data-testid="stSlider"] [role="slider"] { background-color: #347aab; }
[data-testid="stButton"] button[kind="primary"],
[data-testid="stDownloadButton"] button[kind="primary"] {
  background: #1B77B0;
  border-color: #1B77B0;
}
[data-testid="stButton"] button[kind="primary"]:hover,
[data-testid="stDownloadButton"] button[kind="primary"]:hover {
  background: #103f63;
  border-color: #103f63;
}
</style>
""", unsafe_allow_html=True)
def show_daily():
    st.session_state["data_frequency"] = "Daily"


def study_intro(view):
    st.markdown(
        f'<div class="hero"><h1>Chicago area · {view} PM2.5</h1>'
        '<p>PM2.5 is fine particulate matter up to about 2.5 µm in diameter. '
        'Monitors measure its concentration in µg/m³.</p></div>',
        unsafe_allow_html=True,
    )
    with st.expander("Winter 2025–26 · Where are the five Chicago-area monitors?"):
        station_map = ROOT / "docs/results/winter_75_final/station_map.png"
        if station_map.is_file():
            map_col, details = st.columns([1, 1.25])
            map_col.image(str(station_map), width=390)
        else:
            details = st.container()
        with details:
            st.markdown("**December 1, 2025 – February 28, 2026**")
            st.write("From north to south, the five AirNow sites are SCHILPRK, "
                     "CHI_SP, Cicero Liberty, CHI_COM and ALSIP.")
            st.write("Each station-day represents one monitor on one Chicago calendar date. "
                     "Five monitors over 90 dates give 450 station-days.")
            if station_map.is_file():
                st.caption("Map labels show full-winter daily means and stay fixed when you filter.")
            st.caption("AirNow via OpenAQ · Chicago calendar dates · µg/m³ means micrograms per cubic meter.")


def analysis_tabs():
    return st.tabs(["Trends", "Calendar", "Stations", "Events", "Quality & export"])


with st.sidebar:
    st.subheader("Explore PM2.5")
    if PUBLIC_DEMO:
        frequency = "Daily"
        st.caption("Daily observations · Winter 2025–26")
        st.markdown("[Hourly findings](https://github.com/zhenglin0619/chicago-air-quality-analysis/"
                    "tree/v1.4.0/docs/results/hourly_temporal) · "
                    "[Source code](https://github.com/zhenglin0619/chicago-air-quality-analysis)")
    else:
        frequency = st.selectbox("Data frequency", ("Daily", "Hourly"), key="data_frequency",
                                 help="Daily uses the published results. Hourly needs a local CSV or SQLite database.")


def render_daily():
    # Centralized filters. Every analytic panel uses the same selected, filtered daily rows.
    with st.sidebar:
        if PUBLIC_DEMO:
            results_dir = ROOT / dd.DEFAULT_RESULTS
            station_path = ROOT / dd.DEFAULT_STATIONS
        else:
            with st.expander("Data source", expanded=False):
                results_dir = path_from_repo(st.text_input('Daily analysis output folder',
                    str(dd.DEFAULT_RESULTS), key='daily_results'))
                station_path = path_from_repo(st.text_input('Station metadata CSV',
                    str(dd.DEFAULT_STATIONS), key='station_metadata'))
                st.caption('Defaults use the committed winter results. Select another verified analysis run to explore it.')
        if not (results_dir/'daily_values.csv').is_file() or not station_path.is_file():
            st.error('Missing daily_values.csv or station metadata. Check Data source paths.')
            st.stop()
        try:
            all_days, metadata = load_data(str(results_dir),str(station_path))
        except Exception as exc:
            st.error(f'Data cannot be loaded: {exc}')
            st.stop()
        options = [s for s in ORDER if s in set(all_days.location_name)]
        chosen = st.multiselect('Monitoring stations', options, default=options,
                                help='Choose one or several stations. All panels update together.')
        all_months = sorted(all_days.date.dt.strftime('%Y-%m').unique())
        month_opts = ['All months'] + all_months
        month_choice = st.selectbox('Month', month_opts,
            format_func=lambda x: 'All months' if x=='All months' else pd.Period(x).strftime('%B %Y'))
        first,last=all_days.date.min().date(), all_days.date.max().date()
        start,end=st.slider('Date range', min_value=first, max_value=last, value=(first,last), format='MMM D, YYYY')
        coverage=st.slider('Minimum displayed coverage (%)',75,100,75,1,
                           help='Hides records below the selected threshold. Does not re-run cleaning.', key='daily_coverage')
        st.divider()
        show_guide = st.toggle(f'WHO 2021 24-hour reference ({GUIDELINE} µg/m³)',value=True)
        st.caption('Daily averages only. Hourly observation *counts* are not hourly PM2.5 time series.')

    if not chosen:
        st.info('Select at least one station in the sidebar.')
        st.stop()

    unfiltered = dd.filter_daily(all_days,chosen,start,end,75)
    if month_choice!='All months':
        unfiltered=unfiltered[unfiltered.date.dt.strftime('%Y-%m')==month_choice].copy()
    daily = unfiltered[unfiltered.percent_coverage>=coverage].sort_values(['location_name','date']).copy()
    if daily.empty:
        st.warning('No daily records match your filters. Broaden the selection or lower the displayed coverage.')
        st.stop()
    selected = list(chosen)
    chosen = [s for s in chosen if s in set(daily.location_name)]

    full_dates=daily.date.nunique()
    peak = extra.event_ranking(daily)
    peak = peak.loc[peak.stations == len(selected)]
    mean=float(daily.pm25.mean())
    excluded=len(unfiltered)-len(daily)
    summary=dd.station_summary(daily,GUIDELINE)

    kpis = st.columns(4)
    kpis[0].metric("Daily mean (µg/m³)", f"{mean:.2f}", help="Average across displayed station-days.")
    kpis[1].metric("Daily peak (µg/m³)", f"{daily.pm25.max():.2f}", help="Highest single-station daily mean.")
    kpis[2].metric("Station-days", f"{len(daily):,}", help="One station on one local date.")
    kpis[3].metric("Calendar days", str(full_dates))
    st.caption(f"Monitors in view: {len(chosen)} · Station-days excluded by coverage: {excluded:,} · Chicago local dates")

    p_over, p_calendar, p_compare, p_events, p_quality = analysis_tabs()

    with p_over:
        with st.expander("Daily chart settings"):
            mode = st.selectbox("Chart style", ["Daily line", "Dots + line", "Daily bars",
                                "Daily area (independent)", "Area (stacked comparison)"], key="trend_mode")
            is_line = mode in ("Daily line", "Dots + line")
            moving = st.checkbox("Show trailing 7-day mean", value=False, disabled=not is_line,
                                 key="daily_moving", help="Requires at least three observations in seven calendar days.")
        notes = []
        if mode == "Area (stacked comparison)":
            st.warning("Stacked values sum station concentrations. Use Daily line for direct comparisons.")
        elif show_guide:
            notes.append(f"Dashed line · WHO 24-hour reference ({GUIDELINE} µg/m³)")
        if moving and is_line:
            notes.append("Dotted lines · trailing 7-day means")
        st.plotly_chart(daily_plot(daily, mode, moving and is_line, show_guide),
                        width="stretch", key="daily_trend_plot")
        if notes:
            st.caption("  |  ".join(notes))
        st.subheader('Station × day heatmap')
        st.plotly_chart(heatmap_by_date(daily), width="stretch")
        st.caption('Dark cells indicate higher daily values. Missing dates or hidden records remain empty, not interpolated.')


    with p_over.expander("More charts and display options"):
        st.caption('Compare chart styles using the same station and date filters.')
        chart_type = st.selectbox('Choose chart type', gallery.CHART_TYPES, key='gallery_chart_type')
        col_a, col_b = st.columns([1, 1])
        with col_a:
            gallery_ma = st.checkbox('Add 7-calendar-day moving average', value=False, key='gallery_ma',
                                      disabled=chart_type != 'Daily line chart')
        with col_b:
            show_gallery_guide = st.checkbox('Show WHO 24-hour reference when applicable', value=show_guide,
                                             key='gallery_guide')
        fig, message = gallery.create_chart(daily, chart_type, PALETTE,
                                            min_coverage=coverage,
                                            moving_average=(gallery_ma and chart_type == 'Daily line chart'),
                                            reference=GUIDELINE if show_gallery_guide else None)
        if message:
            st.info(message)
        if fig is not None:
            st.plotly_chart(pretty_fig(fig, 490), width="stretch")
        st.caption("All visuals use the same read-only verified daily data. Missing days are not filled, and displayed filters never rerun the team's cleaning workflow.")
        st.markdown('#### Dataset behind this chart')
        chart_table = daily[['location_name','date_local','pm25','percent_coverage']].copy()
        st.dataframe(chart_table, hide_index=True, width="stretch")
        st.download_button('Download chart data', chart_table.to_csv(index=False).encode('utf-8-sig'),
                           file_name='chicago_pm25_chart_gallery.csv', mime='text/csv', key='gallery_download')

    with p_calendar:
        st.subheader('Daily PM2.5 calendar')
        st.caption('Each square represents one local day; the calendar is aligned Monday–Sunday. Darker cells have higher concentration. Blank squares are outside the month or lack a displayed record.')
        cl,cr,cm=st.columns([1.3,1.15,1.1])
        with cl:
            calendar_station=st.selectbox('Station for calendar',[s for s in ORDER if s in set(daily.location_name)], key='calendar_station')
        with cr:
            cal_metric=st.selectbox('Color represents',['PM2.5 concentration','Observation coverage'],key='calendar_metric')
        with cm:
            available_months=sorted(daily.date.dt.strftime('%Y-%m').unique())
            opts=['All visible months']+available_months
            cal_choice=st.selectbox('Calendar month',opts,format_func=lambda v: 'All visible months' if v.startswith('All') else pd.Period(v).strftime('%B %Y'))
        months=available_months if cal_choice=='All visible months' else [cal_choice]
        metric='pm25' if cal_metric=='PM2.5 concentration' else 'percent_coverage'
        st.plotly_chart(calendar_figure(daily,calendar_station,months,metric),width="stretch")
        st.caption('Dates hidden by the global coverage slider are blank. The shared color scale is fixed across the months currently displayed.')
        month_frame=daily[(daily.location_name==calendar_station)&(daily.date.dt.strftime('%Y-%m').isin(months))]
        if not month_frame.empty:
            m1,m2,m3=st.columns(3)
            m1.metric('Average concentration',f'{month_frame.pm25.mean():.2f} µg/m³')
            m2.metric('High days (sample 90th percentile)',str(int((month_frame.pm25>=month_frame.pm25.quantile(.90)).sum())))
            m3.metric('Observed station-days',f'{len(month_frame)}')
        st.markdown('#### Weekday pattern (exploratory)')
        st.caption('Average across observed days of the selected range, not a recurring seasonal effect.')
        weekday=extra.weekday_profile(daily)
        weekday=weekday[weekday.location_name.isin(chosen)].copy()
        weekday['day']=weekday.weekday.map(dict(enumerate(['Mon','Tue','Wed','Thu','Fri','Sat','Sun'])))
        fig=px.line(weekday,x='day',y='mean_pm25',color='location_name',markers=True,
                    category_orders={'day':['Mon','Tue','Wed','Thu','Fri','Sat','Sun'],'location_name':ORDER},
                    color_discrete_map=PALETTE,hover_data=['days'],
                    labels={'mean_pm25':'Mean daily PM2.5 (µg/m³)','day':'Day of week','location_name':'Station'})
        st.plotly_chart(pretty_fig(fig,390),width="stretch")

    with p_compare:
        st.subheader('How do distributions differ?')
        kind=st.selectbox('Distribution chart',['Box plot','Violin plot','Histogram','ECDF'])
        cf=dict(color='location_name',color_discrete_map=PALETTE,category_orders={'location_name':ORDER},
                labels={'location_name':'Station','pm25':'Daily PM2.5 (µg/m³)'})
        if kind=='Box plot':
            fig=px.box(daily,x='location_name',y='pm25',points='outliers',**cf)
        elif kind=='Violin plot':
            fig=px.violin(daily,x='location_name',y='pm25',box=True,points='outliers',**cf)
        elif kind=='Histogram':
            fig=px.histogram(daily,x='pm25',nbins=22,barmode='overlay',opacity=.65,**cf)
        else:
            fig=px.ecdf(daily,x='pm25',**cf)
        fig.update_layout(showlegend=kind not in ('Box plot','Violin plot'),
                          xaxis_title=('Daily PM2.5 (µg/m³)' if kind in ['Histogram','ECDF'] else 'Monitor'),
                          yaxis_title=('Daily PM2.5 (µg/m³)' if kind in ['Box plot','Violin plot'] else 'Days' if kind=='Histogram' else 'Cumulative share'))
        st.plotly_chart(pretty_fig(fig),width="stretch")
        st.subheader('Monthly mean by station')
        monthly=dd.monthly_means(daily).copy()
        monthly['month_label']=monthly['month'].dt.strftime('%b %Y')
        fig=px.bar(monthly,x='month_label',y='mean_pm25',color='location_name',barmode='group',
                   color_discrete_map=PALETTE, text='mean_pm25',hover_data=['days'],category_orders={'location_name':ORDER})
        fig.update_traces(texttemplate='%{text:.1f}',textposition='outside')
        fig.update_layout(xaxis_title='',yaxis_title='Mean of displayed daily values (µg/m³)',legend_title='Station')
        st.plotly_chart(pretty_fig(fig),width="stretch")
        st.dataframe(summary.rename(columns={'location_name':'Station','days':'Days','mean':'Mean','median':'Median','min':'Min',
                     'max':'Max','days_above_guideline':f'Days > {GUIDELINE}'}).round(2),hide_index=True,width="stretch")
        st.caption('Each available daily value receives equal weight. Selected partial months use only displayed days.')

        if len(chosen)>=2:
            st.subheader('Pairwise difference explorer')
            c_a,c_b=st.columns(2)
            available_pair=[s for s in ORDER if s in chosen]
            with c_a:station_a=st.selectbox('Compare station A',available_pair,key='diff_a')
            with c_b:station_b=st.selectbox('Against station B',available_pair,index=1,key='diff_b')
            if station_a!=station_b:
                difference=extra.station_daily_difference(daily,station_a,station_b)
                fig=px.bar(difference,x='date',y='difference',
                           color='difference',color_continuous_scale=['#b45439','#fbfcfd','#1B77B0'],
                           color_continuous_midpoint=0,
                           labels={'date':'Date','difference':f'{station_a} − {station_b} (µg/m³)'},
                           title=f'Daily paired difference: {station_a} minus {station_b}')
                fig.update_layout(coloraxis_showscale=False)
                fig.add_hline(y=0,line_color='#64748b',line_width=1)
                st.plotly_chart(pretty_fig(fig,395),width="stretch")
                st.caption(f'Paired days: {len(difference)}; positive bars mean {station_a} recorded higher PM2.5 on that day. Missing paired dates are never interpolated.')
            else:
                st.info('Select two different stations to compare.')

    with p_compare.expander("Station correlations"):
        st.subheader('Do station concentrations move together?')
        if len(chosen)<2:
            st.info('Select two or more stations to compute pairwise correlations.')
        else:
            pairs=dd.pair_correlations(daily)
            metric=st.radio('Correlation measure',['Daily concentration levels','Consecutive-day changes'],horizontal=True)
            r_key='r_levels' if metric.startswith('Daily') else 'r_changes'
            n_key='n_levels' if metric.startswith('Daily') else 'n_changes'
            names=[s for s in ORDER if s in chosen]
            matrix=pd.DataFrame(np.nan,index=names,columns=names)
            for name in names:matrix.loc[name,name]=1.0
            for p in pairs.itertuples():
                val=getattr(p,r_key)
                matrix.loc[p.station_a,p.station_b]=val
                matrix.loc[p.station_b,p.station_a]=val
            vals=matrix.to_numpy(dtype=float)
            labels=np.where(np.isnan(vals),'—',np.char.mod('%.2f',np.nan_to_num(vals)))
            fig=go.Figure(go.Heatmap(z=vals,x=names,y=names,zmin=-1,zmax=1,zmid=0,
                     colorscale=CORRELATION_SCALE,text=labels,texttemplate='%{text}',
                     hovertemplate='%{x} / %{y}<br>Pearson r: %{z:.3f}<extra></extra>'))
            fig.update_layout(yaxis_autorange='reversed')
            st.plotly_chart(pretty_fig(fig,410),width="stretch")
            st.dataframe(pairs[['station_a','station_b',r_key,n_key]].rename(
                columns={r_key:'Pearson r',n_key:'Paired dates'}).round(3),hide_index=True,width="stretch")
            s_a,s_b=st.columns(2)
            with s_a:a=st.selectbox('Station A',names,index=0)
            with s_b:b=st.selectbox('Station B',names,index=1 if len(names)>1 else 0)
            if a==b:
                st.info('Choose two different stations.')
            else:
                aligned=extra.paired_stations(daily,a,b)
                if len(aligned)>=3:
                    fig=px.scatter(aligned,x=a,y=b,hover_data=['date'],labels={a:f'{a} (µg/m³)',b:f'{b} (µg/m³)'},
                                   title=f'Aligned daily values · n={len(aligned)}')
                    fig.update_traces(marker=dict(color=PALETTE[a],size=8,opacity=.75))
                    st.plotly_chart(pretty_fig(fig),width="stretch")
                else:st.warning('Too few paired dates for a meaningful comparison.')
            st.caption('Pearson correlations use aligned local dates, with no missing-day imputation. Consecutive-day changes never bridge hidden or missing days. Correlation does not imply causation.')

    with p_events:
        st.subheader("Which dates had the highest average PM2.5?")
        if peak.empty:
            st.info("No date has readings from every selected station at this coverage level.")
        else:
            best = peak.iloc[0]
            e1, e2, e3 = st.columns(3)
            e1.metric("Highest daily average", f"{best.mean_pm25:.2f} µg/m³")
            e2.metric("Peak date", best.date.strftime("%b %d, %Y"))
            e3.metric("Station range on peak date", f"{best.spread:.2f} µg/m³",
                      help="Highest minus lowest station reading on that date.")
            st.caption(f"Each of the {len(selected)} selected monitors has equal weight. "
                       f"All reported on {len(peak)} shared dates at the current coverage level. "
                       "Values are in µg/m³.")
            events = peak.head(12).copy()
            events["date"] = events.date.dt.strftime("%b %d, %Y")
            events = events.rename(columns={"date": "Date", "mean_pm25": "Average",
                "min_pm25": "Lowest", "max_pm25": "Highest", "spread": "Range"})
            st.dataframe(events[["Date", "Average", "Lowest", "Highest", "Range"]].round(2),
                         hide_index=True, width="stretch")
            days = sorted(peak.date.dt.date.unique())
            highlight = days[0]
            if len(days) > 1:
                highlight = st.select_slider("Compare stations on a shared date", options=days,
                    value=best.date.date(), format_func=lambda x: x.strftime("%b %d, %Y"))
            comparison=dd.day_comparison(daily,highlight)
            if comparison.empty:st.info('Choose another day or widen the date range for a baseline comparison.')
            else:
                fig=go.Figure()
                fig.add_trace(go.Bar(x=comparison.location_name,y=comparison.pm25,name='Selected day',
                          marker_color=[PALETTE[x] for x in comparison.location_name],
                          customdata=comparison[['ratio','coverage']].to_numpy(),
                          hovertemplate='%{x}<br>PM2.5 %{y:.2f} µg/m³<br>Ratio to other-day median %{customdata[0]:.2f}×<br>Coverage %{customdata[1]:.0f}%<extra></extra>'))
                fig.add_trace(go.Scatter(x=comparison.location_name,y=comparison.baseline_median,
                          name='Median on other shown days',mode='markers',marker=dict(symbol='line-ew',size=26,line=dict(width=3,color='#24384c'))))
                fig.update_layout(yaxis_title='Daily PM2.5 (µg/m³)',xaxis_title='')
                st.plotly_chart(pretty_fig(fig),width="stretch")
                st.caption('Dark ticks are medians of the other displayed dates for each station. This is a descriptive comparison, not a source attribution.')

    with p_quality:
        st.subheader("Do station rankings change with full coverage?")
        st.caption("Both comparisons use the selected stations and dates before the coverage slider. "
                   "A shared date requires every selected station to meet the stated minimum.")
        def shared_dates(minimum):
            rows = unfiltered.loc[unfiltered.percent_coverage >= minimum]
            return (rows.pivot(index="date", columns="location_name", values="pm25")
                    .reindex(columns=selected).dropna())

        baseline = shared_dates(75)
        matched = shared_dates(100)
        counts = st.columns(3)
        counts[0].metric("Shared dates · ≥75%", len(baseline))
        counts[1].metric("Shared dates · 100%", len(matched))
        counts[2].metric("Complete station-days", int(unfiltered.percent_coverage.eq(100).sum()),
                         help="Counts each monitor separately, even when another monitor missed an hour.")
        if matched.empty:
            st.info("No shared date has full coverage. Try a wider date range or fewer stations.")
        else:
            ranks = pd.DataFrame(index=pd.Index(selected, name="Station"))
            for label, frame in [("≥75%", baseline), ("100%", matched)]:
                means = frame.mean()
                ranks[f"Rank · {label}"] = means.rank(method="min", ascending=False).astype(int)
                ranks[f"Mean · {label}"] = means.round(3)
            ranks = ranks.sort_values("Rank · ≥75%").reset_index()
            changed = ranks.loc[ranks["Rank · ≥75%"] != ranks["Rank · 100%"]]
            if len(selected) == 1:
                st.caption("Select another station to compare rankings.")
            elif changed.empty:
                st.write("Station rankings stayed the same.")
            else:
                st.write("Rank changes with full coverage")
                st.write(" · ".join(f"{name} {before} → {after}" for name, before, after in
                         changed[["Station", "Rank · ≥75%", "Rank · 100%"]].itertuples(index=False, name=None)))
            st.dataframe(ranks, hide_index=True, width="stretch")
            st.caption("Means in µg/m³ give each shared date equal weight. "
                       "Ranks use unrounded means, with the highest ranked first.")
        with st.expander("Coverage by threshold and date"):
            sensitivity=extra.coverage_sensitivity(unfiltered,thresholds=[75,90,95,96,100])
            left,right=st.columns([1.3,1])
            with left:
                fig=px.line(sensitivity,x='coverage_threshold',y='station_days',markers=True,
                            labels={'coverage_threshold':'Minimum coverage (%)','station_days':'Displayed station-days'})
                fig.update_traces(line_color='#347aab',marker_size=9)
                st.plotly_chart(pretty_fig(fig,350),width="stretch")
            with right:
                st.dataframe(sensitivity.rename(columns={"coverage_threshold": "Min. %", "station_days": "Station-days",
                    "hidden": "Hidden", "mean_pm25": "Mean (µg/m³)"}).round(2),hide_index=True,width="stretch")
                st.metric('Partial-coverage records in current scope',int((unfiltered.percent_coverage<100).sum()))
                st.metric('Minimum recorded coverage',f'{unfiltered.percent_coverage.min():.0f}%')
            fig=px.strip(unfiltered,x='date',y='percent_coverage',color='location_name',
                         color_discrete_map=PALETTE,labels={'date':'Chicago local date','percent_coverage':'Reported coverage (%)'},
                         category_orders={'location_name':ORDER})
            fig.add_hline(y=coverage,line_dash='dash',line_color='#24384c',annotation_text='Current display threshold')
            st.plotly_chart(pretty_fig(fig,380),width="stretch")
            st.caption('Reported API observation counts are not necessarily distinct observed hours. Daily averages cannot reveal within-day pollution peaks.')

    with p_compare.expander("Map and coordinates"):
        geo=metadata[metadata.location_name.isin(chosen)].merge(summary[['location_name','mean']],on='location_name',how='left')
        if geo.empty:
            st.info('No station coordinates found.')
        else:
            try:
                fig=px.scatter_map(geo,lat='latitude',lon='longitude',color='location_name',
                    size='mean',size_max=20,zoom=9.5,center={'lat':41.82,'lon':-87.76},
                    map_style='open-street-map',color_discrete_map=PALETTE,
                    hover_name='location_name',hover_data={'latitude':':.4f','longitude':':.4f','mean':':.2f'},
                    labels={'mean':'Mean PM2.5 (µg/m³)'})
                fig.update_layout(map=dict(style='open-street-map'),legend_title='Station')
                st.plotly_chart(pretty_fig(fig,520),width="stretch")
                st.caption('Map tiles require an internet connection; PM2.5 data are still read locally. Marker size indicates displayed daily mean, not emission intensity or citywide exposure.')
            except Exception:
                st.dataframe(geo[['location_name','latitude','longitude','mean']],hide_index=True)
                st.caption('Map could not render; numeric coordinates are shown instead.')
        st.dataframe(geo[['location_name','latitude','longitude','provider','mean']].rename(
            columns={'location_name':'Monitor','mean':'Mean PM2.5 (µg/m³)'}).round(3),hide_index=True,width="stretch")

    with p_quality:
        st.subheader('Daily records and export')
        table=daily[['sensor_id','location_name','date_local','pm25','unit','percent_coverage','observed_count','expected_count']].copy()
        st.dataframe(table.rename(columns={"sensor_id": "Sensor ID", "location_name": "Station",
            "date_local": "Local date", "pm25": "PM2.5", "unit": "Unit", "percent_coverage": "Coverage (%)",
            "observed_count": "Observed", "expected_count": "Expected"}), hide_index=True, width="stretch")
        st.download_button('Download filtered daily CSV', data=table.to_csv(index=False).encode('utf-8-sig'),
                           file_name='chicago_pm25_filtered.csv',mime='text/csv')
        with st.expander('Provenance and scientific limitations'):
            st.markdown('''**Source:** AirNow monitoring data through OpenAQ v3. Snapshot: December 2025–February 2026.\n\n- Data are **daily aggregates**, not an hourly PM2.5 time series.\n- All source records passed a **provisional** 75% policy; this is not regulatory certification.\n- The selected five monitoring sites are **not** a representative citywide exposure estimate.\n- Correlations are descriptive and do not prove a shared pollution source.\n- Filtering a subset of an accepted source does **not** re-run cleaning.''')
            provenance=results_dir/'provenance.json'
            if provenance.is_file():
                data=json.loads(provenance.read_text(encoding='utf-8-sig'))
                st.caption('Verification provenance available in the selected results directory.')
                st.json({k:v for k,v in data.items() if k in ['run_id','min_coverage_threshold','status','source_reference']})



def render_hourly():
    # The pipeline creates these relative-path artifacts on each collaborator's
    # machine. No personal absolute path and no secrets are part of the dashboard.
    with st.sidebar:
        with st.expander('Data source', expanded=False):
            source_choice = st.selectbox('Hourly data source', ['Auto', 'CSV', 'SQLite'], key='hourly_source')
            hourly_path = path_from_repo(st.text_input('Hourly CSV', 'data/hourly/hourly_pm25.csv', key='hourly_csv'))
            database_path = path_from_repo(st.text_input('Hourly SQLite database', 'data/workflow/air_quality.sqlite3', key='hourly_database'))
            results_dir = path_from_repo(st.text_input('Daily analysis output folder', str(dd.DEFAULT_RESULTS), key='daily_results'))
            station_path = path_from_repo(st.text_input('Station metadata CSV', str(dd.DEFAULT_STATIONS), key='station_metadata'))

    if source_choice != 'CSV' and database_path.is_file():
        try:
            with closing(sqlite3.connect(f"file:{database_path.resolve()}?mode=ro", uri=True)) as check_db:
                has_hourly_table = check_db.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='hourly_measurements'"
                ).fetchone() is not None
                if has_hourly_table and source_choice == 'Auto':
                    has_hourly_table = check_db.execute('SELECT 1 FROM hourly_measurements LIMIT 1').fetchone() is not None
        except sqlite3.Error as exc:
            st.error(f"Unable to inspect generated SQLite database: {exc}")
            st.stop()
    else:
        has_hourly_table = False

    source = ('SQLite' if has_hourly_table else 'CSV') if source_choice == 'Auto' else source_choice
    data_path = database_path if source == 'SQLite' else hourly_path

    with st.sidebar.expander("Data provenance", expanded=False):
        st.caption(f"Source: selected {source} artifact (read-only)")

    if not data_path.is_file() or (source == 'SQLite' and not has_hourly_table):
        st.warning("Hourly data has not been prepared for this checkout.")
        st.button("Explore daily data", on_click=show_daily, key="back_to_daily")
        with st.expander("Set up hourly data locally"):
            st.write("Set OPENAQ_API_KEY in your environment or local .env file. "
                     "Run this command from the repository root to download the hourly CSV.")
            st.code("python scripts/fetch_hourly_for_dashboard.py", language="bash")
            st.write("Choose CSV under Data source and reload. For SQLite, first create the "
                     "daily database as described in docs/hourly_pipeline.md, then run")
            st.code("python scripts/load_hourly_database.py --csv data/hourly/hourly_pm25.csv "
                    "--database data/workflow/air_quality.sqlite3", language="bash")
            st.caption("If you used custom paths, update them under Data source.")
        st.stop()
    try:
        if source == "SQLite":
            hourly = load_hourly_sqlite(str(data_path), data_path.stat().st_mtime_ns)
        else:
            hourly = load_hourly(str(data_path), data_path.stat().st_mtime_ns)
    except Exception as exc:
        st.error(f"Cannot load the generated Hourly data ({source}): {exc}")
        st.stop()
    if hourly.empty:
        st.info("No hourly measurements found in this source.")
        st.stop()

    with st.sidebar:
        available = set(hourly.location_name.dropna())
        names = [name for name in ORDER if name in available] + sorted(available.difference(ORDER))
        stations=st.multiselect("Monitoring stations",names,default=names)
        months=sorted(hourly.month.unique())
        chosen_month=st.selectbox("Month",["All months"]+months)
        first,last=hourly.date_local.min(),hourly.date_local.max()
        selected_range=st.date_input("Date range",value=(first,last),min_value=first,max_value=last)
        if not isinstance(selected_range,(tuple,list)) or len(selected_range)!=2:
            st.info("Select both start and end dates.")
            st.stop()
        start_day,end_day=selected_range
        only_valid=st.checkbox("Apply hourly quality checks",value=True,
            help="Requires the pipeline's valid status, including coverage checks. Turning this off also shows flagged or low-coverage nonnegative values; it does not change stored data.")
        min_day_cov=st.slider("Min valid hours/day (%) for daily derived summaries",0,100,75,5)

    if not stations:
        st.info("Select one or more stations")
        st.stop()
    if end_day<start_day:
        st.error("End date must be on/after start date")
        st.stop()

    base=hourly[(hourly.location_name.isin(stations)) & hourly.date_local.ge(start_day) & hourly.date_local.le(end_day)].copy()
    if chosen_month!="All months":
        base=base[base.month==chosen_month]
    finite = np.isfinite(base.pm25) & base.pm25.ge(0)
    valid=base[base.quality_status.eq("valid") & finite] if only_valid else base[finite]
    valid=valid.copy()
    if chosen_month!="All months":
        m_start=date.fromisoformat(chosen_month+"-01")
        m_end=date(m_start.year,m_start.month,calendar.monthrange(m_start.year,m_start.month)[1])
        start_day=max(start_day,m_start)
        end_day=min(end_day,m_end)
    if start_day>end_day:
        st.warning("Current month and date range don't overlap")
        st.stop()
    coverage=coverage_table(base,valid,stations,start_day,end_day)
    if valid.empty:
        st.warning("No usable hourly data under current station, date and quality filters")
        st.stop()
    plot_stations = [s for s in stations if s in set(valid.location_name)]
    line_data = dd.with_time_gaps(valid, 'datetime_utc', 'h')

    eligible_count = int((coverage.hours_valid.gt(0) & coverage.valid_coverage_pct.ge(min_day_cov)).sum())
    metrics = st.columns(4)
    metrics[0].metric("Hourly mean (µg/m³)", f"{valid.pm25.mean():.1f}", help="Mean of displayed readings.")
    metrics[1].metric("Hourly peak (µg/m³)", f"{valid.pm25.max():.1f}", help="Highest single-station hourly reading.")
    metrics[2].metric("Hourly values", f"{len(valid):,}", help="Each reading represents one station-hour.")
    metrics[3].metric("Station-days", f"{eligible_count:,}",
                      help=f"Station-days meeting the {min_day_cov}% coverage threshold for daily summaries.")
    st.caption(f"Calendar days with readings: {valid.date_local.nunique()} · "
               f"Coverage rule: ≥{min_day_cov}% of expected hours per station-day · "
               f"Readings filtered out: {len(base)-len(valid):,}")
    if not only_valid:
        st.info('Hourly quality checks are off. Coverage and derived daily summaries below count displayed hours, including flagged or low-coverage values.')

    p_trends, p_heat, p_compare, p_events, p_quality = analysis_tabs()

    with p_trends:
        mode=st.selectbox("Plot type",[
            "24-hour mean profile","Hourly line","Hourly scatter","Hourly area (single station)","Hourly histogram",
            "Station box plot","Station violin plot","Station ECDF",
            "Weekday × hour heatmap","Date × hour heatmap","Calendar heatmap",
        ],key="gallery")
        if mode in ("Hourly line","Hourly scatter","Hourly area (single station)"):
            if mode=="Hourly line":
                fig=px.line(line_data,x="datetime_utc",y="pm25",color="location_name",custom_data=["local_label"],
                    **STATION_STYLE, labels={**HOURLY_LABELS, "datetime_utc":"Timestamp (UTC; hover for Chicago local time)","pm25":"PM2.5 (µg/m³)","location_name":"Station"})
                fig.update_traces(connectgaps=False,hovertemplate="UTC %{x}<br>Chicago %{customdata[0]}<br>PM2.5 %{y:.2f} µg/m³<extra>%{fullData.name}</extra>")
            elif mode=="Hourly scatter":
                fig=px.scatter(valid,x="datetime_utc",y="pm25",color="location_name",custom_data=["local_label"],
                    **STATION_STYLE, labels={**HOURLY_LABELS, "datetime_utc":"Timestamp (UTC)","pm25":"PM2.5 (µg/m³)"})
            else:
                one=st.selectbox("Area: select one station",plot_stations,key="area_station")
                fig=px.area(line_data[line_data.location_name==one],x="datetime_utc",y="pm25",color_discrete_sequence=[PALETTE.get(one, STATION_SERIES_COLORS[0])],
                    labels={"datetime_utc":"Timestamp (UTC)","pm25":"PM2.5 (µg/m³)"})
        elif mode in ("Hourly histogram","Station box plot","Station violin plot","Station ECDF"):
            if mode=="Hourly histogram":
                fig=px.histogram(valid,x="pm25",color="location_name",barmode="overlay",opacity=.7,nbins=35,
                    **STATION_STYLE, labels=HOURLY_LABELS)
            elif mode=="Station box plot":
                fig=px.box(valid,x="location_name",y="pm25",color="location_name",points="outliers",**STATION_STYLE, labels=HOURLY_LABELS)
            elif mode=="Station violin plot":
                fig=px.violin(valid,x="location_name",y="pm25",color="location_name",box=True,points=False,
                    **STATION_STYLE, labels=HOURLY_LABELS)
            else:
                fig=px.ecdf(valid,x="pm25",color="location_name",**STATION_STYLE, labels=HOURLY_LABELS)
        elif mode=="24-hour mean profile":
            clock = pd.MultiIndex.from_product([plot_stations, range(24)],
                                               names=["location_name", "hour_local"])
            g = (valid.groupby(["location_name", "hour_local"]).pm25
                 .agg(mean_pm25="mean", n="size").reindex(clock).reset_index())
            fig = px.line(g, x="hour_local", y="mean_pm25", color="location_name", markers=True,
                          custom_data=["n"], **STATION_STYLE, labels=HOURLY_LABELS)
            fig.update_traces(connectgaps=False, hovertemplate=(
                "%{fullData.name} · %{x:02d}:00<br>Mean: %{y:.2f} µg/m³"
                "<br>Readings: %{customdata[0]}<extra></extra>"))
            fig.update_xaxes(title="Chicago local hour", tickmode="array", tickvals=list(range(0,24,2)),
                             ticktext=[f"{h:02}:00" for h in range(0,24,2)])
            fig.update_yaxes(title="Mean PM2.5 (µg/m³)")
        else:
            single=st.selectbox("Station for heatmap",plot_stations,key="gallery_heat_station")
            if mode=="Calendar heatmap":
                opts=sorted(valid[valid.location_name==single].month.unique())
                cal_month=st.selectbox("Calendar month",opts,key="gallery_cal_month")
                fig=monthly_calendar(valid,single,cal_month)
            else:
                view="Date × hour" if mode.startswith("Date") else "Weekday × hour"
                fig=hourly_pivot_heatmap(valid,single,view)
        st.plotly_chart(style(fig) if mode not in ("Calendar heatmap","Date × hour heatmap","Weekday × hour heatmap") else fig,
            width="stretch",key="hourly_gallery_plot")
        if mode == "24-hour mean profile":
            st.caption("Each point averages one station’s available readings at that local hour. "
                       "Hover for sample counts. Choose Hourly line to inspect individual peaks.")
        else:
            st.caption("Hourly readings cover the selected dates. Missing observations are not imputed.")

    with p_heat:
        st.subheader("Hourly readings by date")
        day=st.date_input("Inspect local date",value=end_day,min_value=start_day,max_value=end_day,key="inspect_day")
        single_day=valid[valid.date_local==day].sort_values("datetime_utc")
        if single_day.empty:
            st.warning("No recorded valid hourly values on this date")
        else:
            fig=px.line(dd.with_time_gaps(single_day, 'datetime_utc', 'h'),x="datetime_utc",y="pm25",color="location_name",markers=True,
                custom_data=["local_label","datetime_utc"],**STATION_STYLE,
                labels={"datetime_utc":"Timestamp (UTC; hover for Chicago local time)","pm25":"PM2.5 (µg/m³)"})
            fig.update_xaxes(dtick=3600000)
            fig.update_traces(hovertemplate="Chicago %{customdata[0]}<br>PM2.5 %{y:.2f} µg/m³<extra>%{fullData.name}</extra>")
            st.plotly_chart(style(fig,500),width="stretch")
            st.dataframe(single_day[["location_name","local_label","pm25","quality_status"]],hide_index=True,width="stretch")
        st.caption("OpenAQ's time periods are plotted by interval start, e.g. 02:00–02:59 as 02:00. "
                   "Daylight-saving transitions may have 23 or 25 hours; repeated hours remain distinct in the data.")

    with p_heat:
        st.subheader("Look for temporal structure")
        a,b=st.columns([1,1])
        with a: station_one=st.selectbox("Station",plot_stations,key="heat_station")
        with b: heat_mode=st.radio("Heatmap view",["Date × hour","Weekday × hour"],horizontal=True)
        st.plotly_chart(hourly_pivot_heatmap(valid,station_one,heat_mode),width="stretch",key="hourly_detail_heatmap")
        month_choices=sorted(valid[valid.location_name==station_one].month.unique())
        cal_month=st.selectbox("Month for calendar",month_choices,key="month_calendar")
        st.plotly_chart(monthly_calendar(valid,station_one,cal_month),width="stretch",key="hourly_detail_calendar")
        st.caption("Blank calendar squares are missing/no-data periods, not zero PM2.5. "
                   "Each cell's daily mean is derived from available hourly records only.")

    with p_compare:
        st.subheader("Compare simultaneous hourly observations")
        wide=wide_hourly(valid)
        if len(wide.columns)<2:
            st.info("Select at least two stations to compute correlations")
        else:
            corr,counts=corr_pairs(wide)
            fig=px.imshow(corr,text_auto=".2f",zmin=-1,zmax=1,color_continuous_scale=CORRELATION_SCALE,
                labels={"color":"Pearson r"})
            st.plotly_chart(style(fig,410),width="stretch")
            st.caption("Correlation requires at least 24 matching UTC hours and nonconstant values. "
                       "This does not establish a shared source or causation.")
            with st.expander("Paired-hour counts (important for interpreting r)"):
                st.dataframe(counts,width="stretch")
            c1,c2=st.columns(2)
            names=list(wide.columns)
            with c1: aa=st.selectbox("Station A",names,index=0)
            with c2: bb=st.selectbox("Station B",[x for x in names if x!=aa])
            both=wide[[aa,bb]].dropna().reset_index()
            if len(both)>=2:
                fig=px.scatter(both,x=aa,y=bb,opacity=.65,trendline=None,
                    labels={aa:f"{aa} (µg/m³)",bb:f"{bb} (µg/m³)"})
                st.plotly_chart(style(fig),width="stretch")
                lag=lagged_correlation(wide,aa,bb)
                st.plotly_chart(style(px.line(lag,x="lag_hours",y="pearson_r",markers=True,
                    hover_data=["paired_hours"],labels={"lag_hours":"Shift applied to station B (hours)",
                    "pearson_r":"Pearson r"}),355),width="stretch")
                st.caption("Lagged correlation is exploratory; positive B shift aligns earlier B values to later A values. "
                           "It must not be interpreted as transport direction or causation.")

    with p_events:
        hourly_events(valid, stations)

    with p_quality:
        st.subheader("How complete are the hourly readings?")
        totals = coverage.groupby("location_name", sort=False)[
            ["hours_expected", "hours_received", "hours_valid"]].sum()
        totals["Missing"] = totals.hours_expected - totals.hours_received
        totals["Filtered"] = totals.hours_received - totals.hours_valid
        totals["Coverage (%)"] = 100 * totals.hours_valid / totals.hours_expected
        expected = int(totals.hours_expected.sum())
        shown = int(totals.hours_valid.sum())
        a, b, c = st.columns(3)
        a.metric("Station-hour coverage", f"{shown / expected:.2%}")
        b.metric("Missing station-hours", f"{totals.Missing.sum():,}",
                 help="Expected station-hours with no reading in the source.")
        c.metric("Filtered station-hours", f"{totals.Filtered.sum():,}",
                 help="Received station-hours excluded by the current quality and value checks.")
        st.caption(f"Showing {shown:,} of {expected:,} expected station-hours. "
                   "One station-hour is one monitor reporting for one hour. "
                   "Chicago calendar days can span 23, 24 or 25 hours.")
        summary = totals.rename_axis("Station").reset_index().rename(columns={
            "hours_expected": "Expected", "hours_received": "Received", "hours_valid": "Shown"})
        st.dataframe(summary, hide_index=True, width="stretch",
                     column_config={"Coverage (%)": st.column_config.NumberColumn(format="%.2f")})
        with st.expander("Daily coverage and source quality flags"):
            fig = px.line(coverage, x="date_local", y="valid_coverage_pct", color="location_name",
                          markers=True, **STATION_STYLE, labels={**HOURLY_LABELS,
                          "date_local": "Chicago date", "valid_coverage_pct": "Coverage (%)"})
            fig.add_hline(y=min_day_cov, line_dash="dash", line_color="#55667a")
            st.plotly_chart(style(fig, 320), width="stretch")
            st.caption(f"The dashed line marks the {min_day_cov}% minimum for daily summaries. "
                       "Each percentage uses the hours shown for one station on one date.")
            flags = base.quality_status.fillna("unknown").value_counts()
            if len(flags) == 1:
                st.write(f"All {len(base):,} source readings have status **{flags.index[0]}**.")
            else:
                st.dataframe(flags.rename_axis("Source status").reset_index(name="Readings"),
                             hide_index=True, width="stretch")

        st.subheader("How closely do hourly averages match verified daily values?")
        st.caption(f"Each comparison pairs one station and Chicago date with its verified daily mean. "
                   f"At least {min_day_cov}% coverage and one displayed reading are required.")
        d=load_daily(str(results_dir))
        if d.empty:
            st.info("Verified daily values are unavailable for comparison.")
        else:
            eligible=coverage[coverage.valid_coverage_pct>=min_day_cov][["location_name","date_local","hours_valid","valid_coverage_pct"]]
            calc=valid.groupby(["location_name","date_local"],as_index=False).pm25.mean().rename(columns={"pm25":"daily_mean_from_hours"})
            calc=calc.merge(eligible,on=["location_name","date_local"],how="inner")
            merged=calc.merge(d[["location_name","date_local","pm25"]].rename(columns={"pm25":"team_daily_pm25"}),
                on=["location_name","date_local"],how="inner")
            if merged.empty:
                st.info("No overlapping qualified days for the current selection")
            else:
                merged["difference"] = merged.daily_mean_from_hours-merged.team_daily_pm25
                a,b,c=st.columns(3)
                a.metric("Matched station-days",len(merged))
                b.metric("Mean absolute difference",f"{merged.difference.abs().mean():.2f} µg/m³")
                c.metric("Max absolute difference",f"{merged.difference.abs().max():.2f} µg/m³")
                with st.expander("Compare daily means and inspect the 30 largest differences"):
                    compare=px.scatter(merged,x="team_daily_pm25",y="daily_mean_from_hours",color="location_name",
                        **STATION_STYLE, labels={**HOURLY_LABELS, "team_daily_pm25":"Verified daily PM2.5 (µg/m³)",
                        "daily_mean_from_hours":"Mean of displayed hours (µg/m³)"})
                    lo=min(merged.team_daily_pm25.min(),merged.daily_mean_from_hours.min())
                    hi=max(merged.team_daily_pm25.max(),merged.daily_mean_from_hours.max())
                    compare.add_trace(go.Scatter(x=[lo,hi],y=[lo,hi],mode="lines",line=dict(dash="dash",color="gray"),name="1:1"))
                    st.plotly_chart(style(compare),width="stretch")
                    st.caption("Difference = mean of displayed hours − verified daily mean (µg/m³). "
                               "The dashed line marks equal values.")
                    largest = merged.sort_values("difference", key=lambda x: x.abs(), ascending=False).head(30)
                    st.dataframe(largest, hide_index=True, width="stretch", column_config={
                        "location_name": "Station", "date_local": "Date", "hours_valid": "Hours",
                        "valid_coverage_pct": st.column_config.NumberColumn("Coverage (%)", format="%.2f"),
                        "daily_mean_from_hours": st.column_config.NumberColumn("From hours", format="%.3f"),
                        "team_daily_pm25": "Verified", "difference": st.column_config.NumberColumn(
                            "Difference", format="%.3f")})

    with p_quality:
        st.subheader("Hourly records and export")
        cols=["location_name","sensor_id","local_label","datetime_utc","pm25","quality_status"]
        cols += [x for x in ("percent_coverage","observed_count","expected_count") if x in valid.columns]
        left, right = st.columns(2)
        left.download_button("Download hourly readings (CSV)",
            valid[cols].to_csv(index=False).encode("utf-8-sig"),
            "chicago_pm25_hourly_filtered.csv", "text/csv")
        right.download_button("Download station-day coverage (CSV)",
            coverage.to_csv(index=False).encode("utf-8-sig"),
            "chicago_pm25_hourly_coverage.csv", "text/csv")
        st.caption("The hourly CSV includes displayed readings and UTC timestamps. "
                   "The coverage CSV includes every selected station-day, including days with no readings.")
        if not only_valid:
            st.caption("With checks off, hours_valid and valid_coverage_pct in the coverage CSV "
                       "include displayed readings with quality flags.")
        with st.expander("Preview hourly readings"):
            preview = valid.sort_values(["location_name", "datetime_utc"])[
                ["location_name", "local_label", "pm25", "quality_status"]].copy()
            preview.columns = ["Station", "Chicago time", "PM2.5 (µg/m³)", "Quality status"]
            st.dataframe(preview, hide_index=True, width="stretch")
        if station_path.exists():
            with st.expander("Station coordinates and providers"):
                m = pd.read_csv(station_path)
                sites = m.loc[m.location_name.isin(stations),
                              ["location_name", "sensor_id", "latitude", "longitude", "provider"]].copy()
                sites.columns = ["Station", "Sensor ID", "Latitude", "Longitude", "Provider"]
                st.dataframe(sites, width="stretch", hide_index=True)


study_intro(frequency)
if frequency == "Daily":
    render_daily()
else:
    render_hourly()
