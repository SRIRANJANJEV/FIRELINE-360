# NASA FIRMS Configuration

## Key handling

1. Request a free MAP_KEY: https://firms.modaps.eosdis.nasa.gov/api/map_key
2. Put it in `backend\.env` only:
   ```
   NASA_FIRMS_MAP_KEY=<your key>
   ```
3. `backend\.env` and `.env` are git-ignored; `.env.example` contains an empty placeholder.

The key is read once in `backend/app/core/config.py`. It is never returned by any endpoint (`/api/status/sources` only reports `configured: true/false`), never logged (error messages pass through `_redact()` in `firms_service.py`, and request URLs are never logged), and never sent to the frontend. Tests use a fake key and assert it does not appear in responses or errors.

> The key was previously written in plaintext into two documentation files (since redacted). Rotate it using the procedure below.

## Key rotation procedure

Never paste the key into chat, tickets, screenshots, docs or commits. Only edit it in `backend\.env`.

1. Request a new MAP_KEY at https://firms.modaps.eosdis.nasa.gov/api/map_key using the account email. FIRMS emails the key.
2. Stop the backend (close its window or press Ctrl+C).
3. Open `backend\.env` in a local editor and replace the value after `NASA_FIRMS_MAP_KEY=`. Do not print it in a terminal (`type`/`cat`), and keep it out of shell history.
4. Start the backend (`scripts\start_backend.ps1`). Confirm it is picked up without revealing it:
   ```powershell
   Invoke-RestMethod http://127.0.0.1:8000/api/status/sources | Select-Object -ExpandProperty firms
   ```
   `configured` must be `True`. Then use **Fetch latest data** on the Dashboard, or `POST /api/fires/ingest`; every source should report `ok: true`.
5. Retire the old key: stop using it everywhere. If the FIRMS site offers no option to disable it, ask FIRMS support (contact link on the FIRMS website) to deactivate it.
6. Verify the old value is not left anywhere in the project (run from the project root; it prints only file names):
   ```powershell
   $old = Read-Host -AsSecureString "Old key"; $plain = [Runtime.InteropServices.Marshal]::PtrToStringAuto([Runtime.InteropServices.Marshal]::SecureStringToBSTR($old))
   Get-ChildItem -Recurse -File -Exclude *.db | Where-Object { $_.FullName -notmatch 'node_modules|\\venv\\' } | Select-String -SimpleMatch $plain -List | Select-Object -ExpandProperty Path
   Remove-Variable plain, old
   ```
   Expected output: nothing.
7. If the project is ever put under git, check that `git check-ignore backend/.env` prints the path before the first commit.

## API usage

Endpoint: `https://firms.modaps.eosdis.nasa.gov/api/area/csv/[MAP_KEY]/[SOURCE]/[AREA]/[DAY_RANGE]/[DATE]`

- `AREA`: `REGION_BBOX` (default `76.0,11.0,77.0,12.0` = west,south,east,north, the Nilgiris region incl. Mudumalai/Bandipur/Wayanad edges).
- `DAY_RANGE`: 1–5 (the API rejects larger values with HTTP 400).
- Live products (`FIRMS_LIVE_SOURCES`): `VIIRS_NOAA20_NRT, VIIRS_NOAA21_NRT, MODIS_NRT`. `VIIRS_SNPP_NRT` is excluded by default because FIRMS' data-availability endpoint showed that stream ending 2026-11-02 (checked 2026-12-22).
- Archive product for ML labels and history: `VIIRS_SNPP_SP` (2012-01-20 → 2026-09-30 at time of check).
- Budget: 5000 transactions per 10 minutes per key. When exceeded FIRMS answers `Invalid MAP_KEY.` even for a valid key. The dataset builder checks `mapserver/mapkey_status` and waits.

## Parsing and data quality (`backend/app/services/firms_service.py`)

| Field | Handling |
|---|---|
| `acq_date` + `acq_time` | combined into UTC timestamp; `acq_time` zero-padded (`530` → 05:30). Rows with unparseable time are **skipped**, never replaced with "now". |
| `confidence` | stored raw (`confidence_raw`). VIIRS `l/n/h` → `low/nominal/high`; MODIS 0–100 → numeric `confidence` and level (<30 low, 30–79 nominal, ≥80 high). |
| `bright_ti4` (VIIRS) / `brightness` (MODIS) | `brightness_temperature`, Kelvin |
| `frp`, `daynight`, `satellite`, `instrument`, `version` | preserved |
| coordinates | rows outside valid ranges or outside the bbox are skipped |
| duplicates | unique on (source, lat, lon, detection_time); re-ingestion counts duplicates instead of inserting |
| errors | timeouts, network errors, non-200, and plain-text error bodies with HTTP 200 are returned as `ok=false` with a key-free message; every attempt is recorded in `ingestion_runs` |
| caching | in-process, `FIRMS_CACHE_TTL_SECONDS` (default 600 s) |

Previous behaviour that was fixed: every VIIRS row was dropped (`float('n')` raised), and MODIS `acq_time` integers broke `zfill`, so timestamps silently became the current time.

## Interpretation rules (enforced in API text and UI)

- FIRMS detections are satellite thermal anomalies — not confirmed wildfires (agricultural burning, industrial heat sources and false positives occur).
- Absence of detections is not evidence of no fire (cloud/smoke, overpass timing, sensor limits).

## Endpoints

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/fires/ingest?day_range=1..5` | fetch live products and store new detections |
| GET | `/api/fires/live?day_range=` | ingest + return detections in window + per-source status |
| GET | `/api/fires?days=&source=&confidence_level=&limit=` | stored detections |
| GET | `/api/fires/stats?days=` | daily counts, by source/confidence/day-night, FRP |
| GET | `/api/fires/{id}` | single detection |
| GET | `/api/reports/fires.csv?days=` | CSV export |
