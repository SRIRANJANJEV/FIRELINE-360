# Development standards

## Workflow

- **Run all checks before and after every change:**
  - `cd backend; venv\Scripts\python.exe -m pytest -q`
  - `venv\Scripts\python.exe -m compileall -q app`
  - `cd frontend; npx tsc --noEmit; npm run build`
- **Protected engines.** Any change touching `app/ml`, `ml_models/`, `app/competition/blackout`, `competition_models/` or `competition_outputs/` must keep the existing regression suites green. It needs an explicit, documented reason (retraining is a separate, reviewed task with its own evaluation report).
- **Files.** New Python and TypeScript files are UTF-8. Keep the existing line endings of edited files.

## Backend

- **Layering.**
  - Routes are thin adapters: validate, call a service, map errors to status codes.
  - Services own logic and take a `Session`; the caller commits.
  - Models are SQLAlchemy declarative on `core.database.Base`.
- **Schema changes** go through a new numbered migration in `app/platform/migrations.py` (additive only). Never edit an applied migration.
- **Integrity.**
  - Every state-changing endpoint writes an audit row.
  - Every model output carries its quantity, model version and kind (observation, prediction, simulation, truth, what-if).
- **No silent fallbacks.** Degraded modes are reported (`prediction_mode`, `status`), never hidden.
- **Tests.** Each new endpoint gets tests for success, validation (422), not found (404) and invalid state (409) where relevant. Tests never use the network or the real database.

## Frontend

- **Navigation.** Sections and routes are defined once in `src/navigation.ts`.
- **API calls** go through `src/api/services/*.service.ts`; components never call `axios` directly.
- **UI primitives.** Use `Panel`, `Notice` (warn tone for limitations and safety), `Stat`, `ErrorBox`, `Loading`, `Empty` and `useApi`.
- **Colour semantics**, used consistently across pages:

  | Meaning | Colour |
  |---|---|
  | Orange | Predictions or primary actions |
  | Cyan | Observations |
  | Yellow | Ground truth |
  | Amber notice | Limitations |
  | Red | Errors or false alarms |
  | Green | Success or correct |

- **Wording.** Never present predictions, satellite detections or what-if results as confirmed facts or guaranteed outcomes.
