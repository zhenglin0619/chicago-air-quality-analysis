"""Audit the winter hourly CSV without writing to SQLite or calling OpenAQ."""

import argparse
from pathlib import Path

import pandas as pd

from chicago_air_quality.hourly_analysis import (
    daily_windows, diurnal_profile, episode_summary, peak_summary,
    aligned_flags, pair_overlap, synchrony_counts,
    reconcile, station_day_peaks, station_episodes, weekday_contrasts,
)
from load_hourly_database import parse_source

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hourly", type=Path, default=ROOT / "data/hourly/hourly_pm25.csv")
    parser.add_argument("--figures", type=Path, help="Save four PNGs in a new directory")
    args = parser.parse_args()
    meta = pd.read_csv(ROOT / "data/samples/2025-12-01_2026-02-28/selected_stations.csv")
    stations = meta.set_index("sensor_id", verify_integrity=True).location_name.to_dict()
    daily = pd.read_csv(ROOT / "docs/results/winter_75_final/daily_values.csv")
    try:
        panel = reconcile(parse_source(args.hourly.read_bytes()), daily, stations=stations,
                          start="2025-12-01", end="2026-02-28")
    except (OSError, ValueError) as exc:
        parser.error(f"{exc}. See docs/hourly_pipeline.md for hourly data preparation.")
    day = panel.comparison
    print(f"Valid station-hours: {len(panel.hours):,} / {len(panel.hours)+len(panel.missing):,}")
    print(f"Missing station-hours: {len(panel.missing)}")
    print(f"Hours with all stations reporting: {panel.aligned_hours:,}")
    print(f"Station-days reconciled: {len(day)}")
    print(f"Maximum absolute daily mean difference: {day.abs_error.max():.6f} µg/m³")
    print(day.groupby("location_name").agg(hours=("usable_hours", "sum"),
                                           expected=("expected_count", "sum"),
                                           max_abs_error=("abs_error", "max")).round(6))

    print("\nChicago local hour | equally weighted five-station means (µg/m³)")
    print("full_mean uses complete dates only. without_max omits one maximum per hour.")
    print(diurnal_profile(panel).round(3).to_string())

    print("\nLocal windows [07,10), [14,17), [18,21). Gaps subtract afternoon (µg/m³).")
    print("Weekday minus weekend | exploratory 95% weekly bootstrap, 10000 draws, seed 42")
    for full, label in [(False, "All nine hours aligned"), (True, "Full dates only")]:
        days = daily_windows(panel, full_days=full)
        summary = days.groupby("weekend").mean()
        summary.insert(0, "dates", days.groupby("weekend").size())
        print(label)
        print(summary.rename(index={False: "Mon-Fri", True: "Sat-Sun"}).round(3).to_string())
        print(weekday_contrasts(days).round(3).to_string())

    peaks = station_day_peaks(panel)
    print("\nObserved hourly peak vs. same-day mean from hours (gaps in µg/m³)")
    print(peak_summary(peaks).round(3).to_string())
    complete = peaks.loc[peaks.complete]
    columns = ["location_name", "date_local", "hourly_mean", "hourly_peak",
               "peak_gap", "peak_ratio"]
    for metric in ("peak_gap", "peak_ratio"):
        print(f"Largest {metric} on complete station-days (including ties)")
        winners = complete.loc[complete[metric].eq(complete[metric].max()), columns]
        print(winners.round(3).to_string(index=False) if len(winners) else "No eligible values")

    for q in (.90, .95):
        runs = station_episodes(panel, q)
        print(f"\nStation runs at or above each sensor's winter P{q * 100:.0f}")
        print("Bounded runs have observed non-high hours on both sides.")
        print(episode_summary(runs).to_string())
        bounded = runs.loc[runs.bounded]
        for label, frame, metric in [("Longest bounded runs", bounded, "hours"),
                                     ("Runs containing the highest peak", runs, "peak")]:
            top = frame.loc[frame[metric].eq(frame[metric].max())].copy()
            for key in ("start", "end"):
                top[key] = top[key + "_utc"].dt.tz_convert("America/Chicago")
            print(f"{label} (Chicago time, end exclusive, µg/m³)")
            cols = ["location_name", "threshold", "start", "end", "hours", "peak", "bounded"]
            print(top[cols].to_string(index=False) if len(top) else "No eligible runs")

        flags = aligned_flags(panel, q)
        print(f"Simultaneous station counts at P{100*q:.0f} | fully observed hours only")
        print(synchrony_counts(flags).round(2).to_string())
        pairs = pair_overlap(flags, lags=(-1, 0, 1))
        for col in ("sensor_a", "sensor_b"):
            pairs[col] = pairs[col].map(stations)
        table = pairs.pivot(index=["sensor_a", "sensor_b"], columns="lag_hours", values="jaccard")
        same = pairs.loc[pairs.lag_hours.eq(0)].set_index(["sensor_a", "sensor_b"])
        print("Jaccard overlap | counts at lag 0, positive lag compares A(t) to B(t+lag)")
        print(same[["both", "either"]].join(table.add_prefix("lag_")).round(3).to_string())
        print("Paired hours by lag:", pairs.groupby("lag_hours").paired.first().to_dict())

    if args.figures:
        from chicago_air_quality.hourly_plots import save_figures

        try:
            save_figures(panel, args.figures)
        except (OSError, ValueError) as exc:
            parser.error(str(exc))
        print(f"Saved four figures to {args.figures}")


if __name__ == "__main__":
    main()
