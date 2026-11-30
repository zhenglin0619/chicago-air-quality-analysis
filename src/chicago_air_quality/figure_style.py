"""Shared look for every analysis figure: palette, ink colors, header/footer layout, export.

Station colors follow a fixed categorical order that was checked for colorblind separation
(OKLab distance under simulated protanopia, deuteranopia and tritanopia). Each station keeps
its color in every figure, and every figure also names stations in text, so identity never
depends on color alone.
"""

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

# Fixed order: CHI_COM, ALSIP, CHI_SP, Cicero Liberty, SCHILPRK.
STATION_COLORS = ['#2a78d6', '#eb6834', '#1baf7a', '#eda100', '#e87ba4']

INK = '#0b0b0b'          # titles, values
INK_SECONDARY = '#52514e'  # subtitles, labels
INK_MUTED = '#898781'    # axis ticks, footnotes
GRID = '#e1e0d9'
AXIS = '#c3c2b7'
SURFACE = '#ffffff'
EMPHASIS = '#172a3a'     # medians, baselines, reference marks

# Single-hue sequential ramp (light -> dark blue) for magnitudes.
SEQUENTIAL = ['#f2f7fd', '#cde2fb', '#9ec5f4', '#6da7ec', '#3987e5', '#256abf', '#184f95', '#0d366b']

# WHO 2021 Air Quality Guideline, 24-hour PM2.5 (µg/m³). Reference context only.
WHO_24H_GUIDELINE = 15

PERIOD_LABEL = 'December 1, 2025 – February 28, 2026 · Chicago local dates'


def short_date(value, _position=None):
    """'Feb 15' without a zero pad; portable (strftime '%-d' fails on Windows)."""
    import matplotlib.dates as mdates
    import pandas as pd
    day = pd.Timestamp(mdates.num2date(value)) if isinstance(value, (int, float)) else pd.Timestamp(value)
    return f'{day:%b} {day.day}'


def apply_style():
    plt.rcParams.update({
        'font.family': 'DejaVu Sans', 'font.size': 10.5,
        'text.color': INK, 'axes.labelcolor': INK_SECONDARY,
        'axes.edgecolor': AXIS, 'axes.linewidth': .8,
        'axes.spines.top': False, 'axes.spines.right': False,
        'axes.titleweight': 'bold', 'axes.titlesize': 11.5, 'axes.titlelocation': 'left',
        'axes.titlecolor': INK, 'axes.titlepad': 8,
        'xtick.color': INK_MUTED, 'ytick.color': INK_MUTED,
        'xtick.labelcolor': INK_SECONDARY, 'ytick.labelcolor': INK_SECONDARY,
        'grid.color': GRID, 'grid.linewidth': .8,
        'legend.frameon': False, 'legend.fontsize': 9.5,
        'figure.facecolor': SURFACE, 'axes.facecolor': SURFACE,
        'savefig.facecolor': SURFACE, 'svg.fonttype': 'none',
    })


def new_figure(width, height, title, subtitle, footnote, top_in=1.0, bottom_in=.75,
               left_in=.85, right_in=.3):
    """Create a figure with a left-aligned title block and footnote at fixed inch offsets.

    Returns the figure; callers add axes inside the reserved plotting area via
    ``fig.subplots_adjust`` defaults set here (left/right/top/bottom in figure fractions).
    """
    fig = plt.figure(figsize=(width, height))
    x = left_in / width
    fig.text(x, 1 - .32/height, title, fontsize=17, weight='bold', color=INK, va='baseline')
    fig.text(x, 1 - .6/height, subtitle, fontsize=10.5, color=INK_SECONDARY, va='baseline')
    if footnote:
        fig.text(x, .22/height, footnote, fontsize=8.8, color=INK_MUTED, va='baseline', wrap=True)
    fig.subplotpars.update(left=x, right=1 - right_in/width, top=1 - top_in/height,
                           bottom=bottom_in/height)
    return fig


def recessive_grid(ax, axis='y'):
    ax.grid(axis=axis, color=GRID, linewidth=.8)
    ax.set_axisbelow(True)
    ax.tick_params(length=0 if axis == 'y' else 3.5)


def save(fig, output, name):
    fig.savefig(output / f'{name}.png', dpi=160)
    fig.savefig(output / f'{name}.svg')
    plt.close(fig)
