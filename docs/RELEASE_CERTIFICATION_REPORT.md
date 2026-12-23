# Release certification report (2026-12-23)

**Product:** FIRELINE 360.

**Version:** remains **1.0.0-rc.2**. The changes from this round are in *Unreleased (rc.3 candidate)*.

**Certification decision: NOT CERTIFIED as reproducibly deployable, NOT production-ready.**

What is certified is **local correctness**:
- every test passes;
- the production build works;
- a production-like run passes;
- backup, restore and migration work.

The version is not bumped to 1.0.0-rc.3 because rc.3's defining criterion, actual container and Linux deployment, could not be met: no Docker, WSL, Linux, nginx or PostgreSQL is available in the release environment. Configuration files alone are not evidence of deployment.

Detail: [RC3_DEPLOYMENT_VERIFICATION.md](RC3_DEPLOYMENT_VERIFICATION.md).

## 1. Implemented

| Area | Items |
|---|---|
| Application (unchanged UI design and models) | Everything in 1.0.0-rc.2; new: backup status (API, CLI, System status card), JSON-only server logging without query strings |
| Deployment assets | Backend and web Dockerfiles, compose plus TLS overlay, env template, `.dockerignore` files; nginx configs with the shared security-header snippet; systemd units and timers; **new** `deploy/linux/install.sh`, **new** `deploy/linux/smoke_test.sh`; Windows scripts including **new** `harden_permissions.ps1` |
| Documentation | Production deployment guide; **new**: operations runbook, disaster recovery plan, production security checklist (with MFA plan and pen-test checklist), deployment verification, this report |

## 2. Locally tested (Windows 11, this release environment)

| Test | Result |
|---|---|
| Full backend suite | **237 passed**, 0 failed, 1 warning (scikit-learn `C` deprecation inside a calibration test) |
| API authentication, RBAC and organisation isolation (within the suite) | Passed (`test_security`, `test_platform`, `test_release_rc2`, cross-organisation tests) |
| Regression (Nilgiris ML, BLACKOUT v1/v2, risk, FIRMS, offline) | Passed (within the suite); model SHA-256 unchanged (`4e4208d2`, `7e2dd7b0`, `794f0632`); 0 engine source files changed |
| Frontend type check | Pass |
| Production build | Pass, no warnings (initial JS 331 kB / 109 kB gzip) |
| Production-like run (container flags, production settings, production build on one origin, disposable database) | **31/31** |
| Deployment smoke test | **18/18** (production build origin), **16/16** (API only) |
| Graceful shutdown under load | Clean drain: 24 completed, 0 HTTP errors |
| Persistence across restarts (data and sessions) | Pass |
| Backup, verification, tamper detection, restore refusal while running, restore, restart, data equality, integrity | Pass |
| Migration of the oldest stored database (copy) to schema v6 | Pass, 0 rows lost |
| Logs: JSON only, request IDs, no secrets | Pass (after fixing plain-text uvicorn logs) |
| Production HTTPS settings (Secure cookie, HSTS) | Pass (application behaviour) |
| Dependency audit | npm 0 / 169 packages; OSV 0 / 48 packages |
| Image readiness (static) | 48/48 Python pins have Linux cp313 wheels; npm lock has the musl binaries; build contexts contain no secrets (emulated) |

**Failures during testing (all resolved and re-run):**
1. Smoke test checked the SPA on the bare API: test design, fixed with `--api-only`.
2. Smoke test judged `/docs` by status code on an SPA origin: test design, fixed to check content.
3. uvicorn emitted plain-text logs with query strings: **product defect, fixed** (test added).
4. A new logging test failed because pytest attaches capture handlers: test fixed to ignore them.

## 3. Successfully deployed

**Nothing.** No deployment to any server, container runtime or Linux host was performed. There is no public deployment and none was requested.

## 4. Not tested

| Item | Reason |
|---|---|
| Docker image builds, compose up, container health checks, named-volume persistence, restart policies, resource limits, non-root and read-only runtime, secrets absent from built images (`docker history`) | No Docker / WSL |
| nginx: config syntax, static security headers (rc.2 inheritance fix), TLS, HTTP → HTTPS redirect, HSTS over real HTTPS | No nginx, no domain or certificate |
| `install.sh` end to end; systemd supervision; SIGTERM shutdown; journald logging | No Linux host |
| Upgrade and rollback rehearsal between real releases | No host; not a git repository (no tags) |
| PostgreSQL | Not implemented |
| Load and concurrency beyond 6 clients | Not performed |
| Restore on a new host from off-host copies | No second host; off-host storage not configured |
| Penetration test, MFA | Not performed / not implemented |
| Windows ACL hardening `-Apply` | Owner's decision (changes system security settings); report mode only |

## 5. Remaining production blockers

1. **Execute the deployment procedure** in RC3_DEPLOYMENT_VERIFICATION §5 on a disposable Linux VM (Docker and native), including TLS, restore, upgrade and rollback. This is the gate for 1.0.0-rc.3.
2. **Independent penetration test** (checklist provided) and **MFA** (plan provided).
3. **PostgreSQL** migration and high availability for anything beyond a single-instance pilot.
4. **Restrict file permissions** on the database and `.env` (Windows: `harden_permissions.ps1 -Apply`; Linux: handled by `install.sh`, unverified).
5. **Off-host backups** and a monitored backup schedule; external monitoring of readiness and logs; on-call contacts.
6. **Notification delivery** (email/SMS/push) if alerts are to be relied on outside the app.
7. **Field validation** of forecasts and alerts; governance and data-sharing agreements.
8. **Version control and CI.** The project is not a git repository; nothing was committed or pushed.

## 6. Note on the real project database

The real database's content is unchanged: its full logical dump is identical to the verified `release-rc1` backup.

A read-only integrity check run in the previous round did change the file: it folded a leftover WAL into the main file, which is normal SQLite housekeeping. This round only read copies of old backups. Details are in RC3_DEPLOYMENT_VERIFICATION §7.

## 7. Commands

From `E:\FIRELINE-360`.

**Start (Windows):**

```powershell
powershell -ExecutionPolicy Bypass -File scripts\start_fireline.ps1
```

**Verify the installation:**

```powershell
powershell -ExecutionPolicy Bypass -File scripts\verify_install.ps1
```

**Backup status** (run in `backend`):

```powershell
venv\Scripts\python.exe -m app.platform.cli backup-status
```

**File permissions:** report first (changes nothing).

```powershell
powershell -ExecutionPolicy Bypass -File scripts\harden_permissions.ps1
```

Then, after reviewing the report, apply the restriction:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\harden_permissions.ps1 -Apply
```

**Smoke test** any deployment (Git Bash):

```
bash deploy/linux/smoke_test.sh <url>
```

Production adds `--tls --behind-nginx`.
