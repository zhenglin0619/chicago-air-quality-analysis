"""Audit the winter hourly CSV without writing to SQLite or calling OpenAQ."""

import argparse
from pathlib import Path

import pandas as pd

from chicago_air_quality.hourly_analysis import daily_windows, diurnal_profile, reconcile, weekday_contrasts
from load_hourly_database import parse_source

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hourly", type=Path, default=ROOT / "data/hourly/hourly_pm25.csv")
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


if __name__ == "__main__":
    main()
