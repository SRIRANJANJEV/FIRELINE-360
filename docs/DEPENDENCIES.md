# Dependency inventory (1.0.0-rc.1, 2026-12-22)

Generated from the verified environment.

- **Python:** `backend/requirements.lock` (exact versions, install with `pip install -r requirements.lock`). `backend/requirements.txt` lists the direct dependencies with minimum versions.
- **JavaScript:** `frontend/package-lock.json` (install with `npm ci`).
- **Audit status:** 0 known advisories (OSV for Python, `npm audit` for npm) on 2026-12-22.

## Runtime toolchain

| Tool | Verified version |
|---|---|
| Python | 3.13.17 |
| Node.js | v26.13.1 |
| npm | 11.20.0 |

## Python packages (direct dependencies → installed version)

| Package | Version | Purpose |
|---|---|---|
| fastapi | 0.168.4 | HTTP API |
| uvicorn | 0.58.0 | ASGI server |
| sqlalchemy | 2.1.10 | ORM / database |
| pydantic | 2.14.4 | Validation |
| pydantic-settings | 2.16.4 | Configuration |
| python-dotenv | 1.2.4 | .env loading |
| requests | 2.34.2 | FIRMS/Open-Meteo HTTP |
| httpx | 0.29.0 | HTTP client, Ollama, tests |
| slowapi | 0.1.10 | Rate limiting |
| pandas | 3.1.2 | Data processing |
| numpy | 2.5.5 | Numerics |
| scikit-learn | 1.10.0 | ML models |
| scipy | 1.18.1 | Scientific routines |
| joblib | 1.6.0 | Model persistence |
| shapely | 2.2.0 | Geometry |
| pytest | 9.2.0 | Tests |
| pytest-asyncio | 1.5.0 | Async tests |

## Frontend packages

| Package | Version | Type |
|---|---|---|
| axios | 1.22.0 | runtime |
| leaflet | 1.9.4 | runtime |
| lucide-react | 1.95.0 | runtime |
| react | 18.3.1 | runtime |
| react-dom | 18.3.1 | runtime |
| react-leaflet | 4.2.1 | runtime |
| react-router-dom | 7.18.8 | runtime |
| recharts | 3.11.3 | runtime |
| @tailwindcss/postcss | 4.3.5 | build |
| @types/leaflet | 1.9.23 | build |
| @types/react | 18.3.33 | build |
| @types/react-dom | 18.3.7 | build |
| @vitejs/plugin-react | 6.4.0 | build |
| autoprefixer | 10.7.1 | build |
| postcss | 8.5.35 | build |
| tailwindcss | 4.3.5 | build |
| typescript | 5.9.3 | build |
| vite | 8.4.5 | build |

## External services

| Service | Role | Requirement |
|---|---|---|
| NASA FIRMS | Satellite detections | Optional; needs MAP_KEY |
| Open-Meteo | Weather and forecasts | Optional; no key |
| OpenStreetMap tiles | Base map | Optional; browser internet access |
| Ollama (local) | AI assistant | Optional |
