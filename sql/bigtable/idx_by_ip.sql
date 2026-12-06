-- idx_by_ip: asynchronous secondary index (a CMV with ORDER BY) for pivots by source IP.
SELECT
  CAST(e['src_ip'] AS STRING) AS src_ip,
  _key,
  e['activity']               AS activity,
  e['user_id']                AS user_id
FROM events
ORDER BY src_ip, _key;
