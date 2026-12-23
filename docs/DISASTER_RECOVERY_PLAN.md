# Disaster recovery plan

**Scope:** a single-instance FIRELINE 360 pilot (SQLite).

Mechanics: [BACKUP_AND_RECOVERY.md](BACKUP_AND_RECOVERY.md). Day-to-day operations: [OPERATIONS_RUNBOOK.md](OPERATIONS_RUNBOOK.md).

## 1. Objectives (pilot targets: agree them with the service owner)

| Objective | Target | Basis |
|---|---|---|
| Recovery point (RPO) | ≤ 24 h | Nightly verified backup; no point-in-time recovery with SQLite |
| Recovery time (RTO) | ≤ 2 h | Restore on the same host: minutes (local test, 5 MB database: the API was ready 1.7 s after restarting on the restored file; the restore itself was not timed separately). New host: install plus artifacts plus restore (not yet measured) |
| Backup retention | 30 days, minimum 7 copies | `BACKUP_KEEP_DAYS`, `BACKUP_KEEP_MIN` |
| Off-host copies | Daily | Owner's storage (not automated by FIRELINE 360) |

**FIRELINE 360 is decision support.** During an outage, operations continue through official channels.

## 2. What must be recoverable

| Asset | Where | Protected by |
|---|---|---|
| Database (users, incidents, audit, resources, alerts, observations, registry) | `backend/data/fireline_360.db` / `fireline-data` volume | Verified backups + off-host copies |
| Configuration and secrets | `backend/.env` / `deploy/docker/fireline.env` | Secret store (not backups shared broadly) |
| Model and competition artifacts | `backend/ml_models`, `competition_models`, `competition_outputs`, `data/competition` | Copy at install; SHA-256 recorded in the model registry |
| TLS certificates | `/etc/letsencrypt` or `deploy/docker/certs` | Re-issue from the CA |
| Application code | Release archive or (future) git tag | Re-download |
| Offline field queues | Each user's browser | Not on the server; users sync after recovery |

## 3. Scenarios

| Scenario | Detection | Response |
|---|---|---|
| API process crash | Liveness fails; users see "server cannot be reached" | Runbook §4.2. No data loss (committed transactions persist; WAL is recovered on start) |
| Host reboot | Same | systemd / Docker `restart` brings it back; check readiness |
| Database corruption | Integrity check fails, or liveness 503 | §4.2 restore |
| Accidental data deletion or bad bulk change | User report; audit log | §4.3 targeted recovery |
| Failed upgrade or migration | Readiness `schema` fail | Deployment guide §8 rollback; restore `pre-upgrade` / `pre-mNNN` backup |
| Disk failure / host loss | Host unreachable | §4.4 rebuild on a new host from off-host backups |
| Ransomware / compromise | Audit chain invalid, unexpected admin actions | §4.5 |
| Provider outage (FIRMS, Open-Meteo) | Stale-feed alerts | Not a disaster: data is labelled stale; nothing is fabricated |

## 4. Procedures

### 4.1 Before any recovery
1. Announce the outage to users (official channels remain authoritative).
2. Preserve evidence: copy the current database file, `-wal` and `-shm` (if present) and the logs to a safe location.
3. Pick the backup: `cli backup-status`, then `cli verify-backup <file>` on the candidate.

### 4.2 Restore on the same host
1. Stop the API:
   - Linux: `systemctl stop fireline-backend`;
   - Docker: `docker compose stop backend`;
   - Windows: close `start_backend.ps1`.
2. Restore:
   - native: `cli restore data/backups/<file>.db --yes`;
   - Docker: `docker compose run --rm --no-deps backend python -m app.platform.cli restore /app/data/backups/<file>.db --yes`.

   It verifies the backup, refuses while the API is listening, writes a `pre-restore` safety copy, restores, and re-applies migrations.
3. Start the API. Check readiness, then `cli integrity`.
4. Sign in and spot-check recent incidents.
5. Tell users: changes after the backup time are lost. Field users should open Field mode, which re-sends queued updates; conflicts appear for review.

**Tested on 2026-12-23 against a disposable database** ([evidence](rc3-evidence/prodlike-harness-results.json)):
- restore refused while running;
- safety copy created;
- data equal to the backup-time state;
- integrity OK;
- restart ready in 1.7 s.

### 4.3 Targeted recovery (no full rollback)
1. Restore the backup into a **separate** location, e.g. `cli restore` with `DATABASE_URL` pointing at a scratch file, or a staging host.
2. Read the needed records and re-enter them through the application, so the audit trail stays continuous.
3. Never edit the live database by hand.

### 4.4 Rebuild on a new host
1. Provision per [PRODUCTION_DEPLOYMENT_GUIDE.md](PRODUCTION_DEPLOYMENT_GUIDE.md) §2.
2. Install (native: `deploy/linux/install.sh`; Docker: compose). Copy the artifacts.
3. Copy the chosen off-host backup into the backup directory and restore (§4.2).
4. Restore `.env` from the secret store; re-issue TLS; update DNS.
5. Run `smoke_test.sh https://<domain> --tls --behind-nginx`.

### 4.5 Suspected compromise
1. Isolate the host (firewall) and preserve evidence (disk image, logs).
2. Rotate all secrets (FIRMS key, AI keys, TLS keys); deactivate and re-invite admin accounts.
3. Rebuild on a clean host (§4.4) from the newest backup whose **audit chain verifies** and that predates the compromise.
4. Review the audit log for the period; notify per your organisation's breach procedure.

## 5. Testing this plan

| Test | Frequency | Pass criteria |
|---|---|---|
| Restore drill on a staging copy | Monthly | Backup verifies; restore plus restart under 15 min; smoke test 0 failures; sample records present |
| Full rebuild on a fresh host | Before go-live, then twice a year | RTO met from off-host copies alone |
| Tabletop: host loss during an active incident | Before go-live | Roles know the official-channel fallback |

**Status on 2026-12-23:**
- Same-host restore: tested on a disposable database (Windows).
- New-host rebuild: **not tested**.
- Off-host copy: **not configured**.
