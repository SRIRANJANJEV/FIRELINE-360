# Production readiness matrix (1.1.0-rc.1, 2026-12-23)

**Status categories:**

| Status | Meaning |
|---|---|
| **VERIFIED** | Evidence from an automated test, a measured run or a browser check in this environment. "Documentation" is never evidence |
| **IMPLEMENTED — NOT INDEPENDENTLY VERIFIED** | Code or config exists; not exercised where it matters (e.g. never run on Linux/Docker/HTTPS) |
| **PARTIALLY IMPLEMENTED** | |
| **NOT IMPLEMENTED** | |
| **BLOCKED** | Needs infrastructure, credentials, privileges or external parties not available here |

## Application

| Capability | Status | Evidence |
|---|---|---|
| Authentication, sessions, lockout, CSRF Origin check | VERIFIED | Backend suite (256 passed); smoke test |
| RBAC (5 roles, 25 permissions), organisation isolation | VERIFIED | Tests; API role probes |
| Incident lifecycle (8 states), audit trail | VERIFIED | Tests; browser |
| **Field verification workflow** (new) | VERIFIED | `test_verification.py` (6); browser test on a scratch instance; harness race test |
| Resource registry and assignments | VERIFIED | Tests; browser (rc.2) |
| Alerts (in-app) | VERIFIED | Tests; race fixed (harness) |
| Email / SMS / push delivery | NOT IMPLEMENTED | — |
| Reports (6 types, preview, export) | VERIFIED | Tests; browser (rc.2) |
| Offline field mode (localStorage queue) | VERIFIED | rc.1 outage test; exactly-once delivery now enforced by the database (tests and harness) |
| Offline copy encryption | NOT IMPLEMENTED | — |
| Design system, responsive UI, accessibility sweep | VERIFIED | Browser QA at 4 viewports (rc.2); 24-route sweep |
| WCAG audit by a third party | NOT IMPLEMENTED | — |
| NASA API Monitor page (added by another contributor) | PARTIALLY IMPLEMENTED | Type errors and envelope bug fixed; renders on a scratch instance; no automated tests for its backend endpoints |

## Data and models

| Capability | Status | Evidence |
|---|---|---|
| FIRMS / Open-Meteo ingestion, duplicates, missing values, freshness | VERIFIED | Tests |
| Retry with backoff, `Retry-After`, permanent-error stop | VERIFIED | `test_provider_reliability.py` |
| Nilgiris model reproducibility, feature consistency, no temporal leakage | VERIFIED | `tools/validate_nilgiris.py`; `test_ml_validation.py` |
| Nilgiris calibration and uncertainty | VERIFIED | ECE 0.003; PR-AUC 95% CI 0.234–0.320 |
| Nilgiris skill at unseen locations | VERIFIED (as a **limitation**) | Leave-one-cell-out PR-AUC 0.172 |
| Field validation against ground truth | BLOCKED | Needs pilot data ([PILOT_VALIDATION_PLAN.md](PILOT_VALIDATION_PLAN.md)) |
| BLACKOUT integrity and bitwise reproducibility | VERIFIED | `tools/validate_blackout.py` |
| BLACKOUT blind-scenario performance | BLOCKED | No labels exist (by design of the competition) |

## Security

| Capability | Status | Evidence |
|---|---|---|
| Headers, CORS, rate limit, generic errors, secret hygiene in logs | VERIFIED | Smoke test; harness (0 secrets in 831 log lines) |
| File-permission self-check; HMAC-signed backups (optional) | VERIFIED | Tests |
| Owner-only backup files on POSIX | IMPLEMENTED — NOT INDEPENDENTLY VERIFIED | No Linux host |
| Windows ACL restriction | BLOCKED (owner action) | Script prepared and run in report mode; apply needs authorisation |
| FIRMS key rotation after the exposure in a draft | BLOCKED (owner action) | Key redacted; rotation at NASA FIRMS required |
| MFA | NOT IMPLEMENTED | Plan in PRODUCTION_SECURITY_CHECKLIST §H |
| Penetration test | BLOCKED (external) | Checklist in PRODUCTION_SECURITY_CHECKLIST §I |
| Dependency audit | VERIFIED | npm 0, OSV 0 |

## Operations and deployment

| Capability | Status | Evidence |
|---|---|---|
| Migrations v1–v8 with automatic backups | VERIFIED | Tests; historical copy v0→v8; real-data copy v7→v8 (10,035 rows identical) |
| Backup, verify, tamper detection, restore, restart | VERIFIED | Harness 34/34 |
| Backup status monitoring | VERIFIED | Tests; harness |
| Graceful shutdown, persistence across restarts | VERIFIED (Windows) | Harness |
| Concurrency (20 clients) and latency | VERIFIED (Windows, loopback) | Harness: 0 errors; p50 30–127 ms |
| JSON logging with request IDs | VERIFIED | Harness |
| Linux native install (`install.sh`, systemd, nginx) | IMPLEMENTED — NOT INDEPENDENTLY VERIFIED | `bash -n` only |
| Docker images and Compose | IMPLEMENTED — NOT INDEPENDENTLY VERIFIED | Static checks; never built |
| HTTPS / TLS | IMPLEMENTED — NOT INDEPENDENTLY VERIFIED | Configs only; no domain or certificate |
| PostgreSQL | NOT IMPLEMENTED | DDL portability verified (20/20 tables); SQLite-specific code in 5 modules |
| High availability, multiple workers | NOT IMPLEMENTED | — |
| External monitoring and on-call | BLOCKED (owner) | Runbook §1 |
| Off-host backups | BLOCKED (owner) | — |
| Version control and CI | NOT IMPLEMENTED | Not a git repository |

## Overall classification

**RELEASE CANDIDATE.** It is not "controlled pilot ready", because these owner actions are still open:
- restrict file permissions;
- rotate the exposed key;
- configure off-host backups;
- schedule backups.

Once they are done on the chosen pilot machine, the Windows single-machine pilot (deployment guide option A) meets the evidence bar for **CONTROLLED PILOT READY**. A Linux or Docker pilot needs the deployment rehearsal first. **Not production ready.**
