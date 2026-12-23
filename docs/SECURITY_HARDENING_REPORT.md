# Security hardening report (1.1.0-rc.1, 2026-12-23)

**No independent penetration test was performed and MFA is not implemented.**

Earlier controls and audits: [SECURITY.md](SECURITY.md), [SECURITY_READINESS_REPORT.md](SECURITY_READINESS_REPORT.md), [PRODUCTION_SECURITY_CHECKLIST.md](PRODUCTION_SECURITY_CHECKLIST.md) (it contains the MFA plan and the pen-test checklist).

## 1. Implemented this round (with tests)

| Control | Detail | Evidence |
|---|---|---|
| File-permission self-check | Reads ACLs (Windows, via `icacls`, read-only) or modes (POSIX) of the database, its folder, backups and `.env`. Non-critical readiness check visible only in the authenticated `/api/system/status`: **not** on the public readiness endpoint, which would advertise a weakness. Platform admins see the findings and the remediation on System status | `test_file_permission_check_private_and_backup_signing` |
| Owner-only backups (POSIX) | Backup folder 700, backup files and manifests 600 (they contain password hashes and the audit log). No-op on Windows | Code (`app/core/filesecurity.py`); POSIX not executed here |
| Signed backup manifests (optional) | With `BACKUP_SIGNING_KEY`, manifests carry an HMAC-SHA256 that `verify-backup` checks. Defeats an attacker who replaces a backup and recomputes its checksum | Same test: tampered manifest rejected; unsigned manifest rejected while a key is set |
| Atomic idempotency (field sync) | Unique index (incident, client_ref) plus `INSERT … ON CONFLICT DO NOTHING`; no duplicate timeline or audit entries under concurrent retries | `test_concurrency_fixes.py`; harness: 200 concurrent writes with 50 duplicates → 150 stored |
| Race-free preference creation | Removes a 500 (information leak plus availability) under concurrent first requests | Same |
| Provider error classification | No hammering of a provider with a bad key (permanent errors stop immediately); `Retry-After` respected | `test_provider_reliability.py` (6 tests) |
| Field verification is human-only | Verdicts need `incidents.confirm` and a written basis; FIELD VERIFIED needs field evidence; satellite or model evidence never counts; organisation isolation (404); field operators only on assigned incidents; audited | `test_verification.py` (6 tests) |

## 2. Re-verified

| Area | Result |
|---|---|
| Authentication, sessions, RBAC, organisation isolation, CSRF Origin check, CORS, headers, rate limiting | Full suite **256 passed**; deployment smoke test 18/18 and 16/16 |
| Dependencies | npm 0 vulnerabilities, OSV 0 advisories (re-checked 2026-12-23; no new dependencies this round) |
| Secrets in logs | 0 occurrences in 831 JSON log lines under load (harness) |
| SQL injection | ORM and bound parameters; the new `insert_ignore` uses SQLAlchemy constructs (no string SQL with user input) |
| File uploads | None exist (evidence is referenced, not uploaded) |

## 3. Secret exposure found and handled

**What was found.** A draft `docs/SECURITY_HARDENING_REPORT.md` written by another contributor at 17:01 contained the live `NASA_FIRMS_MAP_KEY` in plain text.

**What was done.** The key was **redacted** and the draft archived. A scan of all text files outside `backend/.env` now finds it nowhere.

**Owner action.**
1. **Rotate the FIRMS key** at NASA FIRMS if the file was copied, synced or shared.
2. Update `backend/.env`.

The project is not a git repository, so the key is in no commit history.

## 4. Prepared, not executed (needs privileges or external authorisation)

| Item | Exact steps |
|---|---|
| Windows ACL on database, backups and `.env` | Review the report: `powershell -ExecutionPolicy Bypass -File scripts\harden_permissions.ps1`. Then apply: `... -Apply`. Then the System status "File permissions" check turns OK |
| Enable backup signing | Generate a secret (e.g. `python -c "import secrets;print(secrets.token_urlsafe(32))"`), put `BACKUP_SIGNING_KEY=` in `backend/.env` (never in git), restart, take a new backup |
| Key rotation | NASA FIRMS → request a new MAP_KEY → `backend/.env` → restart → Data sources → *Pull now* |
| TLS, HSTS, Secure cookie in production | [REAL_WORLD_PILOT_DEPLOYMENT_GUIDE.md](REAL_WORLD_PILOT_DEPLOYMENT_GUIDE.md) §4 |
| Penetration test and MFA | Plans in PRODUCTION_SECURITY_CHECKLIST §H and §I |

## 5. Residual risks

| Risk | Severity |
|---|---|
| No penetration test | High (production) |
| No MFA | High (production) |
| Windows ACL exposure until the owner applies the script | High (this machine) |
| Unencrypted offline field copy in browser storage | Medium |
| In-process rate limit | Medium |
| `style-src 'unsafe-inline'` in the CSP | Low |
