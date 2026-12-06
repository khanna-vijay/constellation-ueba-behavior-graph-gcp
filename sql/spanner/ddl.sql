-- Spanner Enterprise edition, database `behavior` (design §9.2).
-- Entitlement edges (MEMBER_OF, CAN_ACCESS, GROUP_CAN_ACCESS) say what an entity MAY do;
-- behavioral edges say what it DID. Behavioral edges are written at most once per
-- (source, destination) per 5-minute bucket, as blind writes only.
ALTER DATABASE behavior SET OPTIONS (version_retention_period = '7d');

CREATE TABLE Users (
  user_id STRING(32) NOT NULL, dept STRING(64), region STRING(8), title STRING(128),
  manager_id STRING(32), hr_status STRING(32), peer_group INT64, community_id INT64,
  centrality FLOAT64, risk_score FLOAT64
) PRIMARY KEY (user_id);
-- GROUPS is a reserved keyword, hence UserGroups.
CREATE TABLE UserGroups (group_id STRING(64) NOT NULL, name STRING(128), privileged BOOL) PRIMARY KEY (group_id);
CREATE TABLE Hosts (host_id STRING(32) NOT NULL, kind STRING(16), tier INT64, os STRING(32),
  centrality FLOAT64) PRIMARY KEY (host_id);
CREATE TABLE ServiceAccounts (sa_id STRING(32) NOT NULL, purpose STRING(64), owner_id STRING(32),
  peer_group INT64, centrality FLOAT64) PRIMARY KEY (sa_id);
CREATE TABLE Apps (app_id STRING(64) NOT NULL, sanctioned BOOL) PRIMARY KEY (app_id);
CREATE TABLE DataStores (ds_id STRING(64) NOT NULL, sensitivity STRING(16), crown_jewel BOOL) PRIMARY KEY (ds_id);
CREATE TABLE Locations (loc_id STRING(32) NOT NULL, country STRING(2), city STRING(64),
  lat FLOAT64, lon FLOAT64) PRIMARY KEY (loc_id);

-- Edge tables: one table per (source type, relationship), so keys stay typed.
CREATE TABLE MemberOf       (user_id STRING(32) NOT NULL, group_id STRING(64) NOT NULL) PRIMARY KEY (user_id, group_id);
CREATE TABLE UserCanAccess  (user_id STRING(32) NOT NULL, ds_id STRING(64) NOT NULL, via STRING(64)) PRIMARY KEY (user_id, ds_id);
CREATE TABLE GroupCanAccess (group_id STRING(64) NOT NULL, ds_id STRING(64) NOT NULL, via STRING(64)) PRIMARY KEY (group_id, ds_id);
CREATE TABLE UserAccessed   (user_id STRING(32) NOT NULL, ds_id STRING(64) NOT NULL,
  first_seen TIMESTAMP, last_seen TIMESTAMP) PRIMARY KEY (user_id, ds_id);
CREATE TABLE SaAccessed     (sa_id STRING(32) NOT NULL, ds_id STRING(64) NOT NULL,
  first_seen TIMESTAMP, last_seen TIMESTAMP) PRIMARY KEY (sa_id, ds_id);
CREATE TABLE LoggedInto     (user_id STRING(32) NOT NULL, host_id STRING(32) NOT NULL,
  first_seen TIMESTAMP, last_seen TIMESTAMP) PRIMARY KEY (user_id, host_id);
CREATE TABLE SaLoggedInto   (sa_id STRING(32) NOT NULL, host_id STRING(32) NOT NULL,
  first_seen TIMESTAMP, last_seen TIMESTAMP, interactive BOOL) PRIMARY KEY (sa_id, host_id);
CREATE TABLE HostConnectsTo (src_host_id STRING(32) NOT NULL, dst_host_id STRING(32) NOT NULL,
  first_seen TIMESTAMP, last_seen TIMESTAMP, protocol STRING(16)) PRIMARY KEY (src_host_id, dst_host_id);
CREATE TABLE UsedApp        (user_id STRING(32) NOT NULL, app_id STRING(64) NOT NULL,
  first_seen TIMESTAMP, last_seen TIMESTAMP) PRIMARY KEY (user_id, app_id);
CREATE TABLE RunsAs         (host_id STRING(32) NOT NULL, sa_id STRING(32) NOT NULL) PRIMARY KEY (host_id, sa_id);
-- Interactive logins only; feeds the impossible-travel query.
CREATE TABLE LoggedInFrom   (user_id STRING(32) NOT NULL, ts TIMESTAMP NOT NULL, loc_id STRING(32),
  ip STRING(45), asn INT64) PRIMARY KEY (user_id, ts DESC),
  ROW DELETION POLICY (OLDER_THAN(ts, INTERVAL 30 DAY));

-- Nightly graph-algorithm outputs, copied into the node tables by a short job.
CREATE TABLE UserCommunity    (user_id STRING(32) NOT NULL, community_id INT64) PRIMARY KEY (user_id);
CREATE TABLE EntityCentrality (entity_id STRING(32) NOT NULL, centrality FLOAT64) PRIMARY KEY (entity_id);

-- Cases: relational, same database, ACID with the graph.
CREATE TABLE Cases (case_id INT64 NOT NULL, entity_id STRING(32), opened_at TIMESTAMP, status STRING(16),
  risk_score FLOAT64, scenario_guess STRING(32), narrative_en STRING(MAX),
  narrative_tokens TOKENLIST AS (TOKENIZE_FULLTEXT(narrative_en)) HIDDEN) PRIMARY KEY (case_id);
CREATE TABLE CaseEvents (case_id INT64 NOT NULL, seq INT64 NOT NULL, ts TIMESTAMP, signal STRING(64),
  points FLOAT64, reason STRING(MAX)) PRIMARY KEY (case_id, seq), INTERLEAVE IN PARENT Cases;
CREATE TABLE CaseNarratives (case_id INT64 NOT NULL, lang STRING(5) NOT NULL, text STRING(MAX),
  glossary_fidelity FLOAT64) PRIMARY KEY (case_id, lang), INTERLEAVE IN PARENT Cases;
CREATE SEARCH INDEX CaseNarrativeFTS ON Cases(narrative_tokens);

CREATE PROPERTY GRAPH BehaviorGraph
  NODE TABLES (
    Users           DEFAULT LABEL PROPERTIES ALL COLUMNS
                    LABEL Entity PROPERTIES (user_id AS entity_id),
    ServiceAccounts DEFAULT LABEL PROPERTIES ALL COLUMNS
                    LABEL Entity PROPERTIES (sa_id AS entity_id),
    Hosts           DEFAULT LABEL PROPERTIES ALL COLUMNS
                    LABEL Entity PROPERTIES (host_id AS entity_id),
    UserGroups, Apps, DataStores, Locations)
  EDGE TABLES (
    MemberOf       SOURCE KEY (user_id) REFERENCES Users      DESTINATION KEY (group_id) REFERENCES UserGroups LABEL MEMBER_OF,
    UserCanAccess  SOURCE KEY (user_id) REFERENCES Users      DESTINATION KEY (ds_id) REFERENCES DataStores  LABEL CAN_ACCESS,
    GroupCanAccess SOURCE KEY (group_id) REFERENCES UserGroups DESTINATION KEY (ds_id) REFERENCES DataStores LABEL GROUP_CAN_ACCESS,
    UserAccessed   SOURCE KEY (user_id) REFERENCES Users      DESTINATION KEY (ds_id) REFERENCES DataStores  LABEL ACCESSED,
    SaAccessed     SOURCE KEY (sa_id) REFERENCES ServiceAccounts DESTINATION KEY (ds_id) REFERENCES DataStores LABEL SA_ACCESSED,
    LoggedInto     SOURCE KEY (user_id) REFERENCES Users      DESTINATION KEY (host_id) REFERENCES Hosts      LABEL LOGGED_INTO,
    SaLoggedInto   SOURCE KEY (sa_id) REFERENCES ServiceAccounts DESTINATION KEY (host_id) REFERENCES Hosts  LABEL SA_LOGGED_INTO,
    HostConnectsTo SOURCE KEY (src_host_id) REFERENCES Hosts  DESTINATION KEY (dst_host_id) REFERENCES Hosts  LABEL CONNECTS_TO,
    UsedApp        SOURCE KEY (user_id) REFERENCES Users      DESTINATION KEY (app_id) REFERENCES Apps        LABEL USED_APP,
    RunsAs         SOURCE KEY (host_id) REFERENCES Hosts      DESTINATION KEY (sa_id) REFERENCES ServiceAccounts LABEL RUNS_AS,
    LoggedInFrom   SOURCE KEY (user_id) REFERENCES Users      DESTINATION KEY (loc_id) REFERENCES Locations  LABEL LOGGED_IN_FROM
  );
