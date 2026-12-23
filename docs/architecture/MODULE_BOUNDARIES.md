# Module boundaries and ownership

| Module | Owns | May import | Must NOT |
|---|---|---|---|
| `app/core` | Settings (env), DB engine/session, `init_db`, rate limiter | stdlib, SQLAlchemy, pydantic-settings | Import domain modules, except model registration in `init_db` |
| `app/platform` | Organisations, users, incidents, audit, prediction history, migrations, engine registry, request context | `core`; engines **read-only** through their public status functions and output files | Train, refit, write engine artifacts, or change engine features or predictions |
| Nilgiris engine: `app/ml`, `app/services/*` (except the assistant), `ml_models/` | FIRMS/weather ingestion, heuristic indicator, ML detection-likelihood model | `core` | Import `app/competition` or `app/platform` |
| BLACKOUT engine: `app/competition/blackout`, `competition_models/`, `competition_outputs/` | Competition data, models, simulations, allocation | `core` (config paths only) | Import Nilgiris modules or `app/platform` |
| Assistant: `services/ai_assistant_service`, `ai_safety` | Grounded Q&A, safety classifier | Nilgiris read services | Make safety decisions with the LLM |
| `app/api/routes/*` | HTTP adapters for engines and the assistant | Its own engine, `core` | Hold business logic beyond request mapping |
| `app/platform/routes.py` | `/platform`, `/incidents`, `/audit` | `platform`, `core` | — |

**Data ownership.** Every operational record (incident, user) belongs to an `organisation`. Until auth exists, all data belongs to the seeded `local` organisation.

| Table group | Owner |
|---|---|
| `fire_events`, `weather_observations`, `ingestion_runs` | Nilgiris engine |
| `competition_outputs` (files) | BLACKOUT engine |
| Platform tables | Platform layer |

**Frontend boundaries.**

| Path | Contents |
|---|---|
| `src/navigation.ts` | The 10 product sections (single source of truth) |
| `src/api/services/<domain>.service.ts` | One service per backend domain |
| `src/pages/*Page.tsx` | One page per route |
| `src/components/ui.tsx` | Shared primitives: Panel, Notice, Stat, ErrorBox, `useApi`, formatters |

**Navigation.**

| # | Section | Routes |
|---|---|---|
| 1 | Overview | `/dashboard` |
| 2 | Live Monitoring | `/fires`, `/map` |
| 3 | Fire Intelligence | `/history`, `/assistant` |
| 4 | Risk Forecasting | `/risk` |
| 5 | Simulation | `/blackout` |
| 6 | Incident Command | `/incidents` |
| 7 | Resource Management | `/resources` |
| 8 | Environmental Intelligence | `/weather` |
| 9 | Reports & Analytics | `/reports` |
| 10 | Administration | `/admin` |
