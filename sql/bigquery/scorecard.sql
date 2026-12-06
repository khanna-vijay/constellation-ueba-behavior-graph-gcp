-- Scorecard per run: recall per scenario with a Wilson 95% interval.
-- Offline equivalent: constellation.eval.score
WITH per_class AS (
  SELECT e.scenario, COUNT(*) AS n,
         COUNTIF(EXISTS (
           SELECT 1 FROM constellation.cases AS c
           WHERE c.entity_id IN UNNEST(e.entities)
             AND c.opened_at BETWEEN e.start_ts AND TIMESTAMP_ADD(e.end_ts, INTERVAL 24 HOUR))) AS k
  FROM constellation.episodes AS e
  WHERE e.malicious
  GROUP BY e.scenario
)
SELECT scenario, k, n, k / n AS recall,
  (k / n + 1.96 * 1.96 / (2 * n) - 1.96 * SQRT(k / n * (1 - k / n) / n + 1.96 * 1.96 / (4 * n * n)))
    / (1 + 1.96 * 1.96 / n) AS recall_low,
  (k / n + 1.96 * 1.96 / (2 * n) + 1.96 * SQRT(k / n * (1 - k / n) / n + 1.96 * 1.96 / (4 * n * n)))
    / (1 + 1.96 * 1.96 / n) AS recall_high
FROM per_class
ORDER BY scenario;
