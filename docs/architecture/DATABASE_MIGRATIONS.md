# Database and migration strategy

## Current (local development)

**Database.** SQLite at `backend/data/fireline_360.db`, with WAL mode. Path: `DATABASE_URL`, resolved relative to `backend/`.

**Startup (`init_db`):**
1. Creates the legacy tables if they are missing, exactly as before: `fire_events`, `weather_observations`, `ingestion_runs`.
2. Runs `app.platform.migrations.run_migrations`:
   - creates `schema_migrations` and reads the applied versions;
   - if any migration is pending and the database file has data, writes a consistent copy with the SQLite online-backup API to `backend/data/backups/fireline_360.<UTC>.<label>.db`;
   - applies each pending migration once and records it.

**Migration rules:**
- **Additive only:** new tables, nullable columns, seed rows. Never drop, rename or rewrite data in place.
- **Idempotent and ordered:** each migration is a numbered function.
- **Tested:** preservation of legacy data, the backup, and idempotency (`test_migrations_preserve_legacy_data_back_up_and_are_idempotent`).

| Version | Change |
|---|---|
| 1 | Baseline marker for the legacy tables |
| 2 | Platform tables: organisations, users, incidents, incident_events, audit_log, prediction_records |
| 3 | Seed organisation `local` |
| 4 | Identity and access: user credential/status columns, `auth_sessions`, `auth_tokens`; organisation status/settings; incident lifecycle v2 columns + `incident_evidence`; audit attribution + hash chain + append-only triggers. Value mapping (documented, backed up first): incident statuses verifying→under_investigation, active→active_response, contained→monitoring, closed→resolved; roles viewer→observer, admin/commander→org_admin |
| 5 | Intelligence: `sensor_observations`, `model_registry`, prediction-monitoring columns on `prediction_records` (additive) |
| 6 | Operations: `resources`, `resource_assignments`, `alerts`, `alert_receipts`, `notification_preferences`; `incident_events.client_ref` (additive) |

**First real application (2026-12-22).**
- **Backup:** `backend/data/backups/fireline_360.20261222T154739Z.pre-platform.db`.
- **Before and after:** `fire_events` 9,904 / 9,904; `weather_observations` 9 / 9; `ingestion_runs` 68 / 68.

**Application of migration 6 (2026-12-22).** Backup `backend/data/backups/fireline_360.20261222T164637Z.pre-m006.db`; legacy row counts unchanged.

**Application of migration 5 (2026-12-22).** Backup `backend/data/backups/fireline_360.20261222T162743Z.pre-m005.db`; legacy row counts unchanged.

**Application of migration 4 to the development database (2026-12-22).** Backup `backend/data/backups/fireline_360.20261222T160906Z.pre-m004.db`; `fire_events` 9,904, `weather_observations` 9, `ingestion_runs` 68 before and after.

**Rollback.** Stop the backend and copy the backup over `fireline_360.db`. The platform tables are additive, so the legacy code works with or without them.

## Production path

1. **Adopt Alembic** (justified once columns must be altered or databases other than SQLite are used):
   - generate a baseline revision from the current models, `alembic stamp` it on existing databases, then express future changes as revisions;
   - keep the "additive first, then backfill, then constrain" pattern.
2. **PostgreSQL + PostGIS:**
   - set `DATABASE_URL=postgresql+psycopg://...`;
   - migrate data with a one-off copy job (SQLite → Postgres), verified by row counts and checksums per table;
   - move geometry to PostGIS columns for spatial queries (incidents and detections);
   - the SQLite-specific WAL pragma is already guarded by the dialect.
3. **Backups:** scheduled `pg_dump` plus point-in-time recovery; restore drills before go-live.
4. **Timestamps:** move to `timestamptz` in Postgres; the API contract (ISO-8601 `Z`) does not change.
