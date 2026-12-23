import React, { useState } from 'react';
import { Download, Eye, FileText } from 'lucide-react';
import apiClient, { errorMessage } from '../api';
import { opsService, ReportType } from '../api/services/operations.service';
import { platformService } from '../api/services/platform.service';
import { useApi } from './ui';
import {
  AsyncBlock, Button, Card, Dialog, ErrorState, Field, Input, LoadingState, Notice, Select, StatusPill,
} from '../design';

const DESC: Record<string, string> = {
  incident: 'Details, timeline, evidence references, resource assignments and the most recent recorded forecast for the location.',
  environment: 'Stored weather snapshots and station/sensor observations; missing values listed as missing.',
  risk: 'The most recent recorded Nilgiris forecast run, per cell, with model version and input hash.',
  simulation: 'BLACKOUT predicted cell counts per checkpoint, evaluation status (none for blind scenarios) and policy benchmark.',
  resources: 'Your resource directory and assignments over the period.',
  historical: 'Satellite detections per month and product.',
};

async function readBlobError(e: unknown): Promise<string> {
  let msg = errorMessage(e);
  const blob = (e as { response?: { data?: Blob } }).response?.data;
  if (blob instanceof Blob) { try { msg = JSON.parse(await blob.text()).detail ?? msg; } catch { /* keep generic */ } }
  return msg;
}

/** Downloadable reports built server-side from stored records (JSON, CSV, printable HTML), with a sandboxed preview. */
const ReportCenter: React.FC = () => {
  const cat = useApi(() => opsService.reportCatalog(), [], undefined, { key: 'reports:catalog', ttlMs: 600000 });
  const incidents = useApi(() => platformService.incidents(), [], undefined, { key: 'incidents:all', ttlMs: 10000 });
  const [params, setParams] = useState<Record<string, string>>({ incident_id: '', days: '30', scenario: 'BLIND01' });
  const [busy, setBusy] = useState<string | null>(null);
  const [err, setErr] = useState<Record<string, string>>({});
  const [preview, setPreview] = useState<{ t: ReportType; html: string | null; error: string | null } | null>(null);

  const paramsFor = (needs: string | null) => {
    const p: Record<string, unknown> = {};
    if (needs === 'incident_id') p.incident_id = params.incident_id;
    if (needs === 'days') p.days = params.days;
    if (needs === 'scenario') p.scenario = params.scenario;
    return p;
  };
  const run = async (t: ReportType, format: 'json' | 'csv' | 'html') => {
    setBusy(`${t.type}-${format}`); setErr((e) => ({ ...e, [t.type]: '' }));
    try { await opsService.downloadReport(t.type, format, paramsFor(t.needs)); } catch (e) { const m = await readBlobError(e); setErr((x) => ({ ...x, [t.type]: m })); } finally { setBusy(null); }
  };
  const openPreview = async (t: ReportType) => {
    setPreview({ t, html: null, error: null });
    try {
      const r = await apiClient.get(`/reports/generate/${t.type}`, { params: { ...paramsFor(t.needs), format: 'html' }, responseType: 'blob' });
      setPreview({ t, html: await (r.data as Blob).text(), error: null });
    } catch (e) { setPreview({ t, html: null, error: await readBlobError(e) }); }
  };
  const missingParam = (t: ReportType) => t.needs === 'incident_id' && !params.incident_id;
  const daysErr = Number.isNaN(Number(params.days)) || Number(params.days) < 1 || Number(params.days) > 3650 ? 'Between 1 and 3650 days' : null;

  return (
    <Card title="Report centre" subtitle="Generated on the server from stored records; every report states its sources, generation time, model versions and limitations">
      <AsyncBlock state={cat} loading="table">
        {(types) => (
          <div className="grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-3">
            {types.map((t) => (
              <div key={t.type} className="flex flex-col rounded-md border border-line bg-surface-2 p-3">
                <div className="flex items-start justify-between gap-2">
                  <div className="flex items-center gap-2 text-[13px] font-semibold"><FileText size={15} className="text-fg-subtle" aria-hidden />{t.label}</div>
                  {!t.allowed && <StatusPill tone="unavailable">Not permitted</StatusPill>}
                </div>
                <div className="mt-1 flex-1 text-xs text-fg-muted">{DESC[t.type]}</div>
                <div className="mt-3 space-y-2">
                  {t.needs === 'incident_id' && (
                    <Field label="Incident">
                      <Select value={params.incident_id} onChange={(e) => setParams({ ...params, incident_id: e.target.value })} disabled={!t.allowed}>
                        <option value="">Choose an incident…</option>{(incidents.data ?? []).map((i) => <option key={i.id} value={i.id}>{i.public_id} · {i.title}</option>)}</Select>
                    </Field>)}
                  {t.needs === 'days' && (
                    <Field label="Period (days)" error={daysErr}><Input type="number" min={1} max={3650} value={params.days} onChange={(e) => setParams({ ...params, days: e.target.value })} disabled={!t.allowed} /></Field>)}
                  {t.needs === 'scenario' && (
                    <Field label="Scenario">
                      <Select value={params.scenario} onChange={(e) => setParams({ ...params, scenario: e.target.value })} disabled={!t.allowed}>
                        {['CAL01', 'BLIND01', 'BLIND02'].map((s) => <option key={s} value={s}>{s}</option>)}</Select>
                    </Field>)}
                  {t.allowed ? (
                    <div className="flex flex-wrap gap-1.5">
                      <Button size="sm" variant="primary" icon={Eye} disabled={missingParam(t) || (t.needs === 'days' && !!daysErr)} onClick={() => openPreview(t)}>Preview</Button>
                      {(['html', 'csv', 'json'] as const).map((f) => (
                        <Button key={f} size="sm" icon={Download} disabled={busy !== null || missingParam(t) || (t.needs === 'days' && !!daysErr)} loading={busy === `${t.type}-${f}`}
                          onClick={() => run(t, f)}>{f.toUpperCase()}</Button>))}
                    </div>
                  ) : <div className="text-2xs text-fg-subtle">Requires permission <code>{t.permission}</code>.</div>}
                  {err[t.type] && <ErrorState message={err[t.type]} compact />}
                </div>
              </div>))}
          </div>)}
      </AsyncBlock>
      <div className="mt-3 text-2xs text-fg-subtle">Report generation is recorded in the audit log. Exported files can contain operational information; handle them according to your organisation's policy.</div>

      <Dialog open={!!preview} onClose={() => setPreview(null)} size="lg" title={preview ? `Preview: ${preview.t.label}` : ''}
        description="Rendered from the server's HTML report in an isolated frame (no scripts)."
        footer={preview && <>
          <Button onClick={() => setPreview(null)}>Close</Button>
          {(['html', 'csv', 'json'] as const).map((f) => <Button key={f} icon={Download} variant={f === 'html' ? 'primary' : 'secondary'} loading={busy === `${preview.t.type}-${f}`}
            onClick={() => run(preview.t, f)}>Export {f.toUpperCase()}</Button>)}
        </>}>
        {preview && !preview.html && !preview.error && <LoadingState variant="chart" label="Generating preview" />}
        {preview?.error && <Notice tone="warning">{preview.error}</Notice>}
        {preview?.html && <iframe title="Report preview" sandbox="" style={{ colorScheme: 'light' }}
          srcDoc={`<meta name="color-scheme" content="light"><style>html{background:#fff;color:#111}</style>${preview.html}`} className="h-[60vh] w-full rounded-md border border-line bg-white" />}
      </Dialog>
    </Card>
  );
};

export default ReportCenter;
