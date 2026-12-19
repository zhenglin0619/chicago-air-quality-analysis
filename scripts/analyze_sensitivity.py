"""Run the descriptive comparison on the published winter sample without network access."""
import argparse
from pathlib import Path

import pandas as pd

from chicago_air_quality.sensitivity import (
    block_intervals, build_samples, lag_diagnostics, pair_correlations,
    paired_summary, peak_dates, station_rankings,
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--left", default="CHI_SP")
    parser.add_argument("--right", default="CHI_COM")
    parser.add_argument("--figure", type=Path, help="Write a new winter comparison PNG")
    args = parser.parse_args()
    if args.figure and args.figure.suffix.lower() != ".png":
        parser.error("--figure expects a .png file")
    root = Path(__file__).resolve().parents[1]
    daily = pd.read_csv(root / "docs/results/winter_75_final/daily_values.csv")
    meta = pd.read_csv(root / "data/samples/2025-12-01_2026-02-28/selected_stations.csv")
    samples = build_samples(daily, stations=meta.set_index("sensor_id").location_name.to_dict(),
                            start="2025-12-01", end="2026-02-28")
    print(samples.summary().round(4))
    print(station_rankings(samples).round(4).to_string(index=False))
    print(f"Paired gaps in µg/m³: {args.left} minus {args.right}")
    print(paired_summary(samples, args.left, args.right).round(4).to_string())
    print("Calendar-lag correlations (retained = all stations complete)")
    print(lag_diagnostics(samples, args.left, args.right).round(4).to_string(index=False))
    for size in (3, 7, 14):
        print(f"Exploratory 95% moving-block intervals ({size} days, 10000 draws, seed 42)")
        print(block_intervals(samples, args.left, args.right, block_days=size).round(4))

    print("All station pairs (deltas relative to baseline)")
    pairs = pair_correlations(samples).drop(columns=["sensor_a", "sensor_b"])
    print(pairs.round(4).to_string(index=False))
    print("Fixed-panel daily peaks in µg/m³")
    print(peak_dates(samples).round(4).to_string(index=False))

    if args.figure:
        from chicago_air_quality.sensitivity_plot import coverage_figure

        fig = coverage_figure(samples, args.left, args.right)
        args.figure.parent.mkdir(parents=True, exist_ok=True)
        with args.figure.open("xb") as output:
            fig.savefig(output, format="png", dpi=180)
        print(f"Saved {args.figure}")


if __name__ == "__main__":
    main()
