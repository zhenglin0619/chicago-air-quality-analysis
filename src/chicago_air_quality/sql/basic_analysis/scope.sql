-- Bind exactly one verified cleaning run through a connection-local parameter.
-- All permanent tables remain read-only. No threshold-only filtering is used.
CREATE TEMP VIEW selected_measurements AS
SELECT q.run_id, q.sensor_id, s.location_id, l.name AS location_name,
       q.date_local, d.pm25, d.unit, d.observed_count, d.expected_count,
       d.percent_coverage, d.source_batch_id, d.source_row_number
FROM main.measurement_quality AS q
JOIN main.cleaning_runs AS r ON r.run_id = q.run_id
JOIN main.daily_measurements AS d
  ON d.sensor_id = q.sensor_id AND d.date_local = q.date_local
JOIN main.sensors AS s ON s.sensor_id = q.sensor_id
JOIN main.locations AS l ON l.location_id = s.location_id
WHERE q.run_id = (SELECT run_id FROM analysis_parameters)
  AND q.status = 'accepted' AND r.verified = 1;
