# Design system (1.0.0-rc.2)

**Sources:**
- tokens: `frontend/src/index.css`;
- components: `frontend/src/design/` (`primitives`, `states`, `forms`, `overlays`, `data`);
- domain vocabulary: `frontend/src/components/status.tsx`.

**No new dependencies.** It is built on Tailwind CSS 4, lucide-react icons and Recharts, all already in use.

## Principles

1. **Information first.** Dense but readable: 14 px body text, 20 px page titles, tabular numerals, compact 32 px controls. Nothing decorative that displaces data.
2. **Truthful states.** Every data view shows loading, error (with retry), empty, or content. Stale data is labelled *Stale* with its age. Missing values show "—" or "missing", never 0.
3. **Kinds are explicit.** Observation, incident, prediction, simulation, environment, historical, measured and hypothetical each have a tag, so a reader always knows what a number is.
4. **Never colour alone.** Every status pairs colour with an icon and/or text.
5. **Dark first.** The dark "command centre" theme is the default. The light theme is a complete alternative, not an inversion.

## Tokens

Defined as CSS variables (`:root` = dark, `html.light` = light) and exposed to Tailwind via `@theme inline`.

| Group | Tokens (Tailwind utilities) | Use |
|---|---|---|
| Surfaces | `canvas`, `surface`, `surface-2`, `surface-3` | App background, cards, insets, hover |
| Lines | `line`, `line-strong` | Borders, dividers, control outlines |
| Text | `fg`, `fg-muted`, `fg-subtle` | Primary, secondary, tertiary text |
| Accent | `accent`, `accent-hover`, `accent-fg`, `accent-soft` | Primary actions, selection; used sparingly |
| Status (`x`, `x-bg`, `x-line`) | `info`, `advisory`, `warning`, `critical`, `success`, `unavailable`, `stale` | Status pills, notices, KPI tones |
| Data kinds | `kind-observation`, `kind-incident`, `kind-prediction`, `kind-simulation`, `kind-environment`, `kind-historical` | Chart series, kind tags, map legend |
| Radius | `sm` 4, `md` 6, `lg` 8, `xl` 12 px | Controls (`md`), cards (`lg`), dialogs (`xl`) |
| Shadow | `shadow-card`, `shadow-pop` | Cards; menus, dialogs, map overlays |
| Type | `text-2xs` (11 px labels), `text-xs` 12, `text-[13px]` body-dense, `text-xl` page titles | |

The legacy Tailwind grey scale and the orange utilities are remapped onto these tokens, so older markup follows both themes.

## Status vocabulary

| Tone | Icon | Used for |
|---|---|---|
| info | Info | Reported incidents, unverified observations, informational alerts |
| advisory | Megaphone | Under investigation, advisory alerts, hypothetical results |
| warning | Triangle | Confirmed (needs response), warnings, degraded readiness |
| critical | Octagon | Active response, critical alerts, failed checks |
| success | Check | Resolved, available, live, ready |
| unavailable | Ban | Not configured, no data, archived, out of service |
| stale | Clock (dashed border) | Data older than its live threshold |

Incident lifecycle, severity, alert severity and resource status map onto these tones in `components/status.tsx` (`StatusBadge`, `SeverityPill`, `AlertSeverityPill`, `ResourceStatusPill`, `LifecycleStepper`).

## Components

| Component | Purpose / behaviour |
|---|---|
| `Button`, `IconButton`, `ButtonLink` | Variants: primary, secondary, ghost, danger, subtle; sizes sm/md; `loading` state; icon buttons always have `aria-label` |
| `StatusPill`, `Badge`, `KindTag` | Status (colour + icon + text), neutral counts, data kind |
| `Card` | Header (title, subtitle, actions, drill-down link), body, footer; the header wraps on narrow screens |
| `PageHeader` | Eyebrow (navigation group), title, description, meta, actions |
| `Kpi` | Key figure with unit and hint; a `null` value shows "—" (never a fabricated 0); optional drill-down |
| `Notice` | Callout for limitations and safety statements (role `note`, or `alert` for critical) |
| `DescList` | Label/value detail lists |
| `Field`, `Input`, `Select`, `Textarea`, `Checkbox`, `Segmented` | Labelled controls; hints and errors wired via `aria-describedby` / `aria-invalid` |
| `Dialog` | Modal with focus trap, Escape to close, focus restored to the opener; bottom sheet on phones |
| `Menu` / `MenuItem` | Dropdown (account menu); click-outside and Escape close |
| `Tabs` | `role=tablist` with arrow / Home / End keyboard navigation |
| `ToastProvider` / `useToast` | Non-blocking confirmations; `aria-live` |
| `Skeleton`, `LoadingState` | Shape-matched loading placeholders (lines, KPIs, chart, table) |
| `EmptyState`, `ErrorState`, `AsyncBlock` | Explicit empty and error states with retry; previous data stays visible while a refresh runs |
| `Freshness` | Live / stale / no data / not configured / static, with age |
| `DataTable` | Sticky header, sortable columns, client-side pagination, row keyboard activation, columns hidden by breakpoint |
| `ChartCard` + `CHART` | Every chart has a title, units, range, freshness, source, and loading/empty/error states; Recharts styling follows the theme |

## Layout

- **Shell:**
  - sidebar of 232 px with five navigation groups;
  - collapsible to a 60 px icon rail, and automatically a rail below 1024 px;
  - an overlay drawer below 768 px;
  - a 48 px top bar with breadcrumb, API status, theme, alerts and account menu.
- **Page width:** max 1600 px (dashboards and tables) or 1400 px (detail pages). The operational map is full-bleed.
- **Breakpoints:** `sm` 640, `md` 768, `lg` 1024, `xl` 1280 (Tailwind defaults).

## Accessibility

- Skip link; visible focus ring (accent); `prefers-reduced-motion` respected.
- Every control has an accessible name (automated browser sweep of 24 routes: 0 unlabelled controls); every page has one H1.
- Dialogs and the mobile drawer trap focus and restore it; tabs and menus are keyboard operable.
- Not yet audited against WCAG by a third party.
