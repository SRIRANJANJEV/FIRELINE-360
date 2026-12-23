# Real-world pilot readiness report: FIRELINE 360 1.1.0-rc.1 (2026-12-23)

**Classification: RELEASE CANDIDATE.**

- **Controlled pilot ready** (Windows single machine) once four owner actions are done: restrict file permissions, rotate the exposed FIRMS key, schedule backups, configure off-host copies.
- **Not production ready.**

Details: [PRODUCTION_READINESS_MATRIX.md](PRODUCTION_READINESS_MATRIX.md).

## 1. What changed in this round

| Area | Change | Status |
|---|---|---|
| Incident operations | Field verification workflow (UNREVIEWED → UNDER REVIEW → FIELD VERIFIED / NOT VERIFIED), separate from the lifecycle. Reviewer, time and basis recorded; field evidence required; audited; in the UI, incident list and incident report (situation report) | VERIFIED |
| Data integrity | Fixed duplicate offline notes under concurrent retries (unique index, migration v8, atomic insert) | VERIFIED |
| Reliability | Fixed HTTP 500 on concurrent first `/api/alerts` requests | VERIFIED |
| Data sources | Permanent vs transient failure classification; `Retry-After` honoured (cap 60 s); no retries on a bad key | VERIFIED |
| Security | File-permission self-check (authenticated only); owner-only backups on POSIX; optional HMAC-signed backup manifests; exposed key redacted | VERIFIED (POSIX parts implemented only) |
| ML | Reproducible validation tool; leave-one-cell-out finding; calibration and uncertainty reported; regression tests | VERIFIED |
| BLACKOUT | Integrity and bitwise-reproducibility validation tool | VERIFIED |
| PostgreSQL | Portability tool + test (DDL 20/20); migration work list | PARTIALLY IMPLEMENTED (no runtime support) |
| Other contributor's NASA monitor | Envelope bug and type errors fixed | PARTIALLY IMPLEMENTED |
| Version | 1.0.0-rc.2 → **1.1.0-rc.1** (new feature + schema v7/v8) | — |

## 2. Tests executed (actual results)

| Test | Result |
|---|---|
| Backend suite | **256 passed**, 0 failed, 1 warning (scikit-learn deprecation). 19 new tests: verification 6, provider reliability 6, concurrency fixes 3, ML regression 2, PostgreSQL DDL 1, permission/signing 1 (in `test_release_rc2.py`) |
| Frontend | TypeScript **passes** (after fixing the type errors in the other contributor's files); production build passes |
| Production-like harness (Windows, disposable DB) | **34/34**: first start, smoke tests 18/18 and 16/16, graceful shutdown under load, persistence, **20 concurrent clients (200 writes, 50 duplicate retries → 150 stored, 0 errors)**, simultaneous verification verdicts (one 200, one 409), latency p50 30–127 ms, backup, tamper detection, restore, migration v0→v8 with 0 rows lost, JSON-only logs, 0 secrets |
| Real-data migration | A copy of the live database migrated v7→v8: 10,035 rows byte-identical; integrity and audit chain OK |
| Browser | Verification workflow end to end on a scratch instance; NASA monitor renders |
| ML / BLACKOUT validation | See [NILGIRIS_VALIDATION_REPORT.md](NILGIRIS_VALIDATION_REPORT.md), [BLACKOUT_VALIDATION_REPORT.md](BLACKOUT_VALIDATION_REPORT.md) |

**Defects found by testing and fixed:**
1. Duplicate offline notes (race).
2. 500 on `/api/alerts` (race).
3. NASA monitor envelope bug.
4. Live FIRMS key in a draft document.

## 3. Final status

| Status | Items |
|---|---|
| **VERIFIED** | Auth, RBAC, isolation, incidents, field verification, resources, alerts, reports, offline exactly-once, ingestion and retries, ML reproducibility, calibration and limitations, BLACKOUT reproducibility, backup / restore / migration, monitoring, logging, concurrency (Windows) |
| **IMPLEMENTED — NOT INDEPENDENTLY VERIFIED** | Linux install, Docker, nginx/TLS, POSIX file modes |
| **PARTIALLY IMPLEMENTED** | PostgreSQL (portability only), NASA API Monitor (contributor's page) |
| **NOT IMPLEMENTED** | MFA, notification delivery, offline encryption, HA / multi-worker, PostgreSQL runtime, CI / git |
| **BLOCKED** | Field validation (needs pilot data), penetration test (external), Docker/Linux/TLS execution (no infrastructure), Windows ACL and key rotation (owner authorisation), off-host backups and monitoring (owner) |

## 4. Real database: disclosure

| Item | Detail |
|---|---|
| Migration v7 applied by mistake | During this round a probe of mine applied migration v7 to the real database, with its automatic `pre-m007` backup |
| Effect | Additive only. Verified: every other table is identical to the rc1 backup |
| Real use now in progress | The real database is now in use (1 user, 1 incident, 18 audit rows) by someone running `uvicorn --reload` on port 8000 |
| Migration v8 still to come | The database is at v7. v8 (an additive unique index, with its own automatic backup) will apply the next time that server restarts with this code |
| Rehearsal | Rehearsed on a copy: no row changed |

## 5. Owner actions to reach "controlled pilot ready"

1. `powershell -ExecutionPolicy Bypass -File scripts\harden_permissions.ps1 -Apply` (after reviewing its report).
2. Rotate the NASA FIRMS MAP_KEY and update `backend/.env`.
3. `powershell -ExecutionPolicy Bypass -File scripts\register_backup_task.ps1`, and configure off-host copies of `backend\data\backups`.
4. Optional: set `BACKUP_SIGNING_KEY`.
5. Agree the [PILOT_VALIDATION_PLAN.md](PILOT_VALIDATION_PLAN.md) with the forest authority and train field operators ([FIELD_OPERATOR_GUIDE.md](FIELD_OPERATOR_GUIDE.md)).

## 6. Remaining production blockers

1. Penetration test and MFA.
2. Real Linux/Docker deployment with HTTPS, rehearsed including restore and rollback.
3. PostgreSQL and high availability.
4. Notification delivery.
5. Field validation of the models.
6. Version control and CI.
