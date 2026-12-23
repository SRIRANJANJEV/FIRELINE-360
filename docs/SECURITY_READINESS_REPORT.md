# Security readiness report (1.0.0-rc.2, 2026-12-23)

**Scope:** a production-focused review of the application, its configuration and its deployment files, done by the development team.

**This is not a penetration test.** No independent penetration test or certification has been performed, and none is claimed. Baseline controls and the rc.1 audit are in [SECURITY.md](SECURITY.md).

## 1. Fixed in this release (verified)

| # | Issue | Fix | Evidence |
|---|---|---|---|
| 1 | `/api/health/ready` was public and returned internal detail (free disk space, model and key presence) | Public readiness returns only check names and ok/warn/fail. Details moved to the authenticated `GET /api/system/status` (`engine.read`) | `test_release_rc2.py::test_public_readiness_has_no_internal_detail`, `::test_system_status_requires_engine_read` |
| 2 | `/api/status/sources` was public (Ollama URL, model state, last errors) | Now requires sign-in | `test_health.py::test_source_status_never_exposes_secrets` (asserts 401 unauthenticated) |
| 3 | Security configuration was not visible to operators | `system/status` adds a `security` block (flags only, never secrets) **only for `platform.admin`**; the System status page warns on unsafe production settings | `::test_security_configuration_only_for_platform_admin` (org admin, analyst, field operator and observer do not receive it) |
| 4 | CSRF on the cookie-authenticated refresh endpoint relied only on SameSite=Strict | Added an `Origin` check: a refresh is rejected (403) unless Origin is absent, equals the API host, or is in `ALLOWED_ORIGINS`. The dev proxy keeps `Host` (`changeOrigin: false`) so local development still works | `::test_refresh_rejects_foreign_origin_and_accepts_own`; browser session restore through the proxy verified |
| 5 | nginx (rc.1 Linux config) set security headers only at server level; nginx does not inherit them into `location /assets/` and `/sw.js`, which set their own headers | Shared snippet `deploy/nginx/fireline-security-headers.conf` included in **every** static location (Linux and Docker configs). The CSP adds `object-src 'none'`, `base-uri 'self'`, `form-action 'self'`, `script-src 'self'` | Config review. **Not executed:** no nginx in the release environment |
| 6 | Report preview risk: rendering server HTML inside the app | The preview uses an `<iframe sandbox="">` (no scripts, opaque origin) with `srcdoc`; the HTML is server-escaped (rc.1 test with a `<script>` payload) | Browser-verified preview |
| 7 | After sign-out, cached API data could be shown to the next user of the same browser | The in-memory request cache is cleared on sign-out and on session loss | Code review; browser sign-out / sign-in as a different role showed only that role's data |
| 8 | A silently expired or revoked session returned to sign-in with no explanation | The app shows "Your session ended"; the offline field queue is kept | Browser test: session revoked server-side → next action → notice shown |
| 9 | Placeholder-only form fields (accessibility, and hidden labels risk mis-entry) | Every control has an accessible name; automated sweep of 24 routes found 0 unlabelled controls | Browser sweep result in [PRODUCT_RELEASE_REPORT.md](PRODUCT_RELEASE_REPORT.md) |

## 2. Controls reviewed and confirmed (no change needed)

| Area | Finding |
|---|---|
| Authentication | scrypt N=2^17 with rehash; lockout; generic errors; rotating opaque refresh tokens with reuse detection (rc.1 tests) |
| Authorisation | Unauthenticated probe of all **107** API operations: 99 return 401. The 8 public ones are health (2) and auth entry points (5; registration disabled by default and approval-gated), plus `/api/status/sources`, now closed (fix 2). Role checks re-tested in the browser and API: observer 403 on audit, status changes and incident creation; field operator 403 on users and 404 on unassigned incidents |
| Organisation isolation | Incidents, resources, assignments, alerts, users and audit are organisation-scoped (rc.1 cross-organisation tests). **Shared engine data is not organisation-isolated:** FIRMS detections, weather, forecasts and BLACKOUT are platform-wide reference data visible to any user with `engine.read`. This is by design and labelled; deploy one instance per data-sharing boundary if that is not acceptable |
| SQL | ORM and bound parameters; no user input in SQL text |
| Exports | Reports are generated server-side from stored records; downloads are audited; `Content-Disposition: attachment` for CSV; HTML reports carry a restrictive CSP and escaped values |
| Secrets | FIRMS key present only in `backend/.env` (git-ignored). Examples carry empty placeholders. `deploy/docker/fireline.env` and `certs/` are git-ignored. Dockerfiles copy no `.env` (`.dockerignore` excludes it). No secrets in logs, the frontend bundle or API responses |
| Logging | JSON logs with request and user IDs; query strings and secrets are not logged |
| Dependencies | rc.1 audit: 0 known advisories (OSV, npm). No new runtime dependencies in rc.2 |
| Containers (static review) | Non-root users (uid 10001; nginx-unprivileged); read-only root filesystems; `cap_drop: ALL`; `no-new-privileges`; API port unpublished; resource limits |

## 3. Remaining risks

| Risk | Severity | Mitigation / recommendation |
|---|---|---|
| No independent penetration test or threat-model review | High (for production) | Commission one before operational use |
| No MFA, SSO or OIDC | High (for production) | Add TOTP or WebAuthn, or an OIDC provider |
| Offline field copy stored unencrypted in browser storage | Medium | Use managed devices; signing out clears it |
| In-process rate limiting (per worker, per IP) | Medium | A distributed limiter is needed with multiple workers; NAT users share a budget |
| `--forwarded-allow-ips '*'` in the container | Low (API port unpublished) | Keep the API off public networks; restrict to the nginx address if networks change |
| CSP keeps `style-src 'unsafe-inline'` (charting and map libraries set inline styles) | Low | Nonce-based styles would need library changes |
| Public liveness and readiness reveal version and check names | Low | Restrict at the proxy if required |
| Audit immutability triggers are SQLite-specific | Medium (when migrating) | PostgreSQL rules are required in the migration (deployment guide, section 9) |

## 4. Untested controls

| Control | Reason |
|---|---|
| nginx configs (Linux and Docker), header inheritance fix, TLS settings | No nginx or Docker in the release environment |
| Docker images: non-root, read-only filesystem, health checks, restart policy, limits | No Docker engine available |
| HSTS and Secure-cookie behaviour over real HTTPS | No domain or certificate |
| Behaviour behind a real reverse proxy or load balancer (forwarded headers, client IPs for rate limiting) | Not deployed |
| Load and concurrency (rate limiting under many users) | Not load-tested |

## 5. External requirements (owner's responsibility)

- A domain, DNS records and TLS certificates; firewall rules (only 80/443 public).
- A secret store for the FIRMS key and any AI keys, plus a key-rotation process.
- Off-host backup storage, plus a restore rehearsal on a staging host.
- An independent penetration test before production; MFA or SSO integration.
- An incident-response and vulnerability-disclosure contact.
- A data-protection assessment for personal data (user accounts, audit IP addresses) under applicable law.
- Monitoring and on-call coverage for `/api/health/ready` and the logs; nothing in FIRELINE 360 pages anyone.
