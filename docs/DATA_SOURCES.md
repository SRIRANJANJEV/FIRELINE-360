# Data sources

The live inventory, freshness and ingestion history are at Platform → Data sources (`/api/intel/sources`).

| Source | Kind | Access | Resolution / nature | Freshness rule | Notes |
|---|---|---|---|---|---|
| NASA FIRMS NRT (VIIRS NOAA-20/21, MODIS) | Satellite thermal anomalies | Pull (MAP_KEY) | 375 m / 1 km pixels; location = pixel centre | Live ≤ 12 h | **Unverified anomalies.** No detection ≠ no fire. Key in `backend/.env` only; see [NASA_FIRMS_CONFIGURATION.md](NASA_FIRMS_CONFIGURATION.md) |
| NASA FIRMS archive (VIIRS S-NPP SP) | Historical | Backfill | 375 m | Static | ML training labels; history |
| Open-Meteo current | Weather | Pull, stored snapshots | NWP model grid ~9–11 km (**not** ground stations) | Live ≤ 3 h | Wind stored in km/h; shown in m/s by the intelligence layer |
| Open-Meteo forecast | Forecast inputs | Pull per forecast run | Daily aggregates | On demand | Nilgiris model inputs |
| Open-Meteo archive (ERA5) | Reanalysis | Archive | ~25 km | Static | Training features |
| Station / IoT push API | Observations | `POST /api/intel/observations/sensors` (`data.ingest`) | Point; precision as declared | Live ≤ 3 h / ≤ 60 min | Units normalised; missing stays missing; duplicates and conflicts handled |
| PS1 BLACKOUT dataset (10 CSVs) | Simulation data | Local files | 64 × 64 grid, 100 m, **not georeferenced** | Static, offline | [BLACKOUT_DATA_LINEAGE.md](BLACKOUT_DATA_LINEAGE.md) |
| Terrain (real Nilgiris region) | — | **Not available** | — | Not configured | Not approximated |
| OpenStreetMap tiles | Base map | Browser fetch | — | — | Internet required; attribution shown |
| Ollama (local) | AI assistant | Local HTTP | — | — | Optional; cloud fallback off by default |

**Failure behaviour:**
- Provider pulls retry with backoff (FIRMS 2 attempts, Open-Meteo 3).
- Failures are logged in `ingestion_runs`, shown on the Data sources page, and raised as alerts when feeds go stale.
- **Nothing is fabricated during outages.**
