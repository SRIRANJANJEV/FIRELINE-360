# Production deployment guide (1.0.0-rc.2)

This guide takes FIRELINE 360 from a source checkout to a hosted, HTTPS-only installation for a **controlled pilot**.

**What has and has not been executed:**

| Path | Status in the release environment (Windows 11, no Docker, no WSL, no PostgreSQL) |
|---|---|
| Windows native (`scripts/*.ps1`) | **Executed:** start, health, readiness, backup, verify-backup, integrity |
| Linux systemd + nginx (`deploy/linux`, `deploy/nginx`) | Written and reviewed; **not executed** |
| Docker Compose (`backend/Dockerfile`, `deploy/docker`) | Written and reviewed; **not executed** (no Docker engine available); YAML not machine-validated |
| HTTPS / domain | **Not configured anywhere.** No domain or certificate exists for this project |
| PostgreSQL | **Not implemented** (see section 9) |

Rehearse your chosen path end to end on a staging host (section 6) before any pilot user depends on it.

## 1. Architecture

```
 browser ──HTTPS──▶ nginx (TLS, static SPA, security headers) ──/api/──▶ FastAPI (uvicorn, 1 worker) ──▶ SQLite (WAL)
                                                                                 │
                                                       read-only: ml_models/, competition_models/, competition_outputs/, data/competition/
```

- **Same origin.** The SPA and `/api` share one origin. The refresh cookie is `SameSite=Strict`, CORS credentials are off, and refresh requests from foreign origins are rejected.
- **One API process.** SQLite, the in-process rate limiter and alert throttling assume one worker. **There is no high availability.**
- **Persistent state:**
  - the database and its backups (`backend/data`, or the `fireline-data` volume);
  - `.env` / `fireline.env`;
  - the model and competition artifacts, which are read-only and verified by SHA-256 in the model registry.

## 2. Prerequisites

| Item | Requirement |
|---|---|
| Host | Linux x86-64 (Ubuntu 22.04+ or similar); 2 vCPU, 4 GB RAM, 20 GB disk minimum. BLACKOUT re-evaluation peaks at ~240 MB; normal serving is lighter |
| Native path | Python 3.13, Node.js 20.19+ or 22.12+ (build only), nginx ≥ 1.25 (for `http2 on;`) |
| Docker path | Docker Engine 24+ with Compose v2 |
| DNS | An A/AAAA record for your domain (e.g. `fireline.example.org`) pointing at the host |
| TLS | A certificate for that name (e.g. Let's Encrypt via certbot) |
| Firewall | Allow inbound 443 (and 80 for redirects and ACME). Never expose 8000 |
| Artifacts | `backend/ml_models/`, `backend/competition_models/`, `backend/competition_outputs/` and `backend/data/competition/`, copied from a verified installation. They are git-ignored |
| Secrets | NASA FIRMS MAP_KEY (optional) and any AI fallback key (optional), from your secret store |

## 3. Docker Compose deployment

```bash
git clone <your-private-repository> /opt/fireline360 && cd /opt/fireline360   # or unpack a release archive
# copy the four artifact directories listed in section 2 into backend/
cd deploy/docker
cp fireline.env.example fireline.env && chmod 600 fireline.env
$EDITOR fireline.env              # ALLOWED_ORIGINS=https://<your domain>, secrets, FIRELINE_HTTP_PORT
docker compose --env-file fireline.env build
docker compose --env-file fireline.env up -d
docker compose --env-file fireline.env ps          # backend must become "healthy" (readiness check)
docker compose --env-file fireline.env exec backend python -m app.platform.cli create-superadmin --email admin@example.org --name "Admin"
```

**What the compose file does:**
- The **API** is not published.
- Only `web` (unprivileged nginx on container port 8080) is published, on `FIRELINE_HTTP_PORT`.
- Both containers run with:
  - a read-only root filesystem;
  - `cap_drop: ALL`, `no-new-privileges`;
  - memory and CPU limits;
  - `restart: unless-stopped`;
  - log rotation.
- The database is on the named volume `fireline-data`, so it **survives container rebuilds and removal**. `docker compose down -v` deletes it, so never use `-v` in production.

**HTTPS options (choose one):**
- **TLS in the web container:**
  1. Put `fullchain.pem` and `privkey.pem` in `deploy/docker/certs/` (git-ignored).
  2. Replace `SERVER_NAME` in `nginx-tls.conf`.
  3. Run `docker compose --env-file fireline.env -f docker-compose.yml -f docker-compose.tls.yml up -d`. This publishes 80 → redirect and 443, and forces `AUTH_COOKIE_SECURE=true` and `HSTS_ENABLED=true`.
- **TLS at an existing reverse proxy or load balancer:**
  1. Point it at `http://<host>:FIRELINE_HTTP_PORT`.
  2. Make it send `X-Forwarded-Proto: https`.
  3. Set `AUTH_COOKIE_SECURE=true` and `HSTS_ENABLED=true` in `fireline.env`.
  4. Do not publish the HTTP port publicly.

## 4. Linux native deployment (systemd + nginx)

**Scripted option (rc.3 candidate):**
- `sudo DOMAIN=<domain> deploy/linux/install.sh` installs or upgrades idempotently: service user, venv from `requirements.lock`, frontend build, migrations, systemd units, nginx and header snippet, readiness wait.
- Then run `deploy/linux/smoke_test.sh https://<domain> --tls --behind-nginx`.
- **Status:** both scripts pass `bash -n`; the smoke test ran successfully against a local production-like setup. `install.sh` has **not** been run on a real host. Rehearse it on a disposable VM ([RC3_DEPLOYMENT_VERIFICATION.md](RC3_DEPLOYMENT_VERIFICATION.md) §5).

**Manual option:**

Follow [DEPLOYMENT.md](DEPLOYMENT.md#linux-production-path) (user, venv, `requirements.lock`, `npm ci && npm run build`, services, timers). Then:

```bash
sudo install -D -m 644 deploy/nginx/fireline-security-headers.conf /etc/nginx/snippets/fireline-security-headers.conf
sudo cp deploy/linux/nginx-fireline.conf /etc/nginx/sites-available/fireline      # set server_name and certificate paths
sudo ln -s /etc/nginx/sites-available/fireline /etc/nginx/sites-enabled/fireline
sudo certbot certonly --nginx -d fireline.example.org                             # or your CA
sudo nginx -t && sudo systemctl reload nginx
```

## 5. Configuration reference (production values)

Template files:
- `backend/.env.production.example` (native);
- `deploy/docker/fireline.env.example` (Docker).

| Variable | Production value | Why |
|---|---|---|
| `ALLOWED_ORIGINS` | `https://<your domain>` | Exact origin; also accepted by the refresh Origin check |
| `AUTH_COOKIE_SECURE` | `true` | Refresh cookie only over HTTPS |
| `HSTS_ENABLED` | `true` | Browsers refuse plain HTTP afterwards |
| `EXPOSE_API_DOCS` | `false` | No public OpenAPI UI |
| `LOG_FORMAT` | `json` | Structured logs with request IDs |
| `AUTH_SELF_REGISTRATION` | `false` | Accounts are created by administrators |
| `AUTH_ENGINE_READS_PUBLIC` | `false` | All data requires sign-in |
| `AUTH_SCRYPT_N` | `131072` | OWASP minimum password-hash cost |
| `RATE_LIMIT_PER_MINUTE` | `120` | Per client IP; shared NAT users share the budget |
| `NASA_FIRMS_MAP_KEY` | from secret store | Never commit; never displayed |
| `BACKUP_KEEP_DAYS` / `BACKUP_KEEP_MIN` | `30` / `7` | Backup pruning |

**Check:** after start-up, the **System status** page (platform administrators) shows the security configuration. It warns when docs are exposed, cookies are not secure-only or HSTS is off.

## 6. Verification

Run on the target host (replace the host name):

```bash
curl -fsS https://fireline.example.org/api/health                    # {"status":"healthy","version":"1.0.0-rc.2",...}
curl -fsS https://fireline.example.org/api/health/ready              # {"ready":true,"checks":{...}}  (HTTP 200)
curl -sI  https://fireline.example.org/ | grep -iE 'strict-transport|content-security|x-frame|x-content-type'
curl -sI  https://fireline.example.org/assets/ | grep -i content-security   # headers present on static assets too
curl -s -o /dev/null -w '%{http_code}\n' https://fireline.example.org/api/incidents   # 401 without sign-in
curl -s -o /dev/null -w '%{http_code}\n' https://fireline.example.org/docs            # 404 when EXPOSE_API_DOCS=false
curl -s -o /dev/null -w '%{http_code}\n' -X POST -H 'Origin: https://evil.example' https://fireline.example.org/api/auth/refresh   # 403
```

Then in a browser:
1. Sign in as the super admin.
2. Open **Platform → System status**: all critical checks OK, schema current, security configuration without warnings.
3. Create a test organisation and user, sign in as that user, and check that navigation and permissions match the role.
4. Take a backup (section 7), verify it and restore it **on the staging host**.

## 7. Backup and restore

Details: [BACKUP_AND_RECOVERY.md](BACKUP_AND_RECOVERY.md).

| Task | Native (Linux) | Docker |
|---|---|---|
| Backup (online) | `sudo -u fireline venv/bin/python -m app.platform.cli backup --label manual` | `docker compose --env-file fireline.env exec backend python -m app.platform.cli backup --label manual` |
| Verify | `... cli verify-backup data/backups/<file>.db` | `... exec backend python -m app.platform.cli verify-backup /app/data/backups/<file>.db` |
| Copy off-host | `rsync -a backend/data/backups/ backup-host:/fireline/` | `docker compose cp backend:/app/data/backups ./backups && rsync -a ./backups/ backup-host:/fireline/` |
| Restore | `systemctl stop fireline-backend`, `cli restore <file> --yes`, `systemctl start fireline-backend` | `docker compose stop backend`, `docker compose run --rm --no-deps backend python -m app.platform.cli restore /app/data/backups/<file>.db --yes`, `docker compose start backend` |
| Scheduled | `fireline-backup.timer` | Host cron: `30 2 * * * cd /opt/fireline360/deploy/docker && docker compose --env-file fireline.env exec -T backend python -m app.platform.cli backup --label nightly` |

**Restore safeguards:**
- Restore refuses while the API is listening.
- It takes a safety backup of the current database first.
- It re-applies migrations after restoring.

## 8. Upgrades and rollback

**Upgrade:**
1. Back up with `cli backup --label pre-upgrade`, then verify the backup.
2. Fetch the new release.
3. Rebuild and restart:
   - **Native:** `pip install -r requirements.lock`, `npm ci && npm run build`, `systemctl restart fireline-backend`.
   - **Docker:** `docker compose --env-file fireline.env build && docker compose --env-file fireline.env up -d`.
4. Migrations run automatically at start-up, each preceded by its own backup.
5. Re-run section 6.

**Rollback:**
1. Stop the API.
2. Return to the previous release (git tag or archive; Docker: set `FIRELINE_VERSION` to the previous tag if images were kept).
3. If the new release applied migrations, restore the `pre-upgrade` backup. Migrations are additive, so older code normally runs on a newer schema; restore only if needed.
4. Start the API and re-run section 6.

**Graceful restart:**
- systemd and Docker send SIGTERM, and uvicorn drains requests for up to 20 s (`TimeoutStopSec=30` / `stop_grace_period: 30s`).
- In-flight browser requests are retried by the user. Field-mode updates stay queued and are resent.

## 9. Database strategy

| Option | Suitable for | Status |
|---|---|---|
| SQLite (WAL, foreign keys, busy timeout), single API worker | A controlled single-instance pilot (tens of concurrent users) | **Supported and tested** |
| PostgreSQL (+ PostGIS) | Multiple workers or hosts, high availability, larger organisations | **Not implemented, not tested.** Needed: SQLAlchemy URL support verified end to end, a migration baseline (Alembic) replacing the SQLite-specific migrations, PostgreSQL rules or triggers for audit-log immutability, data copy, `pg_dump`-based backups, connection pooling and a distributed rate limiter. This is a **production blocker** for anything beyond a single-instance pilot |

**No high-availability claim is made for this release.**

## 10. Monitoring and logs

| Signal | Where |
|---|---|
| Liveness / readiness | `/api/health`, `/api/health/ready` (Docker HEALTHCHECK uses readiness) |
| Operational status | Platform → System status (`/api/system/status`, signed in) |
| Logs | `journalctl -u fireline-backend -f` or `docker compose logs -f backend` (JSON lines with `request_id`, `user_id`; no secrets, no query strings) |
| Data feeds | Platform → Data sources; stale feeds raise in-app alerts |
| Audit | Platform → Audit & platform → *Verify integrity* (hash chain) |
| Database | `cli integrity` (integrity check, foreign keys, schema, audit chain) |

There is **no external alerting**: nothing pages anyone. Point your own monitoring at `/api/health/ready` and the JSON logs.

## 11. Troubleshooting

| Symptom | Likely cause | Action |
|---|---|---|
| Sign-in works, then the next page returns you to sign-in | Refresh cookie not sent: HTTPS mismatch with `AUTH_COOKIE_SECURE`, or the SPA and API on different origins | Serve both on one HTTPS origin; check `X-Forwarded-Proto` |
| `403 Cross-origin refresh is not allowed` | `Origin` differs from the host and is not in `ALLOWED_ORIGINS` | Set `ALLOWED_ORIGINS` to the exact browser origin, or ensure the proxy passes `Host` unchanged |
| Readiness 503, `schema` fail | Migration did not complete | Check logs; restore the automatic `pre-mNNN` backup if needed |
| Readiness 503, `disk` fail | Under 500 MiB free | Free space, prune backups (`cli prune-backups`) |
| `nilgiris_model` or `blackout_outputs` warn | Artifacts not copied or not mounted | Copy them (section 2); in Docker check the read-only mounts |
| Map tiles missing | No internet access to tile.openstreetmap.org, or CSP changed | Allow egress; keep the `img-src` entry in the header snippet |
| 429 responses | Rate limit per IP (users behind one NAT) | Raise `RATE_LIMIT_PER_MINUTE` |
| Backend container restarting | Readiness failing at start-up | `docker compose logs backend`; check `fireline.env` and volume permissions (uid 10001) |
