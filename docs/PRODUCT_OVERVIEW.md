# Product overview: FIRELINE 360 1.0.0-rc.1

**Purpose.** FIRELINE 360 turns environmental observations into explainable wildfire intelligence and supports operational coordination. It is **decision-support software**: it informs people; it does not decide, confirm fires or dispatch resources by itself.

**Intended users:**
- forestry departments;
- disaster-management organisations;
- environmental researchers;
- authorised operational staff working in a **controlled pilot**.

## Capabilities

| Area | What it does | Evidence base |
|---|---|---|
| Live monitoring | NASA FIRMS thermal anomalies, operational map, weather and wind | Provider data, labelled "unverified" |
| Fire intelligence | Monthly history of detections; grounded AI assistant (local Ollama) | Stored records |
| Risk forecasting | Nilgiris ML model: probability of a satellite detection per 0.25° cell per day; rule-based fire-weather indicator | Rolling-origin validation; held-out test PR-AUC 0.276 vs base rate 0.047 |
| Simulation | BLACKOUT wind-shift engine: 400-run stochastic spread ensemble with thermal assimilation; resource-policy benchmark | CAL01 forward evaluation only; blind scenarios unevaluated |
| Incident command | 8-stage lifecycle; human confirmation with a stated basis; evidence, notes, timeline; reports | Audited, append-only trail |
| Resources | Resource directory, human assignments, algorithmic suggestions shown separately | Straight-line estimates only |
| Environment | Weather, station/IoT ingestion with validation, trends, freshness | Missing stays missing |
| Alerts | De-duplicated; satellite alerts are always "unverified" | — |
| Field mode | Offline copy, drafts, queued updates, conflict handling | Browser-tested across an outage |
| Platform | Organisations, 5 roles, sessions, audit chain, model registry, monitoring, backups | 230 automated tests |

## What it is not

- **Not certified** for emergency response, and not a replacement for official warnings (India: 112 / 101 / 1077 / 1070).
- **Not a validated predictor** of fire occurrence, spread on real terrain, severity, or containment.
- **Not a tool that makes satellite detections into fires.** Only authorised people confirm incidents.

See [LIMITATIONS.md](LIMITATIONS.md) and [READINESS_ASSESSMENT.md](READINESS_ASSESSMENT.md).
