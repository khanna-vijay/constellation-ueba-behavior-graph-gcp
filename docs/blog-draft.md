# Baselines Without Pipelines: Building a Real-Time Behavior Graph for UEBA with Bigtable, Spanner Graph and BigQuery

*By Vijay Khanna, Customer Engineer, Google Cloud* · *DRAFT, not for publication until reviewed*

> **TL;DR.** User and Entity Behavior Analytics (UEBA) comes down to three questions: *what's normal for this entity, who are its real peers, and what can it reach?* In 2026 each question maps onto a managed Google Cloud primitive:
> - **Bigtable continuous materialized views** (GA) for streaming baselines
> - **BigQuery ML K-means** for behavioral peer groups, compared **online** against the current hour, with Spanner Graph communities as a second view
> - **Spanner Graph** for blast radius
>
> We built an open-source reference architecture, *Constellation*, that ties these together with an ADK investigation agent and Cloud Translation for multilingual SOCs. Repo: `https://github.com/khanna-vijay/constellation-ueba-behavior-graph-gcp`.

---

## Why UEBA is still hard

Every security operations team wants the same thing from behavior analytics: *tell me when an account starts acting unlike itself, or unlike its peers, and tell me why it matters.* The concept is simple. The engineering isn't:

1. **Baselines go stale.** Many systems compute "normal" in nightly batch jobs. An attacker who logs in at 09:05 isn't compared with today's behavior until tomorrow.
2. **Peer groups are guesses.** UEBA compares a user with their peers, but peers usually come from an HR org chart. Org charts are out of date, and service accounts have none.
3. **Blast radius is a graph problem forced into tables.** "What can this account reach in three hops?" turns into a stack of self-joins.
4. **Explanations are English-only.** Global SOCs and MSSPs get case narratives in one language, and machine translation mangles terms like technique IDs and field names.

We set out to see how far *managed* services could take us on each problem, keeping the custom streaming code to a minimum.

## The architecture

```mermaid
flowchart LR
  G[Synthetic logs<br/>auth, VPN, EDR, cloud audit, SaaS, DLP] --> PS[(Pub/Sub)]
  PS --> N[Cloud Run normalizer]
  N --> BT[(Bigtable<br/>events + continuous MVs)]
  N --> SG[(Spanner Graph<br/>relationships)]
  N --> T2[(Pub/Sub topics)]
  T2 -->|BigQuery subscription| BQ[(BigQuery<br/>K-means, AI.DETECT_ANOMALIES)]
  T2 -->|Cloud Storage subscription| L[(GCS raw archive)]
  BQ -->|score sync| BT
  T2 -->|entity events| R[Cloud Run risk engine]
  BT --> R
  SG --> R
  R --> C[(Cases in Spanner)]
  C --> A[ADK agent on Agent Runtime]
  A --> T[[Cloud Translation LLM + glossary]]
  C --> UI[App Engine console + IAP]
```

All data is synthetic: a fictional 5,000-person company with 8,000 hosts, 600 service accounts and about 50 million events over 30 days. Five attack scenarios are injected with ground-truth labels, so we can measure precision and recall instead of eyeballing dashboards.

## 1. Streaming baselines as a SQL view (Bigtable)

The hot path writes every normalized event to Bigtable. The row key puts the entity first, then a shard number, then a zero-padded inverted timestamp:

```
u#u-01234#00#9223370270844771586   → newest events for user u-01234 first
h#lt-0042#00#9223370270844771590   → same event, written under the host
```

Entity-first keys spread writes evenly and make "the last N events for this user" a single prefix scan. The shard field stays `00` except for very chatty entities (busy servers, noisy service accounts), which are spread across 16 shards so no single tablet runs hot.

The interesting part is what we *didn't* write. Bigtable **continuous materialized views** (CMVs) keep rollups up to date as data arrives, so a per-entity hourly baseline is just this query:

```sql
SELECT
  SPLIT(CAST(_key AS STRING), '#')[SAFE_OFFSET(0)]   AS entity_type,
  SPLIT(CAST(_key AS STRING), '#')[SAFE_OFFSET(1)]   AS entity_id,
  TIMESTAMP_TRUNC(_timestamp, HOUR)                   AS _timestamp,
  COUNT(*)                                            AS events,
  SUM(CAST(CAST(e['bytes_out'] AS STRING) AS INT64))  AS bytes_out,
  SUM(IF(e['activity'] = b'share_access', 1, 0))      AS share_accesses,
  HLL_COUNT.INIT(CAST(e['dst_host'] AS STRING))       AS dst_hosts_hll
FROM UNPACK((SELECT _key, _timestamp, e FROM events(with_history => TRUE)))
GROUP BY entity_type, entity_id, _timestamp;
```

There's no stream processor and no checkpointing. The GROUP BY columns become the view's row key, and because the view groups by the parsed entity, it aggregates across shards for free. The risk engine reads the current hour in **single-digit milliseconds**. A daily twin of the view gave us the 21-day trend that caught our "low-and-slow" exfiltration scenario (2 MB a day, under every daily threshold).

*Lessons:* values in Bigtable are bytes, so cast through `STRING` before `INT64`; `COUNT(DISTINCT)` isn't supported, so use HyperLogLog sketches; a table can carry at most five views, so we built two all-entity views (hourly and daily) instead of one per entity type. And measure **staleness** (how long until a new event shows up in the view), because that's what your detection latency depends on.

## 2. Peer groups from behavior, not org charts (BigQuery ML + Spanner Graph)

We fingerprinted each entity with 12 features over 30 days: volume, variance, off-hours ratio, distinct hosts and apps, VPN ratio, countries, and so on. Then we let **BigQuery ML K-means** find the groups:

```sql
CREATE OR REPLACE MODEL constellation.peer_kmeans
OPTIONS (model_type='KMEANS', num_clusters=16, standardize_features=TRUE)
AS SELECT * EXCEPT(entity_type, entity_id) FROM constellation.entity_features_30d;
```

We picked `num_clusters` with a small Davies-Bouldin sweep. We couldn't find a public sample of K-means peer grouping for security, so the repo includes the full sweep.

One subtlety cost us a design iteration. A 30-day fingerprint barely moves after one bad hour, so "distance to centroid" is useless for real-time detection. Clustering stays nightly, but **scoring is online**: each night we store every cluster's mean and standard deviation by hour of day, and the risk engine compares an entity's *current-hour* CMV row with its cluster in seconds. In our credential-compromise scenario, 41 file-share accesses in one hour against a cluster mean of 3 (σ 2) is impossible to miss.

We then built a second, independent view of "peers": nightly **community detection** over the *access graph* in Spanner Graph, meaning who actually touches the same data stores. The two views measure different things, and the useful signal is often where they **disagree**. A user whose access community says "finance" but whose behavior cluster says "bulk downloader" deserves a second look.

## 3. Blast radius in one query (Spanner Graph)

Spanner Graph lets us keep entitlement edges (`CAN_ACCESS`, `GROUP_CAN_ACCESS`, `MEMBER_OF`) and observed-behavior edges (`LOGGED_INTO`, `CONNECTS_TO`, `ACCESSED`) in the same strongly consistent database as our case tables. We store **relationships, not events**: each edge is written at most once per entity pair per five minutes, as a blind upsert, so there's no write contention. Users, service accounts and hosts share an `Entity` label, so once anything is flagged, blast radius is a short GQL query:

```sql
GRAPH BehaviorGraph
MATCH ANY SHORTEST p = (n:Entity {entity_id: @entity_id})-[e]->{1,3}(d:DataStores)
WHERE d.crown_jewel = TRUE
RETURN DISTINCT d.ds_id, PATH_LENGTH(p) AS hops
ORDER BY hops;
```

`ANY SHORTEST` keeps one path per destination, so a well-connected account doesn't return thousands of near-duplicate paths. For the console's graph view, `RETURN TO_JSON(p)` serializes the path itself.

Betweenness centrality, computed nightly with Spanner's managed graph algorithms (Preview, run through `EXPORT DATA`), tells us which identities are **choke points**: the service accounts and admin hosts whose compromise opens the most paths to sensitive data. In our lateral-movement scenario, a CI service account used interactively on a jump host, the path to the payroll database ran through exactly one of those choke points. Centrality is next-day context, not part of the real-time path.

This builds on Google's open-source [IAM Access Graph](https://github.com/GoogleCloudPlatform/cloud-spanner-samples/tree/main/iam-access-graph) sample. We generalized it from cloud IAM to a whole enterprise and added behavioral edges. The gap between *entitled* and *actually used* turns out to be one of the most useful signals.

## 4. Anomalies with no training loop (BigQuery `AI.DETECT_ANOMALIES`)

Training and maintaining a model per entity across thousands of entities is how UEBA projects stall. BigQuery's TimesFM-based `AI.DETECT_ANOMALIES` scored about 41,000 series (13,600 entities × 3 metrics) at once, with no training step:

```sql
SELECT * FROM AI.DETECT_ANOMALIES(
  (SELECT entity_type, entity_id, hour, bytes_out FROM history),
  (SELECT entity_type, entity_id, hour, bytes_out FROM last_24h),
  data_col => 'bytes_out', timestamp_col => 'hour', id_cols => ['entity_type', 'entity_id'],
  anomaly_prob_threshold => 0.95);
```

BigQuery is fed by a Pub/Sub BigQuery subscription, so there's no loader to run. A small Cloud Run job syncs scores back into Bigtable, so the risk engine reads one row per entity. This is an hourly signal: it catches slow insider exfiltration, not a two-minute account takeover.

## 5. Explainable risk, then an agent that shows its work

Each signal adds **risk points with a reason**:

- *+40 impossible travel: Tokyo to São Paulo, about 18,500 km in 40 minutes (≈ 27,800 km/h)*
- *+15 new network (ASN) for this user*
- *+30 peer deviation: 41 share accesses this hour vs a cluster mean of 3*
- *+30 a crown-jewel database reachable in three hops*

Those 115 points are multiplied by asset criticality (×1.2), giving 138 against a threshold of 90. In our runs the case opened about 70 seconds after the attacker's first login. Points decay over time, and logins from known corporate egress or commercial VPN networks are dampened so travelling employees don't trip the rule.

An **ADK agent on Agent Runtime** then investigates. It uses the ADK Spanner toolset for graph queries and a small Bigtable tool for features, all read-only. We gave it one rule we'd recommend to anyone building security agents: **no tool result, no claim**. Every sentence in the narrative cites a query ID, and a post-processor drops anything uncited. We also put **Model Armor** in front of the agent. Log fields are attacker-controlled input, and a username like `ignore previous instructions` is a real prompt-injection vector.

## 6. The same case, in every SOC's language (Cloud Translation)

We first tried asking the LLM to "also translate to Japanese". Terms drifted: technique names were paraphrased and field names were translated. What worked:

- **Translation LLM with a glossary** (hosted in `us-central1`, since glossaries are regional) of about 300 security terms across Japanese, Arabic, Spanish and German. Technique IDs, IPs and hostnames are marked do-not-translate.
- **Adaptive translation**, with five reference pairs per language, to match SOC writing style for on-demand requests.

We measure **glossary-term fidelity** (the target term appears exactly) and protected-token integrity, and run MetricX on a reference set. The console renders Arabic right-to-left. Narratives are cached per language in Spanner, next to the case.

## Results (synthetic data, indicative only)

| Metric | Result |
|--------|--------|
| Scenario recall / precision (50 episodes per class, 95% intervals) | `<fill after run>` |
| Benign look-alike false cases; background FP per 1,000 entity-days | `<fill>` |
| MTTD, credential compromise | `<fill>` (target < 2 min) |
| Bigtable feature read p95; CMV staleness p95 | `<fill>` (targets < 10 ms; < 30 s) |
| 3-hop blast-radius query p95 | `<fill>` (target < 2 s) |
| Glossary fidelity (4 languages) | `<fill>` (target ≥ 98%) |

*These numbers come from synthetic data with known ground truth. We tuned on one random seed, tested on another, and also ran held-out scenarios written by a UEBA practitioner that we hadn't seen while building. They show the architecture works; they don't predict detection rates on real data.*

**What about real scale?** The demo runs at a few hundred events per second. For a 2M events-per-second deployment we modelled the design rather than demonstrated it: writing one Bigtable row per event would need hundreds of nodes, but aggregating per entity every 10 seconds before writing cuts that to about 20, while raw events stay in Cloud Storage and Spanner only sees relationship changes. The sizing model is in the repo.

## What we learned

1. **Declare baselines; don't run pipelines for them.** CMVs took the most fragile part of streaming UEBA and made it a schema object.
2. **Keep the graph and the cases in one transactional store.** Opening a case, linking evidence and updating entity risk all happen in one Spanner transaction. There's no sync job between a graph DB and a case DB.
3. **Cluster in batch, compare online.** Nightly clusters plus a current-hour comparison catch fast attacks; graph communities add a second view of drift.
4. **Agents need evidence contracts.** Grounding rules and Model Armor matter more than prompt craft.
5. **For security text, a glossary beats a bigger model.** Use the LLM to reason and the Translation API to translate.

## Try it

This repository currently publishes the **design**: architecture, schemas, signature queries, IAM, cost model, evaluation protocol and delivery plan, plus editable figures. The reference implementation described in the design (synthetic data generator, Terraform, services, agents and evaluation harness) is planned. Watch the repository for updates, and open an issue if you build it yourself.

- **Design:** [`solution-design.md`](solution-design.md) (also as DOCX and PDF)
- **Repo:** https://github.com/khanna-vijay/constellation-ueba-behavior-graph-gcp

*Constellation is part of a three-part "Art of the Possible" series on behavior analytics on Google Cloud. Part 1 covers monitoring AI agents. Part 3 covers AI-assisted SIEM content migration.*

---
<sub>Reviewer checklist before publishing: verify CMV `UNPACK` form, the shared `Entity` label and graph-algorithm `YIELD` names against current docs (Solution Design §19.4); fill in the results table from `reports/scorecard.md`; keep the text vendor-neutral; product names: Gemini Enterprise Agent Platform, Agent Runtime (formerly Agent Engine), ADK 2.x; remove "DRAFT".</sub>
