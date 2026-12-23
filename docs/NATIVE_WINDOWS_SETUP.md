# FIRELINE 360 — Native Windows Setup

FIRELINE 360 runs natively on Windows 10/11. Docker is not used and not supported.

## Prerequisites

| Tool | Version verified | Notes |
|---|---|---|
| Python | 3.13 (3.11+ should work) | must be on `PATH` |
| Node.js / npm | Node 26, npm 11 (Node 18+ required) | |
| Ollama (optional) | — | local AI assistant; a 7–8B model fits an 8 GB GPU |

## One-command start

```powershell
cd E:\FIRELINE-360
powershell -ExecutionPolicy Bypass -File scripts\start_fireline.ps1
```

This opens two PowerShell windows (backend, frontend), waits for `http://127.0.0.1:8000/api/health`, then starts the frontend.

- App: http://localhost:5173
- API docs: http://127.0.0.1:8000/docs

Individually:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\start_backend.ps1     # -Port 8000 -NoReload optional
powershell -ExecutionPolicy Bypass -File scripts\start_frontend.ps1    # -Port 5173 optional
```

`start_backend.ps1` uses `backend\venv` (or `backend\.venv`), creates `venv` if neither exists, installs `requirements.txt` only when imports fail, copies `.env.example` to `.env` if missing, and refuses to start if the port is taken. `start_frontend.ps1` runs `npm ci` if `node_modules` is missing.

## Manual setup

```powershell
cd E:\FIRELINE-360\backend
python -m venv venv
venv\Scripts\python.exe -m pip install -r requirements.txt
copy .env.example .env        # then set NASA_FIRMS_MAP_KEY (see NASA_FIRMS_CONFIGURATION.md)
venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000

cd E:\FIRELINE-360\frontend
npm ci
npm run dev
```

The Vite dev server proxies `/api` to `http://127.0.0.1:8000`, so no CORS setup is needed in development. For a static production build (`npm run build` → `frontend\dist`), serve `dist` with any web server that proxies `/api` to the backend, or set `VITE_API_BASE_URL` at build time and add the frontend origin to `ALLOWED_ORIGINS`.

## Database

SQLite at `backend\data\fireline_360.db` (path from `DATABASE_URL`, resolved relative to `backend\`). Tables are created at backend startup. Data persists across restarts. `backend\data\` is git-ignored.

## Optional: historical data and ML model

```powershell
cd E:\FIRELINE-360\backend
venv\Scripts\python.exe -m app.ml.dataset_builder --start 2013-01-01 --end 2026-09-30   # real FIRMS + Open-Meteo archives (~30-60 min, resumable)
venv\Scripts\python.exe -m app.ml.train                                                  # trains/evaluates; writes ml_models\
venv\Scripts\python.exe -m app.services.backfill_history                                 # loads the archive into Historical Records
```

Restart the backend after training so it loads the new model.

## Optional: Ollama

```powershell
ollama pull llama3.1:8b
```

Set `OLLAMA_MODEL_NAME` in `backend\.env` to an installed model. 30B models (e.g. the previous `qwen3-coder-30b-tools`) do not fit in 8 GB VRAM. If Ollama is not running, the assistant returns a deterministic data-only summary.

## Verification commands

```powershell
cd E:\FIRELINE-360\frontend; npx tsc --noEmit; npm run build
cd E:\FIRELINE-360\backend; venv\Scripts\python.exe -m compileall app; venv\Scripts\python.exe -m pytest -q
```

## Troubleshooting

- **Port in use**: the scripts print the owning PID; stop it with `Stop-Process -Id <PID>`.
- **"Backend offline" in the top bar**: the backend is not running on 8000.
- **FIRMS errors "Invalid MAP_KEY"** while the key is valid: the key's 5000-transactions-per-10-minutes budget is exhausted; wait 10 minutes.
