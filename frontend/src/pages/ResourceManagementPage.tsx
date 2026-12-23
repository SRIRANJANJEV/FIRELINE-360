import React, { useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { MapPin, Plus, Truck } from 'lucide-react';
import { errorMessage } from '../api';
import { blackoutService } from '../api/services/blackout.service';
import { opsService, Resource, ResourceStatus } from '../api/services/operations.service';
import { useAuth } from '../auth/AuthContext';
import { formatRelative, formatUtc, invalidate, useApi } from '../components/ui';
import { ResourceStatusPill } from '../components/status';
import {
  AsyncBlock, Button, Card, Column, DataTable, DescList, Dialog, EmptyState, ErrorState, Field, Input, KindTag, Kpi, Notice, PageHeader, Select, useToast,
} from '../design';

const KINDS = ['engine', 'crew', 'aircraft', 'vehicle', 'drone', 'equipment', 'other'];
const STATUSES: ResourceStatus[] = ['available', 'assigned', 'en_route', 'on_scene', 'out_of_service'];

const ResourceDetail: React.FC<{ id: number; onChanged: () => void }> = ({ id, onChanged }) => {
  const { can } = useAuth();
  const toast = useToast();
  const d = useApi(() => opsService.resource(id), [id]);
  const [loc, setLoc] = useState({ lat: '', lon: '' });
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  if (d.loading && !d.data) return <AsyncBlock state={d}>{() => null}</AsyncBlock>;
  if (!d.data) return <ErrorState message={d.error ?? 'Not found'} onRetry={d.reload} />;
  const r = d.data;
  const latN = Number(loc.lat), lonN = Number(loc.lon);
  const locErr = (loc.lat || loc.lon) && (Number.isNaN(latN) || Number.isNaN(lonN) || Math.abs(latN) > 90 || Math.abs(lonN) > 180) ? 'Enter a valid latitude and longitude' : null;
  const act = async (body: Record<string, unknown>, done: string) => {
    setBusy(true);
    try { setErr(null); await opsService.updateResource(r.id, body); d.reload(); onChanged(); toast('success', done); } catch (e) { setErr(errorMessage(e)); } finally { setBusy(false); }
  };
  return (
    <div className="space-y-4 text-[13px]">
      <div>
        <div className="flex items-center justify-between gap-2"><b className="text-[15px]">{r.name}</b><ResourceStatusPill s={r.status} /></div>
        <div className="text-xs text-fg-muted">{r.kind}{r.call_sign ? ` · ${r.call_sign}` : ''}{r.home_base ? ` · base ${r.home_base}` : ''}</div>
      </div>
      <DescList cols={2} items={[
        ['Capacity', r.capacity_value != null ? `${r.capacity_value} ${r.capacity_unit ?? ''}` : 'Not recorded'],
        ['Typical speed', r.speed_kmh ? `${r.speed_kmh} km/h` : 'Not recorded (no travel estimates)'],
        ['Last reported position', r.latitude != null ? `${r.latitude}, ${r.longitude}` : 'Unknown'],
        ['Position reported', r.location_updated_at ? `${formatRelative(r.location_updated_at)} (${r.location_source ?? '—'})` : 'Never'],
        ['Current assignment', r.open_assignment ? <Link key="a" className="text-accent" to={`/incidents/${r.open_assignment.incident_id}`}>{r.open_assignment.incident_public_id} ({r.open_assignment.status.replace('_', ' ')})</Link> : 'None'],
      ]} />
      <div className="text-2xs text-fg-subtle">Positions and statuses are as last reported by a person. FIRELINE 360 has no GPS/AVL tracking, so a resource is never shown as physically present unless someone reported it.</div>
      {err && <ErrorState message={err} compact />}
      {can('resources.manage') && (
        <div className="space-y-3 border-t border-line pt-3">
          <div className="flex flex-wrap gap-2">
            {r.status === 'available' && <Button size="sm" loading={busy} onClick={() => act({ status: 'out_of_service' }, `${r.name} marked out of service`)}>Mark out of service</Button>}
            {r.status === 'out_of_service' && <Button size="sm" loading={busy} onClick={() => act({ status: 'available' }, `${r.name} returned to service`)}>Return to service</Button>}
          </div>
          <div className="grid grid-cols-[1fr_1fr_auto] items-end gap-2">
            <Field label="Latitude" error={locErr}><Input inputMode="decimal" value={loc.lat} onChange={(e) => setLoc({ ...loc, lat: e.target.value })} /></Field>
            <Field label="Longitude"><Input inputMode="decimal" value={loc.lon} onChange={(e) => setLoc({ ...loc, lon: e.target.value })} /></Field>
            <Button icon={MapPin} disabled={!loc.lat || !loc.lon || !!locErr} loading={busy}
              onClick={() => act({ latitude: latN, longitude: lonN, location_source: 'manual' }, 'Position reported').then(() => setLoc({ lat: '', lon: '' }))}>Report</Button>
          </div>
        </div>)}
      <div className="border-t border-line pt-3">
        <div className="mb-1.5 text-[13px] font-semibold">Assignment history</div>
        {(r.assignment_history ?? []).length === 0 ? <div className="text-xs text-fg-subtle">No assignments yet.</div> : (
          <ul className="divide-y divide-line text-xs">{r.assignment_history!.map((a) => (
            <li key={a.id} className="flex items-center justify-between gap-2 py-1.5">
              <Link className="text-accent" to={`/incidents/${a.incident_id}`}>{a.incident_public_id}</Link>
              <span className="text-fg-muted">{a.status.replace('_', ' ')}</span>
              <span className="text-fg-subtle">{formatUtc(a.created_at)}{a.closed_at ? ` → ${formatUtc(a.closed_at)}` : ''}</span>
            </li>))}</ul>)}
      </div>
    </div>
  );
};

const RegisterForm: React.FC<{ onDone: (id: number) => void; onCancel: () => void }> = ({ onDone, onCancel }) => {
  const [form, setForm] = useState({ name: '', kind: 'engine', call_sign: '', capacity_value: '', capacity_unit: '', speed_kmh: '', latitude: '', longitude: '', home_base: '' });
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const f = (k: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setForm({ ...form, [k]: e.target.value });
  const num = (v: string) => (v.trim() === '' ? undefined : Number(v));
  const bad = (v: string, lo: number, hi: number) => v.trim() !== '' && (Number.isNaN(Number(v)) || Number(v) < lo || Number(v) > hi);
  const errs = {
    name: form.name && form.name.trim().length < 2 ? 'At least 2 characters' : null,
    capacity: bad(form.capacity_value, 0, 1e9) ? 'A positive number' : null,
    speed: bad(form.speed_kmh, 0.1, 1000) ? 'Between 0.1 and 1000 km/h' : null,
    lat: bad(form.latitude, -90, 90) ? 'Between −90 and 90' : null,
    lon: bad(form.longitude, -180, 180) ? 'Between −180 and 180' : null,
    pair: (form.latitude.trim() === '') !== (form.longitude.trim() === '') ? 'Give both coordinates, or neither' : null,
  };
  const invalid = form.name.trim().length < 2 || Object.values(errs).some(Boolean);
  const submit = async (e: React.FormEvent) => {
    e.preventDefault(); if (invalid) return;
    setBusy(true); setErr(null);
    try {
      const r = await opsService.createResource({ name: form.name.trim(), kind: form.kind, call_sign: form.call_sign || null, capacity_value: num(form.capacity_value) ?? null,
        capacity_unit: form.capacity_unit || null, speed_kmh: num(form.speed_kmh) ?? null, latitude: num(form.latitude) ?? null, longitude: num(form.longitude) ?? null,
        home_base: form.home_base || null });
      onDone(r.id);
    } catch (ex) { setErr(errorMessage(ex)); } finally { setBusy(false); }
  };
  return (
    <form onSubmit={submit} className="space-y-3">
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <Field label="Name" required error={errs.name} hint="Unique in your organisation"><Input value={form.name} onChange={f('name')} maxLength={120} data-autofocus /></Field>
        <Field label="Type"><Select value={form.kind} onChange={f('kind')}>{KINDS.map((k) => <option key={k} value={k}>{k}</option>)}</Select></Field>
        <Field label="Call sign"><Input value={form.call_sign} onChange={f('call_sign')} maxLength={60} /></Field>
        <Field label="Home base"><Input value={form.home_base} onChange={f('home_base')} /></Field>
        <Field label="Capacity" error={errs.capacity}><Input inputMode="decimal" value={form.capacity_value} onChange={f('capacity_value')} /></Field>
        <Field label="Capacity unit" hint="e.g. people, litres"><Input value={form.capacity_unit} onChange={f('capacity_unit')} maxLength={30} /></Field>
        <Field label="Typical speed (km/h)" error={errs.speed} hint="Used only for straight-line travel estimates"><Input inputMode="decimal" value={form.speed_kmh} onChange={f('speed_kmh')} /></Field>
        <div />
        <Field label="Latitude" error={errs.lat ?? errs.pair}><Input inputMode="decimal" value={form.latitude} onChange={f('latitude')} /></Field>
        <Field label="Longitude" error={errs.lon}><Input inputMode="decimal" value={form.longitude} onChange={f('longitude')} /></Field>
      </div>
      {err && <Notice tone="critical">{err}</Notice>}
      <div className="flex justify-end gap-2"><Button onClick={onCancel}>Cancel</Button><Button type="submit" variant="primary" loading={busy} disabled={invalid}>Register resource</Button></div>
    </form>
  );
};

const ResourceManagementPage: React.FC = () => {
  const { can } = useAuth();
  const toast = useToast();
  const list = useApi(() => opsService.resources(), [], 60000, { key: 'resources:all', ttlMs: 10000 });
  const open = useApi(() => opsService.assignments(true), [], 60000);
  const sim = useApi(() => blackoutService.benchmark(), [], undefined, { key: 'blackout:benchmark', ttlMs: 600000 });
  const [filter, setFilter] = useState<'' | ResourceStatus>('');
  const [sel, setSel] = useState<number | null>(null);
  const [adding, setAdding] = useState(false);
  const all = list.data ?? [];
  const rows: Resource[] = useMemo(() => all.filter((r) => !filter || r.status === filter), [all, filter]);
  const by = (s: ResourceStatus) => all.filter((r) => r.status === s).length;
  const refresh = () => { list.reload(); open.reload(); invalidate('resources'); };

  const cols: Column<Resource>[] = [
    { key: 'name', header: 'Resource', sort: (r) => r.name.toLowerCase(), cell: (r) => <span className="font-medium">{r.name}</span> },
    { key: 'kind', header: 'Type', hideBelow: 'sm', sort: (r) => r.kind, cell: (r) => <span className="text-fg-muted">{r.kind}</span> },
    { key: 'status', header: 'Status', sort: (r) => STATUSES.indexOf(r.status), cell: (r) => <ResourceStatusPill s={r.status} /> },
    { key: 'cap', header: 'Capacity', hideBelow: 'lg', cell: (r) => <span className="text-fg-muted">{r.capacity_value != null ? `${r.capacity_value} ${r.capacity_unit ?? ''}` : '—'}</span> },
    { key: 'loc', header: 'Position reported', hideBelow: 'md', sort: (r) => r.location_updated_at ?? '', cell: (r) => <span className="text-fg-muted">{r.latitude != null ? formatRelative(r.location_updated_at) : 'Unknown'}</span> },
    { key: 'asg', header: 'Assignment', hideBelow: 'md', cell: (r) => (r.open_assignment ? <span className="font-mono text-xs">{r.open_assignment.incident_public_id}</span> : <span className="text-fg-subtle">—</span>) },
  ];

  return (
    <div className="mx-auto max-w-[1600px]">
      <PageHeader eyebrow="Operate" title="Resources" description="Your organisation's real resources: availability, last reported position, assignments and history."
        actions={can('resources.manage') && <Button variant="primary" icon={Plus} onClick={() => setAdding(true)}>Register resource</Button>} />
      <div className="mb-4 grid grid-cols-2 gap-2 md:grid-cols-4">
        <Kpi label="Available" value={list.data ? by('available') : null} tone={list.data && by('available') ? 'success' : undefined} />
        <Kpi label="Committed" value={list.data ? by('assigned') + by('en_route') + by('on_scene') : null} hint="Assigned, en route or on scene (reported)" />
        <Kpi label="Out of service" value={list.data ? by('out_of_service') : null} />
        <Kpi label="Total registered" value={list.data ? all.length : null} hint={list.data ? `${all.filter((r) => r.latitude == null).length} without a reported position` : undefined} />
      </div>
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-3">
        <div className="space-y-4 xl:col-span-2">
          <Card title="Directory" actions={(
            <Select aria-label="Filter by status" className="w-44" value={filter} onChange={(e) => setFilter(e.target.value as ResourceStatus | '')}>
              <option value="">All statuses</option>{STATUSES.map((s) => <option key={s} value={s}>{s.replace(/_/g, ' ')}</option>)}</Select>)}>
            <AsyncBlock state={list} loading="table">
              {() => <DataTable rows={rows} columns={cols} rowKey={(r) => r.id} onRowClick={(r) => setSel(r.id)} caption="Resources"
                rowClassName={(r) => (r.id === sel ? '!bg-accent-soft' : undefined)}
                empty={all.length === 0 ? 'No resources registered yet.' : 'No resources with this status.'} />}
            </AsyncBlock>
          </Card>
          <Card title="Open assignments" subtitle="Human decisions made from incident workspaces" bodyClassName="p-0">
            <AsyncBlock state={open} empty={(a) => a.length === 0} emptyText="No resources are committed to incidents.">
              {(a) => (
                <ul className="divide-y divide-line">{a.map((x) => (
                  <li key={x.id} className="flex flex-wrap items-center justify-between gap-2 px-4 py-2 text-[13px]">
                    <span><b>{x.resource_name}</b> → <Link className="text-accent" to={`/incidents/${x.incident_id}`}>{x.incident_public_id}</Link> <span className="text-fg-muted">{x.incident_title}</span></span>
                    <span className="text-2xs text-fg-subtle">{x.status.replace('_', ' ')} · since {formatUtc(x.created_at)}</span>
                  </li>))}</ul>)}
            </AsyncBlock>
          </Card>
        </div>
        <div className="space-y-4">
          <Card title="Resource detail">{sel ? <ResourceDetail key={sel} id={sel} onChanged={refresh} /> : <EmptyState compact icon={Truck}>Select a resource to see its detail and history.</EmptyState>}</Card>
          <Card title="Simulation units" subtitle="BLACKOUT competition grid; not real resources" actions={<KindTag kind="simulation" />}>
            <Notice tone="info" className="mb-3">These units exist only inside the BLACKOUT simulation. Their allocation is scored as predicted-risk coverage; containment is not measured.</Notice>
            <AsyncBlock state={sim} compact>
              {(s) => <div className="text-[13px]">Primary version {s.version}: {Object.keys(s.results).length} scenarios × {Object.keys(Object.values(s.results)[0] ?? {}).length} policies benchmarked.{' '}
                <Link className="text-accent" to="/blackout">Open simulation</Link></div>}
            </AsyncBlock>
          </Card>
        </div>
      </div>
      <Dialog open={adding} onClose={() => setAdding(false)} title="Register resource" description="Adds a real resource to your organisation's directory. Positions are self-reported.">
        <RegisterForm onCancel={() => setAdding(false)} onDone={(id) => { setAdding(false); refresh(); setSel(id); toast('success', 'Resource registered'); }} />
      </Dialog>
    </div>
  );
};

export default ResourceManagementPage;
