-- Nightly managed graph algorithms (Preview). They run only inside EXPORT DATA, return no
-- rows to the caller, need roles/spanner.graphIntelligenceUser and bill as Data Boost.
-- Verify YIELD column names against current documentation before use.

-- Communities over the access graph, written back to a Spanner table.
EXPORT DATA OPTIONS (format = "CLOUD_SPANNER", table = "UserCommunity", write_mode = 'update_ignore_all') AS
GRAPH BehaviorGraph
CALL LabelPropagation(node_labels => ['Users', 'DataStores'],
                      edge_labels => ['ACCESSED', 'CAN_ACCESS']) YIELD node, community_id
RETURN node.user_id AS user_id, community_id;

-- Choke points: betweenness centrality over the whole graph.
EXPORT DATA OPTIONS (format = "CLOUD_SPANNER", table = "EntityCentrality", write_mode = 'update_ignore_all') AS
GRAPH BehaviorGraph
CALL BetweennessCentrality() YIELD node, score
RETURN node.entity_id AS entity_id, score AS centrality;
