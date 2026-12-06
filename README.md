# Constellation: A Real-Time Behavior Graph for UEBA on Google Cloud

![License](https://img.shields.io/badge/license-Apache%202.0-blue) ![Status](https://img.shields.io/badge/status-design%20v1.1%20%2B%20reference%20code-6f42c1) ![Cloud](https://img.shields.io/badge/Google%20Cloud-reference%20architecture-4285F4) ![Data](https://img.shields.io/badge/data-100%25%20synthetic-2ea44f)

> Baselines that maintain themselves, peer groups learned from behavior, blast radius in one query, and case stories in the analyst's own language.

<p align="center"><img src="docs/diagrams/F2_solution_architecture.png" width="640" alt="Constellation solution architecture"></p>

## Why this exists

User and Entity Behavior Analytics (UEBA) has three jobs: learn what is normal for every entity, spot meaningful deviations, and turn them into one explainable story. At millions of events per second across thousands of tenants, four problems dominate: baselines lag reality, peer groups go stale, blast-radius questions are graph problems forced into tables, and case narratives are written once, in one language. Constellation solves each with a managed Google Cloud primitive that became available in 2025–26.

## What the design does

- **Self-maintaining baselines**: **Bigtable continuous materialized views (GA)** keep per-entity hourly and daily baselines, declared in SQL and updated incrementally, with no streaming pipeline code.
- **Behavioral peer groups**: **BigQuery ML K-means** plus **Spanner Graph** community detection (Preview) derive peers from observed behavior and access, not the org chart. The current hour is compared with the peer group online.
- **Blast radius in one query**: "what can this account reach in 3 hops?" is a single GQL query in the same ACID database as the cases.
- **Explainable, multilingual cases**: an ADK investigation agent on Agent Runtime writes a grounded narrative. **Cloud Translation LLM with a glossary** renders it in Japanese, Arabic, Spanish and German with security terms preserved.
- **Honest sizing**: a capacity and cost model for 2M EPS, plus a reproducible `make up seed demo` evaluation on synthetic scenarios.

## Targets the POC is designed to prove

- MTTD < 2 minutes for credential compromise and service-account abuse
- Scenario recall ≥ 0.90 and precision ≥ 0.80 on ≥ 50 episodes per class, including blind SME-authored scenarios
- Blast-radius query p95 < 2 s; analyst triage < 8 minutes per case
- ≥ 98% glossary-term fidelity across four languages
- False-positive change from behavioral peer groups is **measured** (with vs. without), not assumed

## Google Cloud services

| Service | Role in Constellation |
|---------|---------------------|
| Pub/Sub | Ingest bus for normalized security events |
| Cloud Run (services & jobs) | Normalizer, risk engine, synthetic data generator |
| Bigtable + continuous materialized views | Hot store and self-maintaining per-entity baselines |
| BigQuery (K-means, `AI.DETECT_ANOMALIES`, continuous queries) | Peer groups, anomaly scoring, analytics lake |
| Spanner Enterprise (Graph, GQL, vector search) | Behavior/access graph, blast radius, cases |
| Cloud Storage | Raw evidence archive |
| Agent Runtime + ADK, Gemini | Investigation agent and grounded narratives |
| Cloud Translation LLM + glossary | Multilingual case stories |
| App Engine Standard + IAP, Gemini Enterprise | Analyst console and conversational access |

## Key design decisions

1. **Declare, don't stream**: baselines are CMVs in SQL, not bespoke streaming jobs.
2. **Graph and cases in one ACID store**, so investigations never read a stale copy of the graph.
3. **Scores are explainable by construction**: each risk point traces to a rule, a baseline deviation or a peer deviation.
4. **The LLM narrates; it does not score.** Detection is deterministic and measurable.
5. **Evaluation is part of the design**: synthetic ground truth, blind scenarios and confidence intervals.

## Quick start (offline, no Google Cloud project needed)

```bash
uv sync                     # or: pip install -e '.[dev]'
make test                   # unit tests, no cloud access
make demo                   # synthetic end-to-end run with deterministic fakes
```

See [`docs/code.md`](docs/code.md) for the module layout and how each module maps to the design.

## Documents

| Document | Format |
|----------|--------|
| **Solution design** (19 sections: context, architecture, components, data model, security, cost, evaluation, risks, plan, demo) | [Markdown](docs/solution-design.md) · [Word (DOCX)](docs/Constellation_Solution_Design.docx) · [PDF](docs/Constellation_Solution_Design.pdf) |
| Blog draft: the story in about 10 minutes | [Markdown](docs/blog-draft.md) |
| Verification log: every API fact and syntax check, with official sources | [Markdown](docs/verification-log.md) |
| Shared platform figure (all sibling designs share one platform) | [PNG](docs/diagrams/S1_platform_architecture.png) · [draw.io](docs/diagrams/S1_platform_architecture.drawio) |

## Figures (A4 portrait, editable)

<table><tr><td width="50%" align="center"><img src="docs/diagrams/F3_end_to_end_flow.png" width="100%" alt="End-to-end data flow"><br><sub>Figure 2.3 · End-to-end data flow</sub></td> <td width="50%" align="center"><img src="docs/diagrams/F4_sequence_investigation.png" width="100%" alt="Sequence: compromised credentials & impossible travel"><br><sub>Figure 2.4 · Sequence: compromised credentials & impossible travel</sub></td></tr></table>

| # | Figure | Source |
|---|--------|--------|
| Figure 2.1 | [Context & value map](docs/diagrams/F1_context_value_map.png) | [`.drawio`](docs/diagrams/F1_context_value_map.drawio) · [`.svg`](docs/diagrams/F1_context_value_map.svg) |
| Figure 2.2 | [Solution architecture](docs/diagrams/F2_solution_architecture.png) | [`.drawio`](docs/diagrams/F2_solution_architecture.drawio) · [`.svg`](docs/diagrams/F2_solution_architecture.svg) |
| Figure 2.3 | [End-to-end data flow](docs/diagrams/F3_end_to_end_flow.png) | [`.drawio`](docs/diagrams/F3_end_to_end_flow.drawio) · [`.svg`](docs/diagrams/F3_end_to_end_flow.svg) |
| Figure 2.4 | [Sequence: compromised credentials & impossible travel](docs/diagrams/F4_sequence_investigation.png) | [`.drawio`](docs/diagrams/F4_sequence_investigation.drawio) · [`.svg`](docs/diagrams/F4_sequence_investigation.svg) |
| Figure 2.5 | [Data model: graph, hot store and lake](docs/diagrams/F5_data_model.png) | [`.drawio`](docs/diagrams/F5_data_model.drawio) · [`.svg`](docs/diagrams/F5_data_model.svg) |
| Figure 2.6 | [Deployment & security architecture](docs/diagrams/F6_deployment_security.png) | [`.drawio`](docs/diagrams/F6_deployment_security.drawio) · [`.svg`](docs/diagrams/F6_deployment_security.svg) |
| Figure 2.7 | [Approach & delivery plan](docs/diagrams/F7_approach_delivery_plan.png) | [`.drawio`](docs/diagrams/F7_approach_delivery_plan.drawio) · [`.svg`](docs/diagrams/F7_approach_delivery_plan.svg) |
| Figure 2.8 | [Demo storyline](docs/diagrams/F8_demo_storyline.png) | [`.drawio`](docs/diagrams/F8_demo_storyline.drawio) · [`.svg`](docs/diagrams/F8_demo_storyline.svg) |

## Repository layout

```
constellation-ueba-behavior-graph-gcp/
├── README.md
├── docs/
│   ├── solution-design.md          # master design (Markdown)
│   ├── Constellation_Solution_Design.docx
│   ├── Constellation_Solution_Design.pdf
│   ├── blog-draft.md
│   ├── verification-log.md
│   ├── code.md                     # code guide: modules ↔ design sections
│   └── diagrams/                   # F1–F8 + S1 as .drawio / .svg / .png
├── config/
├── constellation/
├── sql/
├── tests/
├── Makefile  pyproject.toml  .env.example
├── CHANGELOG.md  CITATION.cff  CONTRIBUTING.md  SECURITY.md  CODE_OF_CONDUCT.md
└── LICENSE
```

## Status

**Design complete (v1.1), independently reviewed, plus an offline-tested reference implementation.** The code covers the deterministic core of the design: synthetic data generation, the scoring and gating logic, evaluation metrics, and the schema and query files for Google Cloud. Model calls sit behind interfaces with deterministic fakes, so the test suite runs without a Google Cloud project. The cloud adapters and deployment are **not yet exercised against a live project**; treat them as a starting point and validate them before relying on them.

## Sibling designs

- **[Waypoint](https://github.com/khanna-vijay/waypoint-siem-migration-copilot-gcp)**: proof-carrying SIEM migration copilot
- **[Overwatch](https://github.com/khanna-vijay/overwatch-agent-behavior-analytics-gcp)**: behavior analytics and containment for AI agents
- **[Pulse](https://github.com/khanna-vijay/pulse-ingest-forecasting-cogs-gcp)**: forecast-driven ingest and COGS intelligence
- **[Polyglot SOC](https://github.com/khanna-vijay/polyglot-soc-multilingual-security-gcp)**: multilingual security operations with a glossary-safe translation router
- **[Foundry](https://github.com/khanna-vijay/foundry-agentic-detection-factory-gcp)**: agentic parser and detection factory with verifiable lineage
- **[Compass](https://github.com/khanna-vijay/compass-customer-success-intelligence-gcp)**: customer-success intelligence with explainable renewal risk

All seven designs share one platform (Figure S.1): Spanner Enterprise, Bigtable, BigQuery, Cloud Storage, Agent Runtime and Gemini Enterprise.

## Verify before you build

This is a **design**, written against Google Cloud documentation as of 2026-12-05. Several capabilities it relies on are new or in **Preview** (they are labelled in the design). Before implementing, re-check each item in the design's *verify before build* appendix and in [`docs/verification-log.md`](docs/verification-log.md), which records every API fact and syntax check with its official source.

## Editing the figures

Every figure is an **A4-portrait draw.io file** (`docs/diagrams/*.drawio`). Open it in [app.diagrams.net](https://app.diagrams.net) or draw.io Desktop, edit it, then re-export SVG and PNG:

```bash
drawio -x -f svg -o docs/diagrams/F2_solution_architecture.svg docs/diagrams/F2_solution_architecture.drawio
drawio -x -f png -s 2 -o docs/diagrams/F2_solution_architecture.png docs/diagrams/F2_solution_architecture.drawio
```

Colour encodes layer: blue = ingest, green = data, yellow = AI/ML, purple = agents, red = experience, grey = security.

## Disclaimer

- This is a personal reference architecture by a Google Cloud Customer Engineer. It is **not an official Google product**, and it is not supported by Google.
- It describes no specific customer and implies no endorsement by, or affiliation with, any third party. All organisations, people, logs and metrics are **synthetic**. KPIs are design targets until they are measured.
- Prices and quotas change; cost figures are planning estimates only.

## Author

**Vijay Khanna**, Customer Engineer & lead architect, Google Cloud.
Questions and corrections are welcome via [issues](../../issues).

## License

[Apache License 2.0](LICENSE). Diagrams and documents are under the same license.
