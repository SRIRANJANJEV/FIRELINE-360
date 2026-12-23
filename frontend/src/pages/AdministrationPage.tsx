import React, { useState } from 'react';
import { errorMessage } from '../api';
import { identityService } from '../api/services/identity.service';
import { platformService } from '../api/services/platform.service';
import { useAuth } from '../auth/AuthContext';
import { ErrorBox, Loading, Notice, PageTitle, Panel, Stat, formatUtc, useApi } from '../components/ui';

const AdministrationPage: React.FC = () => {
  const { can } = useAuth();
  const info = useApi(() => platformService.info(), []);
  const [filter, setFilter] = useState('');
  const audit = useApi(() => identityService.audit({ action: filter || undefined, limit: 200 }), [filter]);
  const [verify, setVerify] = useState<string | null>(null);
  const d = info.data;
  return (
    <div className="max-w-7xl mx-auto">
      <PageTitle eyebrow="Platform" title="Audit & platform" subtitle="Platform status, intelligence engines, database schema and the audit trail." />
      {info.loading && !d && <Loading />}
      {info.error && <ErrorBox message={info.error} onRetry={info.reload} />}
      {d && (
        <>
          <Notice tone="warn">{d.auth.note} {d.disclaimer}</Notice>
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 mb-6">
            <Stat label="Platform version" value={d.platform_version} sub={d.architecture} />
            <Stat label="Schema" value={`v${Math.max(...d.schema.applied, 0)}`} sub={d.schema.up_to_date ? 'up to date' : `latest v${d.schema.latest}`} />
            <Stat label="Authentication" value={d.auth.enabled ? 'Enforced' : 'Off'} sub="role-based, server-side" />
            <Stat label="Platform writes" value={d.writes_enabled ? 'Enabled' : 'Read-only'} sub="PLATFORM_WRITES_ENABLED" />
          </div>
          <Panel title="Intelligence engines (read-only registry)">
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 text-sm">
              {d.engines.map((e) => (
                <div key={e.key} className="bg-gray-700/50 rounded p-3 space-y-1">
                  <div className="font-semibold">{e.name ?? e.key}</div>
                  <div>Status: <b>{e.status}</b> · model {e.model_version ?? '—'}</div>
                  {e.validation && <div className="text-gray-400">Validation: {e.validation}</div>}
                  {e.limitations?.map((l) => <div key={l} className="text-amber-300 text-xs">• {l}</div>)}
                </div>
              ))}
            </div>
          </Panel>
          <Panel title="Schema migrations">
            <ul className="text-sm space-y-1">{d.schema.migrations.map((m) => (
              <li key={m.version}>{d.schema.applied.includes(m.version) ? '✅' : '⏳'} v{m.version} — {m.name}</li>))}</ul>
          </Panel>
        </>
      )}
      <Panel title="Audit trail" right={
        <div className="flex gap-2 items-center">
          <select aria-label="Filter audit entries" className="bg-gray-900 border border-gray-700 rounded px-2 py-1 text-sm" value={filter} onChange={(e) => setFilter(e.target.value)}>
            <option value="">All actions</option>{['auth.', 'user.', 'org.', 'incident.', 'resource.', 'report.'].map((a) => <option key={a} value={a}>{a}*</option>)}
          </select>
          {can('audit.verify') && (
            <button onClick={async () => { try { const r = await identityService.verifyAudit(); setVerify(r.valid ? `Chain intact (${r.checked} entries)` : `BROKEN at entry ${r.first_invalid_id}`); } catch (e) { setVerify(errorMessage(e)); } }}
              className="px-2 py-1 rounded bg-gray-700 hover:bg-gray-600 text-sm">Verify integrity</button>
          )}
        </div>}>
        {verify && <Notice>{verify}</Notice>}
        <div className="text-xs text-gray-400 mb-2">Append-only (database triggers block edits) and hash-chained. Your view is limited to your organisation unless you are a super admin.</div>
        {audit.error && <ErrorBox message={audit.error} onRetry={audit.reload} />}
        <table className="min-w-full text-sm">
          <thead className="bg-gray-700 text-gray-300"><tr>{['When', 'Actor', 'Action', 'Entity', 'Outcome', 'IP', 'Request ID'].map((h) => <th key={h} className="px-2 py-1 text-left">{h}</th>)}</tr></thead>
          <tbody className="divide-y divide-gray-700">{(audit.data ?? []).map((a) => (
            <tr key={a.id} className={a.outcome !== 'success' ? 'text-red-300' : ''}><td className="px-2 py-1 whitespace-nowrap">{formatUtc(a.at)}</td><td className="px-2 py-1">{a.actor}</td>
              <td className="px-2 py-1 font-mono text-xs">{a.action}</td><td className="px-2 py-1">{a.entity}{a.entity_id ? ` ${a.entity_id}` : ''}</td>
              <td className="px-2 py-1">{a.outcome}</td><td className="px-2 py-1 text-gray-400">{a.ip ?? '—'}</td><td className="px-2 py-1 text-gray-500 font-mono text-xs">{a.request_id ?? '—'}</td></tr>
          ))}</tbody>
        </table>
      </Panel>
    </div>
  );
};

export default AdministrationPage;
