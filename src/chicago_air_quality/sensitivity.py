"""Coverage sensitivity for verified daily PM2.5 exports, using Chicago local dates."""

from collections.abc import Mapping
from dataclasses import dataclass
from itertools import combinations

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class CoverageSamples:
    baseline: pd.DataFrame
    complete: pd.DataFrame
    matched: pd.DataFrame

    def summary(self) -> pd.DataFrame:
        """Count records, distinct dates and equally weighted station-day means."""
        return pd.DataFrame.from_dict({
            name: {
                "station_days": len(frame),
                "dates": frame["date_local"].nunique(),
                "mean_pm25": frame["pm25"].mean(),
            }
            for name, frame in (
                ("baseline", self.baseline),
                ("complete", self.complete),
                ("matched", self.matched),
            )
        }, orient="index")


def build_samples(daily: pd.DataFrame, *, stations: Mapping[int, str],
                  start: str, end: str) -> CoverageSamples:
    """Subset an already verified 75% panel. Fail on missing baseline keys.

    Complete keeps individual full station-days. Matched keeps every station
    on a date only when all selected stations have full coverage.
    """
    required = {"run_id", "sensor_id", "location_name", "date_local", "unit",
                "pm25", "observed_count", "expected_count", "percent_coverage"}
    missing = required.difference(daily.columns)
    if missing:
        raise ValueError(f"Missing columns: {sorted(missing)}")
    df = daily.copy()
    if df[list(required)].isna().any().any() or df["run_id"].nunique() != 1:
        raise ValueError("Expected one verified run with no missing required values")
    if not df["unit"].eq("µg/m³").all():
        raise ValueError("Expected PM2.5 in µg/m³")
    df["date_local"] = pd.to_datetime(df["date_local"], format="%Y-%m-%d")
    dates = pd.date_range(start, end, freq="D")
    if not stations or dates.empty:
        raise ValueError("Expected a nonempty station set and date range")
    if not df["sensor_id"].map(stations).eq(df["location_name"]).all():
        raise ValueError("Unexpected sensor or station name")
    keys = ["sensor_id", "date_local"]
    if df.duplicated(keys).any():
        raise ValueError("Duplicate station-day")
    if len(df) != len(stations) * len(dates) or not df["date_local"].isin(dates).all():
        raise ValueError("Incomplete or out-of-scope baseline panel")

    for col in ("pm25", "observed_count", "expected_count", "percent_coverage"):
        df[col] = pd.to_numeric(df[col], errors="raise")
        if not np.isfinite(df[col]).all() or (df[col] < 0).any():
            raise ValueError(f"Invalid {col}")
    observed, expected = df["observed_count"], df["expected_count"]
    if ((expected <= 0) | (observed > expected) | (observed % 1 != 0)
            | (expected % 1 != 0)).any():
        raise ValueError("Invalid hourly counts")
    coverage = df["percent_coverage"]
    # OpenAQ reports rounded percentages, e.g. 23/24 hours is reported as 96%.
    if not coverage.between(75, 100).all() or (coverage - 100 * observed / expected).abs().gt(0.5).any():
        raise ValueError("Coverage outside policy or inconsistent with hourly counts")

    df = df.sort_values(keys).reset_index(drop=True)
    full = df["observed_count"].eq(df["expected_count"]) & df["percent_coverage"].eq(100)
    common = full.groupby(df["date_local"]).transform("all")
    return CoverageSamples(df, df.loc[full].copy(), df.loc[common].copy())


def station_rankings(samples: CoverageSamples) -> pd.DataFrame:
    """Rank unrounded means, highest first. Ties share the average rank."""
    names = samples.baseline[["sensor_id", "location_name"]].drop_duplicates()
    if names["location_name"].duplicated().any():
        raise ValueError("Station names must uniquely identify sensors")
    result = names.set_index("sensor_id")
    for label in ("baseline", "complete", "matched"):
        group = getattr(samples, label).groupby("sensor_id")["pm25"]
        result[label + "_days"] = group.size().reindex(result.index, fill_value=0)
        result[label + "_mean"] = group.mean()
        result[label + "_rank"] = result[label + "_mean"].rank(ascending=False)
    result["mean_change"] = result.matched_mean - result.baseline_mean
    result["pct_change"] = 100 * result.mean_change / result.baseline_mean.replace(0, np.nan)
    return result.sort_values(["baseline_rank", "location_name"])


def _daily_pair(samples: CoverageSamples, left: str, right: str) -> pd.DataFrame:
    identities = samples.baseline[["sensor_id", "location_name"]].drop_duplicates()
    if identities["location_name"].duplicated().any():
        raise ValueError("Station names must uniquely identify sensors")
    values = samples.baseline.pivot(index="date_local", columns="location_name", values="pm25")
    if left == right or left not in values or right not in values:
        raise ValueError("Select two distinct station names from the panel")
    full = samples.complete
    dates = full[full.location_name.isin([left, right])].groupby("date_local").size()
    return pd.DataFrame({
        "gap": values[left] - values[right],
        "pair_full": values.index.isin(dates[dates.eq(2)].index),
        "matched": values.index.isin(samples.matched.date_local),
    }).sort_index()


def paired_summary(samples: CoverageSamples, left: str, right: str) -> pd.DataFrame:
    """Summarize same-date differences (left minus right). Groups overlap."""
    pair = _daily_pair(samples, left, right)
    rows = {}
    for label, gap in {
        "baseline": pair.gap,
        "pair_full": pair.gap[pair.pair_full],
        "matched": pair.gap[pair.matched],
        "excluded": pair.gap[~pair.matched],
        "either_incomplete": pair.gap[~pair.pair_full],
        "other_only_incomplete": pair.gap[pair.pair_full & ~pair.matched],
    }.items():
        rows[label] = dict(days=len(gap), mean_gap=gap.mean(), median_gap=gap.median(),
                           left_higher=gap.gt(0).sum(), right_higher=gap.lt(0).sum(),
                           tied=gap.eq(0).sum())
    return pd.DataFrame.from_dict(rows, orient="index")


def block_intervals(samples: CoverageSamples, left: str, right: str, *,
                    block_days: int = 7, draws: int = 10000, seed: int = 42) -> pd.DataFrame:
    """Exploratory 95% moving-block percentile intervals for paired mean gaps.

    Resample consecutive dates on the original calendar. Carry the common-date
    mask with each block to preserve the nesting of matched within baseline.
    Assumes approximately stationary short-range dependence within this winter.
    """
    pair = _daily_pair(samples, left, right)
    n = len(pair)
    if not 1 <= block_days < n or draws < 2:
        raise ValueError("Require 1 <= block_days < panel length and at least two draws")
    if not pair.matched.any():
        raise ValueError("No matched dates available")
    rng = np.random.default_rng(seed)
    starts = rng.integers(0, n - block_days + 1, (draws, (n + block_days - 1) // block_days))
    idx = (starts[:, :, None] + np.arange(block_days)).reshape(draws, -1)[:, :n]
    mask = pair.matched.to_numpy()[idx]
    if not mask.any(axis=1).all():
        raise ValueError("A bootstrap draw has no matched dates")
    gaps = pair.gap.to_numpy()[idx]
    baseline = gaps.mean(axis=1)
    matched = np.where(mask, gaps, 0).sum(axis=1) / mask.sum(axis=1)
    b, m = pair.gap.mean(), pair.gap[pair.matched].mean()
    estimates = np.column_stack([baseline, matched, matched - baseline])
    low, high = np.quantile(estimates, [0.025, 0.975], axis=0)
    return pd.DataFrame({"estimate": [b, m, m - b], "lower": low, "upper": high},
                        index=["baseline_gap", "matched_gap", "change_in_gap"])


def _pearson(pair: pd.DataFrame) -> float:
    """Return NaN for insufficient or constant paired observations."""
    if len(pair) < 2 or pair.nunique().min() < 2:
        return np.nan
    return float(pair.iloc[:, 0].corr(pair.iloc[:, 1]))


def pair_correlations(samples: CoverageSamples) -> pd.DataFrame:
    """Compare all unordered pairs without treating gaps as consecutive days."""
    names = samples.baseline.groupby("sensor_id")["location_name"].first()
    if len(names) < 2:
        raise ValueError("At least two sensors are required")
    dates = pd.DatetimeIndex(samples.baseline.date_local.unique()).sort_values()
    rows = []
    for policy, frame in (("baseline", samples.baseline), ("pair_full", samples.complete),
                          ("matched", samples.matched)):
        values = frame.pivot(index="date_local", columns="sensor_id", values="pm25")
        # Restore the validated full calendar before differencing, including
        # dates on which no station was retained.
        values = values.reindex(index=dates, columns=names.index)
        changes = values.diff()
        for a, b in combinations(names.index, 2):
            levels = values[[a, b]].dropna()
            steps = changes[[a, b]].dropna()
            rows.append(dict(policy=policy, sensor_a=a, sensor_b=b,
                             station_a=names[a], station_b=names[b],
                             n_dates=len(levels), n_consecutive_changes=len(steps),
                             pearson_levels=_pearson(levels),
                             spearman_levels=_pearson(levels.rank()),
                             pearson_changes=_pearson(steps)))
    result = pd.DataFrame(rows)
    for metric in ("pearson_levels", "pearson_changes"):
        base = result.groupby(["sensor_a", "sensor_b"])[metric].transform(lambda s: s.iloc[0])
        result["delta_" + metric] = result[metric] - base
    return result


def peak_dates(samples: CoverageSamples) -> pd.DataFrame:
    """All tied maxima for fixed-panel daily means and ranges, in µg/m³."""
    rows = []
    for policy, frame in (("baseline", samples.baseline), ("matched", samples.matched)):
        daily = frame.groupby("date_local")["pm25"]
        for metric, series in (("mean", daily.mean()), ("range", daily.max() - daily.min())):
            for date, value in series[series.eq(series.max())].items():
                rows.append(dict(policy=policy, metric=metric, date_local=date, value=value))
    return pd.DataFrame(rows, columns=["policy", "metric", "date_local", "value"])


def lag_diagnostics(samples: CoverageSamples, left: str, right: str,
                    lags=(1, 2, 3, 7, 14)) -> pd.DataFrame:
    """Pearson correlations at calendar lags, using observed endpoints only.

    The matched gap stays on the original calendar. The retention indicator
    describes clustering of the dates selected by the all-station rule.
    """
    pair = _daily_pair(samples, left, right)
    series = {
        "panel_mean": samples.baseline.groupby("date_local")["pm25"].mean(),
        "baseline_gap": pair.gap,
        "matched_gap": pair.gap.where(pair.matched),
        "retained": pair.matched.astype(float),
    }
    rows = []
    for lag in lags:
        if isinstance(lag, bool) or not isinstance(lag, (int, np.integer)) or lag < 1:
            raise ValueError("Expected positive integer calendar lags")
        row = {"lag_days": lag}
        for name, values in series.items():
            endpoints = pd.concat([values, values.shift(int(lag))], axis=1).dropna()
            row[name + "_r"] = _pearson(endpoints)
            if name in ("baseline_gap", "matched_gap"):
                row[name + "_n"] = len(endpoints)
        rows.append(row)
    return pd.DataFrame(rows)
