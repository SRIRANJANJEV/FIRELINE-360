# Release checklist

Tick each item with evidence for every release. Status for **1.0.0-rc.1**: ✅ done · ⚠ partly done (needs a person or an environment not available here) · ❌ not done.

## Build and test

| Item | Status | Evidence / note |
|---|---|---|
| Version set in `backend/app/version.py` and `frontend/package.json` | ✅ | `1.0.0-rc.1` |
| `cd backend; venv\Scripts\python.exe -m pytest -q` | ✅ | 230 passed |
| `cd frontend; npx tsc --noEmit; npm run build` | ✅ | OK |
| Dependency audit: `npm audit`, Python OSV check | ✅ | 0 / 0 |
| Secret scan (FIRMS key and common key patterns outside `backend/.env`) | ✅ | 0 files |
| Database `cli integrity` on the target | ✅ | OK |

## Data safety

| Item | Status | Evidence / note |
|---|---|---|
| Release backup taken and verified | ✅ | `data/backups/fireline_360.20261222T165731Z.release-rc1.db` |
| Restore rehearsed on a copy | ✅ (tests) / ⚠ (staging) | Automated restore test passes; rehearse on a staging host |
| Off-site copy of backups configured | ⚠ | Organisation-specific |

## Deployment

| Item | Status | Evidence / note |
|---|---|---|
| Windows start scripts smoke-tested | ✅ | Health and readiness OK |
| Linux deployment rehearsed end to end | ⚠ | Documented, not executed here |
| Production `.env` reviewed | ⚠ | Per site: `EXPOSE_API_DOCS=false`, `HSTS_ENABLED=true`, `AUTH_COOKIE_SECURE=true`, exact `ALLOWED_ORIGINS`, `LOG_FORMAT=json` |
| First super admin created on the target | ⚠ | Per site |

## Governance

| Item | Status | Evidence / note |
|---|---|---|
| Release notes and changelog updated | ✅ | |
| Limitations communicated to pilot users | ⚠ | Share [LIMITATIONS.md](LIMITATIONS.md) |
| Git candidate files inspected (no secrets, no large or binary data) | ✅ | Dry run: see the final report |
| Repository initialised, tagged, pushed | ❌ | Not a git repository; never push without explicit authorisation |
