# Operations runbook

**Audience:** administrators of a single-instance FIRELINE 360 pilot.

**Command conventions.** Commands are given for the native Windows install (run in `backend\`).

| Environment | Prefix to use |
|---|---|
| Windows (as written) | `venv\Scripts\python.exe -m app.platform.cli ...` |
| Linux | `sudo -u fireline venv/bin/python -m app.platform.cli ...` |
| Docker | `docker compose --env-file fireline.env exec backend python -m app.platform.cli ...` |

The [disaster recovery plan](DISASTER_RECOVERY_PLAN.md) covers outages and data loss.

## 1. Health signals and what they mean

| Signal | How to check | Healthy | If not |
|---|---|---|---|
| Liveness | `GET /api/health` | 200 `{"status":"healthy"}` | 503: database unusable (section 4.1). No answer: process down (section 4.2) |
| Readiness | `GET /api/health/ready` | 200 `ready: true` | 503: a **critical** check failed (`database`, `schema`, `disk`). Open System status for details |
| Operational detail | Platform → **System status** (or `GET /api/system/status`, signed in) | All checks OK, schema current | Act on the failing check (section 4) |
| Database health | `cli integrity` | Exit 0, `"ok": true` | Exit 2: section 4.3 |
| Ingestion health | System status → *Live feed ingestion*; Platform → Data sources; in-app *data staleness* alerts | Last attempt OK, freshness *Live* | Section 4.5 |
| Model availability | System status → *Model availability* (serving, hash OK) | Nilgiris *Serving*, hash `ok` | Section 4.6 |
| Backups | System status → *Backups*; `cli backup-status` | Exit 0: a verified backup newer than 26 h | Exit 3: section 3.2 |
| Errors | JSON logs, `level: ERROR`; users quote a **reference** (request ID) | None | Section 4.7 |
| Audit chain | Platform → Audit & platform → *Verify integrity*; `cli verify-audit` | Valid | Section 4.8 |

**External monitoring** (FIRELINE 360 pages nobody itself):
- Poll `/api/health/ready` every minute and alert on 2 consecutive failures.
- Run `cli backup-status` daily and alert on a non-zero exit code.
- Alert on `"level": "ERROR"` log lines.

## 2. Logs

| Install | Command |
|---|---|
| Windows | Console of `start_backend.ps1` |
| Linux | `journalctl -u fireline-backend -f` |
| Docker | `docker compose logs -f backend` |

**Format.** With `LOG_FORMAT=json`, every line is JSON: `ts`, `level`, `logger`, `msg`, `request_id`, `user_id`, plus extras. Access lines record method, path (no query string), status, duration and user.

**Finding a user-reported error.** Search the log for the reference they quote (the first 12 characters of `request_id`), e.g. `journalctl -u fireline-backend | grep '"request_id": "5755553c00a7'`.

**Never in logs:** passwords, tokens, the FIRMS key, query strings. Report any occurrence as a security incident.

## 3. Routine tasks

| Frequency | Task | Command / place |
|---|---|---|
| Daily (automatic) | Backup + prune | Linux `fireline-backup.timer`; Windows `scripts\register_backup_task.ps1`; Docker host cron (deployment guide §7) |
| Daily | Confirm the backup succeeded | `cli backup-status` (exit 0) or System status → Backups |
| Daily | Copy backups off-host | `rsync`/robocopy of `backend/data/backups/` to separate storage |
| Every 30 min (optional) | Pull satellite detections | Linux `fireline-ingest.timer`; or `cli pull nasa_firms_nrt` |
| Weekly | Review alerts for stale feeds and model failures | Alerts; System status |
| Weekly | Verify audit chain | `cli verify-audit` |
| Monthly | Integrity check | `cli integrity` |
| Monthly | Restore drill on a staging copy | [DISASTER_RECOVERY_PLAN.md](DISASTER_RECOVERY_PLAN.md) §5 |
| Monthly | Retention dry run, then apply | `cli retention`, then `cli retention --apply` |
| Monthly | Dependency audit | `npm audit` (frontend); OSV query for `requirements.lock` |
| Quarterly | Access review: users, roles, sessions | Platform → Users; revoke unused accounts |
| On change | Review the security configuration panel | System status (platform admins) |

### 3.1 Taking a manual backup

Windows: `powershell -ExecutionPolicy Bypass -File scripts\backup.ps1 -Label manual`, or `cli backup --label manual`. Then `cli verify-backup data\backups\<file>.db`.

### 3.2 "No recent verified backup" (`backup-status` exit 3)

1. Check the scheduler:
   - Linux: `systemctl list-timers fireline-backup.timer`, then `journalctl -u fireline-backup`;
   - Windows: Task Scheduler → *FIRELINE 360 backup*.
2. Run a manual backup (3.1). If it fails, the output says why: disk space, permissions, or an integrity failure (section 4.3).

### 3.3 User administration

| Task | How |
|---|---|
| Invite a user | Users → *Invite user*. Give the one-time activation code through a separate channel |
| Locked account | Unlocks automatically after 15 min; or the admin issues a reset code |
| Lost device or suspected compromise | Users → deactivate (revokes all sessions); the user signs in again elsewhere |
| First super admin | `cli create-superadmin --email ... --name ...` (asks for the password; never pass it on the command line) |

## 4. Incident procedures

### 4.1 Liveness 503 (database unusable)
1. Check disk space and the file: `cli integrity`.
2. If the database is corrupt, follow [DISASTER_RECOVERY_PLAN.md](DISASTER_RECOVERY_PLAN.md) §4.2.

### 4.2 API not running
1. Restart the process:
   - Windows: `scripts\start_backend.ps1`;
   - Linux: `systemctl restart fireline-backend`;
   - Docker: `docker compose restart backend`.
2. Check the log for the start-up error. Common causes: `.env` syntax, a port already in use, a failed migration (section 4.4).

### 4.3 Integrity failure
1. Stop writes: stop the API.
2. Take a copy of the damaged file for analysis.
3. Restore the newest verified backup (DR plan §4.2).

### 4.4 Schema check fails after an upgrade
1. Migrations back up first (`data/backups/*pre-mNNN*`).
2. Read the log, fix the cause, and restart.
3. If it can't be fixed, roll back (deployment guide §8).

### 4.5 Feed stale or failing
1. Data sources → *Pull now*, or `cli pull nasa_firms_nrt`.
2. Check the last error:
   - an invalid or expired FIRMS key → rotate it (section 6);
   - provider down → wait; nothing is fabricated, and data is labelled stale.

### 4.6 Model not serving or hash mismatch
1. Check that `backend/ml_models/` (Docker: the read-only mount) holds the registered artifact.
2. A **hash mismatch** means the file differs from the registered one. Restore the artifact from a verified install and do **not** approve the unknown file.
3. While the model is unavailable, the heuristic indicator remains and is labelled.

### 4.7 Error reports
1. Get the reference from the user and find the log entry (section 2).
2. 500 responses never show internals to users; the traceback is in the log.

### 4.8 Audit chain invalid
1. Treat as a security incident.
2. Preserve the database file and logs, then restore the last backup whose audit chain verified.
3. Investigate access, including the file permissions (`scripts\harden_permissions.ps1`).

### 4.9 Many 429 responses
The rate limit counts requests per IP. Users behind one NAT share it; raise `RATE_LIMIT_PER_MINUTE` and restart.

## 5. Planned maintenance

| Task | Steps |
|---|---|
| Restart | Graceful: requests in flight are drained for up to 20 s. Users only need to retry, and field updates stay queued |
| Upgrade | Deployment guide §8 (backup first; migrations back up again) |
| Certificate renewal | Native: certbot timer, then `nginx -s reload`. Docker: replace `deploy/docker/certs/*.pem`, then `docker compose restart web` |

## 6. Secrets rotation

**FIRMS key:**
1. Edit `backend/.env` (Docker: `fireline.env`).
2. Restart the API.
3. Pull now and confirm success.

**AI fallback key:** the same steps.

**Sessions:**
- Deactivating a user revokes their sessions.
- There is no global "sign everyone out". If it's needed, stop the API and run `UPDATE auth_sessions SET revoked_at = CURRENT_TIMESTAMP WHERE revoked_at IS NULL;` on a backed-up database (this is audited only by the database change itself).

## 7. Contacts and escalation (fill in)

| Role | Name / channel |
|---|---|
| Service owner | |
| On-call administrator | |
| Security contact | |
| Hosting provider | |
| Emergency services | Official channels only (India 112 / 101 / 1077). FIRELINE 360 is not an alerting authority |
