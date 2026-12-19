"""Coverage sensitivity for verified daily PM2.5 exports, using Chicago local dates."""

from collections.abc import Mapping
from dataclasses import dataclass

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
