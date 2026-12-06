# Constellation: reference code kit

Offline, runnable reference code for **Constellation**, a real-time behavior graph for
UEBA on Google Cloud (POC 2 solution design). It covers the whole detection loop:
synthetic org and attacks, normalization, CMV-style baselines, behavioral peer groups,
explainable risk, graph blast radius, evaluation with confidence intervals, and a
grounded case narrative.

Everything in this directory runs on a laptop with **no Google Cloud access**. The
Google Cloud artefacts (Spanner DDL and GQL, Bigtable CMV SQL, BigQuery ML SQL) ship
alongside the Python code that mirrors them, so the logic can be tested before any
infrastructure exists.

## Quick start

```bash
cd constellation-ueba-behavior-graph-gcp
uv run --extra dev pytest                         # or: make test
uv run --extra dev constellation demo --seed 7    # or: make demo
```

Without `uv`:

```bash
python3.12 -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
pytest && ruff check .
constellation evaluate --seed 7 --ablation
```

Other commands:

| Command | What it does |
|---------|--------------|
| `constellation generate --seed 42 --out data` | Writes raw, source-native events (with `_label`) and `episodes.json` |
| `constellation score --seed 7 --out data` | Runs the pipeline and writes `cases.jsonl` (CaseEvents with reasons) |
| `constellation evaluate --seed 7 [--ablation]` | Prints the scorecard; `--ablation` reruns without online peer deviation |
| `constellation demo --seed 7 --lang ja` | Scorecard, one case timeline, the narrative and a translation |

Scale flags: `--users` (default 120), `--days` (24), `--training-days` (10),
`--episodes` (8 per scenario class). The design's evaluation protocol uses 50 episodes
per class; use `--users 600 --episodes 50` for that (about 30 seconds).

## How the loop works

1. `generator` builds a fictional org (users in US/DE/JP/SA, laptops and servers,
   service accounts, groups, data stores, crown jewels) and emits six log sources in
   their own field names and time formats. Scenarios S1–S5 are injected in the
   detection window. Every raw event carries `_label`; episodes are kept separately.
2. `normalizer` validates, maps to the normalized schema, enriches geo-IP and ASN,
   drops `_label`, dedupes by `event_id`, and upserts graph edges at most once per
   (label, source, destination) per 5-minute bucket.
3. `features.FeatureStore` keeps hourly and daily rollups per entity, the offline
   equivalent of `cmv_entity_hourly` and `cmv_entity_daily`.
4. At the end of the training window `peers.fit_peers` builds the 12-feature
   fingerprint, runs a K-means sweep (k-means++, lowest Davies-Bouldin) and computes
   per-(cluster, hour-of-day) μ/σ. The risk engine compares the current hour with those
   statistics online.
5. `risk_engine` turns signals into contributions with reason strings, fuses them with
   multipliers, novelty and a 12-hour half-life, runs blast radius above half the
   threshold, and opens a case at 90 points.
6. `eval.score` matches cases to episodes and reports recall, precision, S5 false
   cases, background FP per 1,000 entity-days and MTTD.
7. `agent` gathers evidence through read-only tools, writes a cited narrative and
   translates it with protected tokens and a glossary.

## Layout

```
constellation-ueba-behavior-graph-gcp/
├── Makefile · README.md · .env.example · pyproject.toml
├── config/
│   ├── risk_weights.yaml            signal base points, multipliers, thresholds
│   ├── models.yaml                  model IDs (only read by the optional Gemini path)
│   └── glossary/security_terms.csv  en/ja/ar/es/de equivalent-term set
├── constellation/
│   ├── geo.py                       synthetic geo-IP table (RFC 5737 IPs, RFC 5398 ASNs), haversine
│   ├── schema.py                    normalized event schema, Bigtable row keys and shards
│   ├── generator/                   org.py · behaviors.py · scenarios/s1..s5.py · main.py
│   ├── normalizer.py                source mappings, enrichment, label stripping, edge writer
│   ├── features.py                  CMV-equivalent hourly/daily rollups, 30-day fingerprint
│   ├── peers.py                     K-means sweep, cluster hourly stats, online deviation
│   ├── anomaly.py                   AI.DETECT_ANOMALIES-shaped scorer (offline robust z-score)
│   ├── graph.py                     BehaviorGraph in memory: blast radius, shortest path
│   ├── risk_engine.py               explainable risk, decay, novelty, cases
│   ├── pipeline.py                  replay in synthetic time with hourly/daily jobs
│   ├── eval/                        Wilson and bootstrap intervals, scorecard
│   ├── agent/                       tools, narrative + grounding, translation
│   └── cli.py
├── sql/
│   ├── bigtable/                    cmv_entity_hourly.sql · cmv_entity_daily.sql · idx_by_ip.sql
│   ├── spanner/                     ddl.sql · graph_algorithms.sql · queries/*.gql, impossible_travel.sql
│   └── bigquery/                    entity_hourly · entity_features_30d · peer_kmeans_sweep ·
│                                    cluster_hourly_stats · detect_anomalies · scorecard
└── tests/
```

The design's planned layout (§13.5) splits `generator/`, `normalizer/`, `risk_engine/`,
`agent/` and `eval/` into separate top-level services. Here they are modules of one
installable package so the whole loop can be tested together; `infra/terraform/`,
`console/` and `bench/` are out of scope for this kit.

## Module ↔ design map

| Module | Design section | Notes |
|--------|----------------|-------|
| `generator/org.py`, `behaviors.py` | §8.1 C1, §9.5 | Poisson rates per department, diurnal and weekly seasonality, itineraries |
| `generator/scenarios/s1..s5.py` | §9.6 | S1 impossible travel, S2 insider, S3 SA abuse, S4 low-and-slow, S5 benign look-alikes (travel, corporate VPN, quarter-end, new hire) |
| `schema.py` | §9.1, §9.3 | `NormalizedEvent`; `{type}#{id}#{shard:02d}#{inverted_ts_ms:019d}` row keys |
| `normalizer.py` | §8.3 C3 | Strips `_label`, idempotent by `event_id`, 5-minute edge buckets |
| `features.py` | §9.3, §10.1 | Mirrors `sql/bigtable/cmv_entity_*.sql`; exact sets instead of HLL sketches |
| `peers.py` | §10.1 | Mirrors `sql/bigquery/peer_kmeans_sweep.sql` and `cluster_hourly_stats.sql` |
| `anomaly.py` | §10.2 | Same inputs/outputs as `AI.DETECT_ANOMALIES`; robust z-score stand-in for TimesFM |
| `graph.py` | §9.2, §10.3 | `blast_radius` ≙ `queries/blast_radius.gql`; `shortest_path` ≙ `lateral_movement.gql` |
| `risk_engine.py` | §8.8 C8, §10.4 | Points formula, dampener, novelty, decay, case threshold |
| `eval/` | §10.7, §14.3 | Recall and precision with Wilson 95% intervals; MTTD median with bootstrap CI |
| `agent/` | §8.9 C9, §10.5, §10.6 | `{status, data, query_id}` tools, grounding checker, glossary fidelity |

## Offline vs. needs Google Cloud

| Runs offline (tests, CLI, `make demo`) | Needs Google Cloud (not exercised here) |
|----------------------------------------|-----------------------------------------|
| Generator, normalizer, feature store, peer groups, anomaly stand-in, graph traversal, risk engine, evaluation | `sql/bigtable/*.sql` as CMVs on a Bigtable instance |
| `TemplateInvestigator` (deterministic, cited narrative) | `sql/spanner/*` on Spanner Enterprise (graph algorithms are Preview) |
| `FakeTranslator` (glossary + protected tokens, deterministic) | `sql/bigquery/*` (BQML K-means, `AI.DETECT_ANOMALIES`) |
| | `GeminiInvestigator` (`google-genai`) when `CONSTELLATION_LLM=gemini` and `GOOGLE_CLOUD_PROJECT` are set |
| | `CloudTranslator` (`google-cloud-translate`) when `CONSTELLATION_TRANSLATE=cloud` is set |

The optional clients are imported lazily and only selected through environment
variables (see `.env.example`); the test suite unsets them. Install them with
`pip install -e ".[gcp]"`.

## Implemented vs. simplified

- **Implemented:** every risk signal in the §10.4 table, including the VPN dampener,
  maturity gating for novelty rules, the HR and asset multipliers, the 12-hour decay,
  per-type maximum, blast-radius caching with invalidation on new edges, and case
  aggregation per entity.
- **Simplified:** peer groups are fitted once at the end of the training window rather
  than nightly; distinct counts are exact rather than HLL; centrality, communities and
  the ×1.2 centrality multiplier are not computed offline (they are next-day context in
  the design); the anomaly scorer is a calibrated robust z-score, not TimesFM. The S4
  trend rule reads a `dns_bytes` rollup column that extends the design's CMV.
- **Not included:** Terraform, Pub/Sub wiring, the App Engine console, Model Armor,
  Gemini Enterprise registration and benchmarks.

## Reading the scorecard

On the default synthetic data the detectors separate attacks from look-alikes almost
perfectly; that says more about clean synthetic data than about production accuracy
(§14.3 treats results as POC-indicative). The more useful outputs are the intervals,
the MTTD figures and the ablation: without online peer deviation, recall drops because
S2 and S3 lose a signal they need to cross the threshold. S2 MTTD is measured from the
first CRM download, while the case opens on the upload day, so it is reported in hours.

## Data

All identities, domains (`*.example`), IPs (RFC 5737) and ASNs (RFC 5398) are synthetic
or reserved. Placeholders such as `${PROJECT_ID}` are never filled in by this kit.

## License

Apache-2.0
