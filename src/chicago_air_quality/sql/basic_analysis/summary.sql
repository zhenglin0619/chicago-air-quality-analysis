-- ALL is aggregated from daily values, not from equally weighted month means.
-- The middle one/two ranked observations give the odd/even sample median.
WITH periods AS (
    SELECT *, 'ALL' AS period FROM selected_measurements
    UNION ALL
    SELECT *, substr(date_local, 1, 7) AS period FROM selected_measurements
), ranked AS (
    SELECT *, row_number() OVER (
        PARTITION BY sensor_id, period ORDER BY pm25, date_local) AS value_rank,
        count(*) OVER (PARTITION BY sensor_id, period) AS group_size
    FROM periods
)
SELECT sensor_id, location_id, location_name, period, unit,
       count(*) AS n_days, min(date_local) AS first_date,
       max(date_local) AS last_date, sum(pm25) AS sum_pm25,
       avg(pm25) AS mean_pm25,
       avg(CASE WHEN value_rank IN ((group_size+1)/2, (group_size+2)/2)
                THEN pm25 END) AS median_pm25,
       min(pm25) AS min_pm25, max(pm25) AS max_pm25,
       min(percent_coverage) AS min_coverage_pct,
       sum(CASE WHEN percent_coverage < 100 THEN 1 ELSE 0 END) AS partial_days
FROM ranked
GROUP BY sensor_id, location_id, location_name, period, unit
ORDER BY sensor_id, period;
