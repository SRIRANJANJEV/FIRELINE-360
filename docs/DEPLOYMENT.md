# Deployment

Three paths. Docker is **optional**; the native paths do not need it. For step-by-step production instructions (domain, TLS, verification, troubleshooting, upgrades, rollback) see **[PRODUCTION_DEPLOYMENT_GUIDE.md](PRODUCTION_DEPLOYMENT_GUIDE.md)**.

| Path | Use | Files |
|---|---|---|
| Windows native | Development, single-machine pilot | `scripts/*.ps1` |
| Linux (systemd + nginx) | Hosted pilot | `deploy/linux/*`, `deploy/nginx/*`, `backend/.env.production.example` |
| Docker Compose (optional, since 1.0.0-rc.2) | Hosted pilot on a container host | `backend/Dockerfile`, `deploy/docker/*` |

## Linux production path

**Install (Ubuntu 22.04+ or similar; run as an administrator):**

```bash
sudo useradd --system --create-home --home-dir /opt/fireline360 fireline
sudo -u fireline git clone <your-private-repo> /opt/fireline360      # or copy a release archive
cd /opt/fireline360/backend
sudo -u fireline python3 -m venv venv
sudo -u fireline venv/bin/pip install -r requirements.lock
sudo -u fireline cp .env.production.example .env      # edit: domain, ALLOWED_ORIGINS, secrets from your secret store
sudo chmod 600 .env
cd ../frontend && sudo -u fireline npm ci && sudo -u fireline npm run build   # produces frontend/dist
```

Competition data, models and outputs are git-ignored. Copy `backend/data/competition/`, `backend/competition_models/`, `backend/competition_outputs/` and `backend/ml_models/` from a verified installation, or regenerate them (see [MODEL_DOCUMENTATION.md](MODEL_DOCUMENTATION.md)).

**Database migration.**
- Migrations run automatically at start-up, taking a pre-migration backup first.
- To run them explicitly: `venv/bin/python -m app.platform.cli migrate`.

**Services:**

```bash
sudo cp deploy/linux/fireline-backend.service deploy/linux/fireline-backup.* deploy/linux/fireline-ingest.* /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now fireline-backend fireline-backup.timer      # fireline-ingest.timer optional (needs FIRMS key)
sudo install -D -m 644 deploy/nginx/fireline-security-headers.conf /etc/nginx/snippets/fireline-security-headers.conf
sudo cp deploy/linux/nginx-fireline.conf /etc/nginx/sites-available/fireline && sudo ln -s ../sites-available/fireline /etc/nginx/sites-enabled/
sudo nginx -t && sudo systemctl reload nginx
sudo -u fireline /opt/fireline360/backend/venv/bin/python -m app.platform.cli create-superadmin --email admin@example.org --name "Admin"
```

**Health checks:**

| Check | Command | Healthy result |
|---|---|---|
| Liveness | `curl -fsS https://<host>/api/health` | 200; 503 if the database is unusable |
| Readiness | `curl -fsS https://<host>/api/health/ready` | 200 when database writable, schema current and disk OK; 503 otherwise. Missing ML model, BLACKOUT outputs or FIRMS key are reported as `warn` and do not make it unready. Since rc.2 the public response lists check states only; details (disk space, configuration) are at the authenticated `GET /api/system/status` and on the System status page |
| Integrity | `sudo -u fireline venv/bin/python -m app.platform.cli integrity` | Exit 0 |
| Logs | `journalctl -u fireline-backend -f` | JSON lines with `LOG_FORMAT=json` |

**Start, stop, restart.** `sudo systemctl start|stop|restart fireline-backend`. Stopping sends SIGTERM; uvicorn drains requests for up to 20 s and the database pool closes cleanly.

**Update:**
1. Back up: `sudo -u fireline venv/bin/python -m app.platform.cli backup --label pre-update`.
2. `git pull` (or unpack the new release), then `venv/bin/pip install -r requirements.lock`, then `npm ci && npm run build`.
3. `sudo systemctl restart fireline-backend`. New migrations apply automatically, after their own backup.
4. Check `/api/health/ready` and `cli integrity`.

**Rollback:**
1. `sudo systemctl stop fireline-backend`.
2. Check out the previous release tag and reinstall `requirements.lock` and the frontend build.
3. If the update applied migrations, restore the pre-update backup (`cli restore <file> --yes`). Migrations are additive, so the older code normally runs on the newer schema; restore only if needed.
4. `sudo systemctl start fireline-backend`, then check readiness.

**Security settings for production** (`.env.production.example`):
- `EXPOSE_API_DOCS=false`
- `HSTS_ENABLED=true`
- `AUTH_COOKIE_SECURE=true`
- `LOG_FORMAT=json`
- exact `ALLOWED_ORIGINS`
- serve the frontend and API on the **same origin**.

## Database options

| Option | Status | Notes |
|---|---|---|
| SQLite (WAL, foreign keys, busy timeout) | **Supported** | Single server, single worker. Online backups with the CLI. Suitable for a pilot |
| PostgreSQL + PostGIS | **Planned** | Required for multiple workers or servers. Steps: Alembic baseline, data copy, PostgreSQL rules for audit immutability, `pg_dump` backups ([architecture/DATABASE_MIGRATIONS.md](architecture/DATABASE_MIGRATIONS.md)). Not yet implemented or tested |

## Docker (optional, since 1.0.0-rc.2)

Container files:
- `backend/Dockerfile`
- `deploy/docker/web.Dockerfile`
- `deploy/docker/docker-compose.yml`
- `deploy/docker/docker-compose.tls.yml`
- nginx configuration in `deploy/docker/`

Setup and operations are in [PRODUCTION_DEPLOYMENT_GUIDE.md](PRODUCTION_DEPLOYMENT_GUIDE.md#3-docker-compose-deployment).

**Status:** written and reviewed, but **not executed** in the release environment (no Docker engine was available there). Run the guide's verification steps on a staging host before relying on it.
