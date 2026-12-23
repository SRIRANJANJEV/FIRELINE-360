import React, { useMemo, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { Plus, Search } from 'lucide-react';
import { errorMessage } from '../api';
import { Incident, IncidentStatus, platformService, STATUS_LABEL } from '../api/services/platform.service';
import { useAuth } from '../auth/AuthContext';
import { formatUtc, invalidate, useApi } from '../components/ui';
import { INCIDENT_FLOW, SeverityPill, StatusBadge, VerificationPill } from '../components/status';
import {
  AsyncBlock, Button, Card, Column, DataTable, Dialog, Field, Input, Kpi, Notice, PageHeader, Select, Textarea,
} from '../design';

export { StatusBadge } from '../components/status';

const SEVERITIES = ['unknown', 'low', 'moderate', 'high', 'extreme'];
const SOURCES: [string, string][] = [['manual', 'Manual entry'], ['field_report', 'Field report'], ['public_report', 'Public report'],
  ['satellite_detection', 'Satellite detection'], ['engine_alert', 'Engine alert']];

const DeclareForm: React.FC<{ det: string | null; lat: string | null; lon: string | null; onDone: (id: number) => void; onCancel: () => void }> = (
  { det, lat, lon, onDone, onCancel },
) => {
  const [form, setForm] = useState({ title: det ? 'Investigate satellite thermal detection' : '', status: 'draft' as 'draft' | 'reported', severity: 'unknown',
    latitude: lat ?? '', longitude: lon ?? '', location_name: '', observation_time: '',
    description: det ? 'Opened from an unverified satellite thermal anomaly; requires ground verification.' : '',
    source: det ? 'satellite_detection' : 'manual', source_ref: det ?? '' });
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const f = (k: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) => setForm({ ...form, [k]: e.target.value });
  const latErr = form.latitude !== '' && (Number.isNaN(Number(form.latitude)) || Math.abs(Number(form.latitude)) > 90) ? 'Latitude must be between −90 and 90' : null;
  const lonErr = form.longitude !== '' && (Number.isNaN(Number(form.longitude)) || Math.abs(Number(form.longitude)) > 180) ? 'Longitude must be between −180 and 180' : null;
  const pairErr = (form.latitude === '') !== (form.longitude === '') ? 'Give both latitude and longitude, or neither' : null;
  const titleErr = form.title.trim().length > 0 && form.title.trim().length < 3 ? 'At least 3 characters' : null;
  const invalid = !!(latErr || lonErr || pairErr || titleErr || form.title.trim().length < 3);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (invalid) return;
    setBusy(true); setErr(null);
    try {
      const inc = await platformService.createIncident({
        title: form.title.trim(), status: form.status, severity: form.severity, source: form.source, description: form.description || undefined,
        location_name: form.location_name || undefined, source_ref: form.source_ref || undefined,
        latitude: form.latitude ? Number(form.latitude) : null, longitude: form.longitude ? Number(form.longitude) : null,
        observation_time: form.observation_time ? new Date(form.observation_time).toISOString() : null,
      });
      invalidate('incidents');
      onDone(inc.id);
    } catch (ex) { setErr(errorMessage(ex)); } finally { setBusy(false); }
  };

  return (
    <form onSubmit={submit} className="space-y-3" id="declare-incident">
      {det && <Notice tone="warning">Pre-filled from satellite observation <b>{det}</b>. It starts as a draft: the detection is evidence, not a confirmed fire.</Notice>}
      <Field label="Title" required error={titleErr}><Input value={form.title} onChange={f('title')} maxLength={200} data-autofocus /></Field>
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <Field label="Initial status" hint="Only authorised people can later confirm an incident">
          <Select value={form.status} onChange={f('status')}><option value="draft">Draft (not yet shared)</option><option value="reported">Reported</option></Select>
        </Field>
        <Field label="Severity (initial estimate)">
          <Select value={form.severity} onChange={f('severity')}>{SEVERITIES.map((s) => <option key={s} value={s}>{s}</option>)}</Select>
        </Field>
      </div>
      <Field label="Location name"><Input value={form.location_name} onChange={f('location_name')} maxLength={200} placeholder="e.g. Doddabetta slope" /></Field>
      <div className="grid grid-cols-2 gap-3">
        <Field label="Latitude" error={latErr ?? pairErr}><Input inputMode="decimal" value={form.latitude} onChange={f('latitude')} placeholder="11.40" /></Field>
        <Field label="Longitude" error={lonErr}><Input inputMode="decimal" value={form.longitude} onChange={f('longitude')} placeholder="76.73" /></Field>
      </div>
      <Field label="Observation time" hint="Your local time; stored in UTC"><Input type="datetime-local" value={form.observation_time} onChange={f('observation_time')} /></Field>
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <Field label="Source"><Select value={form.source} onChange={f('source')}>{SOURCES.map(([k, v]) => <option key={k} value={k}>{v}</option>)}</Select></Field>
        <Field label="Source reference"><Input value={form.source_ref} onChange={f('source_ref')} placeholder="Caller, detection ID…" /></Field>
      </div>
      <Field label="Description"><Textarea rows={3} value={form.description} onChange={f('description')} maxLength={5000} /></Field>
      {err && <Notice tone="critical">{err}</Notice>}
      <div className="flex justify-end gap-2 pt-1">
        <Button onClick={onCancel}>Cancel</Button>
        <Button type="submit" variant="primary" loading={busy} disabled={invalid}>Create incident</Button>
      </div>
    </form>
  );
};

/** Incident directory with filters, lifecycle counts and declaration dialog. */
const IncidentCommandPage: React.FC = () => {
  const { can } = useAuth();
  const nav = useNavigate();
  const [params, setParams] = useSearchParams();
  const det = params.get('from_detection');
  const [status, setStatus] = useState(params.get('status') ?? '');
  const [q, setQ] = useState('');
  const [open, setOpen] = useState(!!det && can('incidents.create'));
  const all = useApi(() => platformService.incidents(), [], 60000, { key: 'incidents:all', ttlMs: 10000 });

  const counts = useMemo(() => (all.data ?? []).reduce<Record<string, number>>((m, i) => ({ ...m, [i.status]: (m[i.status] ?? 0) + 1 }), {}), [all.data]);
  const rows = useMemo(() => {
    const needle = q.trim().toLowerCase();
    return (all.data ?? []).filter((i) => (!status || i.status === status)
      && (!needle || [i.title, i.public_id, i.location_name].some((x) => x?.toLowerCase().includes(needle))));
  }, [all.data, status, q]);
  const active = (counts.confirmed ?? 0) + (counts.active_response ?? 0) + (counts.monitoring ?? 0);
  const pending = (counts.reported ?? 0) + (counts.under_investigation ?? 0);

  const cols: Column<Incident>[] = [
    { key: 'id', header: 'ID', width: '132px', sort: (i) => i.id, cell: (i) => <Link className="font-mono text-xs text-accent hover:underline" to={`/incidents/${i.id}`}>{i.public_id}</Link> },
    { key: 'title', header: 'Title', sort: (i) => i.title.toLowerCase(), cell: (i) => <span className="line-clamp-2">{i.title}</span> },
    { key: 'status', header: 'Status', sort: (i) => INCIDENT_FLOW.indexOf(i.status), cell: (i) => <StatusBadge s={i.status} /> },
    { key: 'verif', header: 'Field verification', hideBelow: 'md', sort: (i) => ['unreviewed', 'under_review', 'not_verified', 'field_verified'].indexOf(i.verification_status), cell: (i) => <VerificationPill s={i.verification_status} /> },
    { key: 'sev', header: 'Severity', hideBelow: 'sm', sort: (i) => SEVERITIES.indexOf(i.severity), cell: (i) => <SeverityPill s={i.severity} /> },
    { key: 'loc', header: 'Location', hideBelow: 'md', cell: (i) => <span className="text-fg-muted">{i.location_name ?? (i.latitude !== null ? `${i.latitude?.toFixed(3)}, ${i.longitude?.toFixed(3)}` : '—')}</span> },
    { key: 'src', header: 'Source', hideBelow: 'lg', cell: (i) => <span className="text-fg-muted">{i.source.replace(/_/g, ' ')}</span> },
    { key: 'created', header: 'Created (UTC)', hideBelow: 'md', sort: (i) => i.created_at, cell: (i) => <span className="whitespace-nowrap text-fg-muted">{formatUtc(i.created_at).replace(' UTC', '')}</span> },
  ];

  const closeDialog = () => { setOpen(false); if (det) { params.delete('from_detection'); params.delete('lat'); params.delete('lon'); setParams(params, { replace: true }); } };

  return (
    <div className="mx-auto max-w-[1600px]">
      <PageHeader eyebrow="Operate" title="Incidents"
        description="Your organisation's incident directory: lifecycle, evidence and timeline. Satellite detections and model outputs are attached as evidence only; they never create or confirm an incident."
        actions={can('incidents.create') && <Button variant="primary" icon={Plus} onClick={() => setOpen(true)}>Declare incident</Button>} />

      <div className="mb-4 grid grid-cols-2 gap-2 md:grid-cols-4">
        <Kpi label="Confirmed / active" value={all.data ? active : null} tone={active ? 'critical' : undefined} hint="Confirmed, active response, monitoring" />
        <Kpi label="Awaiting verification" value={all.data ? pending : null} tone={pending ? 'warning' : undefined} hint="Reported or under investigation" />
        <Kpi label="Drafts" value={all.data ? counts.draft ?? 0 : null} hint="Not yet reported" />
        <Kpi label="Closed" value={all.data ? (counts.resolved ?? 0) + (counts.archived ?? 0) : null} hint="Resolved or archived" />
      </div>

      <Card title="Incident directory" subtitle={all.data ? `${rows.length} of ${all.data.length} visible to you` : undefined}
        actions={(
          <div className="flex flex-wrap items-center gap-2">
            <div className="relative">
              <Search size={14} className="pointer-events-none absolute left-2 top-1/2 -translate-y-1/2 text-fg-subtle" aria-hidden />
              <Input aria-label="Search incidents" className="w-48 pl-7" placeholder="Title, ID or place" value={q} onChange={(e) => setQ(e.target.value)} />
            </div>
            <Select aria-label="Filter by status" className="w-44" value={status} onChange={(e) => setStatus(e.target.value)}>
              <option value="">All statuses</option>
              {INCIDENT_FLOW.map((k) => <option key={k} value={k}>{STATUS_LABEL[k as IncidentStatus]}{counts[k] ? ` (${counts[k]})` : ''}</option>)}
            </Select>
          </div>)}>
        <AsyncBlock state={all} loading="table">
          {() => <DataTable rows={rows} columns={cols} rowKey={(i) => i.id} onRowClick={(i) => nav(`/incidents/${i.id}`)} caption="Incidents"
            initialSort={{ key: 'created', dir: 'desc' }} empty={all.data?.length ? 'No incidents match these filters.' : 'No incidents visible to you yet.'} />}
        </AsyncBlock>
      </Card>

      <Dialog open={open} onClose={closeDialog} title="Declare incident" size="md"
        description="Creates a record for your organisation. It is not an official emergency report; call emergency services where life or property is at risk.">
        <DeclareForm det={det} lat={params.get('lat')} lon={params.get('lon')} onCancel={closeDialog} onDone={(id) => { setOpen(false); nav(`/incidents/${id}`); }} />
      </Dialog>
    </div>
  );
};

export default IncidentCommandPage;
