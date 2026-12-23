# System Health dashboard

**Where:**
- Navigation: **Platform → System health** (`/system-health`).
- API: `GET /api/system/health-dashboard?refresh=true|false` (needs `engine.read`).
- Implementation: `backend/app/operations/system_health.py`.

The existing **System status** page stays: it shows configuration and security for administrators. The Command overview "System" tile now links to System health.

## Status rules

| Status | Meaning |
|---|---|
| HEALTHY | A real check succeeded: a query ran, a provider returned valid data, or the model produced output |
| DEGRADED | Working with a problem: slow (> 5 s), stale data, partial results, missing model, or no verified backup |
| UNAVAILABLE | The check failed |
| UNKNOWN | Nothing could be checked (not configured, never run) |

**A configuration value alone never yields HEALTHY.**

**Overall status:**
- UNAVAILABLE if the application, database or authentication is unavailable;
- DEGRADED if any component is not HEALTHY;
- otherwise HEALTHY.

## Components and checks

| Component | Check |
|---|---|
| Application / backend | The API answered this request (version, process id) |
| Frontend | The page rendered; its build version is compared with the API version (a mismatch shows DEGRADED) |
| Database | `SELECT 1` timing; schema version vs expected; read-only `PRAGMA quick_check` (cached 30 min, never repairs); file size; WAL size and journal mode |
| Authentication | The request was authenticated with a server-side session; user and active-session counts are readable |
| ML inference | Artifact present and loaded, schema compatible, gate passed, one inference produced; last successful prediction |
| BLACKOUT engine | Competition inputs readable and stored evaluation outputs parse |
| NASA FIRMS | Live call to NASA's `mapkey_status` endpoint. It proves reachability and that the key is accepted, and reports quota used/limit **without spending area-API transactions**. Also shown: the last successful and failed ingestion, records fetched/new/duplicate, runs and failures in 24 h, data freshness, last error, configured sources, latest satellite acquisition, stored observations per product, and the latest 10 retrieved observations (with a link to run a live query) |
| Open-Meteo | Live request for the current temperature at the region centre; HTTP status, time, sample value; ingestion history and freshness |
| Ollama | Live `GET /api/tags` on the configured local endpoint; response time; configured model installed or not; last successful inference and its duration, last failure and reason, counts since start (no prompt or answer text kept) |
| Backups | Verified backup age vs a 26 h limit; file and verified counts |

**Background tasks:** FIRMS ingestion, Open-Meteo ingestion and verified backup, with last execution, last success, runs and failures in 24 h, and expected interval. The tasks run under Windows Task Scheduler or systemd timers, outside the API, so the next run time is shown as **not known** rather than guessed.

**History:** an in-memory ring buffer of statuses only, at most one point per minute and 96 points, cleared on restart. Nothing is written to the database.

## Safety and cost

- External probes are cached for 5 min (Ollama 1 min). "Re-check now" forces a probe at most every 30 s. The three probes run in parallel (about 3.5 s total).
- The FIRMS key is sent only to NASA. Errors are reported by exception type, never by text that could contain the URL. Test `test_health_dashboard_never_returns_the_firms_key` asserts the key never appears in the response.
- Only read-only database operations are used.

## Verified result (2026-12-23, scratch copy of the live data)

| Component | Status | Detail |
|---|---|---|
| Application, backend, frontend | HEALTHY | |
| Database | HEALTHY | Schema v8 on the copy, quick_check ok |
| Authentication | HEALTHY | |
| ML inference | HEALTHY | |
| BLACKOUT | HEALTHY | |
| NASA FIRMS | HEALTHY | About 1.2 s; quota 8/5000 per 10 minutes |
| Open-Meteo | HEALTHY | 1.0–3.6 s |
| Ollama | HEALTHY | qwen3:8b installed |
| Backups | DEGRADED | The copy had 1 unverified pre-migration backup |
| **Overall** | **DEGRADED** | Correct, because no verified backup exists |
