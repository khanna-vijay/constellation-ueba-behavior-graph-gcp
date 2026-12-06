-- Per-entity hourly aggregates: the cold mirror of cmv_entity_hourly and the input to
-- AI.DETECT_ANOMALIES. Scheduled hourly.
CREATE OR REPLACE TABLE constellation.entity_hourly
PARTITION BY DATE(hour) CLUSTER BY entity_type, entity_id AS
SELECT
  entity_type, entity_id,
  TIMESTAMP_TRUNC(ts, HOUR)                       AS hour,
  COUNT(*)                                        AS events,
  SUM(bytes_out)                                  AS bytes_out,
  COUNTIF(outcome = 'failure')                    AS failures,
  COUNTIF(activity = 'share_access')              AS share_accesses,
  COUNTIF(activity = 'upload')                    AS uploads,
  SUM(IF(activity = 'dns_query', bytes_out, 0))   AS dns_bytes,
  COUNT(DISTINCT dst_host)                        AS distinct_hosts
FROM constellation.events
WHERE ts >= TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL 30 DAY)
GROUP BY entity_type, entity_id, hour;
