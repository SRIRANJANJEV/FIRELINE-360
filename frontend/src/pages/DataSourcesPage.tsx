import React, { useState } from 'react';
import { errorMessage } from '../api';
import { intelService } from '../api/services/intel.service';
import { useAuth } from '../auth/AuthContext';
import { FreshnessBadge } from '../components/intel';
import { ErrorBox, Loading, Notice, PageTitle, Panel, formatUtc, useApi } from '../components/ui';

const PULLABLE = new Set(['nasa_firms_nrt', 'open_meteo_current']);

const DataSourcesPage: React.FC = () => {
  const { can } = useAuth();
  const d = useApi(() => intelService.sources(), []);
  const [busy, setBusy] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const pull = async (id: string) => {
    setBusy(id); setMsg(null);
    try {
      const r = await intelService.runSource(id);
      setMsg(`${id}: ${r.ok ? 'succeeded' : 'FAILED'} after ${r.attempts?.length ?? 0} attempt(s)${r.ok ? '' : ` (${r.attempts?.slice(-1)[0]?.error ?? 'see log'}); nothing was fabricated`}.`);
      d.reload();
    } catch (e) { setMsg(errorMessage(e)); } finally { setBusy(null); }
  };
  return (
    <div className="max-w-7xl mx-auto">
      <PageTitle eyebrow="Platform" title="Data sources" subtitle="Inventory, freshness, ingestion history and errors for every data source." />
      <Notice>Freshness is computed from the newest stored record. Stale sources are labelled stale, and missing readings are stored as missing (never as zero).</Notice>
      {msg && <Notice tone="warn">{msg}</Notice>}
      {d.loading && !d.data && <Loading />}
      {d.error && <ErrorBox message={d.error} onRetry={d.reload} />}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">{(d.data?.data ?? []).map((s) => (
        <Panel key={s.id} title={s.name} right={<FreshnessBadge f={s.status.freshness} age={s.status.age_minutes ?? null} />}>
          <div className="text-sm space-y-1">
            <div className="text-gray-400">{s.kind} · {s.provider} · {s.access} · {s.cadence}</div>
            <div>Resolution: {s.spatial_resolution}</div><div>Units: {s.units}</div>
            {s.used_by.length > 0 && <div>Used by: {s.used_by.join(', ')}</div>}
            {s.status.data_as_of && <div>Newest data: {formatUtc(s.status.data_as_of)}</div>}
            {s.status.records !== undefined && <div>Records: {s.status.records}{s.status.missing_values ? ` (${s.status.missing_values} missing values)` : ''}{s.status.stations ? ` · ${s.status.stations} stations` : ''}</div>}
            {s.status.ingestion && (
              <div className="text-xs text-gray-400">Last attempt {formatUtc(s.status.ingestion.last_attempt)} ({s.status.ingestion.last_attempt_ok === null ? '—' : s.status.ingestion.last_attempt_ok ? 'ok' : 'failed'})
                · last success {formatUtc(s.status.ingestion.last_success)} · {s.status.ingestion.failed_runs_total} failed runs
                {s.status.ingestion.last_error && <div className="text-red-300 break-all">Last error: {s.status.ingestion.last_error}</div>}</div>)}
            {s.notes && <div className="text-amber-300">{s.notes}</div>}
            {s.limitations.map((l) => <div key={l} className="text-xs text-amber-300/90">• {l}</div>)}
            {PULLABLE.has(s.id) && can('data.ingest') && (
              <button disabled={busy !== null} onClick={() => pull(s.id)} className="mt-2 px-3 py-1 rounded bg-gray-700 hover:bg-gray-600 text-xs disabled:opacity-50">
                {busy === s.id ? 'Pulling (with retry)…' : 'Pull now'}</button>)}
          </div>
        </Panel>))}</div>
    </div>
  );
};

export default DataSourcesPage;
