"""Reconcile parsed OpenAQ hours with the verified daily analysis panel."""

from dataclasses import dataclass
from itertools import combinations

import numpy as np
import pandas as pd

from .sensitivity import build_samples

# Column order returned by scripts/load_hourly_database.py:parse_source.
FIELDS = ("sensor_id", "datetime_utc", "interval_end_utc", "date_local", "hour_local",
          "pm25", "unit", "has_flags", "observed_count", "expected_count",
          "percent_coverage", "quality_status", "location_name")
KEY = ["sensor_id", "date_local"]


@dataclass(frozen=True)
class HourlyPanel:
    hours: pd.DataFrame
    comparison: pd.DataFrame
    missing: pd.MultiIndex
    aligned_hours: int


def reconcile(rows, daily, *, stations, start, end) -> HourlyPanel:
    """Require a valid, hour-aligned export for the specified daily snapshot.

    Input rows must come from parse_source, which verifies UTC, Chicago local
    fields, units, interval length and quality. Do not impute missing hours.
    """
    base = build_samples(daily, stations=stations, start=start, end=end).baseline
    hours = pd.DataFrame.from_records(rows, columns=FIELDS)
    if hours.empty or not hours.quality_status.eq("valid").all():
        raise ValueError("Analysis requires a nonempty export of valid hours")
    if not hours.sensor_id.map(stations).eq(hours.location_name).all():
        raise ValueError("Hourly sensor and station metadata disagree")
    hours["datetime_utc"] = pd.to_datetime(hours.datetime_utc, utc=True)
    hours["date_local"] = pd.to_datetime(hours.date_local)
    midnight = pd.date_range(start, pd.Timestamp(end) + pd.Timedelta(days=1),
                             freq="D", tz="America/Chicago")
    calendar = pd.date_range(midnight[0], midnight[-1], freq="h", inclusive="left")
    expected = pd.MultiIndex.from_product(
        [list(stations), calendar.tz_convert("UTC")], names=["sensor_id", "datetime_utc"]
    )
    actual = pd.MultiIndex.from_frame(hours[expected.names])
    if actual.has_duplicates or not actual.isin(expected).all():
        raise ValueError("Duplicate, off-hour or out-of-scope station timestamp")
    missing = expected.difference(actual)
    local_counts = calendar.tz_localize(None).normalize().value_counts()
    if not base.date_local.map(local_counts).eq(base.expected_count).all():
        raise ValueError("Daily expected counts disagree with Chicago calendar")

    stats = hours.groupby(KEY).pm25.agg(usable_hours="size", hourly_mean="mean",
                                      hourly_peak="max")
    comparison = base.merge(stats, on=KEY, how="left", validate="one_to_one")
    comparison["abs_error"] = (comparison.hourly_mean - comparison.pm25).abs()
    for bad, reason in [
        (comparison.usable_hours.ne(comparison.observed_count), "Hour count mismatch"),
        # Project comparison tolerance in µg/m³, not an API accuracy guarantee.
        (comparison.abs_error.gt(0.05 + 1e-10), "Daily mean difference exceeds 0.05"),
    ]:
        if bad.any():
            first = comparison.loc[bad].iloc[0]
            raise ValueError(f"{reason} on {bad.sum()} station-days, first at "
                             f"{first.location_name} {first.date_local.date()}")
    aligned = len(calendar) - missing.get_level_values("datetime_utc").nunique()
    return HourlyPanel(hours.sort_values(["sensor_id", "datetime_utc"]).reset_index(drop=True),
                       comparison, missing, aligned)


def aligned_means(panel: HourlyPanel) -> pd.DataFrame:
    """One equally weighted network mean per fully observed UTC hour."""
    hours = panel.hours
    wide = hours.pivot(index="datetime_utc", columns="sensor_id", values="pm25")
    values = wide.dropna().mean(axis=1).rename("pm25").to_frame()
    local = values.index.tz_convert("America/Chicago")
    values["date_local"] = local.tz_localize(None).normalize()
    values["hour_local"] = local.hour
    days = panel.comparison
    full = days.usable_hours.eq(days.expected_count).groupby(days.date_local).all()
    values["complete_day"] = values.date_local.isin(full.index[full])
    return values


def diurnal_profile(panel: HourlyPanel) -> pd.DataFrame:
    """Summarize network means by Chicago clock hour, weighting each date equally.

    Average repeated fall-back hours within a date before summarizing dates.
    Leave unobserved hours empty. The last column drops the highest network
    value separately in each hour, so it does not describe a common calendar.
    """
    aligned = aligned_means(panel)
    cells = aligned.groupby(["date_local", "hour_local"]).pm25.mean().reset_index()
    complete = cells.date_local.isin(aligned.loc[aligned.complete_day, "date_local"])
    group = cells.groupby("hour_local").pm25
    result = group.agg(dates="size", mean_pm25="mean", median="median")
    result["p90"] = group.quantile(.90)
    full = cells.loc[complete].groupby("hour_local").pm25
    result["full_dates"] = full.size()
    result["full_mean"] = full.mean()
    result["without_max"] = (group.sum() - group.max()) / (group.size() - 1).replace(0, float("nan"))
    result = result.reindex(range(24))
    counts = ["dates", "full_dates"]
    result[counts] = result[counts].fillna(0).astype(int)
    return result


def daily_windows(panel: HourlyPanel, *, full_days=False) -> pd.DataFrame:
    """One row per Chicago date with all nine aligned hours. Holidays follow weekday."""
    aligned = aligned_means(panel)
    if full_days:
        aligned = aligned.loc[aligned.complete_day]
    clock = aligned.groupby(["date_local", "hour_local"]).pm25.mean().unstack()
    # Exploratory windows chosen after inspecting the pooled diurnal profile.
    windows = {"morning": [7, 8, 9], "afternoon": [14, 15, 16], "evening": [18, 19, 20]}
    values = pd.DataFrame({
        name: clock.reindex(columns=hours).mean(axis=1, skipna=False)
        for name, hours in windows.items()
    }).dropna()
    values["morning_gap"] = values.morning - values.afternoon
    values["evening_gap"] = values.evening - values.afternoon
    values["weekend"] = values.index.dayofweek >= 5
    return values


def weekday_contrasts(days: pd.DataFrame, *, draws=10000, seed=42) -> pd.DataFrame:
    """Weekday minus weekend differences of within-date gaps, weighted by date.

    Resample observed Monday-Sunday clusters (including partial weeks) jointly
    for both groups. Report sensitivity to deleting each week in turn.
    """
    if days.empty or not days.index.is_unique:
        raise ValueError("Expected one record per eligible date")
    week = days.index.to_period("W-SUN")
    groups = days.groupby([week, "weekend"])
    counts = groups.size().unstack(fill_value=0).reindex(columns=[False, True], fill_value=0)
    n = counts.to_numpy(dtype=float)
    if (n > 0).sum(axis=0).min() < 2:
        raise ValueError("Need weekdays and weekends in at least two weeks each")
    weights = np.random.default_rng(seed).multinomial(len(n), np.full(len(n), 1 / len(n)), draws)
    denominators = weights @ n
    if (denominators == 0).any():
        raise ValueError("A weekly bootstrap draw lacks a day type")
    rows = {}
    for gap in ("morning_gap", "evening_gap"):
        sums = groups[gap].sum().unstack(fill_value=0).reindex_like(counts).to_numpy()
        means = sums.sum(axis=0) / n.sum(axis=0)
        boot = (weights @ sums) / denominators
        low, high = np.quantile(boot[:, 0] - boot[:, 1], [.025, .975])
        omitted = (sums.sum(axis=0) - sums) / (n.sum(axis=0) - n)
        contrasts = omitted[:, 0] - omitted[:, 1]
        rows[gap] = dict(weeks=len(n), weekday=means[0], weekend=means[1],
                         difference=means[0] - means[1], lower=low, upper=high,
                         omit_week_min=contrasts.min(), omit_week_max=contrasts.max())
    return pd.DataFrame.from_dict(rows, orient="index")


def station_day_peaks(panel: HourlyPanel) -> pd.DataFrame:
    """Compare the observed maximum and mean of exactly the same hourly values.

    Partial days may miss the true maximum. A zero mean has no defined ratio.
    """
    days = panel.comparison[KEY + ["location_name", "usable_hours", "expected_count",
                                   "hourly_mean", "hourly_peak"]].copy()
    days["complete"] = days.usable_hours.eq(days.expected_count)
    days["peak_gap"] = days.hourly_peak - days.hourly_mean
    days["peak_ratio"] = days.hourly_peak / days.hourly_mean.where(days.hourly_mean > 0)
    return days


def peak_summary(days: pd.DataFrame) -> pd.DataFrame:
    """Count station-days and distinct dates separately. Cutoffs are descriptive."""
    rows = {}
    for name, group in (("complete", days.loc[days.complete]),
                        ("partial", days.loc[~days.complete]), ("all", days)):
        twice = group.peak_ratio.ge(2)
        rows[name] = dict(
            station_days=len(group), dates=group.date_local.nunique(),
            median_gap=group.peak_gap.median(), p90_gap=group.peak_gap.quantile(.9),
            median_ratio=group.peak_ratio.dropna().median(), defined_ratios=group.peak_ratio.count(),
            n_ge_2x=twice.sum(), dates_ge_2x=group.loc[twice, "date_local"].nunique(),
            n_ge_3x=group.peak_ratio.ge(3).sum(),
        )
    return pd.DataFrame.from_dict(rows, orient="index")


def high_hours(panel: HourlyPanel, quantile=.90) -> pd.DataFrame:
    """Use each sensor's empirical percentile across the observed study period."""
    return flag_readings(panel.hours, quantile)


def flag_readings(readings: pd.DataFrame, quantile=.90) -> pd.DataFrame:
    """Flag observed readings before aligning sensors or counting runs."""
    if not 0 < quantile < 1:
        raise ValueError("Expected a quantile strictly between zero and one")
    hours = readings.sort_values(["sensor_id", "datetime_utc"]).copy()
    hours["threshold"] = hours.groupby("sensor_id").pm25.transform("quantile", q=quantile)
    hours["high"] = hours.pm25.ge(hours.threshold)
    return hours


def station_episodes(panel: HourlyPanel, quantile=.90) -> pd.DataFrame:
    """Observed high runs per sensor. End is exclusive. Never bridge a missing hour.

    Mark a boundary censored when its adjacent hour was not observed, including
    the study edges. Only runs with both neighbors observed have known lengths.
    """
    return runs_from_flags(high_hours(panel, quantile))


def runs_from_flags(flagged: pd.DataFrame) -> pd.DataFrame:
    """Group the sorted output of flag_readings without crossing gaps."""
    hours = flagged.copy()
    step = pd.Timedelta(hours=1)
    times = hours.groupby("sensor_id").datetime_utc
    hours["left_censored"] = times.diff().ne(step)
    hours["right_censored"] = times.diff(-1).ne(-step)
    high = hours.loc[hours.high].copy()
    high["run"] = high.groupby("sensor_id").datetime_utc.diff().ne(step).cumsum()
    runs = high.groupby("run").agg(
        sensor_id=("sensor_id", "first"), location_name=("location_name", "first"),
        threshold=("threshold", "first"), start_utc=("datetime_utc", "first"),
        end_utc=("datetime_utc", "last"), hours=("pm25", "size"), peak=("pm25", "max"),
        left_censored=("left_censored", "first"), right_censored=("right_censored", "last"),
    ).reset_index(drop=True)
    runs["end_utc"] += step
    runs["bounded"] = ~(runs.left_censored | runs.right_censored)
    return runs


def episode_summary(runs: pd.DataFrame) -> pd.DataFrame:
    """Separate observed fragments from runs with known start and end."""
    rows = {}
    for label, frame in (("observed", runs), ("bounded", runs.loc[runs.bounded])):
        lengths = frame.hours
        rows[label] = dict(runs=len(frame), station_hours=lengths.sum(),
                           one_hour=lengths.eq(1).sum(), two_to_five=lengths.between(2, 5).sum(),
                           six_plus=lengths.ge(6).sum(), hours_in_six_plus=lengths[lengths.ge(6)].sum(),
                           median_hours=lengths.median(), longest_hours=lengths.max())
    return pd.DataFrame.from_dict(rows, orient="index")


def aligned_flags(panel: HourlyPanel, quantile=.90) -> pd.DataFrame:
    """Compute thresholds before restricting comparisons to fully reported hours."""
    hours = high_hours(panel, quantile)
    flags = hours.pivot(index="datetime_utc", columns="sensor_id", values="high")
    return flags.dropna().astype(bool).sort_index()


def synchrony_counts(flags: pd.DataFrame) -> pd.DataFrame:
    """Distribution of high sensor counts per UTC hour, including zero."""
    n = flags.sum(axis=1)
    bins = pd.RangeIndex(flags.shape[1] + 1, name="stations_high")
    counts = n.value_counts().reindex(bins, fill_value=0).rename("hours")
    any_high = n.gt(0).sum()
    result = counts.to_frame()
    result["pct_all"] = 100 * counts / len(flags) if len(flags) else np.nan
    result["pct_given_any"] = 100 * counts / any_high if any_high else np.nan
    result.loc[0, "pct_given_any"] = np.nan
    return result


def pair_overlap(flags: pd.DataFrame, lags=(0,)) -> pd.DataFrame:
    """Jaccard overlap of high hours. Positive lag compares A(t) with B(t+lag).

    Shift timestamps, not row positions. Both endpoints must be fully observed.
    """
    records = []
    for lag in lags:
        if isinstance(lag, bool) or not isinstance(lag, (int, np.integer)):
            raise ValueError("Lags must be integer hours")
        later = flags.shift(-int(lag), freq="h")
        common = flags.index.intersection(later.index)
        for a, b in combinations(flags.columns, 2):
            x, y = flags.loc[common, a], later.loc[common, b]
            both, either = int((x & y).sum()), int((x | y).sum())
            records.append(dict(sensor_a=a, sensor_b=b, lag_hours=lag, paired=len(common),
                                both=both, either=either, jaccard=both / either if either else np.nan))
    return pd.DataFrame(records)
