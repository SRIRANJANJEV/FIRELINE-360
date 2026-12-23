# Performance measurements (2026-12-22)

**Method.** `backend/tools/perf_measure.py`.
- Runs on a temporary **copy** of the live database (9,904 FIRMS detections) and deletes it afterwards.
- Runs in-process with the ASGI test client on Windows 11, Python 3.13, single process.
- 12 calls per endpoint, the first 2 discarded as warm-up; p50 and p95 are of the remaining 10.
- Raw output: [performance_raw_2026-12-22.json](performance_raw_2026-12-22.json) (from the first run, before the hash cache; the models figure below is from the re-run after the fix).

These figures exclude network and TLS time; expect higher numbers behind nginx over a real network.

## API latency (ms)

| Endpoint | p50 | p95 | Response size |
|---|---|---|---|
| `/api/health` | 2.0 | 2.3 | 101 B |
| `/api/health/ready` | 3.1 | 3.5 | 556 B |
| `/api/incidents` | 3.2 | 3.3 | — |
| `/api/intel/observations/thermal?hours=72` | 3.4 | 3.8 | 0.8 kB |
| `/api/intel/observations/thermal?hours=8760&limit=10000` | 28.2 | 28.4 | 361 kB |
| `/api/fires?limit=1000` | 14.0 | 14.4 | 528 kB |
| `/api/intel/observations/history` | 9.9 | 10.3 | 8.7 kB |
| `/api/intel/sources` | 14.4 | 15.3 | 5.9 kB |
| `/api/intel/models` | **10.3** (was 67.0) | 11.4 | 13 kB |
| `/api/alerts` | 3.7 | 4.2 | — |
| `/api/blackout/status` | 4.9 | 5.0 | 28 kB |
| `/api/blackout/BLIND01/42` (4,096 cells × 4 layers) | 57.0 | 57.6 | 184 kB |
| `/api/reports/generate/historical` | 9.6 | 9.9 | 4.8 kB |
| `/api/intel/environment` | 3.8 | 4.1 | 1.6 kB |

## Other operations

| Operation | Result |
|---|---|
| Login (scrypt N=2^17) | 343 ms total; hashing 308 ms (deliberate work factor) |
| Ingest 5,000 sensor records (validate, normalise, de-duplicate, store) | 1.6 s (~3,100 records/s) |
| Alert generation (satellite clusters, stale feeds, model failures) | 22 ms |
| BLACKOUT v2 ensemble, one checkpoint (400 runs, cutoff 42) | 6.7 s; Python peak memory 238 MiB |

## Frontend bundle (production build, Vite 8)

| | Before | After route splitting |
|---|---|---|
| Initial JavaScript | 1,082 kB (315 kB gzip), one chunk | **297 kB (98 kB gzip)** |
| Charts (Recharts) | In the initial chunk | Separate 397 kB chunk, loaded only by chart pages |
| Map (Leaflet) | In the initial chunk | Separate 153 kB chunk, loaded only by map pages |

The operational map uses Leaflet's **canvas renderer** (`preferCanvas`), so thousands of detection markers draw on one canvas rather than as individual SVG elements.

## Optimisations made, and what was not changed

| Change | Effect | Correctness |
|---|---|---|
| Model artifact SHA-256 cached by (path, size, modification time) for reads | `/api/intel/models` 67 → 10 ms | An explicit `POST /api/intel/models/sync` still re-hashes every artifact in full |
| Route code-splitting | Initial JS 1,082 → 297 kB | Login, token and Field mode stay eager so the offline field view never needs an uncached chunk |
| Canvas renderer on the map | Faster drawing with many markers | None |

**Not changed for speed:**
- The BLACKOUT ensemble size (400 runs) and the password work factor are scientific and security choices.
- No precision or validation was reduced.
