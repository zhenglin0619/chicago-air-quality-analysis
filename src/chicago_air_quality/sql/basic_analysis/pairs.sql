-- LAG is calculated within each sensor before joining on the same local date.
-- Changes across gaps are NULL, never treated as consecutive-day changes.
WITH previous AS (
    SELECT *, lag(pm25) OVER (PARTITION BY sensor_id ORDER BY date_local) AS prior_value,
           lag(date_local) OVER (PARTITION BY sensor_id ORDER BY date_local) AS prior_date
    FROM selected_measurements
), changes AS (
    SELECT *, CASE WHEN julianday(date_local)-julianday(prior_date)=1
                   THEN pm25-prior_value END AS daily_change
    FROM previous
)
SELECT a.sensor_id AS sensor_a, b.sensor_id AS sensor_b,
       a.location_name AS station_a, b.location_name AS station_b,
       a.date_local, a.pm25 AS value_a, b.pm25 AS value_b,
       a.daily_change AS change_a, b.daily_change AS change_b
FROM changes a JOIN changes b
  ON a.date_local=b.date_local AND a.sensor_id < b.sensor_id
ORDER BY a.sensor_id, b.sensor_id, a.date_local;
