import React, { useState } from 'react';
import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { errorMessage } from '../api';
import { intelService, ModelEntry } from '../api/services/intel.service';
import { useAuth } from '../auth/AuthContext';
import { FreshnessBadge } from '../components/intel';
import { Empty, ErrorBox, Loading, Notice, PageTitle, Panel, Stat, formatUtc, useApi } from '../components/ui';

const STATUS_CLS: Record<string, string> = { candidate: 'bg-gray-600', validated: 'bg-blue-800', approved: 'bg-amber-700', deployed: 'bg-green-800', retired: 'bg-gray-700' };

const ModelDetail: React.FC<{ m: ModelEntry; onChange: () => void }> = ({ m, onChange }) => {
  const { can } = useAuth();
  const [note, setNote] = useState('');
  const [err, setErr] = useState<string | null>(null);
  const act = async (a: 'validate' | 'approve' | 'retire') => {
    try { setErr(null); await intelService.decide(m.id, a, note); setNote(''); onChange(); } catch (e) { setErr(errorMessage(e)); }
  };
  const actions: ('validate' | 'approve' | 'retire')[] = m.status === 'candidate' ? ['validate', 'retire'] : m.status === 'validated' ? ['approve', 'retire']
    : m.status === 'approved' ? ['retire'] : m.status === 'deployed' && !m.runtime_loaded ? ['retire'] : [];
  return (
    <div className="text-sm space-y-2">
      <div className="font-semibold text-base">{m.model_id} <span className="text-gray-400">v{m.version}</span></div>
      <div className="flex flex-wrap gap-2 items-center"><span className={`px-2 py-0.5 rounded text-xs ${STATUS_CLS[m.status]}`}>{m.status}</span>
        <span className="text-xs">{m.runtime_loaded ? 'served by the engine now' : 'not served by the engine'}</span>
        <span className={`text-xs ${m.integrity === 'ok' ? 'text-green-400' : 'text-red-300'}`}>integrity: {m.integrity}</span></div>
      {m.status_note && <div className="text-gray-400">{m.status_note}</div>}
      <div><span className="text-gray-400">Type</span> {m.model_type} · <span className="text-gray-400">Quantity</span> {m.quantity}</div>
      <div><span className="text-gray-400">Trained</span> {formatUtc(m.trained_at)} · <span className="text-gray-400">Verified</span> {formatUtc(m.last_verified_at)}</div>
      <div className="font-mono text-xs break-all text-gray-400">{m.artifact_path} · sha256 {m.artifact_sha256?.slice(0, 16)}…</div>
      <div><div className="text-gray-400">Validation methodology</div>{m.validation_methodology ?? '—'}</div>
      <details><summary className="cursor-pointer text-gray-400">Evaluation metrics</summary><pre className="text-xs bg-gray-900 rounded p-2 overflow-auto max-h-64">{JSON.stringify(m.evaluation_metrics, null, 1)}</pre></details>
      <details><summary className="cursor-pointer text-gray-400">Training dataset</summary><pre className="text-xs bg-gray-900 rounded p-2 overflow-auto max-h-64">{JSON.stringify(m.training_dataset_ref, null, 1)}</pre></details>
      {(m.limitations ?? []).map((l) => <div key={l} className="text-xs text-amber-300">• {l}</div>)}
      {err && <ErrorBox message={err} />}
      {can('models.manage') && actions.length > 0 && (
        <div className="space-y-2 pt-2 border-t border-gray-700">
          <textarea aria-label="Decision note" className="w-full bg-gray-900 border border-gray-700 rounded px-2 py-1" rows={2} placeholder="Decision note (evidence reviewed, at least 10 characters)" value={note} onChange={(e) => setNote(e.target.value)} />
          <div className="flex gap-2">{actions.map((a) => <button key={a} disabled={note.trim().length < 10} onClick={() => act(a)}
            className="px-3 py-1 rounded bg-gray-700 hover:bg-gray-600 disabled:opacity-40 capitalize">{a}</button>)}</div>
          <div className="text-xs text-gray-400">Approval records a decision only. An approved artifact becomes “deployed” when an operator installs it in the engine and registry verification confirms the engine serves it.</div>
        </div>
      )}
    </div>
  );
};

const ModelsPage: React.FC = () => {
  const reg = useApi(() => intelService.models(), []);
  const mon = useApi(() => intelService.monitoring(), []);
  const runs = useApi(() => intelService.predictions(), []);
  const [sel, setSel] = useState<number | null>(null);
  const selected = reg.data?.data.find((m) => m.id === sel);
  return (
    <div className="max-w-7xl mx-auto">
      <PageTitle eyebrow="Platform" title="Models & monitoring" subtitle="Model registry with controlled promotion, plus execution history, failures, missing inputs and output distributions." />
      <Notice>A model is never replaced because a newer one scores higher. Promotion needs a human validation and approval with notes, and “deployed” is set only when the engine is verified to serve that exact artifact (SHA-256).</Notice>
      <div className="grid grid-cols-1 xl:grid-cols-2 gap-6">
        <Panel title="Model registry">
          {reg.loading && !reg.data && <Loading />}
          {reg.error && <ErrorBox message={reg.error} onRetry={reg.reload} />}
          <table className="min-w-full text-sm">
            <thead className="bg-gray-700 text-gray-300"><tr>{['Engine', 'Model', 'Version', 'Status', 'Served'].map((x) => <th key={x} className="px-2 py-1 text-left">{x}</th>)}</tr></thead>
            <tbody className="divide-y divide-gray-700">{(reg.data?.data ?? []).map((m) => (
              <tr key={m.id} onClick={() => setSel(m.id)} className={`cursor-pointer hover:bg-gray-700/50 ${sel === m.id ? 'bg-gray-700/60' : ''}`}>
                <td className="px-2 py-1">{m.engine}</td><td className="px-2 py-1">{m.model_id}</td><td className="px-2 py-1">{m.version}</td>
                <td className="px-2 py-1"><span className={`px-2 py-0.5 rounded text-xs ${STATUS_CLS[m.status]}`}>{m.status}</span></td>
                <td className="px-2 py-1">{m.runtime_loaded ? '●' : ''}</td></tr>))}</tbody>
          </table>
        </Panel>
        <Panel title="Model detail">{selected ? <ModelDetail key={selected.id} m={selected} onChange={reg.reload} /> : <Empty>Select a model.</Empty>}</Panel>
      </div>
      <Panel title="Prediction monitoring (last 7 days)">
        {mon.error && <ErrorBox message={mon.error} />}
        {mon.data && (
          <>
            {mon.data.data.source_alerts.length > 0 && (
              <Notice tone="warn">Input alerts (sensor-side uncertainty): {mon.data.data.source_alerts.map((a) => `${a.source} ${a.freshness}`).join(' · ')}</Notice>)}
            {Object.keys(mon.data.data.engines).length === 0 && <Empty>No tracked runs yet. Runs are recorded when forecasts are requested through the intelligence API.</Empty>}
            {Object.entries(mon.data.data.engines).map(([eng, e]) => (
              <div key={eng} className="mb-4">
                <div className="grid grid-cols-2 md:grid-cols-5 gap-3 mb-3">
                  <Stat label={`${eng} runs`} value={e.runs} sub={Object.entries(e.status_counts).map(([k, v]) => `${k} ${v}`).join(' · ')} />
                  <Stat label="Failure rate" value={`${(e.failure_rate * 100).toFixed(1)}%`} />
                  <Stat label="Runs with missing inputs" value={e.missing_input_runs} />
                  <Stat label="Mean duration" value={e.mean_duration_ms ? `${Math.round(e.mean_duration_ms)} ms` : '—'} />
                  <Stat label="Output shift" value={e.drift ? (e.drift.flag ? 'CHECK' : 'normal') : 'n/a'} sub={e.drift ? `robust z ${e.drift.robust_z}` : 'needs ≥ 6 runs'} />
                </div>
                {e.distribution_series.length > 1 && (
                  <div className="h-48"><ResponsiveContainer width="100%" height="100%">
                    <LineChart data={e.distribution_series}><CartesianGrid strokeDasharray="3 3" stroke="#374151" />
                      <XAxis dataKey="at" tick={{ fill: '#9ca3af', fontSize: 10 }} /><YAxis tick={{ fill: '#9ca3af', fontSize: 11 }} />
                      <Tooltip contentStyle={{ background: '#1f2937', border: '1px solid #374151' }} /><Legend />
                      <Line dataKey="mean" name="mean probability" stroke="#f97316" dot={false} /><Line dataKey="p90" name="p90" stroke="#60a5fa" dot={false} />
                    </LineChart></ResponsiveContainer></div>)}
                {e.drift && <div className="text-xs text-gray-400">{e.drift.note}</div>}
              </div>))}
          </>
        )}
        <div className="font-semibold text-sm mt-2 mb-1">Recent runs</div>
        <table className="min-w-full text-sm">
          <thead className="bg-gray-700 text-gray-300"><tr>{['When', 'Engine', 'Model', 'Status', 'Missing inputs', 'Duration', 'Input hash', 'Error'].map((x) => <th key={x} className="px-2 py-1 text-left">{x}</th>)}</tr></thead>
          <tbody className="divide-y divide-gray-700">{(runs.data?.data ?? []).map((r) => (
            <tr key={r.id} className={r.status === 'failed' ? 'text-red-300' : ''}><td className="px-2 py-1 whitespace-nowrap">{formatUtc(r.created_at)}</td>
              <td className="px-2 py-1">{r.engine}</td><td className="px-2 py-1">{r.model_version}</td><td className="px-2 py-1">{r.status}</td>
              <td className="px-2 py-1">{r.missing_inputs.length}</td><td className="px-2 py-1">{r.duration_ms ? `${Math.round(r.duration_ms)} ms` : '—'}</td>
              <td className="px-2 py-1 font-mono text-xs">{r.input_hash.slice(0, 10)}</td><td className="px-2 py-1 text-xs">{r.error ?? ''}</td></tr>))}</tbody>
        </table>
        <div className="mt-2"><FreshnessBadge f="on_demand" /> <span className="text-xs text-gray-400">Model uncertainty is described in each model's evaluation metrics; input uncertainty appears as missing inputs and source alerts.</span></div>
      </Panel>
    </div>
  );
};

export default ModelsPage;
