-- Descriptive summaries of these five equally weighted monitors, not the city.
SELECT date_local, count(*) AS n_stations,
       avg(pm25) AS five_station_mean, min(pm25) AS min_station_pm25,
       max(pm25) AS max_station_pm25,
       max(pm25)-min(pm25) AS station_range
FROM selected_measurements
GROUP BY date_local ORDER BY date_local;
