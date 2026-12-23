# Real-world pilot deployment guide (1.1.0-rc.1)

**Scope:** a **controlled pilot**: one organisation or a few, a small number of trained users, a single server, SQLite, with official channels remaining authoritative.

Details referenced below:
- [PRODUCTION_DEPLOYMENT_GUIDE.md](PRODUCTION_DEPLOYMENT_GUIDE.md) (full procedures);
- [OPERATIONS_RUNBOOK.md](OPERATIONS_RUNBOOK.md);
- [DISASTER_RECOVERY_PLAN.md](DISASTER_RECOVERY_PLAN.md).

**Execution status of the options:**

| Option | Status |
|---|---|
| A. Windows single machine (native) | **Tested locally** (scripts, production-like harness 34/34) |
| B. Linux native (systemd + nginx, `deploy/linux/install.sh`) | Written and syntax-checked; **never run on a Linux host** |
| C. Docker Compose (`deploy/docker`) | Written and statically checked; **never built or run** (no Docker here) |
| PostgreSQL | **Not implemented.** SQLite only; see [REAL_WORLD_READINESS_AUDIT.md](REAL_WORLD_READINESS_AUDIT.md) §2 item 10 |

## 1. Before you start (pilot owner)

1. Named service owner, an administrator, and a security contact (runbook §7).
2. Written agreement with the participating forest/disaster authority: FIRELINE 360 is decision support; official warnings and dispatch stay authoritative.
3. Rotate the NASA FIRMS key if earlier draft documents were shared ([SECURITY_HARDENING_REPORT.md](SECURITY_HARDENING_REPORT.md) §3).
4. Decide where off-host backups go.

## 2. Option A: Windows single machine (fastest pilot start)

```powershell
cd E:\FIRELINE-360
powershell -ExecutionPolicy Bypass -File scripts\harden_permissions.ps1          # review the report
powershell -ExecutionPolicy Bypass -File scripts\harden_permissions.ps1 -Apply   # restrict data, backups, .env
powershell -ExecutionPolicy Bypass -File scripts\start_fireline.ps1
cd backend
venv\Scripts\python.exe -m app.platform.cli create-superadmin --email you@org --name "Your Name"
powershell -ExecutionPolicy Bypass -File ..\scripts\register_backup_task.ps1     # nightly verified backup
powershell -ExecutionPolicy Bypass -File ..\scripts\verify_install.ps1
```

**Limitations of option A:**
- Users reach it over the LAN only.
- There is no TLS unless you put a reverse proxy in front.
- The machine must stay on.

Suitable for a supervised pilot in one control room.

## 3. Options B and C: Linux server (recommended for multi-site pilots)

Follow PRODUCTION_DEPLOYMENT_GUIDE §3 (Docker) or §4 (native: `sudo DOMAIN=<domain> deploy/linux/install.sh`). **Rehearse first** on a disposable VM using RC3_DEPLOYMENT_VERIFICATION §5. The first real run of these scripts is still ahead.

## 4. HTTPS, cookies, CORS (Linux)

| Setting | Value |
|---|---|
| DNS | A/AAAA record → server |
| TLS | Let's Encrypt (certbot) or the organisation's CA; nginx config in `deploy/linux` or `deploy/docker/nginx-tls.conf` |
| `.env` | `AUTH_COOKIE_SECURE=true`, `HSTS_ENABLED=true`, `ALLOWED_ORIGINS=https://<domain>`, `EXPOSE_API_DOCS=false`, `LOG_FORMAT=json`, optional `BACKUP_SIGNING_KEY` |
| Check | `deploy/linux/smoke_test.sh https://<domain> --tls --behind-nginx` must report 0 failures; the System status security panel must show no warnings |

## 5. Data sources

| Source | Setup | Behaviour on failure |
|---|---|---|
| NASA FIRMS (VIIRS NOAA-20/21, MODIS) | `NASA_FIRMS_MAP_KEY` in `.env`; scheduled pull (`fireline-ingest.timer`, or Windows Task Scheduler with `cli pull nasa_firms_nrt`) | Retries with backoff; respects `Retry-After`; a bad key is **not** retried; failures shown on Data sources and System status; nothing fabricated |
| Open-Meteo | No key | Same; stale data labelled *Stale* with its age |

## 6. Schema migrations at start-up

The app applies pending migrations automatically, with an automatic backup before each one (`data/backups/*pre-mNNN*`). 1.1.0-rc.1 adds:
- **v7:** field verification columns;
- **v8:** a unique index for offline idempotency.

Both are additive. Before upgrading, take a manual backup: `cli backup --label pre-1.1.0`.

## 7. Go-live checklist

- [ ] Permissions restricted (System status → File permissions **OK**).
- [ ] Super admin created; organisation(s) and users invited (activation codes delivered out-of-band).
- [ ] Backup scheduled and `cli backup-status` exit 0; off-host copy configured.
- [ ] FIRMS pull succeeds; Data sources fresh.
- [ ] Field operators trained with [FIELD_OPERATOR_GUIDE.md](FIELD_OPERATOR_GUIDE.md).
- [ ] Pilot measurement plan agreed ([PILOT_VALIDATION_PLAN.md](PILOT_VALIDATION_PLAN.md)).
- [ ] Restore drill done on a copy.
