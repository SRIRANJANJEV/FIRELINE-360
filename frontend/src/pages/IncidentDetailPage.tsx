import React, { useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import {
  ArrowLeft, BadgeCheck, CircleDot, Eye, FileEdit, Paperclip, Pencil, Repeat, ShieldCheck, Truck, UserRound,
} from 'lucide-react';
import { errorMessage } from '../api';
import { identityService } from '../api/services/identity.service';
import { IncidentEvent, IncidentStatus, platformService, STATUS_LABEL, VERIFICATION_LABEL, VerificationStatus } from '../api/services/platform.service';
import { useAuth } from '../auth/AuthContext';
import { formatUtc, invalidate, useApi } from '../components/ui';
import { LifecycleStepper, SeverityPill, StatusBadge, VerificationPill } from '../components/status';
import { IncidentForecast, IncidentMap, IncidentOps, IncidentReports } from '../components/IncidentWorkspace';
import {
  Badge, Button, ButtonLink, Card, DescList, Dialog, EmptyState, ErrorState, Field, Input, LoadingState, Notice, Select, Tabs, Textarea, useToast,
} from '../design';

const EVIDENCE_KINDS: [string, string][] = [['satellite_detection', 'Satellite detection'], ['photo', 'Photo'], ['document', 'Document'], ['link', 'Link'],
  ['model_output', 'Model output'], ['field_observation', 'Field observation']];
const EVENT_ICON: Record<string, React.ElementType> = { created: CircleDot, status_change: Repeat, note: Pencil, field_observation: Eye, evidence: Paperclip,
  assignment: UserRound, resource: Truck, verification: BadgeCheck };

type Tab = 'overview' | 'timeline' | 'evidence' | 'resources';

const Timeline: React.FC<{ events: IncidentEvent[] }> = ({ events }) => (
  <ol className="relative ml-3 border-l border-line">
    {events.map((e) => {
      const Icon = EVENT_ICON[e.kind] ?? CircleDot;
      return (
        <li key={e.id} className="relative pb-4 pl-6 last:pb-0">
          <span className="absolute -left-[11px] top-0 flex h-[22px] w-[22px] items-center justify-center rounded-full border border-line bg-surface text-fg-muted">
            <Icon size={12} aria-hidden /></span>
          <div className="text-[13px]">
            <b>{e.kind === 'status_change'
              ? <>{STATUS_LABEL[e.from_status as IncidentStatus] ?? e.from_status} → {STATUS_LABEL[e.to_status as IncidentStatus] ?? e.to_status}</>
              : e.kind === 'verification'
                ? <>Field verification: {VERIFICATION_LABEL[e.from_status as VerificationStatus] ?? e.from_status} → {VERIFICATION_LABEL[e.to_status as VerificationStatus] ?? e.to_status}</>
                : e.kind.replace(/_/g, ' ')}</b>
            <span className="text-fg-subtle"> · {e.actor}</span>
          </div>
          <div className="text-2xs text-fg-subtle">{formatUtc(e.created_at)}</div>
          {e.note && <div className="mt-1 whitespace-pre-wrap rounded-md bg-surface-2 px-2.5 py-1.5 text-[13px] text-fg">{e.note}</div>}
        </li>);
    })}
  </ol>
);

const IncidentDetailPage: React.FC = () => {
  const { id } = useParams();
  const iid = Number(id);
  const { can, user } = useAuth();
  const toast = useToast();
  const d = useApi(() => platformService.incident(iid), [iid]);
  const members = useApi(() => (can('incidents.assign') ? identityService.users({ status: 'active' }) : Promise.resolve([])), [iid]);
  const [tab, setTab] = useState<Tab>('overview');
  const [note, setNote] = useState('');
  const [noteKind, setNoteKind] = useState<'note' | 'field_observation'>('note');
  const [transition, setTransition] = useState<IncidentStatus | null>(null);
  const [vTarget, setVTarget] = useState<VerificationStatus | null>(null);
  const [vNote, setVNote] = useState('');
  const [statusNote, setStatusNote] = useState('');
  const [ev, setEv] = useState({ kind: 'satellite_detection', reference: '', description: '' });
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  const act = async (key: string, fn: () => Promise<unknown>, done: string, reset?: () => void) => {
    setBusy(key);
    try { setErr(null); await fn(); reset?.(); d.reload(); invalidate('incidents'); toast('success', done); return true; }
    catch (e) { setErr(errorMessage(e)); return false; } finally { setBusy(null); }
  };

  if (d.loading && !d.data) return <div className="mx-auto max-w-[1400px]"><LoadingState variant="kpis" /><div className="mt-4"><LoadingState variant="table" rows={6} /></div></div>;
  if (!d.data) {
    return (
      <div className="mx-auto max-w-xl pt-6">
        <ErrorState message={d.error ?? 'Not found'} onRetry={d.reload} title="Incident unavailable" />
        <div className="mt-3"><ButtonLink to="/incidents" icon={ArrowLeft} size="sm">Back to incidents</ButtonLink></div>
      </div>);
  }
  const { incident: inc, events, evidence, allowed_transitions: allowed } = d.data;
  const isOperatorOwn = user?.role !== 'field_operator' || user.id === inc.responsible_user_id || user.id === inc.created_by_user_id;
  const canNote = can('incidents.note') && isOperatorOwn;
  const confirming = transition === 'confirmed';

  return (
    <div className="mx-auto max-w-[1400px]">
      <Link to="/incidents" className="mb-3 inline-flex items-center gap-1 text-xs text-fg-muted hover:text-accent"><ArrowLeft size={13} aria-hidden /> Incidents</Link>
      <header className="mb-4 rounded-lg border border-line bg-surface p-4">
        <div className="flex flex-col gap-3 lg:flex-row lg:items-start lg:justify-between">
          <div className="min-w-0">
            <div className="mb-1 flex flex-wrap items-center gap-2">
              <span className="font-mono text-xs text-fg-muted">{inc.public_id}</span>
              <StatusBadge s={inc.status} /><SeverityPill s={inc.severity} /><VerificationPill s={inc.verification_status} />
              {inc.confirmed_at && <Badge title={`Confirmed ${formatUtc(inc.confirmed_at)}`}><ShieldCheck size={11} className="mr-1" />Human-confirmed</Badge>}
            </div>
            <h1 className="text-lg font-semibold leading-snug">{inc.title}</h1>
            <div className="mt-0.5 text-xs text-fg-muted">{inc.location_name ?? 'No location name'}{inc.latitude !== null ? ` · ${inc.latitude}, ${inc.longitude}` : ''} · created {formatUtc(inc.created_at)} by {inc.created_by}</div>
          </div>
          {allowed.length > 0 && (
            <div className="flex shrink-0 flex-wrap gap-2" aria-label="Status actions">
              {allowed.map((s) => (
                <Button key={s} size="sm" variant={s === 'confirmed' ? 'primary' : 'secondary'} icon={s === 'confirmed' ? ShieldCheck : undefined}
                  onClick={() => { setStatusNote(''); setTransition(s); }}>
                  {s === 'confirmed' ? 'Confirm incident' : `Move to ${STATUS_LABEL[s].toLowerCase()}`}
                </Button>))}
            </div>)}
        </div>
        <div className="mt-4"><LifecycleStepper status={inc.status} /></div>
        {allowed.length === 0 && <div className="mt-2 text-2xs text-fg-subtle">No status changes are available to your role at this stage.</div>}
      </header>

      {err && <div className="mb-4"><ErrorState message={err} title="Action not completed" /></div>}

      <Tabs label="Incident sections" value={tab} onChange={setTab} className="mb-4" tabs={[
        { value: 'overview', label: 'Overview' },
        { value: 'timeline', label: 'Timeline', badge: <Badge>{events.length}</Badge> },
        { value: 'evidence', label: 'Evidence', badge: <Badge>{evidence.length}</Badge> },
        { value: 'resources', label: 'Resources' },
      ]} />

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-3">
        <div className="space-y-4 xl:col-span-2" role="tabpanel">
          {tab === 'overview' && (
            <>
              <Card title="Details">
                <DescList cols={2} items={[
                  ['Severity assessment', <SeverityPill s={inc.severity} key="s" />],
                  ['Reported via', `${inc.source.replace(/_/g, ' ')}${inc.source_ref ? ` · ${inc.source_ref}` : ''}`],
                  ['Observation time', formatUtc(inc.observation_time)],
                  ['Responsible operator', d.data.responsible_name ?? 'Unassigned'],
                  ['Confirmed by', d.data.confirmed_by_name ? `${d.data.confirmed_by_name}, ${formatUtc(inc.confirmed_at)}` : 'Not confirmed'],
                  ['Last updated', formatUtc(inc.updated_at)],
                ]} />
                {inc.description && <p className="mt-4 whitespace-pre-wrap border-t border-line pt-3 text-[13px]">{inc.description}</p>}
              </Card>
              {inc.latitude !== null && inc.longitude !== null && <IncidentMap lat={inc.latitude} lon={inc.longitude} label={inc.public_id ?? ''} />}
              <IncidentForecast inc={inc} />
            </>)}
          {tab === 'timeline' && <Card title="Activity timeline" subtitle="Every change is also written to the tamper-evident audit log">{events.length ? <Timeline events={events} /> : <EmptyState compact>No activity yet.</EmptyState>}</Card>}
          {tab === 'evidence' && (
            <Card title="Evidence" subtitle="Evidence supports a human decision; it never changes the incident status by itself">
              {evidence.length === 0 ? <EmptyState compact icon={Paperclip}>No evidence attached.</EmptyState> : (
                <ul className="divide-y divide-line">{evidence.map((e) => (
                  <li key={e.id} className="py-2.5 text-[13px]">
                    <div className="flex flex-wrap items-center gap-2"><Badge>{e.kind.replace(/_/g, ' ')}</Badge><span className="break-all font-mono text-xs">{e.reference}</span></div>
                    {e.description && <div className="mt-1 text-fg-muted">{e.description}</div>}
                    <div className="mt-0.5 text-2xs text-fg-subtle">Attached {formatUtc(e.created_at)}</div>
                  </li>))}</ul>)}
              {canNote && (
                <div className="mt-4 space-y-3 border-t border-line pt-4">
                  <div className="text-[13px] font-semibold">Attach evidence</div>
                  <div className="grid grid-cols-1 gap-3 sm:grid-cols-[200px_1fr]">
                    <Field label="Kind"><Select value={ev.kind} onChange={(e) => setEv({ ...ev, kind: e.target.value })}>{EVIDENCE_KINDS.map(([k, v]) => <option key={k} value={k}>{v}</option>)}</Select></Field>
                    <Field label="Reference" hint="Detection ID, file path or URL. Files are referenced, not uploaded."><Input value={ev.reference} onChange={(e) => setEv({ ...ev, reference: e.target.value })} /></Field>
                  </div>
                  <Field label="Description"><Input value={ev.description} onChange={(e) => setEv({ ...ev, description: e.target.value })} /></Field>
                  <Button icon={Paperclip} disabled={!ev.reference.trim()} loading={busy === 'ev'}
                    onClick={() => act('ev', () => platformService.addEvidence(inc.id, { kind: ev.kind, reference: ev.reference.trim(), description: ev.description || undefined }), 'Evidence attached',
                      () => setEv({ kind: 'satellite_detection', reference: '', description: '' }))}>Attach evidence</Button>
                </div>)}
            </Card>)}
          {tab === 'resources' && <IncidentOps inc={inc} onChanged={d.reload} />}
        </div>

        <aside className="space-y-4">
          <Card title="Field verification" subtitle="Has anyone on the ground checked this? Separate from the lifecycle status"
            actions={<VerificationPill s={inc.verification_status} />}>
            <DescList items={[
              ['Reviewed by', d.data.verification_by_name ? `${d.data.verification_by_name}, ${formatUtc(inc.verification_at)}` : 'Not yet reviewed'],
              ['Basis', inc.verification_basis ?? '—'],
            ]} />
            {inc.status === 'confirmed' && inc.verification_status !== 'field_verified' && (
              <Notice tone="warning" className="mt-3">Confirmed in the lifecycle, but not field verified.</Notice>)}
            {d.data.allowed_verification.length > 0 ? (
              <div className="mt-3 flex flex-wrap gap-2">
                {d.data.allowed_verification.map((v) => (
                  <Button key={v} size="sm" variant={v === 'field_verified' ? 'primary' : 'secondary'} onClick={() => { setVNote(''); setVTarget(v); }}>
                    {v === 'under_review' ? (inc.verification_status === 'unreviewed' ? 'Start review' : 'Reopen review')
                      : v === 'unreviewed' ? 'Return to unreviewed' : `Mark ${VERIFICATION_LABEL[v].toLowerCase()}`}
                  </Button>))}
              </div>
            ) : <div className="mt-3 text-2xs text-fg-subtle">No verification changes are available to your role at this stage.</div>}
            <div className="mt-2 text-2xs text-fg-subtle">"Field verified" needs field evidence (a field observation, photo or document). Satellite detections and model outputs never count.</div>
          </Card>
          {can('incidents.assign') && (
            <Card title="Responsible operator">
              <Select aria-label="Responsible operator" value={inc.responsible_user_id ?? ''} disabled={busy === 'assign'}
                onChange={(e) => act('assign', () => platformService.assign(inc.id, e.target.value ? Number(e.target.value) : null), 'Responsible operator updated')}>
                <option value="">Unassigned</option>
                {(members.data ?? []).filter((m) => m.organisation_id === inc.organisation_id).map((m) => <option key={m.id} value={m.id}>{m.display_name} ({m.role.replace('_', ' ')})</option>)}
              </Select>
            </Card>)}
          {canNote && (
            <Card title="Add to the record">
              <div className="space-y-3">
                <Field label="Entry type">
                  <Select value={noteKind} onChange={(e) => setNoteKind(e.target.value as 'note' | 'field_observation')}>
                    <option value="note">Note</option><option value="field_observation">Field observation</option></Select>
                </Field>
                <Field label="Text"><Textarea rows={4} value={note} onChange={(e) => setNote(e.target.value)} maxLength={5000} /></Field>
                <Button variant="primary" icon={FileEdit} disabled={!note.trim()} loading={busy === 'note'}
                  onClick={() => act('note', () => platformService.addIncidentNote(inc.id, note.trim(), noteKind), noteKind === 'note' ? 'Note added' : 'Field observation added', () => setNote(''))}>
                  Add {noteKind === 'note' ? 'note' : 'observation'}</Button>
              </div>
            </Card>)}
          <IncidentReports incidentId={inc.id} />
          <Notice tone="info">FIRELINE 360 is decision support, not an official emergency system. Contact emergency services where life or property is at risk.</Notice>
        </aside>
      </div>

      <Dialog open={transition !== null} onClose={() => setTransition(null)} tone={confirming ? 'warning' : undefined}
        title={confirming ? 'Confirm this incident' : `Move to ${transition ? STATUS_LABEL[transition].toLowerCase() : ''}`}
        description={confirming ? 'Confirmation is a human decision recorded under your name in the audit log.' : 'The change and your note are added to the timeline and audit log.'}
        footer={<>
          <Button onClick={() => setTransition(null)}>Cancel</Button>
          <Button variant="primary" disabled={confirming && !statusNote.trim()} loading={busy === 'status'}
            onClick={async () => {
              if (!transition) return;
              const ok = await act('status', () => platformService.setIncidentStatus(inc.id, transition, statusNote.trim() || undefined),
                confirming ? 'Incident confirmed' : `Status: ${STATUS_LABEL[transition]}`);
              if (ok) setTransition(null);
            }}>{confirming ? 'Confirm incident' : 'Change status'}</Button>
        </>}>
        {confirming && (
          <Notice tone="warning" className="mb-3">Satellite detections and model outputs are evidence, not confirmation. Confirm only on the basis of
            verified information (for example a ground report or an authorised observer).</Notice>)}
        <Field label={confirming ? 'Basis for confirmation' : 'Note (optional)'} required={confirming}
          hint={confirming ? 'Required. Who verified it, how and when.' : undefined}>
          <Textarea rows={4} value={statusNote} onChange={(e) => setStatusNote(e.target.value)} data-autofocus maxLength={2000} />
        </Field>
      </Dialog>

      <Dialog open={vTarget !== null} onClose={() => setVTarget(null)} tone={vTarget === 'field_verified' ? 'success' : undefined}
        title={vTarget ? (vTarget === 'under_review' ? 'Field verification: start or reopen review' : `Field verification: ${VERIFICATION_LABEL[vTarget].toLowerCase()}`) : ''}
        description="Recorded under your name in the timeline and the audit log."
        footer={<>
          <Button onClick={() => setVTarget(null)}>Cancel</Button>
          <Button variant="primary" loading={busy === 'verif'}
            disabled={(vTarget === 'field_verified' || vTarget === 'not_verified' || inc.verification_status === 'field_verified' || inc.verification_status === 'not_verified') && !vNote.trim()}
            onClick={async () => {
              if (!vTarget) return;
              const ok = await act('verif', () => platformService.setVerification(inc.id, vTarget, vNote.trim() || undefined, inc.verification_status),
                `Verification: ${VERIFICATION_LABEL[vTarget]}`);
              if (ok) setVTarget(null);
            }}>Save</Button>
        </>}>
        {vTarget === 'field_verified' && (
          <Notice tone="info" className="mb-3">Use only when people on the ground (or an authorised observer) have checked the incident. Field evidence must already be attached.</Notice>)}
        <Field label={vTarget === 'field_verified' || vTarget === 'not_verified' ? 'Basis (who checked, how and when)' : 'Note'}
          required={vTarget === 'field_verified' || vTarget === 'not_verified'}>
          <Textarea rows={4} value={vNote} onChange={(e) => setVNote(e.target.value)} data-autofocus maxLength={2000} />
        </Field>
      </Dialog>
    </div>
  );
};

export default IncidentDetailPage;
