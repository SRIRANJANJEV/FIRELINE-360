/* Domain status vocabulary shared across pages: incident lifecycle, severity, alert severity, resource status. */
import React from 'react';
import {
  Archive, CheckCheck, CircleDashed, Eye, FileEdit, Flame, Megaphone, Radio, Search, ShieldCheck,
} from 'lucide-react';
import { IncidentStatus, STATUS_LABEL, VERIFICATION_LABEL, VerificationStatus } from '../api/services/platform.service';
import { StatusPill, Tone, cx } from '../design';

export const INCIDENT_FLOW: IncidentStatus[] = ['draft', 'reported', 'under_investigation', 'confirmed', 'active_response', 'monitoring', 'resolved', 'archived'];

export const INCIDENT_TONE: Record<IncidentStatus, Tone> = {
  draft: 'neutral', reported: 'info', under_investigation: 'advisory', confirmed: 'warning', active_response: 'critical',
  monitoring: 'info', resolved: 'success', archived: 'unavailable',
};
const INCIDENT_ICON: Record<IncidentStatus, React.ElementType> = {
  draft: FileEdit, reported: Megaphone, under_investigation: Search, confirmed: ShieldCheck, active_response: Flame,
  monitoring: Eye, resolved: CheckCheck, archived: Archive,
};

/** Incident lifecycle status (icon + label). */
export const StatusBadge: React.FC<{ s: string }> = ({ s }) => {
  const k = s as IncidentStatus;
  return <StatusPill tone={INCIDENT_TONE[k] ?? 'neutral'} icon={(INCIDENT_ICON[k] ?? CircleDashed) as never}>{STATUS_LABEL[k] ?? s}</StatusPill>;
};

export const VERIFICATION_TONE: Record<VerificationStatus, Tone> = { unreviewed: 'unavailable', under_review: 'advisory', field_verified: 'success', not_verified: 'neutral' };
/** Field-verification state (separate from the lifecycle): whether people on the ground have checked the incident. */
export const VerificationPill: React.FC<{ s: string | null | undefined }> = ({ s }) => {
  const k = (s ?? 'unreviewed') as VerificationStatus;
  return <StatusPill tone={VERIFICATION_TONE[k] ?? 'neutral'} title="Field verification (separate from the lifecycle status)">{VERIFICATION_LABEL[k] ?? k}</StatusPill>;
};

export const SEVERITY_TONE: Record<string, Tone> = { unknown: 'unavailable', low: 'info', moderate: 'advisory', high: 'warning', extreme: 'critical' };
export const SeverityPill: React.FC<{ s: string | null | undefined }> = ({ s }) => (
  <StatusPill tone={SEVERITY_TONE[s ?? 'unknown'] ?? 'neutral'} icon={null}>{s ?? 'unknown'}</StatusPill>
);

export const ALERT_TONE: Record<string, Tone> = { critical: 'critical', warning: 'warning', advisory: 'advisory', info: 'info' };
export const AlertSeverityPill: React.FC<{ s: string }> = ({ s }) => <StatusPill tone={ALERT_TONE[s] ?? 'neutral'}>{s}</StatusPill>;

export const RESOURCE_TONE: Record<string, Tone> = { available: 'success', assigned: 'warning', en_route: 'advisory', on_scene: 'critical', out_of_service: 'unavailable' };
const RESOURCE_LABEL: Record<string, string> = { available: 'Available', assigned: 'Assigned', en_route: 'En route (reported)', on_scene: 'On scene (reported)', out_of_service: 'Out of service' };
export const ResourceStatusPill: React.FC<{ s: string }> = ({ s }) => (
  <StatusPill tone={RESOURCE_TONE[s] ?? 'neutral'} icon={s === 'en_route' || s === 'on_scene' ? Radio : undefined}
    title={s === 'en_route' || s === 'on_scene' ? 'Status as last reported by a person, not verified by GPS' : undefined}>
    {RESOURCE_LABEL[s] ?? s}
  </StatusPill>
);

/** Horizontal lifecycle stepper; the current step is highlighted, past steps are marked. */
export const LifecycleStepper: React.FC<{ status: IncidentStatus }> = ({ status }) => {
  const idx = INCIDENT_FLOW.indexOf(status);
  return (
    <>
    <div className="mb-1.5 text-xs text-fg-muted sm:hidden" aria-hidden>Step {idx + 1} of {INCIDENT_FLOW.length} · <b className="text-fg">{STATUS_LABEL[status]}</b></div>
    <ol className="flex w-full items-center gap-1 pb-1" aria-label="Incident lifecycle">
      {INCIDENT_FLOW.map((s, i) => {
        const state = i < idx ? 'past' : i === idx ? 'current' : 'future';
        return (
          <li key={s} className="flex min-w-0 flex-1 flex-col gap-1" aria-current={state === 'current' ? 'step' : undefined}>
            <span className={cx('h-1 rounded-full', state === 'current' ? 'bg-accent' : state === 'past' ? 'bg-fg-subtle' : 'bg-line')} aria-hidden />
            <span className={cx('sr-only truncate text-2xs sm:not-sr-only sm:block', state === 'current' ? 'font-semibold text-fg' : state === 'past' ? 'text-fg-muted' : 'text-fg-subtle')}>
              {STATUS_LABEL[s]}{state === 'current' && <span className="sr-only"> (current)</span>}
            </span>
          </li>);
      })}
    </ol>
    </>
  );
};
