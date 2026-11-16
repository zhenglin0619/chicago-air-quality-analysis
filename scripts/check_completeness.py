import argparse

import pandas as pd


def main():
    parser = argparse.ArgumentParser(description="Check monthly data completeness for each sensor")
    parser.add_argument("--input", default="data/daily_measurements.csv")
    parser.add_argument("--stations", default="data/candidate_stations.csv")
    parser.add_argument("--min-coverage", type=float, default=75,
                        help="A day counts as valid if at least this %% of hours were observed")
    args = parser.parse_args()

    df = pd.read_csv(args.input, parse_dates=["date"])

    # attach readable station names
    names = pd.read_csv(args.stations)[["sensor_id", "location_name"]].drop_duplicates("sensor_id")
    df = df.merge(names, on="sensor_id", how="left")
    df["station"] = df["location_name"].fillna(df["sensor_id"].astype(str))

    # mark valid days and group by month
    df["valid"] = df["percent_coverage"] >= args.min_coverage
    df["month"] = df["date"].dt.to_period("M")

    valid_days = df[df["valid"]].pivot_table(index="month", columns="station",
                                             values="date", aggfunc="count", fill_value=0)

    # include months where a station has no valid days at all
    all_months = pd.period_range(df["month"].min(), df["month"].max(), freq="M")
    valid_days = valid_days.reindex(all_months, fill_value=0)
    valid_days.index.name = "month"
    days_in_month = pd.Series(all_months.days_in_month, index=all_months)

    # percent of days in each month with valid data
    monthly_pct = valid_days.div(days_in_month, axis=0).mul(100).round(0)
    print(f"\n% of days with >= {args.min_coverage:g}% hourly coverage, by month:\n")
    print(monthly_pct.to_string())
    monthly_pct.to_csv("data/completeness_by_month.csv")

    # score every 3-month window by its worst station
    window_pct = valid_days.rolling(3).sum().div(days_in_month.rolling(3).sum(), axis=0).mul(100)
    windows = pd.DataFrame({
        "start_month": (all_months - 2).astype(str),
        "end_month": all_months.astype(str),
        "worst_station_pct": window_pct.min(axis=1).round(1),
        "average_pct": window_pct.mean(axis=1).round(1),
    }).dropna()
    windows = windows.sort_values(["worst_station_pct", "average_pct"], ascending=False)

    print("\nBest 3-month windows (ranked by the worst station):\n")
    print(windows.head(10).to_string(index=False))


if __name__ == "__main__":
    main()