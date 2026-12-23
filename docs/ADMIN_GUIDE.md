# Administrator guide

All commands run from `backend\` (Windows) or `/opt/fireline360/backend` (Linux). On Linux use `venv/bin/python` in place of `venv\Scripts\python.exe`.

## Accounts and organisations

| Task | How |
|---|---|
| First super admin | `venv\Scripts\python.exe -m app.platform.cli create-superadmin --email ... --name "..."` (password prompted) |
| Create an organisation (super admin) | Administration → Organisations → Create |
| Invite a user | Administration → Users → Invite. A **one-time activation code** is shown once; deliver it through a trusted channel |
| Reset a password | User details → Issue reset code. Reset revokes the user's sessions |
| Deactivate a user | User details → Deactivate. Their sessions end immediately |
| Change a role | Role selector. You cannot grant a role above your own, change your own role, or manage equal or higher ranks |
| Suspend an organisation | Organisations → Suspend. All its members' sessions stop working |
| Audit trail | Platform → Audit & platform (filters; *Verify integrity* for super admins) |
| Models | Platform → Models & monitoring. Validate and approve with notes. "Deployed" is set only when the engine actually serves that artifact |
| Data feeds | Platform → Data sources → *Pull now* (retries; failures are logged, nothing is invented) |

## Maintenance commands

| Purpose | Command | Notes |
|---|---|---|
| Verified backup (safe while running) | `venv\Scripts\python.exe -m app.platform.cli backup --label manual` | Writes `data\backups\*.db` plus a `.db.json` manifest (checksum, integrity, counts, audit chain) |
| Verify a backup | `... cli verify-backup data\backups\<file>.db` | Exit 0 = OK |
| Restore | Stop the API, then `... cli restore data\backups\<file>.db --yes` | Refuses while the API runs; takes a safety backup first; re-applies migrations |
| Integrity check | `... cli integrity` | integrity_check, foreign keys, schema version, audit chain |
| Data retention | `... cli retention` (dry run), then `... cli retention --apply` | See below |
| Prune backups | `... cli prune-backups` | Keeps `BACKUP_KEEP_MIN` newest and anything younger than `BACKUP_KEEP_DAYS` |
| Provider pull | `... cli pull nasa_firms_nrt` / `open_meteo_current` | Exit ≠ 0 on failure |
| Refresh alerts | `... cli refresh-alerts` | |

**Scheduled tasks:**

| Platform | Backup | FIRMS pull |
|---|---|---|
| Windows | `scripts\register_backup_task.ps1` (daily, review first) | Task Scheduler job running `cli pull nasa_firms_nrt` |
| Linux | `fireline-backup.timer` | `fireline-ingest.timer` |

## Data retention policy (`cli retention`)

| Data | Kept for | Notes |
|---|---|---|
| Ended or expired sessions, used or expired tokens | 30 days | |
| System alerts (satellite, staleness, model failure) and their receipts | 180 days | |
| Prediction run records, ingestion run logs | 365 days | |
| Station/IoT observations | 730 days | |
| Audit log, incidents and their events and evidence, users, organisations, resources and assignments, model registry, FIRMS detections, weather snapshots | **Never deleted automatically** | The audit log is append-only by database trigger |

Change the periods in `app/platform/maintenance.py` (`RETENTION`) only with your organisation's records policy.

## Monitoring

| What | Where | Expected |
|---|---|---|
| Liveness | `GET /api/health` | 200 |
| Readiness | `GET /api/health/ready` | 200, with per-check detail |
| Request correlation | Every response carries `X-Request-ID` | Error responses include it; search the logs for it |
| Logs | `LOG_FORMAT=json` | One JSON object per line, with `request_id`, `user_id` and timing; no query strings, tokens or passwords |
| Feeds and models | Data sources and Models & monitoring pages | Stale feeds and failed runs also raise alerts |

## Backup status and operations (since the rc.3 candidate)

- `venv\Scripts\python.exe -m app.platform.cli backup-status` shows the latest verified backup and its age. It exits 0 if one is newer than 26 h (`--max-age-hours`), otherwise 3; use it in monitoring. The same information is on Platform → System status → Backups.
- Day-to-day procedures: [OPERATIONS_RUNBOOK.md](OPERATIONS_RUNBOOK.md). Recovery: [DISASTER_RECOVERY_PLAN.md](DISASTER_RECOVERY_PLAN.md). Pre-go-live security: [PRODUCTION_SECURITY_CHECKLIST.md](PRODUCTION_SECURITY_CHECKLIST.md).
- Windows: `scripts\harden_permissions.ps1` reports (and with `-Apply`, restricts) access to the database folder and `.env`.
