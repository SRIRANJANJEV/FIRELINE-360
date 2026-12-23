# API conventions

- **Authentication.** Send `Authorization: Bearer <access token>`. A missing, invalid, expired or revoked token returns 401 with `WWW-Authenticate: Bearer`; a missing permission returns 403. Objects of another organisation return 404. Details: [IDENTITY_AND_ACCESS.md](IDENTITY_AND_ACCESS.md).
- **Prefix.** Everything lives under `/api` (`settings.api_prefix`). `/health` is also served without the prefix, for liveness probes.
- **Resources.** Plural nouns: `/incidents`, `/incidents/{id}`. Actions on a resource are sub-resources using **POST**, such as `/incidents/{id}/status` and `/incidents/{id}/notes`. This avoids PATCH and DELETE, which CORS does not allow and which are not needed.
- **Status codes:**

  | Code | Meaning |
  |---|---|
  | 200 | Read or update succeeded |
  | 201 | Created |
  | 400 | Bad parameter |
  | 401 | Not authenticated or session invalid |
  | 403 | Permission missing, or writes disabled |
  | 423 | Account temporarily locked |
  | 404 | Not found |
  | 409 | Invalid state transition |
  | 422 | Validation error (pydantic) |
  | 429 | Rate limited |
  | 500 | Server error (never contains secrets) |

- **Errors.** FastAPI's standard body, `{"detail": <string or validation list>}`. Kept for compatibility with every existing client.
- **Validation.** Every request body has a pydantic schema (`app/platform/schemas.py`, `app/schemas/*`) with explicit bounds, such as latitude in [−90, 90] and string lengths.
- **Time.** UTC only. Responses use ISO-8601 with `Z` (`2026-12-22T15:47:39Z`); the database stores naive UTC. New code uses `app.platform.timeutil.utcnow()`.
- **Correlation.** Clients may send `X-Request-ID` (`[A-Za-z0-9._-]{1,64}`), otherwise the server generates one. It is echoed on every response, along with `X-Response-Time-ms`, and stored on audit rows.
- **Provenance.** Model outputs state:
  - their quantity, such as `satellite_thermal_detection_probability`;
  - the model version;
  - whether they are observation, prediction, simulation or ground truth (BLACKOUT returns these under separate keys).

  Assumed or what-if results are labelled as such in the payload.
- **Secrets.** Never returned, logged or stored in audit details (`services._scrub` redacts keys containing password, api_key, map_key, token or secret).
- **Versioning.** Additive changes only within `/api`. A breaking change will introduce `/api/v2/...` alongside the old path.
- **Pagination.** `limit` query parameter with a server-side maximum; newest first.
