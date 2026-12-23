# Limitations (read before relying on FIRELINE 360)

## Status

- **Not certified or operationally validated for emergency response.** It is decision support for a **controlled pilot**.
- **Wildfire containment effectiveness has not been measured or validated.** No feature claims to reduce burned area.
- Official warnings and emergency services remain authoritative (India: 112, 101, 1077 / 1070).

## Scientific

1. **FIRMS detections are unverified thermal anomalies.** They have pixel-level location uncertainty (375 m / 1 km). Clouds and overpass timing cause misses.
2. **The Nilgiris model predicts satellite detection, not fire.**
   - Test PR-AUC is 0.276 against a base rate of 0.047, a modest gain over climatology (0.203).
   - It is trained on reanalysis but runs on forecast data.
   - The VIIRS S-NPP label source ended 2026-11-02.
3. **BLACKOUT** is competition simulation data on an unreferenced grid.
   - Only CAL01 is labelled, so performance on new scenarios is unknown.
   - There is no spotting.
   - What-if results rest on an assumed effectiveness.
4. **The heuristic fire-weather indicator** is rule-based and unvalidated.
5. **No terrain or fuel data exists** for the real region.
6. **Open-Meteo "current" values** are model analyses, not station measurements.

## Operational

7. **Resource suggestions** use straight-line distance and the last reported locations; there is no GPS or road routing. Assignments are human decisions.
8. **Notifications** are in-app only; there is no email, SMS or push.
9. **Alerts** are generated on request (at most once per minute) or by the optional scheduled CLI job, not by a continuous background service.
10. **Field mode:** offline copies are unencrypted in browser storage. Live data is never available offline. The app shell works offline only in production builds that have been loaded at least once.
11. **Map base tiles** need internet.

## Technical

12. **Single server, single worker, SQLite.** Horizontal scaling needs the documented PostgreSQL migration, which is not implemented.
13. **Recovery** goes back to the last backup only; there is no point-in-time recovery.
14. **Security:**
    - no independent penetration test;
    - no MFA or SSO;
    - in-process rate limiting;
    - see [SECURITY.md](SECURITY.md) for residual risks.
15. **Accessibility** follows good practice (keyboard focus, labels, reduced motion) but has not been audited against WCAG by a third party.
