# User guide (1.0.0-rc.2)

**Signing in.**
- Your administrator gives you a one-time activation code. Open **Have an activation code?**, enter it and choose a password: at least 12 characters, mixing three of lowercase, uppercase, digits and symbols.
- After 5 wrong passwords the account locks for 15 minutes.
- **Forgot password?** notifies your administrator, who issues a reset code.
- If your session ends (it expired, or an administrator or you signed it out elsewhere), you return to the sign-in page with the notice **"Your session ended"**. Unsent field updates stay queued on the device.

**What you see depends on your role:**

| Role | Can do |
|---|---|
| Observer | Read data and incidents |
| Analyst | Analysis, forecasts, simulation, reports; create and investigate incidents |
| Field operator | Incidents assigned to them; field observations, resource updates |
| Organisation admin | Users, settings, confirmation, assignment |
| Super admin | Platform-wide administration |

The navigation shows only what your role can use. The server enforces the same rules independently: a page you open by URL without permission shows "Not available to your role".

## The screen

- **Navigation (left).** Five groups:
  - **Overview:** Command overview, Alerts.
  - **Monitor:** Operational map, Satellite intelligence, Detection feed, Conditions & trends, Weather.
  - **Analyse:** Risk intelligence, BLACKOUT simulation, Historical analysis, AI assistant.
  - **Operate:** Incidents, Resources, Field mode, Reports.
  - **Platform:** System status, Data sources, Models & monitoring, Audit & platform, Users, Organisations, Roles & permissions.

  *Collapse* shrinks the navigation to icons; it is compact automatically on tablets. On phones use the ☰ button.
- **Top bar.** Where you are; the API status (click for System status); light/dark theme; alerts (the bell shows unread count); your account menu (account and sessions, roles, sign out).
- **Labels you will see:**
  - **Live / Stale / No data / Not configured / Static dataset** show the freshness of every data value. Stale data always shows its age and is never presented as current.
  - **Observation, Incident, Prediction, Simulation, Measured, Hypothetical** say what kind of information a value is.
  - Status labels always combine colour, icon and text.

## Everyday workflows

1. **Command overview.** Key figures (each opens its page), monthly satellite detections from the stored archive, current conditions, recent incident activity, incidents by lifecycle stage, the latest risk forecast, BLACKOUT summary, alerts, data-source health, model monitoring, resources and (for auditors) recent audit activity. Every chart states its units, period, source and freshness; an empty chart says so instead of showing invented values.
2. **Monitor → Operational map.** The map fills the screen.
   - **Layers & filters** (top-left button):
     - detection time window (24 h to 1 year);
     - thermal anomalies (*unverified*; nearby detections are grouped into numbered circles until you zoom in);
     - incidents (squares);
     - detection-likelihood cells (dashed, *predictions*, not fire boundaries) with *Run new forecast*;
     - weather points and wind arrows (pointing downwind);
     - resources (triangles, last reported position).
   - Terrain and the BLACKOUT grid are listed as **unavailable layers** with the reason.
   - Other controls: *Zoom to region*, *Full screen*, and *Count only what is in view*.
   - Click any feature for its details panel.
3. **From satellite observation to incident.** In *Satellite intelligence* (search, confidence and date filters, sortable table) or on the map, open a detection and choose *Open incident from this observation*. It starts as a **draft**: a detection is evidence, not a confirmed fire.
4. **Incident workspace:**
   - The header shows status, severity and the lifecycle (draft → reported → under investigation → confirmed → active response → monitoring → resolved → archived), plus only the status changes your role may make.
   - **Confirm incident** opens a dialog that requires the **basis for confirmation**. The decision is recorded under your name. Only authorised staff see this button.
   - Tabs:
     - **Overview** (details, position, related forecast on request);
     - **Timeline**;
     - **Evidence** (attach references; files are referenced, not uploaded);
     - **Resources**: assigned resources are human decisions. *Show suggestions* opens a separately marked "Algorithmic suggestion · not a decision" box; *Assign (my decision)* records your decision. Positions and statuses are as reported by people; there is no GPS tracking.
   - The side panel holds the responsible operator, add a note or field observation, and the incident report (HTML, CSV, JSON).
5. **Field mode** (phone-friendly):
   - Your incidents are copied to the device with the time they were synchronised.
   - Write observations; they are saved as drafts and queued.
   - When the server cannot be reached, updates **stay queued** and are sent at the next sync.
   - If someone changed the incident meanwhile, you get a **conflict** to resolve; nothing is overwritten silently.
   - Signing out removes the copy from the device.
6. **Conditions & trends / Weather.**
   - Weather (model analysis, not station measurements) and station/sensor values with quality, age and freshness.
   - Missing values appear as *missing*; trend charts leave gaps.
   - Units are shown with every value.
7. **Risk intelligence.**
   - The rule-based fire-weather indicator and the Nilgiris model's detection likelihood are shown separately.
   - Each comes with its model version, timestamp, input freshness, metrics, threshold and limitations.
   - A prediction is a probability of a satellite detection, never a certainty of fire.
8. **BLACKOUT simulation.** Four tabs:
   - **Simulation workspace:** choose a scenario, checkpoint, model and layer. CAL01 is labelled *Evaluated against CAL01 labels*; BLIND01/BLIND02 are labelled **Unvalidated inference**.
   - **Measured evaluation:** CAL01 results only.
   - **Resource policies:** **Hypothetical** comparisons; the what-if numbers depend on an assumed effectiveness.
   - **Limitations.**
9. **Reports.** For each report type choose its parameters, then **Preview** (rendered safely inside the page) or export HTML, CSV or JSON. Every report lists its sources, generation time, model versions and limitations, and its generation is audited.
10. **Alerts** (bell icon):
    - Satellite alerts are grouped by place and day and labelled *unverified*.
    - Show all or unread, filter by type, mark read or acknowledge.
    - Set the minimum severity and the alert types you want.
    - **Delivery channels** shows that only in-app delivery is active; email, SMS and push are *not configured*.
11. **System status** (Platform): readiness checks, version, uptime, schema, live-feed ingestion, data-source freshness and model availability. Platform administrators also see the security configuration.
12. **Theme.** Use the sun/moon button for light or dark; dark is the default.

**Important.** In an emergency, call the official services (India: 112, fire 101, disaster 1077 / 1070). FIRELINE 360 is decision support, not an alerting authority.
