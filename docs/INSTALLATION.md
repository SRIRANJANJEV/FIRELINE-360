# Installation

## Requirements

| Component | Version | Notes |
|---|---|---|
| Python | 3.11+ (tested 3.13) | Backend |
| Node.js | 20.19+ or 22.12+ (tested 26.13) | Frontend build (Vite 8) |
| Disk | ≥ 2 GB free | Models, competition outputs, database, backups (readiness fails below 500 MiB) |
| RAM | ≥ 4 GB | ~8 GB recommended if BLACKOUT pipelines are re-run (peak ~240 MiB per ensemble checkpoint) |
| Optional | Ollama with `qwen3:8b` | AI assistant; everything else works without it |
| Optional | NASA FIRMS MAP_KEY | Live satellite detections |

## Windows (development and single-machine use)

```powershell
cd E:\FIRELINE-360
copy backend\.env.example backend\.env        # then edit: NASA_FIRMS_MAP_KEY=... (never commit .env)
powershell -ExecutionPolicy Bypass -File scripts\start_fireline.ps1
```

**First start:**
- `start_backend.ps1` creates `backend\venv` and installs `requirements.txt`.
- `start_frontend.ps1` runs `npm install`.
- The database is created and migrated automatically.

**Create the first super admin**, from `backend\` (you are prompted for the password; nothing is hard-coded):

```powershell
venv\Scripts\python.exe -m app.platform.cli create-superadmin --email you@example.org --name "Your Name"
```

**Verify the installation:**

```powershell
powershell -ExecutionPolicy Bypass -File scripts\verify_install.ps1
```

**Reproducible install.** Exact pinned versions of the verified environment:

```powershell
cd backend; venv\Scripts\python.exe -m pip install -r requirements.lock
cd ..\frontend; npm ci
```

**Stop.** Press Ctrl+C in the backend and frontend windows. The backend drains requests (graceful shutdown, 20 s).

## Linux (production)

See [DEPLOYMENT.md](DEPLOYMENT.md): systemd service, nginx with TLS, backup timer.
