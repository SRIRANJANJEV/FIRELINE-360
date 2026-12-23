# Production security checklist

Tick each item with evidence before a deployment serves real users. Status at 2026-12-23:
- ✅ verified locally (test or measurement);
- ⚠ implemented, but needs the target environment to verify;
- ❌ not implemented / not done;
- ☐ owner action.

**No penetration test has been performed and MFA is not implemented.** Neither is claimed.

## A. Authentication and sessions

| Item | Status | Evidence |
|---|---|---|
| Passwords hashed with scrypt N=2^17, rehash on login | ✅ | `test_hardening.py` |
| Password policy (≥ 12 characters, 3 classes), lockout after 5 failures (15 min) | ✅ | `test_security.py` |
| Generic login errors; unknown accounts timing-comparable | ✅ | `test_security.py` |
| Access token 15 min, memory only; refresh token in an httpOnly, SameSite=Strict cookie scoped to `/api/auth`, rotated, with reuse detection | ✅ | `test_security.py` |
| Cookie `Secure` and HSTS when the production settings are on | ✅ app behaviour / ⚠ real HTTPS | `test_production_https_settings_take_effect` |
| Refresh rejects foreign `Origin` (CSRF defence in depth) | ✅ | `test_refresh_rejects_foreign_origin_and_accepts_own`; smoke test |
| Session revocation (logout, deactivation, role change, password change, organisation suspension) | ✅ | rc.1 tests; browser test of server-side revocation (rc.2) |
| Self-registration disabled; engine reads require sign-in | ✅ defaults | Settings; unauthenticated probe |
| **MFA** | ❌ | See section H |

## B. Authorisation and isolation

| Item | Status | Evidence |
|---|---|---|
| 99 of 107 API operations reject unauthenticated calls; the 8 public ones are health (2) and auth entry points (5), plus `status/sources`, which now needs sign-in | ✅ | rc.2 probe; smoke test |
| Role permissions enforced server-side | ✅ | `test_security.py`, `test_platform.py`; API checks for observer and field operator (rc.2) |
| Organisation isolation (404 outside organisation) for incidents, resources, assignments, alerts, users, audit | ✅ | Cross-organisation tests |
| Shared engine data (FIRMS, weather, forecasts, BLACKOUT) is platform-wide by design | Documented | One instance per data-sharing boundary if not acceptable |

## C. Transport, browser and API surface

| Item | Status | Evidence |
|---|---|---|
| HTTPS only, HTTP → HTTPS redirect, TLS 1.2/1.3 | ⚠ | nginx configs; `smoke_test.sh --tls` on the target |
| Security headers on API responses | ✅ | Smoke test |
| Security headers on **static** responses, including `/assets/` and `/sw.js` | ⚠ | Snippet in every location; `smoke_test.sh --behind-nginx` on the target |
| CORS: exact origins, credentials off, foreign preflight gets no ACAO header | ✅ | Smoke test |
| API docs disabled in production | ✅ | Smoke test (production settings) |
| Generic 500 responses with request ID | ✅ | `test_hardening.py` |
| Rate limiting (per IP, per worker) | ✅ in-process / ⚠ multi-worker | Documented limit |

## D. Secrets and configuration

| Item | Status | Evidence |
|---|---|---|
| Secrets only in `.env` / `fireline.env`, git-ignored; examples empty | ✅ | Git dry-run scan: key in 0 candidate files |
| No secrets in images | ✅ emulated / ⚠ real image | `.dockerignore` emulation; on the target run `docker history --no-trunc` |
| No secrets in logs | ✅ | Harness: 0 password, 0 key, 0 bearer occurrences in 122 JSON log lines |
| No secrets in the frontend bundle | ✅ | Key in 0 `dist` files |
| `.env` and the data directory readable only by the service account | ❌ on this Windows machine (Authenticated Users: Modify) / ⚠ Linux | `scripts\harden_permissions.ps1` (report shows the issue; apply is the owner's decision). Linux: `install.sh` sets `chmod 600 .env`, `700 data/`; systemd `ProtectSystem=strict` |
| Secret rotation procedure | ✅ documented | Runbook §6 |

## E. Data protection

| Item | Status | Evidence |
|---|---|---|
| Audit log append-only (triggers) and hash-chained | ✅ | Tests; `cli verify-audit` |
| Database integrity checks | ✅ | `cli integrity` |
| Backups verified (checksum, integrity, foreign keys, audit chain); tampering detected | ✅ | Harness |
| Off-host backup copies | ☐ | Owner |
| Retention policy applied | ☐ | `cli retention --apply` (dry run first) |
| Offline field copy contains no tokens or passwords | ✅ | Code review of `field/store.ts` |
| Offline field copy is unencrypted in browser storage | ❌ (risk accepted for pilot) | Use managed devices; sign-out clears it |
| Database permissions (PostgreSQL roles) | n/a (SQLite) | Required in the PostgreSQL migration |

## F. Dependencies and supply chain

| Item | Status | Evidence |
|---|---|---|
| npm audit | ✅ 0 vulnerabilities (169 packages), 2026-12-23 | |
| Python advisories (OSV) | ✅ 0 for 48 pinned packages, 2026-12-23 | |
| Pinned versions (`requirements.lock`, `package-lock.json`) | ✅ | |
| Base images pinned by digest | ❌ (tags only) | Pin `python:3.13-slim`, `node:22-alpine`, `nginx-unprivileged:1.27-alpine` by digest after the first verified build |
| Re-audit monthly | ☐ | Runbook §3 |

## G. Operations

| Item | Status |
|---|---|
| Readiness monitored externally; backup status monitored | ☐ (runbook §1) |
| Logs retained and access-controlled | ☐ |
| Incident response contacts filled in (runbook §7) | ☐ |
| Restore drill done on staging | ☐ |

## H. MFA implementation plan (not implemented)

**Goal:** a second factor for every account, mandatory for `super_admin` and `org_admin`, optional then mandatory for others.

| Step | Design |
|---|---|
| 1. Factor | TOTP (RFC 6238, 30 s, SHA-1, 6 digits; works offline with standard authenticator apps). WebAuthn/passkeys as phase 2 |
| 2. Data model | Migration v7: `user_mfa` (user_id, type, secret encrypted with a server key from the environment (`MFA_ENCRYPTION_KEY`), created_at, last_used_step) and `user_recovery_codes` (hashed, single use). Additive, with a pre-migration backup like the others |
| 3. Enrolment | `POST /api/auth/mfa/totp/setup` returns the otpauth URI/QR (shown once); `POST .../confirm` with a valid code activates it and returns 10 recovery codes (shown once, stored hashed). All audited |
| 4. Login | Password OK → if MFA is enabled, return `mfa_required` with a short-lived (5 min), single-use challenge token instead of a session. `POST /api/auth/mfa/verify` (challenge + code) → normal session. The code is rate-limited and counts towards lockout; replay is prevented via `last_used_step` |
| 5. Policy | Organisation setting `mfa_required_roles`; admins cannot opt out; a grace period for enrolment on next login |
| 6. Recovery | Recovery code, or an admin reset (audited, requires the admin's own MFA, notifies the user in-app) |
| 7. Sessions | Enabling or disabling MFA or using a recovery code revokes the other sessions |
| 8. UI | Account → Security: enrol, QR, verify, recovery codes, disable (requires password + code); login second step |
| 9. Tests | Enrolment, wrong code, replay, lockout, recovery single use, policy enforcement per role, cross-organisation, audit entries |
| 10. Alternative | OIDC/SAML SSO with the organisation's identity provider enforcing MFA. Preferred for large organisations; needs per-organisation IdP configuration |

**Estimated effort:** about 1–2 developer weeks plus review. Dependency: a vetted TOTP library (e.g. `pyotp`), or about 40 lines implemented against RFC 6238 test vectors.

## I. Independent penetration-test checklist (for the testers' scope)

**Scope:** the staging deployment (same build and configuration as production), with test accounts for each role in two organisations, and source code access (grey box).

| Area | Tests |
|---|---|
| Authentication | Brute force and lockout bypass (IP rotation, username variants, case); timing-based user enumeration; password reset and activation token guessing, reuse, expiry; session fixation |
| Sessions | Refresh-token theft and reuse detection; cookie attributes; CSRF on every state-changing endpoint (Origin/Referer, SameSite bypass, content-type tricks); token leakage via referrer or logs |
| Authorisation | Vertical escalation (observer → admin actions); horizontal / IDOR on every `{id}` route across organisations (incidents, resources, assignments, alerts, users, audit, reports); role change race conditions; field-operator assignment scoping |
| Input handling | SQL injection (ORM bypass spots: search, sort, filters); stored XSS in incident titles, notes, evidence references, resource names, alert text, reports (HTML export and preview iframe); CSV formula injection in exports; header injection via `X-Request-ID` |
| API surface | Unauthenticated endpoint enumeration; verbose errors; OpenAPI exposure; HTTP method tampering; mass assignment (extra JSON fields); oversize bodies; rate limiting |
| Business logic | Confirming incidents without `incidents.confirm`; bypassing the required basis; assignment state machine skips; idempotency key (`client_ref`) collisions across users; `expected_status` conflict bypass |
| Frontend | CSP effectiveness; service worker cache poisoning; offline storage contents on shared devices; clickjacking |
| Infrastructure | TLS configuration (protocols, ciphers, HSTS); nginx misconfiguration (path traversal, alias, header inheritance); container escape surface (non-root, read-only, capabilities); exposed ports (8000 must be closed); secrets in images, environment and logs |
| Data | Backup file exposure; audit tamper detection; retention correctness |

**Deliverables expected from the testers:** findings with CVSS, reproduction steps, and retest after fixes.
