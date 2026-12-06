# Constellation: A Real-Time Behavior Graph for UEBA on Google Cloud

*Solution Design & POC Documentation · version 1.1 · 2026-12-05 · Author: Vijay Khanna, Customer Engineer, Google Cloud*

> All data, scenarios and metrics are synthetic or stated assumptions. KPIs are projections until measured. Preview features are labelled; items in the *verify before build* appendix must be validated before implementation.

# 1. Document control

| Field | Value |
|-------|-------|
| Document | POC 2 · Constellation: Solution Design & POC Documentation |
| Version | 1.1 (draft for review) |
| Date | 2026-12-05 |
| Author | Vijay Khanna, Customer Engineer & Lead GCP Architect, Google Cloud |
| Technical sponsor (customer) | CTO |
| Product sponsor (customer) | Chief AI & Product Officer |
| Technical owner (customer) | Technical Owner |
| Source documents | Idea I2 (proposal), POC 2 implementation plan, shared platform architecture, program plan |
| Data classification | Synthetic data only. No customer, user or log data is used. |

**Revision history**

| Version | Date | Author | Change |
|---------|------|--------|--------|
| 0.1 | 2026-12-05 | V. Khanna | Idea proposal (I2) and implementation plan |
| 1.0 | 2026-12-05 | V. Khanna | Consolidated solution design, A4 figure set (Figures 2.1–2.8), DOCX/PDF |
| 1.1 | 2026-12-05 | V. Khanna | Independent architecture review applied; syntax verified against official documentation (verification log); 2M EPS sizing, graph model, evaluation protocol, IAM and cost model corrected |

**Review and approval**

| Role | Responsibility | Status |
|------|----------------|--------|
| CTO | Architecture sign-off | Pending |
| Chief AI & Product Officer | Product fit and success criteria | Pending |
| Technical Owner | Data shapes, scenario realism, environment | Pending |
| Google CE Manager | Scope and resourcing | Pending |

**Conventions.** Syntax was checked against official documentation on 2026-12-05 (see [`verification-log.md`](verification-log.md)). Bigtable continuous materialized views (CMVs) are GA; Spanner managed graph algorithms and TimesFM 3.0 are Preview. Remaining items marked *verify* are listed in §19.4. Product names follow the April 2026 renaming: **Gemini Enterprise Agent Platform** ("Agent Platform", formerly Vertex AI) and **Agent Runtime** (formerly Agent Engine). All KPI baselines are stated assumptions, and all targets are POC hypotheses.

# 2. Executive summary

**The opportunity.** User and Entity Behavior Analytics (UEBA) has three jobs. It learns what is normal for every entity, spots meaningful deviations, and turns them into one explainable story. At 2M+ events per second (EPS) across thousands of tenants, four engineering problems dominate:

- baselines that lag reality
- peer groups that go stale
- blast-radius questions that are graph problems forced into tables
- case narratives written once, in one language

**The solution.** Constellation is a reference architecture and runnable POC that solves each problem with a managed Google Cloud primitive that became available in 2025–26:

| Problem | Google Cloud primitive | What changes |
|---------|------------------------|--------------|
| Baselines lag reality | **Bigtable continuous materialized views (CMVs, GA)** | Per-entity hourly and daily baselines are declared in SQL and maintained incrementally as data arrives. No streaming pipeline code. |
| Peer groups are stale | **BigQuery ML K-means** + **Spanner Graph communities (Preview)** | Peers come from observed behavior and the access graph, not the HR org chart. The current hour is compared with the peer group *online*. |
| Blast radius is a join nightmare | **Spanner Graph** (GQL) | "What can this account reach in 3 hops?" is one query, in the same ACID database as cases. |
| One language, one story | **Gemini** + **Cloud Translation LLM with glossary** | A grounded case narrative in Japanese, Arabic, Spanish and German, with security terms preserved. |

**What the demo proves (targets, measured with confidence intervals).** Mean time to detect (MTTD) under 2 minutes for credential compromise and service-account abuse. Scenario recall ≥ 0.90 and precision ≥ 0.80 on ≥ 50 episodes per scenario class, including scenarios authored by the customer's SME that the builders never see. Blast radius in one query at p95 under 2 seconds. Analyst triage under 8 minutes per case in a timed walkthrough. At least 98% glossary-term fidelity across four languages. The false-positive reduction from behavioral peer groups is *measured and reported* (with versus without), not assumed. Everything is reproducible from a clean project with `make up seed demo`.

**Why it matters.** Constellation gives the product organization a credible path to real-time, graph-native UEBA at a time when SIEM-bundled UEBA offerings keep raising the baseline. It gives engineering fewer moving parts, and an honest sizing model for 2M EPS (§12.2). It gives international SOCs and MSSPs native-language case stories. It also gives both companies a joint reference architecture for behavior analytics on Google Cloud.

**Ask.** Approve the scope in §4, nominate Technical Owner and one engineer (4 h/week) for weeks 3–6, and agree the success criteria in §14.

![Figure 2.1 — Context & value map](diagrams/F1_context_value_map.png)

# 3. Business context & problem

## 3.1 Context

For a UEBA-focused security vendor, behavior analytics is the core franchise, and it now extends to non-human identities and AI agents. A typical platform of this kind is cloud-native, sold through a cloud marketplace, and positioned as a behavior layer that works on top of many log sources. SIEM-bundled UEBA offerings increasingly provide "good-enough" behavior analytics, so the bar for differentiation keeps rising: real-time baselines, behavior-derived peer groups and graph-native context are where a specialist can still lead.


## 3.2 Problem statements

| ID | Problem | Impact today | Root cause |
|----|---------|--------------|------------|
| P1 | **Baselines lag reality** | Credential compromise detected hours after the fact; analysts chase stale context | Baselines computed in hourly or daily batch; real-time feature stores need custom streaming code and an operations team |
| P2 | **Peer groups are stale** | False positives for people who changed roles; blind spots for service accounts | Peers derived from HR org charts, which drift and don't cover non-human identities |
| P3 | **Blast radius is a join nightmare** | "Is this a crisis?" takes several pivots across tools | Multi-hop reachability modelled in relational tables or search indices |
| P4 | **One language, one story** | Global SOCs and MSSPs re-translate cases by hand; terminology mangled | Narratives authored once in English; generic machine translation breaks MITRE IDs and UEBA terms |

## 3.3 Why now

Each problem now has a managed primitive:

- **Bigtable CMVs** (GA since April 2026) turn streaming aggregation into a declared SQL view (P1).
- **Spanner Graph** (Enterprise edition) adds GQL, vector and full-text search, and managed graph algorithms (Preview) to a strongly consistent database (P2, P3).
- **BigQuery `AI.DETECT_ANOMALIES`** (TimesFM) scores thousands of time series with no training, and **BQML K-means** clusters entities by behavior (P1, P2).
- **Cloud Translation LLM** with glossaries and **Adaptive MT** keeps security terminology exact (P4).

No public Google sample combines these for UEBA. Constellation fills that gap.

# 4. Objectives, scope, non-goals, assumptions, constraints

## 4.1 Objectives

| # | Objective | Measured by |
|---|-----------|-------------|
| O1 | Show **real-time per-entity baselines** with Bigtable CMVs and zero streaming-pipeline code | Feature read p95 < 10 ms; CMV staleness p95 measured; code inventory |
| O2 | Show **behavioral peer groups** (K-means, compared online) and **graph communities, centrality and blast radius** (Spanner Graph) | FP delta with vs without peer groups; GQL latency |
| O3 | Fuse signals into an **explainable risk timeline** that opens cases for S1–S4 and stays quiet on S5 | Precision and recall with Wilson 95% CIs against ground truth |
| O4 | Deliver an **investigation agent** that writes grounded narratives in **ja / ar / es / de** | Uncited-claim rate = 0; glossary fidelity ≥ 98% |
| O5 | Ship an **App Engine** analyst console behind IAP and register the agent in **Gemini Enterprise** | Live console; agent usable in Gemini Enterprise |
| O6 | Make it **reproducible and public** | Clean-project rebuild < 45 min |

## 4.2 In scope

- Six synthetic log source types: auth/IdP, VPN, endpoint/EDR, cloud audit, SaaS, DLP.
- Streaming ingest, normalization, hot store, data lake, graph, ML, risk engine, cases, investigation agent, translation, analyst console, Gemini Enterprise registration.
- Five scenario classes (S1–S5), ≥ 50 labelled episodes each, plus at least two SME-authored held-out scenario variants; an evaluation harness and benchmarks.
- A documented sizing model for 2M EPS (§12.2). The POC itself runs at ≈ 20–200 EPS.
- Terraform, Makefile, documentation, figures and a blog draft.

## 4.3 Non-goals

- Not a SIEM replacement: no parser coverage beyond the six synthetic sources, no search UI, no retention policies.
- No real customer data, no production SLOs, no multi-tenant isolation (designed for in §18, not built).
- No automated response (SOAR). The agent *recommends*; humans act.
- No model fine-tuning. Foundation models and zero-training TimesFM only.

## 4.4 Assumptions

| ID | Assumption |
|----|------------|
| A1 | A dedicated POC project is available with billing, and the Phase-0 foundation (APIs, App Engine app, shared config) is complete. |
| A2 | Spanner Enterprise edition, Bigtable CMVs (GA) and BigQuery `AI.DETECT_ANOMALIES` are available in `us-central1` / `US`; Spanner graph algorithms (Preview) can be enabled on the instance. |
| A3 | `gemini-3.8-flash-cyber` is allowlist-only and may not be granted; `gemini-3.8-flash` (GA) is an acceptable fallback, and public builds use it by default. |
| A4 | Synthetic scale of ≈50M events / 30 days shows latency and cost behavior at POC scale; 2M EPS behavior is *modelled* (§12.2), not demonstrated. Results are *indicative*. |
| A5 | Native-speaker reviewers (ja, ar, es, de) are available for about 2 hours in week 5. |
| A6 | The customer UEBA SME validates data shapes and scenario realism (2 h/week) and authors at least two held-out scenario variants without sharing them with the builders. |

## 4.5 Constraints

- Streaming aggregation uses Bigtable CMVs *by design* (ADR C-01). Dataflow remains a supported fallback; it runs with private IPs (`--no_use_public_ips` with Private Google Access), so the organization's external-IP policy does not block it.
- Region `us-central1`. The App Engine region (`us-central`) is permanent once created. Translation glossaries must live in `us-central1`.
- POC budget guardrail of about $1,250 for 4 weeks (§12.4). Bigtable cannot be paused: outside demos the cluster is scaled to 1 node or deleted.
- Public repository: no project IDs, emails, or names of customer personnel in published artefacts. The author is credited by name as the document owner.

# 5. Stakeholders & RACI

## 5.1 Stakeholders

| Stakeholder | Interest | Engagement |
|-------------|----------|------------|
| CEO | Partnership value, competitive positioning | Program executive readout (week 9, after all three POCs complete) |
| Chief AI & Product Officer | Real-time UEBA and dynamic peer groups as product differentiators | Success criteria; bi-weekly demo |
| CTO | Architecture simplicity, latency, COGS | Architecture sign-off; ADR review |
| Technical Owner | Data shapes, environment, hand-over | Weekly build sync |
| Field CISO | Analyst and board narrative; global SOC story | Demo rehearsal; blog review |
| Customer UEBA SME | Scenario realism, risk-weight sanity | 2 h/week |
| Google CE / lead architect (author) | Design, build, demo, documentation | Accountable for delivery |
| Google data / ML specialist | BQML, TimesFM, evaluation | Weeks 4–6 |
| Google database specialist | Spanner Graph and Bigtable review | Design reviews |

## 5.2 RACI

| Activity | Google CE | Google specialists | CTO | Chief AI & Product Officer | Technical Owner |
|----------|:---:|:---:|:---:|:---:|:---:|
| Architecture & ADRs | A/R | C | A | C | C |
| Synthetic data & scenarios | A/R | C | I | C | R |
| Bigtable / Spanner build | A/R | C | I | I | C |
| BQML & evaluation | A | R | I | C | C |
| Agent & translation | A/R | C | I | C | I |
| Console & Gemini Enterprise | A/R | I | I | C | C |
| Success-criteria sign-off | R | I | A | A | C |
| Executive readout | A/R | C | C | C | C |

*R = responsible, A = accountable, C = consulted, I = informed.*

# 6. Solution overview & approach

## 6.1 What Constellation does

The capabilities summarized in §2 work as one loop:

1. **Baselines in the serving store.** Events land in Bigtable; CMVs maintain per-entity hourly and daily rollups; the risk engine reads the current hour plus history in under 10 ms (p95).
2. **Peer comparison in two time scales.** Nightly, BQML K-means assigns each entity to a peer group and publishes per-cluster means and standard deviations. *Online*, the risk engine compares the entity's current-hour features with its cluster's statistics, so a deviation scores within seconds, not the next morning.
3. **Context from the graph.** For risky entities, GQL lists crown jewels reachable within three hops. Communities and centrality (computed nightly) add next-day context.
4. **Explainable risk.** Every signal adds points *with a reason*; a case opens at 90 points.
5. **Explanation in the analyst's language.** An ADK agent on Agent Runtime gathers evidence through tools, writes a cited narrative with Gemini and localizes it with the Translation LLM and glossary.

## 6.2 Approach: Build → Measure → Explain → Show

| Phase | Principle | Concretely |
|-------|-----------|------------|
| **Build** | Right store for the right question | Bigtable for hot per-entity state, Spanner Graph for relationships and cases, BigQuery for history and ML, GCS for raw evidence |
| **Measure** | Ground truth or it didn't happen | Every scenario episode is labelled; precision, recall, MTTD and FP rate are computed automatically with confidence intervals; weights are tuned on one seed, frozen, then tested on another seed and on SME-authored held-out scenarios |
| **Explain** | Every point has a reason; every sentence has a citation | Risk points carry reason strings; agent claims cite tool-result IDs; uncited sentences are dropped |
| **Show** | Zero-ops, human-first experience | App Engine + IAP console; Gemini Enterprise for conversational access; 5-minute scripted demo |

## 6.3 Design principles

1. **Baselines without pipelines.** Declarative CMVs instead of a streaming job.
2. **Graph and relational in one ACID store.** Cases, narratives and the behavior graph live together in Spanner. The graph stores *relationships*, written once per entity pair per 5-minute bucket, never per event.
3. **Zero-training anomaly scoring.** TimesFM via `AI.DETECT_ANOMALIES` across about 41,000 series (13,600 entities × 3 metrics).
4. **Grounded, glossary-exact language.** Translation LLM plus glossary for terminology, Gemini only for reasoning and narrative.
5. **Reproducible and public.** Synthetic data, deterministic seeds, Terraform, a one-command teardown.

![Figure S.1 — Shared platform reference architecture (all three POCs)](diagrams/S1_platform_architecture.png)

# 7. Architecture

## 7.1 Logical architecture

Constellation follows the shared five-layer platform (Figure S.1), specialized for UEBA (Figure 2.2):

- **Sources and ingest.** A synthetic generator (Cloud Run Job) emulates six log sources for a fictional organization ("Cymbal Analytics": 5,000 users, 8,000 hosts, 600 service accounts) and publishes to Pub/Sub. A Cloud Run normalizer maps events to a common schema.
- **Data.** The normalizer writes per-entity rows to Bigtable (CMVs roll them up), publishes normalized events to Pub/Sub topic `norm-events`, and upserts time-bucketed relationship edges to Spanner Graph. Two Pub/Sub subscriptions on `norm-events` need no code: a **BigQuery subscription** streams into the native `events` table, and a **Cloud Storage subscription** archives raw evidence to GCS.
- **Detection and intelligence.** BigQuery ML computes peer groups, per-cluster statistics and anomaly probabilities; a score-sync job writes them to Bigtable and Spanner. Spanner graph algorithms (Preview) compute communities and centrality nightly. The risk engine fuses online signals into explainable risk points.
- **Agent.** When a case opens, the investigator agent on Agent Runtime gathers evidence through read-only tools on Spanner and Bigtable. Model Armor screens the agent's input and output (a guard on the agent, not a pipeline hop). Gemini writes the narrative and the Translation LLM localizes it.
- **Experience.** Analysts use the App Engine console (behind IAP) or Gemini Enterprise.

![Figure 2.2 — Solution architecture](diagrams/F2_solution_architecture.png)

## 7.2 End-to-end data flow

The numbered steps in Figure 2.3 correspond to the table below. The **hot path** (steps 1 → 2 → 3 → 7) runs in seconds. The **warm path** (4 → 5 → 6) runs hourly or nightly and enriches the hot stores. The **explain path** (8 → 9 → 10 → 11) runs on demand.

| Step | Component | What happens | Latency budget |
|------|-----------|--------------|----------------|
| 1 | Generator → Pub/Sub `raw-events` | Synthetic events from six sources: live (~200 EPS) or backfill (50M events) | — |
| 2 | Normalizer (Cloud Run) | Map to the common schema; enrich geo-IP and asset tier; strip `_label`; write Bigtable rows; publish `norm-events`; publish entity notifications to `entity-events`; publish DLP matches (severity ≥ 3) directly to `high-signal` | < 1 s |
| 3 | Bigtable `events` + CMVs | One row per event under the primary entity (and host); CMVs update hourly and daily rollups incrementally | write < 50 ms; read p95 < 10 ms; **CMV staleness p95 measured** (target < 30 s) |
| 4 | Pub/Sub subscriptions | BigQuery subscription → native `events` table (streaming); Cloud Storage subscription → raw archive in GCS | seconds to minutes |
| 5 | BigQuery ML | Features; K-means peer groups and per-cluster μ/σ (nightly); `AI.DETECT_ANOMALIES` per entity (hourly) | hourly / nightly |
| 6 | Score sync (Cloud Run Job) | Writes peer group, cluster statistics and anomaly probability to Bigtable `entity_scores` and to Spanner node properties | after each model run |
| 7 | Risk engine (Cloud Run) | Pushed by `entity-events` and `high-signal`; reads current-hour CMV features and scores (Bigtable) and graph context (Spanner); computes risk points; opens or updates cases | < 5 s; **MTTD < 2 min** |
| — | Spanner Graph (parallel to 3) | Relationship edges upserted once per entity pair per 5-minute bucket; nightly communities and centrality (Preview algorithms) | upsert < 100 ms |
| 8 | Investigator agent (Agent Runtime) | Read-only tools: case timeline, blast radius, entity features; Model Armor screens input and output | — |
| 9 | Gemini | Writes structured, cited JSON narrative | 10–20 s |
| 10 | Cloud Translation (`us-central1`) | Translation LLM + glossary for ja / ar / es / de; Adaptive MT on demand; cached in Spanner | cached per (case, language) |
| 11 | App Engine console / Gemini Enterprise | Timeline, graph explorer, chat, language toggle | case → screen < 3 s |

**MTTD budget (S1):** normalizer < 1 s + CMV staleness (≤ 30 s target, measured) + risk evaluation < 5 s + case write < 1 s. The 120-second target leaves headroom for Pub/Sub retries and cold starts.

![Figure 2.3 — End-to-end data flow](diagrams/F3_end_to_end_flow.png)

## 7.3 Key sequence: compromised credentials and impossible travel (S1)

Figure 2.4 follows scenario S1. Times are relative to the **first malicious event** (T+0), which is how MTTD is defined (§10.7):

1. *Benign context, T−40 min:* the legitimate Japan-based user `u-01234` logs in from Tokyo. Nothing scores.
2. *T+0:* the same account logs in from a São Paulo residential ISP (an ASN never seen for this user) and starts enumerating file shares.
3. The normalizer writes each event to Bigtable, records the login in `LoggedInFrom`, and notifies the risk engine.
4. The risk engine reads features (under 10 ms) and runs the impossible-travel check: about 18,500 km in 40 minutes, **≈ 27,800 km/h** against a 900 km/h threshold (**+40**). The ASN is not a known corporate egress or VPN provider, so no dampener applies.
5. It adds new-ASN (**+15**) and online peer-deviation (**+30**: 41 share accesses in the current hour against a cluster mean of 3, σ 2). Half the threshold is crossed, so it runs the blast-radius query: two crown jewels are reachable in three hops through a service account (**+30**).
6. Raw points (40 + 15 + 30 + 30) = 115, × 1.2 asset multiplier = **138 ≥ 90**. Case 1042 opens at about **T+70 s**, within the 120-second target.
7. The analyst asks the agent to summarize. The agent calls tools, writes a cited narrative (T1078 Valid Accounts, T1021 Remote Services), and translates and caches it in four languages.

![Figure 2.4 — Sequence: S1 compromised credentials & impossible travel](diagrams/F4_sequence_investigation.png)

## 7.4 Deployment architecture

The POC runs in a single project in `us-central1` (Figure 2.6). Gemini is reached through the `global` endpoint; Cloud Translation runs in `us-central1`, where the glossary lives.

- **Compute:** App Engine Standard `python314` (console), Agent Runtime (agent), Cloud Run services (normalizer, risk engine) and Cloud Run Jobs (generator, score sync).
- **Messaging:** Pub/Sub topics `raw-events`, `norm-events`, `entity-events`, `high-signal`, `scenario-inject`, `dlq`. Push subscriptions use OIDC tokens from `sa-push`, which holds `run.invoker` on the target services.
- **Data:** Spanner Enterprise (100 PU), Bigtable (1–3 SSD nodes), BigQuery (`US`) and GCS.
- **Identity:** each component has a dedicated service account with only the roles it needs (§11.2). Analysts reach the console through IAP with their Google identity; employees reach the agent through Gemini Enterprise.

![Figure 2.6 — Deployment & security architecture](diagrams/F6_deployment_security.png)

# 8. Component design

## 8.1 C1 · Synthetic data generator (Cloud Run Jobs)

| Aspect | Design |
|--------|--------|
| Responsibility | Generate the synthetic organization, normal behavior, attack scenarios and ground-truth labels |
| Modules | `org.py` (departments, regions, manager tree, hosts, SA ownership); `behaviors.py` (per-persona Poisson rates, diurnal and weekly seasonality, travel itineraries, quarter-end spikes, new-hire ramps); `scenarios/s1…s5.py` |
| Modes | `--backfill`: bulk load to Bigtable and BigQuery plus GCS archive (fast). `--live`: publish to Pub/Sub at a configurable EPS; listens on topic `scenario-inject` so the console can trigger a scenario during the demo |
| Scale | `--scale 0.02` ≈ 1M events (CI, laptop); `--scale 1.0` ≈ 50M events (30 days) |
| Reproducibility | `--seed 42` for development and tuning, `--seed 7` held out for testing; SME-authored scenario variants loaded from a sealed directory only for the final run |
| Output | Events to Pub/Sub; `labels` and `episodes` tables to BigQuery (evaluation only) |

## 8.2 C2 · Ingest bus (Pub/Sub)

| Topic | Producer → consumer | Notes |
|-------|---------------------|-------|
| `raw-events` | Generator → normalizer (push) | 7-day retention; `seek` replays a demo |
| `norm-events` | Normalizer → BigQuery subscription (`events` table) and Cloud Storage subscription (raw archive) | No consumer code |
| `entity-events` | Normalizer → risk engine (push) | One notification per entity per event batch |
| `high-signal` | Normalizer → risk engine (push) | DLP matches with severity ≥ 3; no BigQuery hop |
| `scenario-inject` | Console → live generator | Demo admins only |
| `dlq` | All push subscriptions | Alert on depth |

Push subscriptions authenticate with OIDC tokens issued for `sa-push`, which holds `roles/run.invoker` on the normalizer and risk engine.

## 8.3 C3 · Normalizer (Cloud Run)

- Validates the event against a JSON Schema, then maps it to the common schema (§9.1).
- Enriches with geo-IP (static synthetic table), asset tier and HR status (cached from Spanner).
- **Strips `_label`** before any write to hot stores. A unit test guards against label leakage.
- Writes one Bigtable row per event under the primary entity, plus a host row when a host is involved. Entities above a rate threshold (chatty service accounts and servers) are written across 16 shards (§9.3).
- Aggregates relationship edges in memory and upserts each (source, destination) pair **at most once per 5-minute bucket** to Spanner: `LOGGED_INTO`, `SA_LOGGED_INTO`, `CONNECTS_TO`, `ACCESSED`, `SA_ACCESSED`, `USED_APP`, `RUNS_AS`. Interactive logins also write a `LoggedInFrom` row. Upserts are blind writes (`INSERT OR UPDATE` of `last_seen`; `first_seen` set by `INSERT OR IGNORE`); counters live in Bigtable and BigQuery, never as Spanner read-modify-write.
- Publishes `norm-events`, `entity-events` and, for DLP severity ≥ 3, `high-signal`.
- Idempotent by `event_id`. Failures go to the DLQ.

## 8.4 C4 · Hot store (Bigtable)

Table `events` uses entity-prefixed row keys with a shard field and a zero-padded inverted timestamp, so "last N events" for an entity is a short prefix scan. Two CMVs keep per-entity hourly and daily rollups for all entity types; an asynchronous secondary index supports pivots by source IP; table `entity_scores` receives model scores and per-cluster statistics (§9.3).

## 8.5 C5 · Evidence archive and analytics tables

- **Raw archive:** a Pub/Sub Cloud Storage subscription writes `norm-events` to bucket `${PROJECT_ID}-constellation-lake` as Avro files under a time-based prefix. Pub/Sub manages batching, so no data is lost when Cloud Run instances scale in. Uniform bucket-level access, no public access, lifecycle to Nearline after 30 days, retention policy unlocked in the POC.
- **Analytics:** a Pub/Sub BigQuery subscription streams the same events into the native, date-partitioned table `constellation.events`. A native table is required because BigQuery continuous queries cannot read external (BigLake) tables. An optional nightly job can compact the archive to Parquet.

## 8.6 C6 · Analytics & ML (BigQuery)

Feature engineering (`entity_features_30d`, `entity_hourly`), a K-means sweep and model, per-cluster hourly statistics, and `AI.DETECT_ANOMALIES` per entity. Scheduled with BigQuery scheduled queries (hourly features and anomalies, nightly K-means). On-demand pricing is enough; a continuous query is an *optional* extension (it needs an Enterprise-edition reservation with a CONTINUOUS assignment, costed in §12.4).

## 8.7 C7 · Behavior graph (Spanner Enterprise)

Database `behavior` holds node and edge tables, the `BehaviorGraph` property graph, and the relational case tables (`Cases`, interleaved `CaseEvents` and `CaseNarratives`). Managed graph algorithms (Preview) run nightly inside `EXPORT DATA` statements that write `community_id` and `centrality` back to Spanner tables. A full-text search index on narratives supports "find similar cases". Point-in-time recovery is enabled with `version_retention_period = '7d'`.

## 8.8 C8 · Risk engine (Cloud Run)

- Pushed by `entity-events` and `high-signal`.
- For each entity notification: read the current-hour CMV row, history and scores from Bigtable; evaluate rules (impossible travel, new ASN or country, first interactive service-account logon, online peer deviation, DLP); query Spanner for blast radius when the entity has crossed half the threshold; compute risk points (§10.4); open or update a case.
- Writes every contribution, with its reason string, to `CaseEvents`.
- Stateless and horizontally scalable; per-entity session state (decayed score, last signals) lives in Bigtable family `f`.
- Never runs graph queries per event: blast radius runs only for entities above half the threshold, and its result is cached for 15 minutes.

## 8.9 C9 · Investigation agent (ADK on Agent Runtime)

| Aspect | Design |
|--------|--------|
| Framework | ADK 2.x `LlmAgent`, deployed to Agent Runtime (formerly Agent Engine) with `agents-cli deploy` |
| Tools | `SpannerToolset` (`from google.adk.tools.spanner import SpannerToolset`, `spanner_tool_settings` with `Capabilities.DATA_READ`, database role `agent_reader`) exposing allow-listed queries `case_timeline`, `blast_radius`, `shortest_path`, `similar_cases`; `get_entity_features`, `get_recent_events` (Bigtable, read-only); `translate_narrative` (Cloud Translation); `save_narrative` (writes only `CaseNarratives`) |
| Models | `gemini-3.8-flash-cyber` (allowlist) → fallback `gemini-3.8-flash`; sub-agent on `gemini-3.1-pro-preview` (Preview) for multi-hop questions |
| Output | Pydantic `CaseNarrative`: summary, ATT&CK techniques, evidence (with tool-result IDs), recommended actions, confidence |
| Guardrails | Model Armor template on input and output (`sanitizeUserPrompt` / `sanitizeModelResponse`); grounding checker drops uncited sentences; tools return `{status, data, query_id}` and never raise |
| Memory | Agent Runtime sessions per analyst; no long-term memory in the POC |

## 8.10 C10 · Analyst console (App Engine Standard)

FastAPI, Jinja2 and HTMX (no SPA build), with Cytoscape.js for the graph. Pages:

1. **Live ops:** EPS, Bigtable p95, open cases.
2. **Case view:** risk timeline with reasons, plus a language toggle with right-to-left support for Arabic.
3. **Graph explorer:** GQL results, with crown jewels and choke points highlighted.
4. **Agent chat:** streaming from Agent Runtime.
5. **Scorecard:** evaluation results.
6. **Inject scenario:** demo admin only, behind an IAP group check; publishes to `scenario-inject`.

## 8.11 C11 · Conversational access (Gemini Enterprise)

The investigator agent is registered in the Gemini Enterprise app (`agents-cli publish gemini --gemini-app-id …`), so analysts and managers can ask "Explain case 1042 in Japanese" or "Who can reach the payroll database?" from their workspace. Registration is part of `make agent`.

# 9. Data design

## 9.1 Normalized event schema

| Field | Type | Notes |
|-------|------|-------|
| `event_id` | STRING (UUID) | Idempotency key |
| `ts` | TIMESTAMP | Event time (UTC) |
| `source_type` | STRING | `auth`, `vpn`, `edr`, `cloud_audit`, `saas`, `dlp` |
| `activity` / `outcome` | STRING | e.g. `logon` / `success`, `upload`, `share_access`, `dlp_match` |
| `user_id`, `account` | STRING | Synthetic sequential identities (`u-01234`, `jdoe@cymbal.example`) |
| `src_host`, `dst_host`, `src_ip`, `asn` | STRING / INT | Documentation-range IPs (RFC 5737) only |
| `geo.country/city/lat/lon` | STRUCT | From the synthetic geo-IP table |
| `app`, `resource`, `process` | STRING | SaaS domain, path or share, process name |
| `bytes_out`, `bytes_in`, `severity` | INT64 | |
| `_label` | STRUCT | `scenario`, `malicious`, `step`. **Evaluation only, stripped before hot stores** |

## 9.2 Spanner Graph schema

The schema separates **entitlement edges** (what an entity *may* do: `MEMBER_OF`, `CAN_ACCESS`, `GROUP_CAN_ACCESS`) from **behavioral edges** (what it *did*: `LOGGED_INTO`, `SA_LOGGED_INTO`, `CONNECTS_TO`, `ACCESSED`, `SA_ACCESSED`, `USED_APP`). The gap between entitled and used is itself a risk signal: a newly used path to a crown jewel scores +30. Users, service accounts and hosts also carry a shared `Entity` label with a common `entity_id` property, so one query can start from any of them.

```sql
-- sql/spanner/ddl.sql (abridged). Spanner Enterprise edition.
ALTER DATABASE behavior SET OPTIONS (version_retention_period = '7d');   -- PITR

CREATE TABLE Users (
  user_id STRING(32) NOT NULL, dept STRING(64), region STRING(8), title STRING(128),
  manager_id STRING(32), hr_status STRING(32), peer_group INT64, community_id INT64,
  centrality FLOAT64, risk_score FLOAT64
) PRIMARY KEY (user_id);
CREATE TABLE UserGroups (group_id STRING(64) NOT NULL, name STRING(128), privileged BOOL) PRIMARY KEY (group_id);
                                                     -- GROUPS is a reserved keyword, hence UserGroups
CREATE TABLE Hosts (host_id STRING(32) NOT NULL, kind STRING(16), tier INT64, os STRING(32),
  centrality FLOAT64) PRIMARY KEY (host_id);
CREATE TABLE ServiceAccounts (sa_id STRING(32) NOT NULL, purpose STRING(64), owner_id STRING(32),
  peer_group INT64, centrality FLOAT64) PRIMARY KEY (sa_id);
CREATE TABLE Apps (app_id STRING(64) NOT NULL, sanctioned BOOL) PRIMARY KEY (app_id);
CREATE TABLE DataStores (ds_id STRING(64) NOT NULL, sensitivity STRING(16), crown_jewel BOOL) PRIMARY KEY (ds_id);
CREATE TABLE Locations (loc_id STRING(32) NOT NULL, country STRING(2), city STRING(64),
  lat FLOAT64, lon FLOAT64) PRIMARY KEY (loc_id);

-- Edge tables: one table per (source type, relationship), so keys stay typed.
-- Behavioral edges: written at most once per (source, destination) per 5-minute bucket, blind writes only.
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
CREATE TABLE LoggedInFrom   (user_id STRING(32) NOT NULL, ts TIMESTAMP NOT NULL, loc_id STRING(32),
  ip STRING(45), asn INT64) PRIMARY KEY (user_id, ts DESC),
  ROW DELETION POLICY (OLDER_THAN(ts, INTERVAL 30 DAY));          -- interactive logins only

-- Cases: relational, same database, ACID with the graph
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
-- Each edge label is backed by exactly one table, so no cross-table property-set rules apply.
-- The shared Entity label exposes the same single property (entity_id STRING) on all three tables (verify).
```

**Key queries.**

```sql
-- Blast radius from ANY entity (user, service account or host): crown jewels within 3 hops.
-- ANY SHORTEST keeps one shortest path per (entity, store) pair, so each store appears once.
GRAPH BehaviorGraph
MATCH ANY SHORTEST p = (n:Entity {entity_id: @entity_id})-[e]->{1,3}(d:DataStores)
WHERE d.crown_jewel = TRUE
RETURN DISTINCT d.ds_id, d.sensitivity, PATH_LENGTH(p) AS hops
ORDER BY hops LIMIT 25;

-- Drill-down: the path itself, serialized for the console's graph explorer
GRAPH BehaviorGraph
MATCH ANY SHORTEST p = (n:Entity {entity_id: @entity_id})-[e]->{1,3}(d:DataStores {ds_id: @ds_id})
RETURN TO_JSON(p) AS path;

-- Lateral movement (S3): shortest path from a compromised host to a target store,
-- traversing CONNECTS_TO, RUNS_AS and SA_ACCESSED edges
GRAPH BehaviorGraph
MATCH ANY SHORTEST p = (h:Hosts {host_id: @host})-[e]->{1,6}(d:DataStores {ds_id: @target})
RETURN TO_JSON(p) AS path;
```

**Nightly graph algorithms (Preview).** Managed algorithms run only inside `EXPORT DATA`; they return no rows to the caller and write results to GCS or back to Spanner. They need `roles/spanner.graphIntelligenceUser` and are billed as Data Boost.

```sql
-- Communities over the access graph, written back to a Spanner table (verify YIELD column names)
EXPORT DATA OPTIONS (format = "CLOUD_SPANNER", table = "UserCommunity", write_mode = 'update_ignore_all') AS
GRAPH BehaviorGraph
CALL LabelPropagation(node_labels => ['Users', 'DataStores'],
                      edge_labels => ['ACCESSED', 'CAN_ACCESS']) YIELD node, community_id
RETURN node.user_id AS user_id, community_id;

-- Choke points: betweenness centrality over the whole graph
EXPORT DATA OPTIONS (format = "CLOUD_SPANNER", table = "EntityCentrality", write_mode = 'update_ignore_all') AS
GRAPH BehaviorGraph
CALL BetweennessCentrality() YIELD node, score
RETURN node.entity_id AS entity_id, score AS centrality;
```

A short job then copies `UserCommunity` and `EntityCentrality` into the node tables. Centrality and communities are **next-day context**: they enrich the narrative and act as a path multiplier, but they are never required for real-time detection.

Impossible travel uses a relational query over the two most recent `LoggedInFrom` rows with a haversine UDF, wrapped in a subquery because Spanner has no `QUALIFY`.

## 9.3 Bigtable design

| Object | Design |
|--------|--------|
| Instance | `constellation-bt`, SSD, autoscaling 1–3 nodes, CPU target 60% |
| Table `events` | Row key `{type}#{id}#{shard:02d}#{inverted_ts_ms:019d}`, e.g. `u#u-01234#00#9223370271000000000`. Families `e` (event fields, GC max-age 7 d) and `f` (derived per-entity state, max-versions 1). Cell timestamps carry the event time |
| Why this key | The entity prefix spreads writes across tablets; the zero-padded 19-digit inverted timestamp keeps lexicographic order newest-first. `shard` is `00` for normal entities; entities above 50 events/s (chatty service accounts, busy servers) are written across shards `00`–`15`, and readers fan out 16 prefix scans. CMVs group by the parsed entity, so they aggregate across shards automatically |
| CMVs (GA) | `cmv_entity_hourly` and `cmv_entity_daily`, both keyed by (entity type, entity id, time bucket). They cover users, hosts and service accounts in one view each (well within the limit of 5 CMVs per table, including the index) |
| CMV retention | CMVs do not take garbage-collection policies. Their row counts stay small (13,600 entities × 24 hourly rows per day), and views are recreated when the POC is re-seeded. Whether source-table GC propagates to CMV aggregates is listed in §19.4 |
| Table `entity_scores` | Row key `{type}#{id}`; columns `peer_group`, `anomaly_prob_1h`, `centrality_pct`, `updated_at`. Row key `cluster#{k}#{hour_of_day}` holds per-cluster μ/σ for `events`, `share_accesses`, `bytes_out` and `distinct_hosts` |
| Async secondary index | `idx_by_ip`, a CMV with `ORDER BY src_ip, _key` for pivots by source IP |

```sql
-- cmv_entity_hourly: query passed to `gcloud bigtable materialized-views create` or the
-- Terraform resource google_bigtable_materialized_view (verify UNPACK form and string functions)
SELECT
  SPLIT(CAST(_key AS STRING), '#')[SAFE_OFFSET(0)]            AS entity_type,
  SPLIT(CAST(_key AS STRING), '#')[SAFE_OFFSET(1)]            AS entity_id,
  TIMESTAMP_TRUNC(_timestamp, HOUR)                            AS _timestamp,
  COUNT(*)                                                     AS events,
  SUM(CAST(CAST(e['bytes_out'] AS STRING) AS INT64))           AS bytes_out,
  SUM(IF(e['outcome'] = b'failure', 1, 0))                     AS failures,
  SUM(IF(e['activity'] = b'share_access', 1, 0))               AS share_accesses,
  HLL_COUNT.INIT(CAST(e['dst_host'] AS STRING))                AS dst_hosts_hll
FROM UNPACK((SELECT _key, _timestamp, e FROM events(with_history => TRUE)))
GROUP BY entity_type, entity_id, _timestamp;
```

Notes: there is no required `_key` column (the GROUP BY columns become the view's row key); BYTES values are cast through STRING before INT64; distinct counts use HLL sketches because `COUNT(DISTINCT)` is not supported; `cmv_entity_daily` is identical with `DAY` truncation. The 21-day upload trend for S4 is computed by the risk engine from `cmv_entity_daily` rows; it is not a CMV output.

## 9.4 BigQuery datasets

| Table / model | Purpose |
|---------------|---------|
| `events` | Native table fed by the Pub/Sub BigQuery subscription, partitioned by `DATE(ts)`, clustered by `entity_type, entity_id` |
| `entity_hourly` | Per-entity hourly aggregates (cold mirror of the CMVs; input to anomaly scoring) |
| `entity_features_30d` | 12-feature behavior fingerprint per entity (users and service accounts) |
| `peer_kmeans_k{8..40}` | K-means sweep models; the winner is copied to `peer_kmeans` |
| `peer_groups` | `centroid_id` per entity |
| `cluster_hourly_stats` | Per cluster and hour-of-day: mean and standard deviation of current-hour features (synced to Bigtable for online peer deviation) |
| `anomaly_scores` | `AI.DETECT_ANOMALIES` output: `is_anomaly`, `anomaly_probability`, `lower_bound`, `upper_bound` |
| `labels`, `episodes` | Ground truth (evaluation only) |
| `scorecard` | Precision, recall, MTTD, FP rates with Wilson intervals per run |

Figure 2.5 summarizes the three stores and the raw archive.

![Figure 2.5 — Data model: graph, hot store and lake](diagrams/F5_data_model.png)

## 9.5 Mock data specification

| Entity | Count | Notes |
|--------|------:|-------|
| Users | 5,000 | 12 departments, 4 regions (US, DE, JP, SA), manager chain, HR status (including "resignation submitted") |
| Hosts | 8,000 | Laptops, servers, VDI; criticality tier 1–4 |
| Service accounts | 600 | CI/CD, ETL, backup, integration |
| Apps / SaaS | 120 | Sanctioned and unsanctioned domains (`*.example`) |
| Data stores | 300 | Public / internal / confidential / crown-jewel |
| Events | ≈ 50M / 30 days | ≈ 19 EPS average with diurnal and weekly seasonality; live demo at ~200 EPS; downscalable to 1M |

All identities, domains (`.example`) and IP ranges (RFC 5737) are reserved or fictional.

## 9.6 Scenario library and ground truth

| ID | Scenario | Signals expected | Episodes |
|----|----------|------------------|---------:|
| S1 | **Compromised credentials + impossible travel.** Legitimate Tokyo login, then a São Paulo residential-ISP login 40 minutes later, then file-share enumeration | Geo-velocity, new ASN, online peer deviation, path to crown jewel | 50 |
| S2 | **Insider exfiltration before resignation.** HR status change, then rising CRM downloads, then uploads to personal cloud | TimesFM volume anomaly, new SaaS domain, DLP (high-signal), HR multiplier | 50 |
| S3 | **Service-account abuse / lateral movement.** CI service account used interactively on a jump host, `CONNECTS_TO` the build server, which `RUNS_AS` a service account that reads a crown-jewel database | First interactive SA logon, new `CONNECTS_TO` edge, newly used path to crown jewel | 50 |
| S4 | **Low-and-slow.** 2 MB/day DNS-tunnel-like uploads from a finance host over 3 weeks | 21-day upload trend from `cmv_entity_daily`, TimesFM trend anomaly | 50 |
| S5 | **Benign look-alikes.** Pre-registered travel, corporate VPN egress, quarter-end finance spikes, new-hire ramp | Should *not* open cases | 50 |
| H1–H2 | **SME-authored held-out variants** (sealed until the final run) | Unknown to builders | ≥ 10 each |

Episodes are injected at random times within days 18–29 with different actors and parameter variations (timing, volumes, hop counts, geographies), so no two episodes are identical. A case counts as a true positive if it opens for the episode's entity between the episode start and 24 hours after its end. **Background false positives** (cases on entities with no episode) are reported per 1,000 entity-days.

# 10. AI/ML design

## 10.1 Behavioral peer groups (BQML K-means) and online peer deviation

Peer comparison works in two time scales. Clustering is a nightly batch job; **scoring is online**.

- **Fingerprint (12 features, standardized), users and service accounts:**
  - activity level: average and standard deviation of hourly events, average and p95 hourly bytes out, average failures
  - breadth: distinct hosts, distinct apps, distinct countries
  - work pattern: off-hours ratio, VPN ratio
  - sensitive actions: share accesses, uploads
- **Model:** `model_type='KMEANS'`, `standardize_features=TRUE`, `kmeans_init_method='KMEANS++'`.
- **Choosing k:** a scripted sweep over k ∈ {8, 12, 16, 24, 32, 40}; the model with the lowest Davies-Bouldin index from `ML.EVALUATE` becomes `peer_kmeans`.
- **Cluster statistics (nightly):** for each cluster and hour of day, the mean μ and standard deviation σ of four *current-hour* features (`events`, `share_accesses`, `bytes_out`, `distinct_hosts`) are written to `cluster_hourly_stats` and synced to Bigtable.
- **Online peer deviation (seconds):** on each entity notification the risk engine reads the entity's *current-hour* row from `cmv_entity_hourly` and computes z = (x − μ<sub>c,h</sub>) / σ<sub>c,h</sub> for its cluster c and hour h. z > 3 on any feature scores **+30** with a reason string. A single new login does not move a 30-day fingerprint, but 41 share accesses in the current hour against a cluster mean of 3 does move the current-hour z-score immediately.
- **Second view:** Spanner community detection (nightly) over `ACCESSED` and `CAN_ACCESS` edges. An entity whose K-means cluster is unusual for its graph community is flagged for review (context, not points).

```sql
-- Sweep (BigQuery scripting); entity_type and entity_id are excluded from the features
FOR k IN (SELECT * FROM UNNEST([8, 12, 16, 24, 32, 40]) AS k) DO
  EXECUTE IMMEDIATE FORMAT("""
    CREATE OR REPLACE MODEL constellation.peer_kmeans_k%d
    OPTIONS (model_type='KMEANS', num_clusters=%d, standardize_features=TRUE,
             kmeans_init_method='KMEANS++')
    AS SELECT * EXCEPT(entity_type, entity_id) FROM constellation.entity_features_30d""", k.k, k.k);
END FOR;
-- Pick the lowest davies_bouldin_index from ML.EVALUATE across the sweep, then:
CREATE OR REPLACE TABLE constellation.peer_groups AS
SELECT entity_type, entity_id, centroid_id
FROM ML.PREDICT(MODEL constellation.peer_kmeans, TABLE constellation.entity_features_30d);
```

## 10.2 Per-entity time-series anomalies (TimesFM)

`AI.DETECT_ANOMALIES` scores hourly series for `bytes_out`, `events` and `distinct_hosts` per entity, for all 13,600 entities: about 41,000 series. There is no per-entity training. TimesFM 2.5 (the default) is used; TimesFM 3.0 is Preview and, from 1 December 2026, billed per token, so it is evaluated only on a sample. An **ARIMA_PLUS** baseline is kept so the blog can compare the two on explainability. Anomaly probability is an **hourly** signal: it feeds S2 and S4, not the 2-minute MTTD path.

```sql
SELECT * FROM AI.DETECT_ANOMALIES(
  (SELECT entity_type, entity_id, hour, bytes_out FROM constellation.entity_hourly WHERE hour <  @cutoff),  -- history
  (SELECT entity_type, entity_id, hour, bytes_out FROM constellation.entity_hourly WHERE hour >= @cutoff),  -- target
  data_col => 'bytes_out', timestamp_col => 'hour', id_cols => ['entity_type', 'entity_id'],
  anomaly_prob_threshold => 0.95);
-- Output: is_anomaly, lower_bound, upper_bound, anomaly_probability per (entity, hour)
```

## 10.3 Graph algorithms

| Algorithm (Preview) | Graph scope | Output | Use | Timing |
|---------------------|-------------|--------|-----|--------|
| `LabelPropagation` (community detection) | Users and DataStores over `ACCESSED`, `CAN_ACCESS` (30 days) | `Users.community_id` | Second peer-group view; related-case clustering | Nightly |
| `BetweennessCentrality` | Whole graph | `centrality` on users, hosts and service accounts | Choke-point identities; ×1.2 multiplier for paths through top-1% nodes | Nightly (next-day signal) |
| GQL `ANY SHORTEST` paths | On demand | Store list and JSON paths | Blast radius and lateral movement | Online, for entities above half the threshold |

**Fallback** if managed algorithms are unavailable: label propagation in BigQuery SQL over the exported 30-day subgraph, or NetworkX in a Cloud Run Job.

## 10.4 Risk scoring

```
points(s, e) = base_points(s) × severity_factor(s) × asset_multiplier(e) × hr_multiplier(e) × novelty(s, e)
risk(e, W)   = Σ points(s, e) over distinct signal types in a rolling 24 h window, capped per type,
               with exponential decay (half-life 12 h)
case opens when risk(e, W) ≥ 90
```

| Signal | Base points | Source | Latency |
|--------|-----------:|--------|---------|
| Impossible travel (> 900 km/h between consecutive interactive logins) | 40 | Spanner `LoggedInFrom` | Online |
| — dampener: either login from a known corporate egress or commercial VPN ASN | 40 → 10 | ASN allow-list | Online |
| New ASN / new country | 15 / 25 | Bigtable history | Online |
| Online peer deviation (current-hour z > 3 vs cluster) | 30 | Bigtable CMV + cluster stats | Online |
| First-time interactive SA logon | 45 | Bigtable + rule | Online |
| Newly used path to a crown jewel (≤ 3 hops) | 30 | Spanner GQL | Online (above half threshold) |
| DLP match severity ≥ 3 | 25 | `high-signal` topic | Online |
| TimesFM anomaly probability > 0.95 | 20–35 (scaled) | `AI.DETECT_ANOMALIES` | Hourly |
| 21-day cumulative upload trend | 35 | Risk engine over `cmv_entity_daily` | Daily |

Multipliers: asset tier 1.0–1.6; HR status "resignation submitted" 1.5; path through a top-1% centrality node 1.2 (next-day); novelty 1.0 for the first occurrence and 0.5 for repeats within 7 days. Weights live in versioned `config/risk_weights.yaml`, are tuned on seed 42, frozen, and tested on seed 7 and the SME-authored variants. Every contribution stores a human-readable reason, for example *"+30 peer deviation: share_accesses 19.0σ above cluster 7 (hour 08)"*.

## 10.5 Narrative generation (Gemini)

- **Model routing:** triage and narrative on `gemini-3.8-flash-cyber` (fallback `gemini-3.8-flash`); multi-hop questions on `gemini-3.1-pro-preview`.
- **Grounding:** the prompt allows claims only from tool results, and each sentence must cite a `query_id`. A post-processor removes uncited sentences and flags the narrative if more than 10% were removed.
- **Structured output:** `summary`, `attack_techniques[]` (ATT&CK IDs), `evidence[]`, `recommended_actions[]`, `confidence`.
- **Injection defense:** log fields such as usernames and URLs are attacker-controlled. They are passed as quoted data, never as instructions, and Model Armor screens input and output.

## 10.6 Translation quality

| Element | Design |
|---------|--------|
| Engine | Cloud Translation `general/translation-llm` in `us-central1` with an equivalent-term-set glossary (≈ 300 entries, en/ja/ar/es/de; glossaries must be hosted in `us-central1`) |
| Protected tokens | ATT&CK IDs, IPs, hostnames, field names in backticks: do-not-translate |
| Style | Adaptive MT (`adaptiveMtTranslate`) with 5 SOC-style reference pairs per language; on demand only (designed for 1 QPS: the feature page states 1 QPS per project, the quota page 900 requests/min) |
| Caching | `CaseNarratives(case_id, lang)` in Spanner |
| Evaluation | Glossary fidelity (exact target-term match), protected-token integrity, MetricX/COMET on 20 references per language, native-speaker spot check (5 per language), head-to-head of Gemini direct translation vs Translation LLM + glossary |

## 10.7 Evaluation

| Metric | Definition | Target |
|--------|------------|--------|
| Recall (S1–S4) | Detected episodes ÷ injected episodes (200 on seed 7), with Wilson 95% interval | ≥ 0.90 (lower bound ≥ 0.85) |
| Precision | True-positive cases ÷ all cases | ≥ 0.80 |
| S5 false cases | Cases opened on 50 benign look-alike episodes | ≤ 2 of 50 (upper bound reported) |
| Background FP rate | Cases on entities with no episode, per 1,000 entity-days | ≤ 0.5 |
| Held-out recall (H1–H2) | Recall on SME-authored variants, reported separately | Reported, no gate |
| MTTD (S1, S3) | `opened_at` − timestamp of the first malicious event | median < 120 s |
| S4 detection | Days from onset to case | ≤ 7 days |
| Peer-group FP delta | S5 + background FP with vs without online peer deviation | Reported with interval |
| Uncited-claim rate | Uncited sentences ÷ all sentences (after the checker) | 0 |
| Glossary fidelity | Correct target terms ÷ glossary terms present | ≥ 98% |

With 50 episodes per class, a measured recall of 0.94 has a Wilson 95% interval of about 0.84–0.98. This is why the class size is 50 rather than 5, and why intervals, not point estimates, are reported. Synthetic data is cleaner than production; optional external validation on a public insider-threat dataset (for example CERT r6.2) is listed in the production path.

# 11. Security, privacy & governance

## 11.1 Threat model (POC scope)

| Threat | Vector | Control |
|--------|--------|---------|
| Prompt injection through log fields | Attacker-controlled usernames, URLs or file names reach the agent | Data/instruction separation in prompts; Model Armor on input and output; read-only, allow-listed tools |
| Unauthorized console access | Public URL | IAP with a Google group; no unauthenticated routes |
| Forged events on push endpoints | Unauthenticated calls to the normalizer or risk engine | Cloud Run ingress internal + authenticated; push uses OIDC tokens from `sa-push` (`run.invoker` only) |
| Over-privileged services | Broad roles | One service account per component, least privilege (§11.2); no primitive roles; no keys |
| Ground-truth leakage | `_label` reaches detectors and inflates metrics | Stripped in the normalizer; automated leakage test |
| Data exposure to model endpoints | Identities, IPs and hostnames in tool results reach Gemini and Translation | No raw event streams are sent; tool results are minimized to the fields a narrative needs; synthetic data in the POC. Production: regional endpoints and per-tenant residency controls, optional Sensitive Data Protection redaction |
| Cost abuse | Runaway scale or forgotten clusters | Budget alerts, autoscaling caps, `make bt-min` (scale Bigtable to 1 node), `make destroy` |

## 11.2 Identity and access

Spanner access is fine-grained: each service account holds `roles/spanner.fineGrainedAccessUser` plus a named database role that grants only the tables it needs. No component holds `spanner.databaseUser`.

| Service account | Roles (scoped to resources) |
|-----------------|-----------------------------|
| `sa-push` | `run.invoker` on the normalizer and risk engine (identity for Pub/Sub push OIDC tokens) |
| `sa-normalizer` | `bigtable.user` (table `events`); `pubsub.publisher` (`norm-events`, `entity-events`, `high-signal`, `dlq`); Spanner DB role `normalizer_writer` (edge tables, `LoggedInFrom`; read `Users`, `Hosts` for enrichment) |
| `sa-risk` | `bigtable.user` (writes family `f`; reads `events`, CMVs, `entity_scores`); Spanner DB role `risk_writer` (read graph; write `Cases`, `CaseEvents`) |
| `sa-agent` | `bigtable.reader`; Spanner DB role `agent_reader` (read graph and cases; write `CaseNarratives` only); `cloudtranslate.user`; `aiplatform.user`; `modelarmor.user` |
| `sa-console` | `bigtable.reader`; Spanner DB role `console_reader`; `aiplatform.user` (invoke the agent); `pubsub.publisher` on `scenario-inject` |
| `sa-jobs` | `bigquery.jobUser`, `bigquery.dataEditor` (dataset); `bigtable.user` (`entity_scores`); Spanner DB role `jobs_writer`; `spanner.graphIntelligenceUser` and `spanner.databaseReaderWithDataBoost` (graph algorithms) |
| Pub/Sub service agent | `bigquery.dataEditor` on table `events` (BigQuery subscription); `storage.objectCreator` on the lake bucket (Cloud Storage subscription) |

## 11.3 Data protection & privacy

- 100% synthetic data with reserved domains and IP ranges; no personal data.
- Google-managed encryption at rest; CMEK optional (documented in the production path).
- Spanner point-in-time recovery with `version_retention_period = '7d'` (the default is 1 hour); GCS uniform access, no public ACLs.
- **Data residency, stated plainly:** all stores are in `US` / `us-central1`. Tool results sent to Gemini contain identities, IPs and hostnames, and the `global` endpoint gives no residency guarantee. That is acceptable for synthetic data. Production deployments use regional endpoints and data-residency controls per tenant (Gemini ML-processing residency is available for `us` and `eu`), plus optional redaction before model calls.

## 11.4 AI governance

- Model IDs centralized in `config/models.yaml` with fallbacks; every call logs model, latency and token counts.
- Agent tool calls traced with OpenTelemetry GenAI semantic conventions (Cloud Trace).
- Human-in-the-loop: the agent recommends, analysts decide; no automated containment in this POC.
- Evaluation artefacts (golden questions, judge prompts, scorecards) are versioned in the repository.

## 11.5 Audit & compliance hygiene

Admin Activity and Data Access audit logs are enabled for Spanner, Bigtable and BigQuery. Terraform state lives in a versioned GCS bucket. Every resource carries the label `poc=constellation`. The publishing checklist (`PUBLISHING.md`) gates any public release.

# 12. Non-functional requirements

## 12.1 Performance

| NFR | Target | Measurement |
|-----|--------|-------------|
| Bigtable feature read | p95 < 10 ms | Risk-engine OTel histogram |
| CMV staleness (event write → visible in `cmv_entity_hourly`) | p95 < 30 s (measured; CMVs are eventually consistent) | `bench/cmv_staleness.py` (write a marker event, poll the view) |
| Blast-radius GQL (3 hops, full scale) | p95 < 2 s | `bench/gql_bench.py` |
| End-to-end MTTD (S1, S3) | median < 120 s | `eval/mttd.py` |
| Case → console render | < 3 s | Console TTFB |
| Narrative generation | < 20 s | Agent trace |

## 12.2 Scalability and 2M EPS sizing

The POC runs at about 20–200 EPS, so 2M EPS behavior is **modelled, not demonstrated**. The model below uses planning figures (about 10,000 operations per second per Bigtable SSD node at 70% CPU, and about 2,000 writes per second per Spanner node) that must be validated by a load test before any commitment. Prices are approximate list prices; verify them in the pricing calculator.

| Component | Option A: one Bigtable row per event (POC pattern) | Option B: 10-second per-entity micro-aggregates (production pattern) |
|-----------|----------------------------------|----------------------------------|
| Write fan-out | 2M EPS × 2 rows (entity + host) = **4M mutations/s** | ≈ 375k active entities per 10 s window → **≈ 37,500 mutations/s** (plus hot-key shards) |
| Bigtable nodes | ≈ 570 for writes, ≈ 700 with CMV maintenance | ≈ 6 for writes + ≈ 11 for online reads → **≈ 20 nodes** |
| Bigtable node cost | ≈ $330k / month | **≈ $9.5k / month** |
| Bigtable SSD storage (7-day TTL) | ≈ 2.4 PB, impractical on SSD | ≈ 7 TB → **≈ $1.2k / month** |
| Spanner graph writes | Per-event upserts: read-modify-write contention, infeasible | One blind write per (source, destination) pair per 5 min: ≈ 2M pairs → ≈ 6,700 writes/s → **5–6 nodes** (≈ $6–8k / month) |
| Raw events | — | **GCS only** (Avro, compressed ≈ 5×): ≈ 35 TB/day; the platform's existing lake in production |
| BigQuery ingest | Raw-event streaming ≈ 173 TB/day: avoid | Micro-aggregates ≈ 1 TB/day (≈ $25/day ingest) |

**Design decisions that follow from the model:**

1. The production normalizer aggregates per entity per 10 seconds before writing to Bigtable; CMVs then roll up the micro-aggregates exactly as they roll up raw rows in the POC.
2. Hot entities (chatty service accounts, busy servers) are sharded across 16 row-key shards; CMVs aggregate across shards because they group by the parsed entity.
3. Bigtable keeps 7 days of detail (GC max-age); history lives in BigQuery aggregates and GCS.
4. Spanner holds relationships, not events: one blind upsert per entity pair per 5-minute bucket, no counters.
5. The ingest bus (Pub/Sub at about 2 GB/s) is assumed to be the platform's existing ingest path and is excluded from the incremental cost.

Every tier then scales horizontally: Cloud Run with event rate, Bigtable linearly with nodes, Spanner with processing units (POC 100 PU; benchmark 1,000 PU), BigQuery serverless.

## 12.3 Availability & resilience (POC)

Single region, best effort. Pub/Sub retention and `seek` allow replay. The normalizer is idempotent by `event_id`, with a dead-letter queue. The raw archive is written by a Pub/Sub Cloud Storage subscription, so instance scale-in cannot lose buffered data. On demo day, `min_instances: 1` on the console and risk engine avoids cold starts.

## 12.4 Cost (4-week POC, approximate list prices; verify in the pricing calculator)

| Resource | Sizing | ≈ Monthly |
|----------|--------|----------:|
| Spanner Enterprise | 100 PU (1,000 PU for a 1-day benchmark); graph algorithms billed as Data Boost | $120–200 |
| Bigtable | 1 SSD node average (3 for 1 day) + ~50 GB; CMV maintenance uses node CPU, no separate charge | $500–600 |
| BigQuery | On-demand, ~2 TB scanned + ML + `AI.DETECT_ANOMALIES` (TimesFM 2.5) + subscription ingest | $60–160 |
| Cloud Run, Pub/Sub | Scale to zero | $20–50 |
| App Engine Standard | F2, min 0 | $0–20 |
| Agent Runtime | ~1 vCPU-hour/day during build and demos | $20–60 |
| Model Armor | ~2M tokens screened | $0–20 |
| GCS | ~20 GB archive | < $5 |
| Translation | ~2M characters | $40–80 |
| Gemini | ~5M tokens | $10–40 |
| **Base total** | | **≈ $770–1,235** |
| *Optional:* BigQuery continuous query | Enterprise-edition reservation, 50 slots with a CONTINUOUS assignment, demo week only | *+ ≈ $500* |

Not included: Gemini Enterprise seats (existing licences). The biggest lever is Bigtable: it cannot be paused, so outside demos the cluster is scaled to 1 node (`make bt-min`) or deleted and re-seeded (`make bt-delete`, ≈ 15 minutes to restore).

## 12.5 Observability

A Cloud Monitoring dashboard shows EPS, normalizer lag, Bigtable latency and CPU, Spanner CPU and query latency, risk-engine decisions per minute, agent latency and tokens, and cost to date. Alerts fire on DLQ depth, Bigtable CPU above 80%, CMV staleness above 60 s, and budget at 50% / 90%.

## 12.6 Maintainability & portability

Python 3.14 (`python314` runtime on App Engine) with `uv`; Terraform for all infrastructure (IAP via `google_iap_settings` and `google_iap_web_type_app_engine_iam_*`; the removed `google_iap_brand`/`google_iap_client` resources are not used); SQL kept in versioned files; ADK tool contracts in pydantic. Open formats (Parquet, GQL, JSON Schema) avoid lock-in at the data boundary.

# 13. Implementation plan

## 13.1 Work breakdown structure

| WBS | Work package | Key deliverables | Owner |
|-----|--------------|------------------|-------|
| 1 | Foundation reuse | Terraform base, APIs, instances, buckets, dataset | CE |
| 2 | Generator & ground truth | Org, behaviors, S1–S5, labels, `--scale` | Data/ML eng |
| 3 | Hot path | Normalizer, Bigtable schema, CMVs, async index, Pub/Sub BigQuery and Cloud Storage subscriptions, CMV staleness benchmark | CE |
| 4 | Behavior graph | Spanner DDL, property graph, loaders, GQL, algorithms or fallback | CE |
| 5 | Peer groups & anomalies | Features, K-means sweep, cluster statistics, `AI.DETECT_ANOMALIES`, score sync | Data/ML eng |
| 6 | Risk engine & cases | Online peer deviation, fusion, decay, reasons, case lifecycle | CE |
| 7 | Agent & grounding | ADK agent, tools, grounding checker, Model Armor, deploy | CE |
| 8 | Translation | Glossary (300 terms), Translation LLM, Adaptive MT, evaluation | CE + reviewers |
| 9 | Console & Gemini Enterprise | App Engine app, IAP, registration | Full-stack eng |
| 10 | Evaluation & hardening | 50 episodes per class, Wilson intervals, SME held-out run, scale to 50M, benchmarks, tuning, clean rebuild, sizing-model write-up | Data/ML eng |
| 11 | Demo, docs & blog | Demo script, documentation, blog draft, readout | CE |

## 13.2 Timeline

Program weeks 3–6 (POC 2 overlaps POC 3 in weeks 3–4). Weekly exit gates:

| Gate | End of | Criteria |
|------|--------|----------|
| M1 | Week 3 | 1M events flowing; CMV reads < 10 ms; CMV staleness measured |
| M2 | Week 4 | Peer groups and anomaly scores in hot stores; blast-radius query correct on S3 |
| M3 | Week 5 | S1–S4 open cases at 1M scale; narratives in 4 languages; SME variants sealed |
| M4 | Week 6 | SC1–SC10 met at 50M scale; clean rebuild < 45 min; demo signed off |

![Figure 2.7 — Approach & delivery plan](diagrams/F7_approach_delivery_plan.png)

## 13.3 Environments

| Environment | Purpose | Data |
|-------------|---------|------|
| Local / CI | Unit and integration tests on Bigtable and Spanner emulators | `--scale 0.002` |
| POC project | Build, evaluation, demo | `--scale 0.02` → `1.0` |
| Clean project (week 6) | Reproducibility test | `--scale 0.02` |

## 13.4 CI/CD

- GitHub Actions: `ruff`, `pytest` (unit and emulator integration), JSON Schema contract tests, secret scanning, and a sanitizer that fails the build on project IDs or emails.
- Cloud Build: container images to Artifact Registry; `gcloud app deploy` for the console; ADK deploy script for the agent.
- Makefile targets: the public path is `make up seed demo`; supporting targets are `models`, `agent`, `console`, `eval`, `bench`, `bt-min`, `bt-delete`, `destroy`.

## 13.5 Repository layout (planned implementation)

*Planned layout of the reference implementation; this repository currently contains the design only.*

```
constellation-ueba-behavior-graph-gcp/
├── Makefile · README.md · .env.example
├── config/            models.yaml · risk_weights.yaml · glossary/security_terms.csv
├── infra/terraform/   all GCP resources
├── generator/         org.py · behaviors.py · scenarios/ · main.py
├── normalizer/        Cloud Run service
├── risk_engine/       Cloud Run service
├── sql/               bigtable/ · spanner/ · bigquery/
├── agent/             agent.py · tools/ · prompts/ · deploy.py
├── console/           App Engine app (app.yaml, FastAPI, templates, Cytoscape)
├── eval/ · bench/ · tests/
```

# 14. Test & evaluation strategy

## 14.1 Test levels

| Level | Scope | Tooling |
|-------|-------|---------|
| Unit | Row-key builder, schema mapping, risk formula, haversine, glossary protection regex | `pytest` |
| Contract | Event schema, tool input/output schemas | `jsonschema`, pydantic |
| Integration | Generator → Pub/Sub → normalizer → Bigtable/Spanner on emulators | `pytest -m integration`, docker-compose |
| Data quality | Row counts per stage; no `_label` in Bigtable or Spanner | `tests/test_no_label_leak.py` |
| Detection | Precision, recall, MTTD, background FP with Wilson intervals on seed 7 and SME variants | `eval/score.py` |
| Agent | 20 golden questions; groundedness; tool-call correctness; LLM judge (`gemini-3.1-pro-preview`) | ADK eval |
| Translation | Fidelity, token integrity, MetricX/COMET, native review | `eval/translation_eval.py` |
| Performance | Bigtable p95, CMV staleness p95, GQL p95, console TTFB | `bench/*` |
| Security | IAP enforced, no public endpoints, Model Armor blocks injected log-field prompts | Scripted and manual |

## 14.2 Success criteria (exit gate)

| # | Criterion | Target |
|---|-----------|--------|
| SC1 | Scenario recall (S1–S4, 200 episodes on seed 7) | ≥ 0.90, Wilson lower bound ≥ 0.85 |
| SC2 | Case precision | ≥ 0.80 |
| SC3 | False cases on S5 benign look-alikes; background FP rate | ≤ 2 of 50; ≤ 0.5 per 1,000 entity-days |
| SC4 | MTTD (S1, S3), from first malicious event | median < 120 s |
| SC5 | Bigtable feature read p95; CMV staleness p95 | < 10 ms; < 30 s |
| SC6 | Blast-radius GQL p95 (3 hops, full scale) | < 2 s |
| SC7 | Glossary-term fidelity (4 languages) | ≥ 98% |
| SC8 | Clean-project reproducibility (`make up seed demo`) | < 45 min |
| SC9 | Analyst triage time per case (timed walkthrough, 3 analysts, median) | < 8 min (indicative) |
| SC10 | Held-out SME scenarios and peer-group FP delta | Reported with intervals (no pass/fail) |

## 14.3 Evaluation protocol

1. Generate with seed 42 and tune risk weights and thresholds on its episodes.
2. Freeze configuration (commit hash recorded in the scorecard).
3. Generate with seed 7 (50 episodes per class, parameter-varied), run the full pipeline, and compute SC1–SC4 with Wilson 95% intervals.
4. Unseal the SME-authored variants (H1–H2), run them once with the frozen configuration, and report recall separately.
5. Report ablations: with and without online peer deviation (FP delta), and with and without the glossary (fidelity delta).
6. Present results as *POC-indicative*. Synthetic data is cleaner than production, so §17 lists this as a risk.

# 15. Demo script

| Time | Presenter action | What the audience sees | Talking point |
|------|-----------------|------------------------|---------------|
| 0:00 | Open console (Live ops) | ~200 EPS, Bigtable p95 6 ms, CMV staleness p95, 0 open cases | "Baselines are SQL views. There's no streaming pipeline here." |
| 0:45 | Click **Inject S1** | Risk timeline climbs with reasons; case opens about 70 s after the São Paulo login (138 points) | "Every point has a reason. That's what analysts trust." |
| 1:45 | Open **Graph** | Blast radius: 2 crown jewels in 3 hops via a service account | "One query on Spanner Graph, not a dozen joins." |
| 2:45 | Ask the agent *"Summarize and recommend"* | Tool calls stream, then narrative with T1078 and T1021 | "Grounded: every sentence cites a query." |
| 3:30 | Toggle 日本語 → العربية → Español → Deutsch | Glossary terms highlighted; Arabic right-to-left | "Same case, every SOC, every language." |
| 4:15 | Open the S4 case | 21-day upload trend from CMV + TimesFM | "Low-and-slow: no daily threshold would catch this." |
| 4:45 | Scorecard tab | Precision, recall with intervals, MTTD, FP on benign look-alikes, held-out SME results | "Measured against ground truth, not anecdotes." |

**Preparation:** pre-seed 30 days; warm caches; `min_instances: 1`; rehearse twice with the customer UEBA SME. **Backup:** a 20-second recording and a screenshot for each beat.

![Figure 2.8 — Demo storyline](diagrams/F8_demo_storyline.png)

# 16. Business benefits & KPI / value model

## 16.1 KPIs

| KPI | Baseline (assumption) | POC target | How measured |
|-----|----------------------|------------|--------------|
| MTTD, credential compromise | 4–24 h (batch baselines) | median < 2 min | Ground-truth timestamps vs case open (SC4) |
| False positives from stale peer groups | Static peer groups | Reduction measured, not promised | FP delta with vs without online peer deviation (SC10) |
| Analyst triage time per case | 25–40 min | < 8 min (indicative) | Timed walkthrough with 3 analysts (SC9) |
| Lateral-movement visibility | Manual multi-system pivots | 1 query, < 2 s | GQL latency (SC6) |
| Global SOC coverage | English only | 4 languages, ≥ 98% fidelity | Glossary exact-match rate (SC7) |
| Streaming code for baselines | Custom pipeline | 0 lines (CMVs) | Code inventory |

## 16.2 Illustrative value model

The figures below are *assumptions for discussion*, not commitments. They show how the KPIs translate into value for a customer SOC:

| Driver | Assumption | Illustrative annual effect |
|--------|------------|----------------------------|
| Triage time saved | 240 cases/day team-wide (12 analysts × 20 cases each) × (30 − 8) min saved × 250 working days | ≈ 22,000 analyst hours per year redirected to hunting |
| False-positive reduction | If the measured reduction is 40% on a base of 15 FP cases/day (6% of the 240) | ≈ 2,200 fewer cases per year |
| Faster detection | MTTD from hours to minutes on credential compromise | Smaller dwell time and blast radius per incident |
| Engineering simplification | One fewer streaming system per region | Lower operational toil and on-call load |

## 16.3 Strategic benefits

- **Product:** real-time UEBA and behavior-derived peer groups as visible differentiators.
- **Engineering:** fewer moving parts and one consistent store for graph and cases.
- **International:** native-language case stories for Middle East, APAC and EMEA SOCs and MSSPs.
- **Partnership:** a joint, publishable reference architecture.


# 17. RAID log

## 17.1 Risks

| ID | Risk | L | I | Mitigation | Owner |
|----|------|:-:|:-:|------------|-------|
| R1 | CMV limits (no `COUNT(DISTINCT)`, no GC on views, eventual consistency) | M | M | HLL sketches; two CMVs over all entity types; staleness measured (SC5); Cloud Run aggregation fallback for unsupported aggregates | CE |
| R2 | Spanner managed graph algorithms (Preview) change or are unavailable | M | L | Next-day context only, behind a feature flag; BigQuery label propagation or NetworkX fallback | CE |
| R3 | `gemini-3.8-flash-cyber` allowlist not granted | M | L | Config fallback to `gemini-3.8-flash`; report the delta if granted later | CE |
| R4 | Synthetic data too clean, inflating metrics; builders write both attacks and detectors | H | M | Parameter-varied episodes, noise and drift, benign look-alikes, held-out seed, sealed SME-authored variants; label results "indicative" | Data/ML eng |
| R5 | Cost overrun (Bigtable cannot be paused; continuous-query reservation left on) | L | M | `make bt-min` / `bt-delete`; reservation only in demo week; budget alerts; `make destroy` | CE |
| R6 | Arabic security-text translation quality | M | M | Glossary, Adaptive MT pairs, native review | CE |
| R7 | Org policy blocks (IAP configuration, external IPs) | M | M | Validate on day 1 of week 3; `google_iap_settings` path | CE |
| R8 | Risk-weight overfitting | M | M | Tune on seed 42, freeze, test on seed 7 and SME variants; report all | Data/ML eng |
| R9 | 2M EPS sizing model wrong by a large factor | M | H | Planning figures validated by the 1,000 PU / 3-node benchmark; Option B micro-aggregation as default production pattern | CE |
| R10 | Hot keys from chatty entities | M | M | 16-way sharding above 50 events/s; Key Visualizer check in the benchmark | CE |

## 17.2 Assumptions

See §4.4 (A1–A6).

## 17.3 Issues (open at v1.1)

| ID | Issue | Next step |
|----|-------|-----------|
| I1 | Spanner, Bigtable, Translation and App Engine APIs not yet enabled in the POC project | Enable in Phase 0 |
| I2 | CMV `UNPACK` form and string functions over row keys to confirm on a live instance | Spike in week 3, day 1 |
| I3 | Spanner graph algorithm `YIELD` column names (Preview) | Spike in week 4 |

## 17.4 Dependencies

| ID | Dependency | Needed by |
|----|------------|-----------|
| D1 | Phase-0 foundation: APIs, App Engine app, shared `models.yaml`, telemetry library | Week 3 day 1 |
| D2 | Gemini Enterprise app ID | Week 6 |
| D3 | Native reviewers (ja, ar, es, de) | Week 5 |
| D4 | Customer UEBA SME availability | Weeks 3–6 |

# 18. Production path & roadmap

| Stage | Horizon | What changes |
|-------|---------|--------------|
| **1. Shadow mode** | Q+1 | Run CMV baselines (Option B micro-aggregates) next to existing baselining on a design-partner tenant's metadata; compare detection deltas, latency and cost; optional external validation on a public insider-threat dataset |
| **2. Entity-context service** | Q+2 | Spanner Graph as a multi-tenant service (per-tenant databases, or a `tenant_id` key prefix with fine-grained access control), exposed through the platform's MCP server so existing investigation agents can call it |
| **3. Peer-group service** | Q+2 | Nightly per-tenant BQML refresh; scores pushed to the hot store; drift monitoring |
| **4. Real-time baselines at scale** | Q+3 | Regional Bigtable instances with replication; CMV catalogue as product configuration; capacity planned from the §12.2 model, validated per 100k EPS |
| **5. Localization asset** | Q+3 | Glossary maintained by content engineering and reused for UI, documentation and detections |
| **6. Hardening** | Ongoing | VPC Service Controls perimeter, CMEK, multi-region Spanner (Enterprise Plus), SLOs, regional model endpoints and data residency per tenant, Marketplace packaging |

**Production architecture deltas:** multi-tenant isolation, VPC-SC, CMEK, multi-region Spanner configuration, Bigtable replication, private service connectivity for consoles, per-tenant cost attribution, and committed-use discounts for Spanner and Bigtable.

# 19. Appendices

## 19.1 Glossary

| Term | Meaning |
|------|---------|
| UEBA | User and Entity Behavior Analytics |
| CMV | Bigtable continuous materialized view (GA): incrementally maintained, eventually consistent SQL aggregation |
| GQL | Graph Query Language (ISO standard), supported by Spanner Graph |
| Peer group | Set of entities with similar behavior, used as the comparison baseline |
| Blast radius | Set of sensitive resources reachable from a given entity |
| Choke point | Node with high betweenness centrality; compromise opens many paths |
| MTTD | Time to detect: first malicious event → case opened (reported as median) |
| TimesFM | Google's time-series foundation model, used by BigQuery `AI.FORECAST` / `AI.DETECT_ANOMALIES` |
| Glossary fidelity | Share of glossary terms rendered with the approved target term |
| Agent Runtime | Managed runtime for ADK agents in Gemini Enterprise Agent Platform (formerly Vertex AI Agent Engine; renamed April 2026) |
| Online peer deviation | Current-hour features compared with the entity's peer-cluster mean and standard deviation for that hour of day |
| Wilson interval | Confidence interval for a proportion that stays accurate at small sample sizes |

## 19.2 Upstream Google samples extended

| Pattern | Upstream |
|---------|----------|
| IAM Access Graph on Spanner Graph | github.com/GoogleCloudPlatform/cloud-spanner-samples/tree/main/iam-access-graph |
| Impossible-travel graph pattern | github.com/GoogleCloudPlatform/cloud-spanner-samples/tree/main/TransitFraud |
| Fraud detection with GraphSAGE | github.com/GoogleCloudPlatform/cloud-spanner-samples/tree/main/fraud-detection |
| ADK SpannerToolset agents | github.com/GoogleCloudPlatform/cloud-spanner-samples/tree/main/spanner-adk-agents |
| GraphRAG on Spanner + ADK | github.com/GoogleCloudPlatform/generative-ai (gemini/use-cases/graphrag) |
| Bigtable CMVs, async index, GoogleSQL | docs.cloud.google.com/bigtable/docs/continuous-materialized-views |
| BigQuery external query over Bigtable | github.com/GoogleCloudPlatform/python-docs-samples (bigquery/biglake) |
| `AI.DETECT_ANOMALIES` (TimesFM) | docs.cloud.google.com/bigquery/docs/timesfm-anomaly-detection-tutorial |
| BigQuery continuous queries (optional) | github.com/GoogleCloudPlatform/python-docs-samples (bigquery/continuous-queries) |
| Spanner graph algorithms (Preview) | docs.cloud.google.com/spanner/docs/graph/graph-algorithms-overview |
| Pub/Sub BigQuery and Cloud Storage subscriptions | docs.cloud.google.com/pubsub/docs/subscriber |
| Translation glossaries and Adaptive MT | github.com/GoogleCloudPlatform/python-docs-samples (translate/samples/snippets) |
| App Engine Standard (Python 3) | github.com/GoogleCloudPlatform/python-docs-samples (appengine/standard_python3) |

## 19.3 Architecture decision records

| ADR | Decision | Rationale | Alternatives rejected |
|-----|----------|-----------|-----------------------|
| C-01 | Bigtable CMVs for baselines | The baseline lives in the serving store itself, so there is no second system to keep consistent; declared in SQL, incrementally maintained, GA; sub-10 ms reads | Dataflow windowed aggregation into Bigtable: valid (runs with private IPs) and richer in windowing semantics, but a separate streaming job to operate; kept as the fallback for aggregations CMVs cannot express. Redis + custom code: more code and a second store |
| C-02 | Spanner Graph for behavior graph and cases | Graph + relational + full-text + vector, ACID, one system to secure | Separate graph DB (second copy, no ACID with cases) |
| C-03 | BQML K-means + TimesFM | ML in SQL where the data is; no per-entity training | Custom Python models on Vertex (more MLOps) |
| C-04 | Translation LLM + glossary, Gemini only for narrative | Deterministic terminology, auditability, cost | Gemini direct translation (term drift) |
| C-05 | App Engine for console, Cloud Run for services | Zero-ops versions and traffic splitting for demo rehearsal, scale to zero, and the program's aim of showing App Engine for human-facing consoles; Cloud Run for containers, push endpoints and jobs | Cloud Run with native IAP for the console: equally valid; not chosen only for program consistency |
| C-06 | Separate edge tables per (source type, relationship) | Typed keys; simpler GQL; avoids polymorphic joins | One polymorphic edge table |
| C-07 | Ground-truth labels only in BigQuery | Prevents leakage into detectors | Labels in event payloads |
| C-08 | Raw archive and analytics via Pub/Sub subscriptions | No custom file writer; no data loss on scale-in; native BigQuery table usable by continuous queries | Cloud Run writing hourly files (loses buffers); BigLake-only analytics (no continuous queries) |
| C-09 | Relationships, not events, in Spanner | Bounded write rate (one blind write per pair per 5 min); no read-modify-write contention | Per-event edge upserts with counters |

## 19.4 Verify-before-build list

Items confirmed on 2026-12-05 (CMV grammar and GA status, Spanner property-graph DDL, GQL path functions, `TO_JSON`, graph algorithms via `EXPORT DATA`, full-text search, `AI.DETECT_ANOMALIES` signature, K-means outputs, `EXPORT DATA` to Bigtable, continuous-query requirements, ADK `SpannerToolset`, App Engine `python314`, IAP Terraform, Translation glossary location) are recorded in the verification log and removed from this list.

| # | Item | Why | Fallback |
|---|------|-----|----------|
| V1 | CMV `UNPACK(... with_history => TRUE)` form, string functions on `_key`, and whether source-table GC changes CMV aggregates | Grammar detail not covered by examples | Write entity fields as columns and group by them |
| V2 | Shared `Entity` label across three node tables with a computed `entity_id` property | Label property-set rules | Union of three typed queries |
| V3 | Graph algorithm `YIELD` column names and `write_mode` options (Preview) | Preview API | BigQuery label propagation / NetworkX |
| V4 | Planning figures for Bigtable ops/node and Spanner writes/node at our row sizes | Sizing model input (§12.2) | Load test before any capacity commitment |
| V5 | Pub/Sub Cloud Storage subscription output format and time-prefix options | Archive layout | Nightly compaction job |
| V6 | `gemini-3.8-flash-cyber` allowlist for the project | Access gating | `gemini-3.8-flash` |
| V7 | Adaptive MT quota (1 QPS on the feature page vs 900 requests/min on the quota page) | Conflicting documentation | Design for 1 QPS |

## 19.5 Figure index

| Figure | Title | Source |
|--------|-------|--------|
| 2.1 | Context & value map | `diagrams/F1_context_value_map.drawio` |
| 2.2 | Solution architecture | `diagrams/F2_solution_architecture.drawio` |
| 2.3 | End-to-end data flow | `diagrams/F3_end_to_end_flow.drawio` |
| 2.4 | Sequence: S1 compromised credentials & impossible travel | `diagrams/F4_sequence_investigation.drawio` |
| 2.5 | Data model: graph, hot store and lake | `diagrams/F5_data_model.drawio` |
| 2.6 | Deployment & security architecture | `diagrams/F6_deployment_security.drawio` |
| 2.7 | Approach & delivery plan | `diagrams/F7_approach_delivery_plan.drawio` |
| 2.8 | Demo storyline | `diagrams/F8_demo_storyline.drawio` |
| S.1 | Shared platform reference architecture | `diagrams/S1_platform_architecture.drawio` |

Every figure is an editable A4-portrait draw.io source (`.drawio`) with `.svg` and `.png` exports in `diagrams/`.
