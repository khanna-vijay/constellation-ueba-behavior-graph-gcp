-- Two most recent interactive logins for a user, with distance and speed.
-- Spanner has no QUALIFY, so the ranking is wrapped in a subquery.
-- haversine_km is a SQL UDF; offline equivalent: constellation.geo.haversine_km.
SELECT cur.user_id, prev.loc_id AS from_loc, cur.loc_id AS to_loc,
       haversine_km(pl.lat, pl.lon, cl.lat, cl.lon) AS km,
       haversine_km(pl.lat, pl.lon, cl.lat, cl.lon)
         / GREATEST(TIMESTAMP_DIFF(cur.ts, prev.ts, SECOND) / 3600.0, 1 / 60.0) AS kmh
FROM (
  SELECT user_id, ts, loc_id, asn, ROW_NUMBER() OVER (ORDER BY ts DESC) AS rn
  FROM LoggedInFrom WHERE user_id = @user_id
) AS cur
JOIN (
  SELECT user_id, ts, loc_id, asn, ROW_NUMBER() OVER (ORDER BY ts DESC) AS rn
  FROM LoggedInFrom WHERE user_id = @user_id
) AS prev ON prev.rn = cur.rn + 1
JOIN Locations AS cl ON cl.loc_id = cur.loc_id
JOIN Locations AS pl ON pl.loc_id = prev.loc_id
WHERE cur.rn = 1;
