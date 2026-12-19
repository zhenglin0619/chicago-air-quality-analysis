"""Offline figures for the five-monitor winter analysis."""

import numpy as np
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.figure import Figure
from matplotlib.ticker import PercentFormatter

from .hourly_analysis import (aligned_flags, diurnal_profile, pair_overlap,
                              station_day_peaks, station_episodes)

INK, MUTED, TEAL, RUST = "#152f49", "#496579", "#00786e", "#b44a16"


def _canvas(number, title, subtitle, note):
    fig = Figure(figsize=(11, 6.5), facecolor="white")
    fig.text(.06, .935, f"{number:02}    /    CHICAGO AREA     •     WINTER 2025–26",
             size=10, color=TEAL, weight="bold")
    fig.text(.06, .852, title, size=19, color=INK, weight="bold")
    fig.text(.06, .795, subtitle, size=11, color=MUTED)
    fig.text(.06, .045, note, size=10, color=MUTED)
    fig.text(.95, .045, "AirNow via OpenAQ", ha="right", size=10, color=MUTED)
    return fig


def _axes(fig):
    ax = fig.add_axes([.11, .20, .84, .49])
    ax.spines[:].set_visible(False)
    ax.tick_params(length=0, pad=7, colors=MUTED)
    ax.grid(axis="y", color="#dee7ec")
    ax.set_axisbelow(True)
    return ax


def profile_figure(panel):
    p = diurnal_profile(panel)
    fig = _canvas(1, "How does PM2.5 vary over the day?",
                  f"Five-station mean by Chicago hour   /   {panel.aligned_hours:,} aligned hours   /   µg/m³",
                  "Each date has equal weight within a clock hour. Missing hours are excluded.")
    ax = _axes(fig)
    for col, label, style, color in [
        ("mean_pm25", "All aligned hours", "o-", TEAL),
        ("full_mean", f"Complete dates only (n = {p.full_dates.max()})", "s--", RUST),
    ]:
        ax.plot(p.index, p[col], style, color=color, ms=5, lw=2, label=label)
    ax.set_xticks(range(0, 24, 2), [f"{i:02}:00" for i in range(0, 24, 2)])
    ax.set_xlim(-.3, 23.3)
    ax.margins(y=.15)
    ax.legend(frameon=False, ncol=2, loc="lower left", bbox_to_anchor=(0, 1.02))
    return fig


def peak_figure(panel):
    days = station_day_peaks(panel)
    days = days.loc[days.complete & days.peak_ratio.notna()]
    if days.empty:
        raise ValueError("Peak figure requires complete station-days")
    high = days.peak_ratio.ge(2)
    fig = _canvas(2, f"Peak ≥ 2× daily mean on {high.sum()} of {len(days)} station-days",
                  "Complete station-days with positive means   /   Daily mean and peak from the same hours   /   µg/m³",
                  "The dashed line marks twice the daily mean. It is a descriptive reference.")
    ax = _axes(fig)
    xlim = days.hourly_mean.max() * 1.1
    ax.plot([0, xlim], [0, 2*xlim], "--", color=MUTED, lw=1.3)
    for mask, label, color in [(~high, "Below 2×", TEAL), (high, "At least 2×", RUST)]:
        ax.scatter(days.hourly_mean[mask], days.hourly_peak[mask], color=color, label=label,
                   s=30, alpha=.7, edgecolor="white", linewidth=.4)
    ax.set(xlim=(0, xlim), ylim=(0, days.hourly_peak.max()*1.12))
    ax.set_xlabel("Daily mean", color=INK, labelpad=8)
    ax.set_ylabel("Hourly peak", color=INK, labelpad=8)
    ax.legend(frameon=False, ncol=2, loc="lower left", bbox_to_anchor=(0, 1.02))
    row = days.loc[days.hourly_peak.idxmax()]
    ax.annotate(f"{row.location_name}   /   {row.date_local:%b %d}   /   {row.hourly_peak:g}",
                (row.hourly_mean, row.hourly_peak), xytext=(-12, -3), textcoords="offset points",
                ha="right", color=RUST, weight="bold")
    return fig


def duration_figure(panel):
    fig = _canvas(3, "How much time falls in sustained high periods?",
                  "Each station uses its own winter threshold. Only runs with both boundaries observed are included.",
                  "A station-hour counts one monitor for one hour. Gaps break a run.")
    ax = _axes(fig)
    positions = np.array([0, 1, 2, 3.5, 4.5, 5.5])
    for i, q in enumerate((.90, .95)):
        runs = station_episodes(panel, q)
        hours = runs.loc[runs.bounded, "hours"]
        if hours.empty:
            raise ValueError("Duration figure requires bounded runs")
        masks = [hours.eq(1), hours.between(2, 5), hours.ge(6)]
        for shift, color, label, shares in [
            (-.19, INK, "Share of runs", [m.mean() for m in masks]),
            (.19, TEAL, "Share of high station-hours", [hours[m].sum()/hours.sum() for m in masks]),
        ]:
            bars = ax.bar(positions[i*3:i*3+3] + shift, shares, .36, color=color,
                          label=label if i == 0 else None)
            ax.bar_label(bars, labels=[f"{x:.1%}" for x in shares], padding=4, color=color)
    ax.set_xticks(positions, [f"P{q}  ·  {s}" for q in (90, 95) for s in ("1 h", "2–5 h", "6+ h")])
    ax.yaxis.set_major_formatter(PercentFormatter(1))
    ax.set_ylim(0, ax.get_ylim()[1]*1.12)
    ax.legend(frameon=False, ncol=2, loc="lower left", bbox_to_anchor=(0, 1.02))
    return fig


def overlap_figure(panel):
    fig = _canvas(4, "Which stations had high PM2.5 at the same time?",
                  f"Jaccard overlap   /   Hours when both stations were high ÷ hours when either was high   /   {panel.aligned_hours:,} aligned hours",
                  "Each station uses its own winter percentile. Darker cells indicate more overlap.")
    names = panel.hours.groupby("sensor_id").location_name.first()
    cmap = LinearSegmentedColormap.from_list("overlap", ["#edf5f6", "#75c9ba", "#07566a"])
    for x, q in [(.18, .90), (.61, .95)]:
        pairs = pair_overlap(aligned_flags(panel, q))
        matrix = pairs.pivot(index="sensor_a", columns="sensor_b", values="jaccard")
        matrix = matrix.reindex(index=names.index, columns=names.index)
        values = matrix.combine_first(matrix.T).to_numpy()
        ax = fig.add_axes([x, .225, .30, .49])
        ax.imshow(values, cmap=cmap, vmin=.30, vmax=.70)
        ax.set_title(f"P{q*100:.0f}", color=INK, weight="bold", pad=8)
        ax.set_xticks(range(len(names)), names, rotation=28, ha="right")
        ax.set_yticks(range(len(names)), names)
        ax.tick_params(length=0, labelsize=9, colors=MUTED)
        ax.spines[:].set_visible(False)
        for (i, j), value in np.ndenumerate(values):
            label = "—" if i == j else f"{value:.3f}" if np.isfinite(value) else "n/a"
            ax.text(j, i, label, ha="center", va="center", size=10,
                    color="white" if value > .62 else INK)
    return fig


def save_figures(panel, directory):
    """Require a fresh directory so prior results cannot be overwritten."""
    if directory.exists():
        raise FileExistsError(directory)
    figures = {}
    for name, build in [("diurnal", profile_figure), ("peaks", peak_figure),
                        ("duration", duration_figure), ("overlap", overlap_figure)]:
        figures[name] = build(panel)
    directory.mkdir(parents=True, exist_ok=False)
    for name, figure in figures.items():
        figure.savefig(directory / f"{name}.png", dpi=160)
