-- cmv_entity_hourly: continuous materialized view over table `events` (design §9.3).
-- Pass to `gcloud bigtable materialized-views create` or the Terraform resource
-- google_bigtable_materialized_view. Row key of `events`:
--   {type}#{id}#{shard:02d}#{inverted_ts_ms:019d}
-- GROUP BY columns become the view's row key, so shards aggregate automatically.
-- `uploads` and `dns_bytes` extend the design's column list; they feed the S4 trend rule.
SELECT
  SPLIT(CAST(_key AS STRING), '#')[SAFE_OFFSET(0)]            AS entity_type,
  SPLIT(CAST(_key AS STRING), '#')[SAFE_OFFSET(1)]            AS entity_id,
  TIMESTAMP_TRUNC(_timestamp, HOUR)                            AS _timestamp,
  COUNT(*)                                                     AS events,
  SUM(CAST(CAST(e['bytes_out'] AS STRING) AS INT64))           AS bytes_out,
  SUM(IF(e['outcome'] = b'failure', 1, 0))                     AS failures,
  SUM(IF(e['activity'] = b'share_access', 1, 0))               AS share_accesses,
  SUM(IF(e['activity'] = b'upload', 1, 0))                     AS uploads,
  SUM(IF(e['activity'] = b'dns_query',
         CAST(CAST(e['bytes_out'] AS STRING) AS INT64), 0))    AS dns_bytes,
  HLL_COUNT.INIT(CAST(e['dst_host'] AS STRING))                AS dst_hosts_hll
FROM UNPACK((SELECT _key, _timestamp, e FROM events(with_history => TRUE)))
GROUP BY entity_type, entity_id, _timestamp;
