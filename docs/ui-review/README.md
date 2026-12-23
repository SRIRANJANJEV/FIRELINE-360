# UI review screenshots (1.0.0-rc.2)

**How these were captured:**
- **Browser:** the built-in Chromium browser pane on 2026-12-23, against the Vite dev server.
- **Backend:** the real backend code, running on a **staging copy** of the real database. The copy was made with the SQLite backup API, so the real database was never written. It holds the real 9,904 FIRMS detections, plus labelled `[QA]` users, incidents and resources created only in the copy.
- **Scaling:** screenshots are scaled by the browser pane (1366×768 captures are 1280×719 JPEGs).

## Before (1.0.0-rc.1)

| File | Notes |
|---|---|
| `before/01-login.jpg` … `before/06-satellite.jpg` | Original UI, light theme, 1211×908 |
| `before/768-dark-dashboard-wide-sidebar-defect.jpg` | Tablet defect found during QA (full sidebar squeezing content). Fixed: compact rail below 1024 px |

## After (1.0.0-rc.2)

| Viewport | Theme | Files |
|---|---|---|
| 1920×1080 | Dark | `1920-dark-dashboard.jpg` |
| 1366×768 | Dark | `1366-dark-01-login`, `02-dashboard`, `03-map`, `04-incidents`, `05-incident-detail`, `06-satellite`, `07-blackout`, `08-system-status`, `12-session-expired`, `1366-dark-dashboard-observer-role` |
| 1366×768 | Light | `1366-light-02-dashboard`, `09-resources`, `10-alerts`, `11-report-preview` |
| 768×1024 (tablet) | Dark | `768-dark-resources.jpg` |
| 375×812 (mobile) | Light | `375-light-dashboard`, `375-light-navigation-drawer`, `375-light-map`, `375-light-incident-detail` |

## Defects found visually and fixed before these captures

| Defect | Fix |
|---|---|
| Map overlays (layers panel, zoom, notices) were partly covered by Leaflet panes and looked washed out | Map container given its own stacking context (`z-index: 0`); overlays made solid |
| Layers panel overlapped the zoom control | Panel offset below the toolbar |
| Card titles crushed to one word per line on phones | Card headers wrap; actions drop below the title |
| Incident filters stacked vertically (width class conflict) | Controls are full width only when no width is given |
| Report preview showed black text on dark background | Preview frame forced to the report's light colour scheme |
| Lifecycle stepper labels truncated on phones | "Step n of 8 · status" summary on small screens; labels kept for screen readers |
| Tablet: full sidebar squeezed tables | Compact icon rail below 1024 px |
| Risk forecast subtitle wrapped onto four lines | Kind tag moved into the subtitle |
| Tab strip showed a stray vertical scrollbar | Vertical overflow hidden |

## Not covered

- **Light theme:** not captured at 1920 or 768.
- **Dark theme:** not captured at 375 (both themes were checked at 1366, and the theme tokens are shared).
- **Real devices:** no real phone or tablet, and no Safari or Firefox; Chromium only.
