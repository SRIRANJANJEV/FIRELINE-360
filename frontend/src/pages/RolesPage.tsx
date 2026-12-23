import React from 'react';
import { identityService } from '../api/services/identity.service';
import { ErrorBox, Loading, Notice, PageTitle, Panel, useApi } from '../components/ui';

/** Read-only permission matrix, served by the backend (the single source of truth used for enforcement). */
const RolesPage: React.FC = () => {
  const m = useApi(() => identityService.roles(), []);
  return (
    <div className="max-w-7xl mx-auto">
      <PageTitle eyebrow="Platform" title="Roles & permissions" subtitle="Enforced by the API on every request. Role assignment happens in Users." />
      <Notice>Nobody can grant a role above their own, change their own role or status, or manage a user of equal or higher rank (super admins excepted).</Notice>
      {m.loading && !m.data && <Loading />}
      {m.error && <ErrorBox message={m.error} />}
      {m.data && (
        <Panel>
          <div className="overflow-x-auto">
            <table className="min-w-full text-sm">
              <thead className="bg-gray-700 text-gray-300"><tr><th className="px-2 py-1 text-left">Permission</th>
                {m.data.roles.map((r) => <th key={r.key} className="px-2 py-1 text-center">{r.label}</th>)}</tr></thead>
              <tbody className="divide-y divide-gray-700">{Object.entries(m.data.permissions).map(([p, desc]) => (
                <tr key={p}><td className="px-2 py-1"><div className="font-mono text-xs">{p}</div><div className="text-gray-400 text-xs">{desc}</div></td>
                  {m.data!.roles.map((r) => <td key={r.key} className="px-2 py-1 text-center">{m.data!.grants[r.key].includes(p) ? <span className="text-green-400">●</span> : <span className="text-gray-600">·</span>}</td>)}</tr>
              ))}</tbody>
            </table>
          </div>
        </Panel>
      )}
    </div>
  );
};

export default RolesPage;
