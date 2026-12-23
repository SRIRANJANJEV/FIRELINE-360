# FIRELINE 360

**Version 1.1.0-rc.2: release candidate.** Wildfire intelligence, prediction and response decision-support platform.

> **Not certified** for emergency response, and wildfire containment effectiveness has not been validated.
> - NASA FIRMS detections are **unverified satellite thermal anomalies**.
> - Model outputs are **probabilities with documented limitations**.
>
> See [docs/LIMITATIONS.md](docs/LIMITATIONS.md).

FIRELINE 360 has two independent intelligence engines:
- **Nilgiris engine:** satellite thermal observations (NASA FIRMS), Open-Meteo weather, a rule-based fire-weather indicator and a validated ML detection-likelihood model for the Nilgiris region.
- **BLACKOUT engine** (PS1 Ooty Hacks 2026 · Team VISION X · OTY255): a physics-based wildfire-spread simulation and ensemble on the competition grid.

A shared platform adds:
- incident command with an audited lifecycle;
- resource management;
- alerts and reports;
- an offline-capable field mode;
- multi-organisation, role-based access.

## Quick start (Windows, native; no Docker)

```powershell
cd E:\FIRELINE-360
powershell -ExecutionPolicy Bypass -File scripts\start_fireline.ps1
```

Create the first administrator once (you will be prompted for a password), from `backend\`:

```powershell
venv\Scripts\python.exe -m app.platform.cli create-superadmin --email you@example.org --name "Your Name"
```

Open http://localhost:5173.

### Ollama (Local AI Assistant)

FIRELINE 360 includes automatic Ollama model discovery:

1. Install Ollama from https://ollama.com/
2. Start Ollama: `ollama serve`
3. Install models (e.g., `ollama pull qwen2.5:7b` or `ollama pull llama3.2:3b`)
4. Set `OLLAMA_BASE_URL=http://localhost:11434` in `backend/.env`
5. Leave `OLLAMA_MODEL_NAME` empty for auto-discovery, or set a specific model
6. Set `OLLAMA_AUTO_DISCOVER=true` to enable automatic model selection on startup

The System Health page shows installed models and allows manual model selection. The AI Assistant page displays the currently active model.

Check the installation:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\verify_install.ps1
```

## Documentation

| Topic | Document |
|---|---|
| What it is, who it is for | [docs/PRODUCT_OVERVIEW.md](docs/PRODUCT_OVERVIEW.md) |
| Architecture | [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) (details in [docs/architecture/](docs/architecture/)) |
| Install (Windows development, Linux) | [docs/INSTALLATION.md](docs/INSTALLATION.md) |
| Production deployment, updates, rollback | [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) |
| Using the application | [docs/USER_GUIDE.md](docs/USER_GUIDE.md) |
| Administration | [docs/ADMIN_GUIDE.md](docs/ADMIN_GUIDE.md) |
| API | [docs/API_DOCUMENTATION.md](docs/API_DOCUMENTATION.md) |
| Security | [docs/SECURITY.md](docs/SECURITY.md) |
| Backup and recovery | [docs/BACKUP_AND_RECOVERY.md](docs/BACKUP_AND_RECOVERY.md) |
| Models | [docs/MODEL_DOCUMENTATION.md](docs/MODEL_DOCUMENTATION.md) |
| Data sources | [docs/DATA_SOURCES.md](docs/DATA_SOURCES.md) |
| Limitations | [docs/LIMITATIONS.md](docs/LIMITATIONS.md) |
| Performance | [docs/PERFORMANCE.md](docs/PERFORMANCE.md) |
| Readiness assessment | [docs/READINESS_ASSESSMENT.md](docs/READINESS_ASSESSMENT.md) |
| Release notes, checklist, dependencies | [docs/RELEASE_NOTES_1.0.0-rc.2.md](docs/RELEASE_NOTES_1.0.0-rc.2.md) (previous: [rc.1](docs/RELEASE_NOTES_1.0.0-rc.1.md)), [docs/RELEASE_CHECKLIST.md](docs/RELEASE_CHECKLIST.md), [docs/DEPENDENCIES.md](docs/DEPENDENCIES.md) |
| Production deployment (Linux, Docker, TLS) | [docs/PRODUCTION_DEPLOYMENT_GUIDE.md](docs/PRODUCTION_DEPLOYMENT_GUIDE.md) |
| Security readiness | [docs/SECURITY_READINESS_REPORT.md](docs/SECURITY_READINESS_REPORT.md) |
| Design system and UI review | [docs/DESIGN_SYSTEM.md](docs/DESIGN_SYSTEM.md), [docs/ui-review/](docs/ui-review/README.md) |
| Product release report (rc.2) | [docs/PRODUCT_RELEASE_REPORT.md](docs/PRODUCT_RELEASE_REPORT.md) |
| Engineering verification (1.1.0-rc.2) | [docs/FINAL_ENGINEERING_VERIFICATION_REPORT.md](docs/FINAL_ENGINEERING_VERIFICATION_REPORT.md), [docs/COMPLETE_ERROR_AUDIT.md](docs/COMPLETE_ERROR_AUDIT.md), [docs/ML_PERFORMANCE_DASHBOARD.md](docs/ML_PERFORMANCE_DASHBOARD.md), [docs/SYSTEM_HEALTH_DASHBOARD.md](docs/SYSTEM_HEALTH_DASHBOARD.md), [docs/HACKATHON_SHORTLISTING_READINESS.md](docs/HACKATHON_SHORTLISTING_READINESS.md), [docs/CLAUDE_EXECUTION_STATE.md](docs/CLAUDE_EXECUTION_STATE.md) |
| Real-world pilot (1.1.0-rc.1) | [docs/REAL_WORLD_PILOT_READINESS_REPORT.md](docs/REAL_WORLD_PILOT_READINESS_REPORT.md), [docs/PRODUCTION_READINESS_MATRIX.md](docs/PRODUCTION_READINESS_MATRIX.md), [docs/REAL_WORLD_PILOT_DEPLOYMENT_GUIDE.md](docs/REAL_WORLD_PILOT_DEPLOYMENT_GUIDE.md), [docs/FIELD_OPERATOR_GUIDE.md](docs/FIELD_OPERATOR_GUIDE.md), [docs/PILOT_VALIDATION_PLAN.md](docs/PILOT_VALIDATION_PLAN.md), [docs/REAL_WORLD_READINESS_AUDIT.md](docs/REAL_WORLD_READINESS_AUDIT.md), [docs/SECURITY_HARDENING_REPORT.md](docs/SECURITY_HARDENING_REPORT.md), [docs/NILGIRIS_VALIDATION_REPORT.md](docs/NILGIRIS_VALIDATION_REPORT.md), [docs/BLACKOUT_VALIDATION_REPORT.md](docs/BLACKOUT_VALIDATION_REPORT.md) |
| Deployment verification and certification (rc.3 candidate) | [docs/RC3_DEPLOYMENT_VERIFICATION.md](docs/RC3_DEPLOYMENT_VERIFICATION.md), [docs/RELEASE_CERTIFICATION_REPORT.md](docs/RELEASE_CERTIFICATION_REPORT.md) |
| Operations, recovery, security checklist | [docs/OPERATIONS_RUNBOOK.md](docs/OPERATIONS_RUNBOOK.md), [docs/DISASTER_RECOVERY_PLAN.md](docs/DISASTER_RECOVERY_PLAN.md), [docs/PRODUCTION_SECURITY_CHECKLIST.md](docs/PRODUCTION_SECURITY_CHECKLIST.md) |
| Changes | [CHANGELOG.md](CHANGELOG.md) |
| PS1 BLACKOUT competition submission | [docs/BLACKOUT_FINAL_SUBMISSION.md](docs/BLACKOUT_FINAL_SUBMISSION.md) |
| Ollama auto-discovery implementation | [docs/OLLAMA_AUTO_DISCOVERY_IMPLEMENTATION.md](docs/OLLAMA_AUTO_DISCOVERY_IMPLEMENTATION.md) |

## Tests

```powershell
cd backend;  venv\Scripts\python.exe -m pytest -q
cd frontend; npx tsc --noEmit; npm run build
```

Data: NASA FIRMS (https://firms.modaps.eosdis.nasa.gov/), Open-Meteo (https://open-meteo.com/), map tiles © OpenStreetMap contributors.
