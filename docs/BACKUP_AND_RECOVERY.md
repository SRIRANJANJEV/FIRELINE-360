# Backup and recovery

**What must be protected:**

| Item | Location | How |
|---|---|---|
| Database (users, incidents, audit, resources, alerts, observations, registry) | `backend/data/fireline_360.db` | `cli backup` (below) |
| Configuration and secrets | `backend/.env` | Your secret store or encrypted copy; never in git or plain backups shared broadly |
| Models and competition outputs | `backend/ml_models/`, `backend/competition_models/`, `backend/competition_outputs/`, `backend/data/competition/` | File-level copy after any regeneration (the model registry records their SHA-256) |
| Frontend | `frontend/dist` | Rebuildable (`npm ci && npm run build`) |

## Manual backup (safe while the server runs)

```powershell
cd backend
venv\Scripts\python.exe -m app.platform.cli backup --label manual
# or: powershell -ExecutionPolicy Bypass -File scripts\backup.ps1 -Label manual
```

Each backup is a **single self-contained SQLite file**, made with the online backup API, plus a `.db.json` manifest recording:
- SHA-256 checksum and size;
- app version and schema version;
- row counts per table;
- `integrity_check` result and foreign-key violations;
- audit-chain verification.

The command exits non-zero if the new backup fails verification.

## Automated backups

| Platform | Setup | Runs |
|---|---|---|
| Windows | `powershell -ExecutionPolicy Bypass -File scripts\register_backup_task.ps1` (review first) | Daily, 02:30 |
| Linux | `systemctl enable --now fireline-backup.timer` | Nightly, with pruning |

**Pruning** (`cli prune-backups`) keeps the newest `BACKUP_KEEP_MIN` (7) plus anything younger than `BACKUP_KEEP_DAYS` (30). Migrations also write `pre-mNNN` backups automatically before changing the schema.

**Off-site copies are your responsibility.** Copy `backend/data/backups/` to separate storage (another disk or host). A backup on the same disk does not survive disk loss.

## Verify a backup

```powershell
venv\Scripts\python.exe -m app.platform.cli verify-backup data\backups\<file>.db
```

The check recomputes the checksum against the manifest, then reruns `integrity_check`, the foreign-key check, the audit chain and the row counts. Tampering is detected: a test edits an audit row in a copy, and verification fails.

## Restore (recovery procedure)

1. **Stop the API.** Restore refuses while something listens on the API port.
2. Choose and verify the backup: `cli verify-backup <file>`.
3. Restore: `venv\Scripts\python.exe -m app.platform.cli restore data\backups\<file>.db --yes`. This:
   - verifies the backup again;
   - takes a **pre-restore safety backup** of the current database;
   - copies the backup in through the SQLite backup API;
   - applies any newer migrations;
   - prints the integrity result and row counts.
4. Start the API. Check `GET /api/health/ready` and `cli integrity`.
5. Sessions issued after the backup time no longer exist, so users sign in again. Record the restore in your incident log.

**Tested.** The restore test checks that a backup restores the earlier state, that a safety backup is kept, and that restore refuses while the port is in use.

**Real-environment check (2026-12-22).** A release backup `fireline_360.20261222T165731Z.release-rc1.db` was taken from the live database and verified (integrity OK, schema 6, audit chain valid).

## Recovery limitations

| Limitation | Effect |
|---|---|
| Recovery point | The last backup. Changes after it are lost (no point-in-time recovery or WAL archiving) |
| SQLite only | PostgreSQL needs `pg_dump` / `pg_restore` (not implemented) |
| Model and data files | Not included in database backups; copy them separately |
| Offline field queues | Live in each user's browser until synced; a database restore does not touch them, but updates already synced after the backup point are lost |
| Restore downtime | Requires stopping the API |
