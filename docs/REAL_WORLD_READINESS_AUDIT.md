# Real-world readiness audit (1.1.0-rc.1, 2026-12-23)

**Baseline before this round:** 1.0.0-rc.2, 237 backend tests passing, TypeScript and build clean, schema v6.

**This round:** audit, then engineering; results are in [REAL_WORLD_PILOT_READINESS_REPORT.md](REAL_WORLD_PILOT_READINESS_REPORT.md).

Superseded drafts written by another contributor are in [archive/agent-drafts-2026-12-23](archive/agent-drafts-2026-12-23/README.md).

## 1. System as found

| Area | State |
|---|---|
| Backend | FastAPI modular monolith: `platform` (identity, 5 roles / 25 permissions, organisations, incidents, hash-chained audit, migrations, maintenance CLI), `intelligence` (envelope, ingestion, sources, registry, monitoring), `operations` (resources, alerts, reports) |
| Engines | Nilgiris ML (`app/ml`) and BLACKOUT (`app/competition/blackout`), independent |
| Database | SQLite (WAL, foreign keys, busy timeout), single API worker; backups with verified manifests |
| Frontend | React 18 / TypeScript / Vite 8 / Tailwind 4 design system; role-aware shell; 26 routes |
| Deployment | Windows scripts (executed); Linux systemd + nginx and Docker Compose (written, never executed: no Docker/Linux/nginx here); production-like Windows harness |
| Other contributor's work found mid-round | NASA API Monitor page + `firms_monitor` backend (added 18:38–18:48); 8 draft documents (17:00–17:02) |

## 2. Findings and what was done

| # | Finding | Severity | Action this round |
|---|---|---|---|
| 1 | No incident **field-verification** workflow (lifecycle "confirmed" was the only signal) | High (operational) | **Implemented** UNREVIEWED → UNDER REVIEW → FIELD VERIFIED / NOT VERIFIED (schema v7), separate from the lifecycle; field evidence required |
| 2 | Concurrent retries of the same offline note created **duplicate timeline entries** (158 stored for 150 keys) | High (data integrity) | **Fixed**: database unique index (schema v8) and atomic insert |
| 3 | Two simultaneous first requests to `/api/alerts` returned **HTTP 500** (preferences insert race) | Medium | **Fixed**: atomic insert-if-absent |
| 4 | Provider retries ignored `Retry-After` and retried permanent errors (bad key, 4xx) | Medium | **Fixed**: classification, `Retry-After` (capped 60 s), stop on permanent errors |
| 5 | Nilgiris model never tested at **unseen locations**; uncertainty and calibration not reported | High (scientific) | **Validated**: reproducible script; finding: leave-one-cell-out PR-AUC 0.172 vs 0.276 on known cells |
| 6 | BLACKOUT reproducibility not re-checked since submission | Medium | **Validated**: bitwise-identical reruns, input and output hashes intact |
| 7 | Windows: database, backups and `.env` readable and writable by all local accounts | High (on this machine) | **App-level detection added** (System status); POSIX owner-only backups; HMAC-signed backup manifests (optional). Windows ACL change prepared (`scripts/harden_permissions.ps1`), **not executed** (system-level) |
| 8 | The live NASA FIRMS key was written in plain text into a draft document by another contributor | High (secret exposure) | **Redacted**; **key rotation recommended** (owner action) |
| 9 | Other contributor's NASA monitor page read the API envelope wrongly (fields always empty) and did not type-check | Medium | **Fixed** (service unwraps the envelope); TypeScript passes |
| 10 | PostgreSQL runtime support absent | Production blocker | **Measured**: all 20 tables compile to PostgreSQL DDL; SQLite-specific code located (5 modules). Runtime **not implemented** (no server available) |
| 11 | Docker / Linux / TLS never executed | Production blocker | **Blocked**: no Docker, WSL, Linux or nginx here |

## 3. Events affecting the real database (full disclosure)

| Time (local) | Event | Effect | Verification |
|---|---|---|---|
| 15:53 | A probe I ran started the app **without** a scratch `DATABASE_URL`, so the real database received **migration v7** (with its automatic `pre-m007` backup) | 4 columns added to the then-empty `incidents` table; 1 schema row | All other tables identical to the rc1 backup; `pre-m007` backup equals the prior state exactly |
| 17:15 | Someone made a manual backup and a restore (not this session) | — | Backups present in `data/backups` |
| 18:22 | Last write to the main file, by someone running the app (`uvicorn --reload` on port 8000, not this session) | Real work now present: 1 user, 1 incident, 18 audit rows | — |
| Now | Schema **v7**. Migration v8 (unique index) will be applied, with an automatic backup, the next time that `--reload` server restarts with this code | Additive index | A copy of the current real database migrated to v8: all 10,035 rows byte-identical; integrity and audit chain OK |

Since the 15:53 incident, every probe in this session asserts a scratch database before starting the app.
