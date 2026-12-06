-- K-means sweep (BigQuery scripting); entity_type and entity_id are excluded from the features.
-- Offline equivalent: constellation.peers.sweep / fit_peers
FOR k IN (SELECT * FROM UNNEST([8, 12, 16, 24, 32, 40]) AS k) DO
  EXECUTE IMMEDIATE FORMAT("""
    CREATE OR REPLACE MODEL constellation.peer_kmeans_k%d
    OPTIONS (model_type='KMEANS', num_clusters=%d, standardize_features=TRUE,
             kmeans_init_method='KMEANS++')
    AS SELECT * EXCEPT(entity_type, entity_id) FROM constellation.entity_features_30d""", k.k, k.k);
END FOR;

-- Pick the lowest Davies-Bouldin index across the sweep.
SELECT 8 AS k, davies_bouldin_index FROM ML.EVALUATE(MODEL constellation.peer_kmeans_k8)
UNION ALL SELECT 12, davies_bouldin_index FROM ML.EVALUATE(MODEL constellation.peer_kmeans_k12)
UNION ALL SELECT 16, davies_bouldin_index FROM ML.EVALUATE(MODEL constellation.peer_kmeans_k16)
UNION ALL SELECT 24, davies_bouldin_index FROM ML.EVALUATE(MODEL constellation.peer_kmeans_k24)
UNION ALL SELECT 32, davies_bouldin_index FROM ML.EVALUATE(MODEL constellation.peer_kmeans_k32)
UNION ALL SELECT 40, davies_bouldin_index FROM ML.EVALUATE(MODEL constellation.peer_kmeans_k40)
ORDER BY davies_bouldin_index LIMIT 1;

-- After copying the winner to constellation.peer_kmeans:
CREATE OR REPLACE TABLE constellation.peer_groups AS
SELECT entity_type, entity_id, centroid_id
FROM ML.PREDICT(MODEL constellation.peer_kmeans, TABLE constellation.entity_features_30d);
