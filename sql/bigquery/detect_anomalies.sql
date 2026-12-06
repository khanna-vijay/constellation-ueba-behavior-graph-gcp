-- Per-entity time-series anomalies with TimesFM (no training), scheduled hourly.
-- Repeat for data_col => 'events' and 'distinct_hosts'.
-- Offline equivalent: constellation.anomaly.RobustZScorer
SELECT * FROM AI.DETECT_ANOMALIES(
  (SELECT entity_type, entity_id, hour, bytes_out FROM constellation.entity_hourly WHERE hour <  @cutoff),  -- history
  (SELECT entity_type, entity_id, hour, bytes_out FROM constellation.entity_hourly WHERE hour >= @cutoff),  -- target
  data_col => 'bytes_out', timestamp_col => 'hour', id_cols => ['entity_type', 'entity_id'],
  anomaly_prob_threshold => 0.95);
-- Output: is_anomaly, lower_bound, upper_bound, anomaly_probability per (entity, hour)
