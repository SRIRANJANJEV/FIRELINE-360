# Security

FIRELINE 360 has **not** been independently penetration-tested or certified. This document records the controls, the audit performed for 1.0.0-rc.1 (2026-12-22), and the residual risks.

**1.0.0-rc.2 review:** see [SECURITY_READINESS_REPORT.md](SECURITY_READINESS_REPORT.md) (fixed issues, remaining risks, untested controls, external requirements).

**Reporting a vulnerability.** Contact the project maintainers privately. Do not open public issues containing exploit details or credentials.

## Controls

| Area | Control | Verified by |
|---|---|---|
| Authentication | scrypt N=2^17, r=8, p=1 (OWASP minimum), per-user salt, constant-time compare. Older hashes are upgraded at the next login. Password policy: ≥ 12 characters, 3 character classes | `test_security.py`, `test_hardening.py` |
| Sessions | Opaque 256-bit tokens, stored as SHA-256 only. Access token 15 min (memory only). Refresh token 7 days in an httpOnly, SameSite=Strict cookie scoped to `/api/auth`, rotated on use. Reuse revokes the session. Logout, deactivation, role change, password change and organisation suspension revoke sessions | 31 security tests |
| Brute force | Generic login errors, comparable timing for unknown accounts, 10 logins/min per IP, account lockout after 5 failures (15 min) | Tests |
| Authorisation | 5 roles, 25 permissions, enforced server-side on every route. Organisation isolation returns 404. No self-escalation | Cross-organisation and escalation tests |
| Input validation | Pydantic schemas with bounds on every body. Sensor ingestion validates units, ranges and time | Tests |
| SQL injection | ORM / bound parameters throughout. The only interpolated SQL uses fixed table and column names from metadata or code constants, never user input | Code audit |
| XSS | React escaping. No `dangerouslySetInnerHTML`. The one Leaflet HTML snippet escapes its label. HTML reports escape every value (tested with a `<script>` payload) and carry a restrictive CSP | Test + audit |
| Security headers | `X-Content-Type-Options`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `Permissions-Policy`, `COOP`, and a CSP on API responses (`default-src 'none'`). Optional HSTS. `Cache-Control: no-store` on auth and user responses. nginx adds a CSP for the SPA | `test_hardening.py` |
| CORS | Exact origin list, credentials disabled, GET/POST only. Production must be same-origin (nginx) | Configuration |
| Secrets | Loaded only from `backend/.env` or the environment. `.env` is git-ignored, examples hold empty placeholders. FIRMS key redacted in client errors. No secrets in logs, audit details (redacted), frontend bundle or docs. Scan: **0 files** contain the FIRMS key outside `backend/.env` | Scan 2026-12-22 |
| File uploads | **None exist**. Evidence is stored as references, so there is no upload attack surface | Code audit |
| Rate limiting | Global 60 requests/min per IP by default (`RATE_LIMIT_PER_MINUTE`), login 10/min | Configuration |
| Errors | Global handler returns a generic 500 with the request ID; the traceback goes only to the server log | Test |
| Audit | Append-only (SQLite triggers), SHA-256 hash chain, attributable (user, organisation, IP, request ID, outcome) | Tests incl. tampering detection |
| Integrity | `PRAGMA foreign_keys=ON` (0 existing violations), `cli integrity` | Tests |

## Dependency audit (2026-12-22)

| Ecosystem | Method | Result |
|---|---|---|
| Python (48 installed packages) | OSV.dev query for exact versions | **0 known advisories** |
| npm, production dependencies | `npm audit --omit=dev` | **0** |
| npm, dev dependencies | `npm audit` | **Fixed:** vite 4 (critical, dev-server file access) and esbuild (moderate). Upgraded to vite 8.4.5 and @vitejs/plugin-react 6.4.0; build and type check verified; now 0 |

Re-run before each release:
- `cd frontend; npm audit`
- Python: query OSV with `pip freeze`, or use `pip-audit` if available.

## Fixed in this release

1. **Password hashing cost** raised from N=2^14 to N=2^17, with transparent rehash on login.
2. **Missing security headers** and CSP added.
3. **API docs** can be disabled in production.
4. **Unhandled errors** now return a generic body with the request ID.
5. **Vulnerable dev tooling** (vite, esbuild) upgraded.
6. **Foreign keys** now enforced; SQLite busy timeout added.
7. **Unescaped label** in one map marker now escaped (defence in depth; its source was a server-generated ID).

## Residual risks and recommendations before wider deployment

| Risk | Status / recommendation |
|---|---|
| Independent testing | No penetration test or threat model review yet; recommended before any operational use |
| Multi-factor authentication | None; no SSO/OIDC |
| CSRF | No CSRF token; relies on a SameSite=Strict, path-scoped refresh cookie plus bearer tokens for everything else |
| Offline field copy | Stored unencrypted in browser storage; avoid shared devices (cleared on sign-out) |
| Rate limiting | In-process (single worker); no distributed limiter |
| `/api/status/sources` | Public; it reveals non-secret configuration (Ollama URL, model status). Restrict at the proxy if needed |
| Audit immutability on PostgreSQL | The triggers are SQLite-specific; PostgreSQL would need equivalent rules |
