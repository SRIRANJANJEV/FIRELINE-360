# Pilot validation plan

**Purpose:** collect the independent, real-world evidence that the release does not yet have:
- field truth for satellite detections;
- the operational usefulness of the risk forecast;
- workflow reliability.

**Nothing here has been carried out yet.** No pilot results exist and none are claimed.

## 1. Design

| Item | Plan |
|---|---|
| Duration | One fire season (Nilgiris: roughly January–May), at least 12 weeks |
| Area | The 16-cell Nilgiris model grid (76–77°E, 11–12°N) only; the model is not valid elsewhere ([NILGIRIS_VALIDATION_REPORT.md](NILGIRIS_VALIDATION_REPORT.md)) |
| Users | One forest division: 1 org admin, 2–3 analysts/reviewers, 5–15 field operators |
| Authority | Official dispatch and warnings unchanged; FIRELINE 360 runs alongside |

## 2. What is measured, and how

| Question | Measurement | Source in FIRELINE 360 | Target / decision rule |
|---|---|---|---|
| How often is a satellite detection a real fire? | Share of detection-linked incidents ending FIELD VERIFIED vs NOT VERIFIED | Incident verification status + `source=satellite_detection` | Reported with a 95% confidence interval; no target (this is the unknown) |
| How many fires does the satellite miss? | Field-verified incidents from patrols / public reports with no FIRMS detection within 1 km and 24 h | Incidents with `source` ≠ satellite + detection history | Reported with CI |
| Is the risk forecast useful? | PR-AUC and the precision of "above threshold" cell-days against FIELD VERIFIED fires, compared with climatology | Prediction records (monitoring) + verified incidents | Useful only if it beats climatology with CI not crossing 0; otherwise keep it informational |
| Is the forecast calibrated on live inputs? | Reliability of live forecasts vs observed detections | Prediction records vs FIRMS | ECE ≤ 0.02 (test-year ECE was 0.003 on reanalysis) |
| Time to verdict | Time from incident creation to FIELD VERIFIED / NOT VERIFIED | Verification timestamps | Report median and 90th percentile |
| Offline reliability | Queued field updates delivered exactly once; conflicts | Timeline `client_ref`; sync errors | 0 lost, 0 duplicated |
| Availability | Readiness uptime; restore drill time | External monitor; DR drill | Agree a target before the pilot |
| Usability | Task-completion test and interview with field operators | Observation sessions | Defects triaged |

## 3. Data handling

- Verification verdicts must cite field evidence; reviewers must not verify from satellite or model evidence (enforced).
- At the end of the season, export incidents (Reports → Incident, CSV/JSON) and prediction records for analysis. Personal data is minimised (no phone numbers in exports).
- Archive daily Open-Meteo **forecasts** to measure the forecast-vs-reanalysis shift.

## 4. Analysis and decision (after the season)

1. Recompute the Nilgiris metrics against field-verified outcomes. **Retrain or recalibrate only if** a candidate beats the served model on held-out field data, then promote through the model registry (human approval).
2. Publish a pilot report with confidence intervals, including negative results.
3. Go/no-go for wider deployment depends on this report **and** the production blockers in [PRODUCTION_READINESS_MATRIX.md](PRODUCTION_READINESS_MATRIX.md).

## 5. Stop conditions

Stop or pause the pilot if any of these occurs:
- an incorrect verification verdict led to an operational decision;
- audit chain verification fails;
- data loss is detected;
- a security incident occurs.
