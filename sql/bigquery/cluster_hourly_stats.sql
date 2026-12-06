-- Per cluster and hour of day: mean and standard deviation of the four current-hour
-- features used for online peer deviation. Synced to Bigtable `entity_scores` as
-- row key cluster#{k}#{hour_of_day}. Offline equivalent: PeerModel.stats
CREATE OR REPLACE TABLE constellation.cluster_hourly_stats AS
SELECT
  g.centroid_id AS cluster,
  EXTRACT(HOUR FROM h.hour) AS hour_of_day,
  AVG(h.events) AS events_mu,                 STDDEV_POP(h.events) AS events_sigma,
  AVG(h.share_accesses) AS share_accesses_mu, STDDEV_POP(h.share_accesses) AS share_accesses_sigma,
  AVG(h.bytes_out) AS bytes_out_mu,           STDDEV_POP(h.bytes_out) AS bytes_out_sigma,
  AVG(h.distinct_hosts) AS distinct_hosts_mu, STDDEV_POP(h.distinct_hosts) AS distinct_hosts_sigma,
  COUNT(*) AS samples
FROM constellation.entity_hourly AS h
JOIN constellation.peer_groups AS g USING (entity_type, entity_id)
GROUP BY cluster, hour_of_day;
