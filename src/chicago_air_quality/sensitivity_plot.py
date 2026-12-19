"""Build a static, offline summary of the winter coverage comparison."""

from matplotlib.figure import Figure

from .sensitivity import CoverageSamples, block_intervals, station_rankings

INK = "#152f49"
MUTED = "#496579"
TEAL = "#00786e"
RUST = "#b44a16"


def coverage_figure(samples: CoverageSamples, left: str, right: str) -> Figure:
    """Show the full ranking and uncertainty for a selected station contrast."""
    ranks = station_rankings(samples)
    if ranks.baseline_rank.duplicated().any() or ranks.matched_rank.duplicated().any():
        raise ValueError("The winter slope chart requires distinct station ranks")
    intervals = block_intervals(samples, left, right, block_days=7, draws=10000, seed=42)
    summary = samples.summary()
    n, m = (int(summary.loc[k, "dates"]) for k in ("baseline", "matched"))
    fig = Figure(figsize=(11, 8), facecolor="white")

    def label(x, y, text, size=11, color=INK, bold=False, align="left"):
        fig.text(x, y, text, fontsize=size, color=color, ha=align, va="center",
                 weight="bold" if bold else "normal")

    label(.05, .945, "How does full coverage affect PM2.5 rankings?", 21, bold=True)
    label(.05, .897, "Chicago area   /   Dec 2025 – Feb 2026   /   Daily mean concentrations in µg/m³", 12, MUTED)
    label(.05, .823, f"Baseline  ·  {n} days", 14, bold=True)
    label(.95, .823, f"Matched  ·  {m} days", 14, bold=True, align="right")
    label(.5, .823, "RANK BY MEAN", 10, MUTED, True, "center")
    slope = fig.add_axes([.34, .505, .32, .26])
    slope.set_axis_off()
    slope.set(xlim=(-.05, 1.05), ylim=(len(ranks) + .3, .7))
    for row in ranks.itertuples():
        a, b = row.baseline_rank, row.matched_rank
        color = TEAL if b < a else RUST if b > a else MUTED
        slope.plot([0, 1], [a, b], color=color, lw=2.6 if a != b else 1.2, marker="o")
        for rank, x, value, side in [(a, .05, row.baseline_mean, 0),
                                     (b, .71, row.matched_mean, 1)]:
            y = .505 + .26 * (len(ranks) + .3 - rank) / (len(ranks) - .4)
            label(x, y, f"{rank:g}   {row.location_name}", 12, color, a != b)
            label(.95 if side else .29, y, f"{value:.3f}", 12, color, True, "right")
    label(.05, .45, "Matched dates require full hourly coverage at every station. Ranks use unrounded means.", 11, MUTED)
    label(.05, .375, f"Mean daily gap   /   {left} minus {right}", 16, bold=True)
    label(.95, .375, "Estimate  [95% interval]", 11, MUTED, True, "right")
    forest = fig.add_axes([.27, .157, .39, .178])
    forest.axvline(0, color=MUTED, ls="--", lw=1)
    forest.set(ylim=(2.5, -.5), yticks=[])
    forest.spines[:].set_visible(False)
    forest.tick_params(axis="x", colors=MUTED, length=0)
    forest.grid(axis="x", color="#e0e8ef")
    forest.set_axisbelow(True)
    for i, (name, row) in enumerate(zip(("Baseline", "Matched", "Matched − baseline"),
                                         intervals.itertuples())):
        color = TEAL if i == 2 else INK
        y = .157 + .178 * (2.5 - i) / 3
        label(.05, y, name, 11, color, i == 2)
        forest.plot([row.lower, row.upper], [i, i], "|-", color=color, lw=2, ms=9)
        forest.plot(row.estimate, i, "o", color=color, ms=8)
        label(.95, y, f"{row.estimate:+.3f}  [{row.lower:+.3f}, {row.upper:+.3f}]",
              11, color, i == 2, "right")
    label(.05, .068, "Exploratory 95% percentile intervals in µg/m³ from 10,000 paired moving-block draws (7 days per block).", 10, MUTED)
    label(.05, .036, "Source  ·  AirNow via OpenAQ   /   One winter only. Station pairs were selected after reviewing the rankings.", 10, MUTED)
    return fig
