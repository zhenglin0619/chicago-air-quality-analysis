-- Select one date for each criterion, with earliest-date tie breaking.
-- If both criteria select the same date, it is shown under both labels.
WITH days AS (
    SELECT date_local, avg(pm25) AS five_station_mean,
           max(pm25)-min(pm25) AS station_range
    FROM selected_measurements GROUP BY date_local HAVING count(*)=5
), ordered AS (
    SELECT *, row_number() OVER (ORDER BY five_station_mean DESC,date_local) AS mean_rank,
           row_number() OVER (ORDER BY station_range DESC,date_local) AS spread_rank FROM days
), chosen AS (
    SELECT 'highest_five_station_mean' AS criterion, date_local FROM ordered WHERE mean_rank=1
    UNION ALL
    SELECT 'largest_between_station_range', date_local FROM ordered WHERE spread_rank=1
), baseline_values AS (
    SELECT c.criterion, c.date_local AS event_date, s.sensor_id, s.pm25,
           row_number() OVER (PARTITION BY c.criterion,s.sensor_id ORDER BY s.pm25,s.date_local) AS rn,
           count(*) OVER (PARTITION BY c.criterion,s.sensor_id) AS n
    FROM chosen c JOIN selected_measurements s ON s.date_local != c.date_local
), baseline AS (
    SELECT criterion, event_date, sensor_id, count(*) AS baseline_days,
           avg(CASE WHEN rn IN ((n+1)/2,(n+2)/2) THEN pm25 END) AS baseline_median
    FROM baseline_values GROUP BY criterion,event_date,sensor_id
)
SELECT c.criterion,s.sensor_id,s.location_name,s.date_local,s.pm25,s.unit,
       s.percent_coverage,s.observed_count,s.expected_count,
       b.baseline_days,b.baseline_median,
       s.pm25-b.baseline_median AS difference_from_baseline,
       s.pm25/nullif(b.baseline_median,0) AS ratio_to_baseline,
       s.source_batch_id,s.source_row_number
FROM chosen c JOIN selected_measurements s ON s.date_local=c.date_local
JOIN baseline b ON b.criterion=c.criterion AND b.sensor_id=s.sensor_id
ORDER BY c.criterion,s.sensor_id;
