# Identity, access control, organisations and incidents

Status as of 2026-12-22 (platform v2.0.0, schema v4). Role-based access is enforced by the API. This is not a certified security product and has not been independently penetration-tested.

## 1. Authentication

| Aspect | Design |
|---|---|
| Passwords | scrypt (N=2^14, r=8, p=1, 16-byte salt, 32-byte key) from the Python standard library. Format `scrypt$n$r$p$salt$hash`. Constant-time comparison. Policy: ≥ 12 characters, three of four character classes, must not contain the email name. Plaintext is never stored, logged or returned |
| Sessions | Opaque random 256-bit tokens. Only SHA-256 digests are stored in `auth_sessions`. **No signing secret exists**, so none can be hard-coded or leaked |
| Access token | Bearer, 15 min (`AUTH_ACCESS_TTL_MINUTES`). Kept in browser memory only |
| Refresh token | 7 days (`AUTH_REFRESH_TTL_DAYS`). httpOnly, SameSite=Strict cookie scoped to `/api/auth` (`Secure` when `AUTH_COOKIE_SECURE=true`). **Rotated on every refresh**; reusing an old refresh token revokes the whole session |
| Logout | Revokes the session server-side and clears the cookie |
| Failure protection | Generic error for unknown account, wrong password or inactive account. Unknown accounts take comparable time. Per-IP rate limit on `/auth/login` (`AUTH_LOGIN_RATE_LIMIT`). Account lockout after 5 failures for 15 minutes (HTTP 423) |
| Activation | An administrator creates a **pending** user. A single-use activation code (72 h) is returned once and delivered out of band. The user sets their own password at `/activate` |
| Password reset | An administrator issues a single-use reset code (2 h) at `/reset-password`. `/auth/forgot` only records the request for administrators, because no email service is configured. Reset and password change revoke other sessions |
| Self-registration | Off by default (`AUTH_SELF_REGISTRATION`). When on, it creates a **pending observer** that an administrator must activate. The response is identical whether or not the account exists |
| Deactivation | Immediately revokes all sessions. Organisation suspension blocks every member's tokens and logins |
| Bootstrap | `venv\Scripts\python.exe -m app.platform.cli create-superadmin --email … --name …` prompts for the password. Nothing is hard-coded |

## 2. Roles and permission matrix

Backend source of truth: `app/platform/rbac.py` (also served at `GET /api/roles`).

| Permission | Super admin | Org admin | Analyst | Field operator | Observer |
|---|---|---|---|---|---|
| platform.admin, orgs.read_all, orgs.manage, audit.verify | ● | | | | |
| org.settings, users.read, users.manage, audit.read | ● | ● | | | |
| engine.read (monitoring, forecasts, simulation, reports) | ● | ● | ● | ● | ● |
| assistant.use | ● | ● | ● | ● | |
| incidents.read_all | ● | ● | ● | | ● |
| incidents.read_assigned | ● | ● | | ● | |
| incidents.create | ● | ● | ● | ● | |
| incidents.triage | ● | ● | ● | | |
| incidents.confirm, incidents.resolve, incidents.assign | ● | ● | | | |
| incidents.respond (active response ↔ monitoring) | ● | ● | | ● (assigned only) | |
| incidents.note (notes, field observations, evidence) | ● | ● | ● | ● (own/assigned only) | |
| resources.assign | ● | ● | | ● (assigned only) | |

**Escalation rules:**
- Nobody can grant a role above their own. Only super admins grant super admin.
- Nobody can change their own role or status.
- Org admins cannot manage users of equal or higher rank.
- A role change revokes the user's sessions.

## 3. Organisation isolation

**Who sees what:**
- **Users, incidents and audit rows** are filtered to the caller's organisation.
- **Field operators** see only incidents assigned to them or created by them.
- **Super admins** see across organisations.

**Rules:**
- Objects outside the caller's scope return **404**, never 403, so their IDs cannot be enumerated.
- Incidents can be assigned only to active users of the incident's organisation.

## 4. Incident lifecycle

```
draft → reported → under_investigation → confirmed → active_response ⇄ monitoring → resolved → archived
          └──────────────┴─→ resolved (false alarm)        resolved → monitoring (reopen)      draft → archived
```

| Rule | Detail |
|---|---|
| Who may move it | Every transition requires a specific permission (section 2) |
| Confirmation | Needs `incidents.confirm` **and** a note stating the basis. `confirmed_by` and `confirmed_at` are recorded |
| Automated sources | Satellite detections (`satellite_detection`) and model outputs (`engine_alert`, `model_output` evidence) never confirm or create incidents automatically. They can be recorded as the incident source or attached as **evidence**, which does not change the status. A test asserts that only `services.change_status` can set the confirmation fields |
| Recorded fields | Public ID `INC-YYYY-NNNNNN`, location name, coordinates, detection source and reference, observation time (separate from creation time), severity assessment, assigned organisation, responsible operator, notes and field observations, evidence references, resource updates, append-only timeline (`incident_events`) |

## 5. Audit trail

**Events recorded:**

| Area | Events |
|---|---|
| Authentication | Login success and failure, lockout, refresh, refresh-token reuse, logout, password change, activation, reset, reset request |
| Access | Permission denials |
| User administration | Create, role, status, reset and activation codes |
| Organisations | Create, update, status |
| Incidents | Create, status, notes and observations, evidence, assignment |
| Resources | Resource assignments |
| Reports | Report generation (`/api/reports/*`) |
| Administration | Super admin bootstrap |

**Each row records:**
- actor and actor user ID;
- organisation, IP and request ID;
- outcome (success / failure / denied);
- details, with secret-looking keys redacted.

**Protection:**
- No API can modify or delete audit rows.
- SQLite triggers abort any UPDATE or DELETE on `audit_log`.
- Every row is SHA-256 hash-chained to the previous one. `GET /api/audit/verify` (super admin) or `python -m app.platform.cli verify-audit` detects edits made by someone who bypasses the triggers with direct file access.
- **Limitation:** the chain does not stop an attacker with file access from rewriting the entire chain. Off-host log shipping is recommended for production.

## 6. API

| Area | Endpoints |
|---|---|
| Auth | `POST /api/auth/login`, `/refresh`, `/logout`, `/register`, `/activate`, `/reset`, `/forgot` |
| Account | `GET /api/auth/me`; `POST /api/auth/me/profile`, `/me/password`; `GET /api/auth/me/sessions`; `POST /api/auth/me/sessions/{id}/revoke` |
| Organisations | `GET/POST /api/orgs`; `GET/POST /api/orgs/{id}`; `POST /api/orgs/{id}/status` |
| Users | `GET/POST /api/users`; `GET /api/users/{id}` (with activity); `POST /api/users/{id}/role`, `/status`, `/reset-token` |
| Roles | `GET /api/roles` |
| Audit | `GET /api/audit`, `GET /api/audit/verify` |
| Incidents | `GET/POST /api/incidents`; `GET /api/incidents/{id}`; `POST /api/incidents/{id}/status`, `/notes`, `/evidence`, `/assign`, `/resources`; `GET /api/incidents/meta/lifecycle` |
| Platform | `GET /api/platform/info`, `/platform/engines`, `/platform/config` (super admin) |
| Existing engine endpoints | Unchanged paths and responses; now require `engine.read` (assistant: `assistant.use`). `/health` and `/status/sources` stay public |

## 7. Known limitations

- No email or SMS delivery: activation and reset codes are handed over out of band by an administrator.
- No MFA, SSO or OIDC yet.
- No CSRF token. The refresh cookie is SameSite=Strict and path-scoped, and every other call needs the in-memory bearer token.
- Rate limiting is in-process (per server instance).
- The engine-read guard covers whole routers; there is no per-organisation filtering of engine data (FIRMS, forecasts and BLACKOUT outputs are not organisation-owned).
- SQLite triggers protect the audit table only on SQLite. PostgreSQL needs equivalent rules or grants at migration time.
- The audit hash chain is tamper-evident, not tamper-proof.
