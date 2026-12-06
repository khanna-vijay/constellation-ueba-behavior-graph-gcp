-- 12-feature behavior fingerprint per user and service account (design §10.1).
-- Offline equivalent: constellation.features.FeatureStore.fingerprint
CREATE OR REPLACE TABLE constellation.entity_features_30d AS
WITH h AS (
  SELECT e.entity_type, e.entity_id, TIMESTAMP_TRUNC(e.ts, HOUR) AS hour,
         COUNT(*) AS events, SUM(e.bytes_out) AS bytes_out,
         COUNTIF(e.outcome = 'failure') AS failures,
         COUNTIF(e.activity = 'share_access') AS share_accesses,
         COUNTIF(e.activity = 'upload') AS uploads,
         COUNTIF(e.source_type = 'vpn') AS vpn_events,
         COUNTIF(EXTRACT(HOUR FROM e.ts AT TIME ZONE IFNULL(u.tz, 'UTC')) NOT BETWEEN 7 AND 18) AS offhours_events
  FROM constellation.events AS e
  LEFT JOIN constellation.user_timezones AS u USING (entity_id)
  WHERE e.entity_type IN ('user', 'sa')
    AND e.ts >= TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL 30 DAY)
  GROUP BY 1, 2, 3
),
breadth AS (
  SELECT entity_type, entity_id,
         COUNT(DISTINCT dst_host) AS distinct_hosts, COUNT(DISTINCT app) AS distinct_apps,
         COUNT(DISTINCT geo.country) AS distinct_countries
  FROM constellation.events
  WHERE entity_type IN ('user', 'sa') AND ts >= TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL 30 DAY)
  GROUP BY 1, 2
)
SELECT
  entity_type, entity_id,
  AVG(events) AS avg_hourly_events, STDDEV_POP(events) AS std_hourly_events,
  AVG(bytes_out) AS avg_hourly_bytes, APPROX_QUANTILES(bytes_out, 100)[OFFSET(95)] AS p95_hourly_bytes,
  AVG(failures) AS avg_failures,
  ANY_VALUE(b.distinct_hosts) AS distinct_hosts, ANY_VALUE(b.distinct_apps) AS distinct_apps,
  ANY_VALUE(b.distinct_countries) AS distinct_countries,
  SAFE_DIVIDE(SUM(offhours_events), SUM(events)) AS offhours_ratio,
  SAFE_DIVIDE(SUM(vpn_events), SUM(events)) AS vpn_ratio,
  AVG(share_accesses) AS share_accesses, AVG(uploads) AS uploads
FROM h JOIN breadth AS b USING (entity_type, entity_id)
GROUP BY entity_type, entity_id;
