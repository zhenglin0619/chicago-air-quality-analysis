"""Reconcile parsed OpenAQ hours with the verified daily analysis panel."""

from dataclasses import dataclass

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
