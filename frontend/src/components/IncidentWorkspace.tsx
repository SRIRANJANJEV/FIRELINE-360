import React, { useState } from 'react';
import { CircleMarker, MapContainer, TileLayer, Tooltip } from 'react-leaflet';
import 'leaflet/dist/leaflet.css';
import { Download, Lightbulb, Play } from 'lucide-react';
import apiClient, { errorMessage } from '../api';
import { Assignment, opsService } from '../api/services/operations.service';
import { Incident } from '../api/services/platform.service';
import { useAuth } from '../auth/AuthContext';
import { formatUtc, invalidate, useApi } from './ui';
import {
  AsyncBlock, Button, Card, EmptyState, ErrorState, KindTag, LoadingState, Notice, StatusPill, Tone, useToast,
} from '../design';

const NEXT: Record<string, string[]> = { assigned: ['en_route', 'on_scene', 'released', 'cancelled'], en_route: ['on_scene', 'released', 'cancelled'], on_scene: ['released'] };
const ASG_TONE: Record<Assignment['status'], Tone> = { assigned: 'warning', en_route: 'advisory', on_scene: 'critical', released: 'success', cancelled: 'unavailable' };
const ASG_LABEL: Record<string, string> = { assigned: 'Assigned', en_route: 'En route', on_scene: 'On scene', released: 'Released', cancelled: 'Cancelled' };

/** Resource assignments (human decisions) and, kept visually separate, algorithmic suggestions. All changes go through the API. */
export const IncidentOps: React.FC<{ inc: Incident; onChanged: () => void }> = ({ inc, onChanged }) => {
  const { can, user } = useAuth();
  const toast = useToast();
  const asg = useApi(() => (can('resources.read') ? opsService.incidentAssignments(inc.id) : Promise.resolve([])), [inc.id]);
  const [showRec, setShowRec] = useState(false);
  const rec = useApi(() => (showRec ? opsService.recommendations(inc.id) : Promise.resolve(null)), [inc.id, showRec]);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  if (!can('resources.read')) return <Notice tone="info">Resource assignments are not available to your role.</Notice>;
  const mayAssign = can('resources.assign') && (user?.role !== 'field_operator' || user.id === inc.responsible_user_id)
    && !['draft', 'resolved', 'archived'].includes(inc.status);
  const act = async (key: string, fn: () => Promise<unknown>, done: string) => {
    setBusy(key);
    try { setErr(null); await fn(); asg.reload(); rec.reload(); invalidate('resources'); onChanged(); toast('success', done); } catch (e) { setErr(errorMessage(e)); } finally { setBusy(null); }
  };
  return (
    <div className="space-y-4">
      {err && <ErrorState message={err} title="Action not completed" />}
      <Card title="Assigned resources" subtitle="Human decisions, with status as reported by people (no GPS tracking)" bodyClassName="p-0">
        <AsyncBlock state={asg} loading="table" empty={(a) => a.length === 0} emptyText="No resources assigned to this incident.">
          {(rows) => (
            <ul className="divide-y divide-line">
              {rows.map((a) => (
                <li key={a.id} className="px-4 py-2.5 text-[13px]">
                  <div className="flex items-center justify-between gap-2">
                    <b className="truncate">{a.resource_name}</b>
                    <StatusPill tone={ASG_TONE[a.status]}>{ASG_LABEL[a.status] ?? a.status}</StatusPill>
                  </div>
                  <div className="mt-0.5 text-2xs text-fg-subtle">Assigned {formatUtc(a.created_at)} · human decision{a.recommendation ? ' (a suggestion was shown)' : ''}
                    {a.closed_at ? ` · closed ${formatUtc(a.closed_at)}` : ''}{a.note ? ` · “${a.note}”` : ''}</div>
                  {mayAssign && NEXT[a.status] && (
                    <div className="mt-1.5 flex flex-wrap gap-1">{NEXT[a.status].map((s) => (
                      <Button key={s} size="sm" variant={s === 'cancelled' ? 'ghost' : 'secondary'} loading={busy === `${a.id}-${s}`}
                        onClick={() => act(`${a.id}-${s}`, () => opsService.assignmentStatus(a.id, s), `${a.resource_name}: ${ASG_LABEL[s]}`)}>Mark {ASG_LABEL[s].toLowerCase()}</Button>))}</div>)}
                </li>))}
            </ul>)}
        </AsyncBlock>
      </Card>

      {mayAssign && (
        <section aria-label="Algorithmic suggestions" className="rounded-lg border border-dashed border-advisory-line bg-advisory-bg/40">
          <div className="flex items-center justify-between gap-2 px-4 py-2.5">
            <div className="flex items-center gap-2 text-[13px] font-semibold"><Lightbulb size={15} className="text-advisory" aria-hidden /> Suggestions</div>
            <Button size="sm" variant="ghost" onClick={() => setShowRec((x) => !x)} aria-expanded={showRec}>{showRec ? 'Hide' : 'Show'} suggestions</Button>
          </div>
          {showRec && (
            <div className="border-t border-dashed border-advisory-line px-4 py-3">
              <div className="mb-2 text-2xs font-semibold uppercase tracking-wider text-advisory">Algorithmic suggestion · not a decision</div>
              {rec.loading && !rec.data ? <LoadingState /> : rec.error ? <ErrorState message={rec.error} onRetry={rec.reload} compact /> : rec.data && (
                <>
                  {rec.data.reason && <div className="mb-2 text-xs text-fg-muted">{rec.data.reason}</div>}
                  {rec.data.candidates.length === 0 && !rec.data.reason && <EmptyState compact>No available resources in your organisation.</EmptyState>}
                  <ul className="divide-y divide-line text-[13px]">
                    {rec.data.candidates.map((c) => (
                      <li key={c.resource_id} className="flex items-center justify-between gap-3 py-2">
                        <span className="min-w-0">{c.name} <span className="text-2xs text-fg-subtle">{c.kind}{c.capacity ? ` · ${c.capacity}` : ''}</span>
                          <span className="block text-2xs text-fg-muted">{c.distance_km == null ? (c.note ?? 'distance unknown') : `${c.distance_km} km straight line`}
                            {c.travel_minutes_estimate != null ? ` · ~${c.travel_minutes_estimate} min estimate` : ''}{c.location_age_minutes != null ? ` · location ${c.location_age_minutes} min old` : ''}</span></span>
                        <Button size="sm" variant="primary" loading={busy === `rec-${c.resource_id}`}
                          onClick={() => act(`rec-${c.resource_id}`, () => opsService.assign(inc.id, c.resource_id, undefined, c as unknown as Record<string, unknown>), `${c.name} assigned`)}>
                          Assign (my decision)</Button>
                      </li>))}
                  </ul>
                  {rec.data.limitations && rec.data.limitations.length > 0 && (
                    <ul className="mt-2 space-y-0.5 text-2xs text-fg-subtle">{rec.data.limitations.map((l) => <li key={l}>• {l}</li>)}</ul>)}
                </>)}
            </div>)}
        </section>)}
    </div>
  );
};

export const IncidentMap: React.FC<{ lat: number; lon: number; label: string }> = ({ lat, lon, label }) => (
  <Card title="Position" subtitle={`${lat}, ${lon} · as entered; precision not verified`} padded={false}>
    <div className="h-56 overflow-hidden rounded-b-lg" role="region" aria-label={`Map of ${label}`}>
      <MapContainer center={[lat, lon]} zoom={11} style={{ height: '100%', width: '100%', zIndex: 0 }} scrollWheelZoom={false}>
        <TileLayer attribution='&copy; OpenStreetMap contributors' url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png" />
        <CircleMarker center={[lat, lon]} radius={9} pathOptions={{ color: '#fff', fillColor: '#e5484d', fillOpacity: 0.9 }}><Tooltip permanent>{label}</Tooltip></CircleMarker>
      </MapContainer>
    </div>
  </Card>
);

/** Runs a tracked point forecast only when asked (it fetches live weather inputs). */
export const IncidentForecast: React.FC<{ inc: Incident }> = ({ inc }) => {
  interface PointEnv { model_version: string | null; prediction_record_id: number | null;
    data: { cell_geometry?: { cell_id: string }; cell?: { predictions?: { date: string; probability: number | null }[] } } }
  const [state, setState] = useState<{ loading: boolean; err?: string; data?: PointEnv }>({ loading: false });
  if (inc.latitude === null || inc.longitude === null) return null;
  const run = async () => {
    setState({ loading: true });
    try { setState({ loading: false, data: (await apiClient.get('/intel/nilgiris/forecast/point', { params: { lat: inc.latitude, lon: inc.longitude }, timeout: 90000 })).data }); }
    catch (e) { setState({ loading: false, err: errorMessage(e) }); }
  };
  const d = state.data?.data;
  return (
    <Card title="Related forecast" subtitle="Nilgiris detection-likelihood model, on request" actions={<KindTag kind="prediction" />}>
      {!state.data && !state.loading && !state.err && (
        <div className="flex flex-wrap items-center gap-3">
          <Button icon={Play} size="sm" onClick={run}>Run forecast for this location</Button>
          <span className="text-xs text-fg-subtle">Fetches current weather inputs; recorded for monitoring.</span>
        </div>)}
      {state.loading && <LoadingState label="Running forecast (fetching weather inputs)" />}
      {state.err && <ErrorState message={state.err.includes('Not found') ? 'This location is outside the Nilgiris model region.' : state.err} onRetry={run} />}
      {d && (
        <div className="space-y-2 text-[13px]">
          <div className="text-xs text-fg-muted">Cell {d.cell_geometry?.cell_id} · model {state.data?.model_version} · run #{state.data?.prediction_record_id}</div>
          <ul className="divide-y divide-line">{(d.cell?.predictions ?? []).map((p) => (
            <li key={p.date} className="flex justify-between py-1"><span className="text-fg-muted">{p.date}</span><b>{p.probability == null ? 'missing input' : `${(p.probability * 100).toFixed(1)}%`}</b></li>))}</ul>
          <Notice tone="info">Probability that a satellite detects a thermal anomaly in the ~28 km cell that day. It does not confirm, rule out or size this incident.</Notice>
        </div>)}
    </Card>
  );
};

export const IncidentReports: React.FC<{ incidentId: number }> = ({ incidentId }) => {
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const get = async (f: 'json' | 'csv' | 'html') => {
    setBusy(f); setErr(null);
    try { await opsService.downloadReport('incident', f, { incident_id: incidentId }); } catch (e) { setErr(errorMessage(e)); } finally { setBusy(null); }
  };
  return (
    <Card title="Incident report" subtitle="Built from stored records with sources, generation time and limitations">
      <div className="flex flex-wrap gap-2">{(['html', 'csv', 'json'] as const).map((f) => (
        <Button key={f} size="sm" icon={Download} loading={busy === f} onClick={() => get(f)}>{f.toUpperCase()}</Button>))}</div>
      <div className="mt-2 text-2xs text-fg-subtle">HTML is printable. Downloads are recorded in the audit log.</div>
      {err && <div className="mt-2"><ErrorState message={err} compact /></div>}
    </Card>
  );
};
