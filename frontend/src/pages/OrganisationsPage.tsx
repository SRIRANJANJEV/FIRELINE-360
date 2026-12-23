import React, { useState } from 'react';
import { errorMessage } from '../api';
import { identityService, Org } from '../api/services/identity.service';
import { useAuth } from '../auth/AuthContext';
import { Empty, ErrorBox, Loading, PageTitle, Panel, formatUtc, useApi } from '../components/ui';
import { inputCls } from './LoginPage';

const KINDS = ['forestry', 'disaster_management', 'research', 'other'];

const OrgEditor: React.FC<{ org: Org; onSaved: () => void; canSuspend: boolean; isOwn: boolean }> = ({ org, onSaved, canSuspend, isOwn }) => {
  const detail = useApi(() => identityService.org(org.id), [org.id]);
  const [form, setForm] = useState({ name: org.name, contact_email: org.contact_email ?? '', region: org.region ?? '', settings: '' });
  const [err, setErr] = useState<string | null>(null);
  const save = async () => {
    try {
      setErr(null);
      const settings = form.settings.trim() ? JSON.parse(form.settings) : undefined;
      await identityService.updateOrg(org.id, { name: form.name, contact_email: form.contact_email || undefined, region: form.region || undefined, settings });
      onSaved(); detail.reload();
    } catch (e) { setErr(e instanceof SyntaxError ? 'Settings must be valid JSON' : errorMessage(e)); }
  };
  return (
    <div className="space-y-2 text-sm">
      <div className="text-gray-400">Identifier <b className="text-white font-mono">{org.slug}</b> · {org.kind} · created {formatUtc(org.created_at)}</div>
      {detail.data && <div className="text-gray-400">Users: {Object.entries(detail.data.user_counts).map(([k, v]) => `${k} ${v}`).join(' · ') || 'none'}</div>}
      <input aria-label="Name" className={inputCls} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder="Name" />
      <input aria-label="Contact email" className={inputCls} value={form.contact_email} onChange={(e) => setForm({ ...form, contact_email: e.target.value })} placeholder="Contact email" />
      <input aria-label="Region" className={inputCls} value={form.region} onChange={(e) => setForm({ ...form, region: e.target.value })} placeholder="Region" />
      <textarea aria-label="Organisation settings (JSON)" className={inputCls} rows={4} placeholder={`Settings JSON (current: ${JSON.stringify(detail.data?.settings ?? {})})`}
        value={form.settings} onChange={(e) => setForm({ ...form, settings: e.target.value })} />
      {err && <ErrorBox message={err} />}
      <div className="flex gap-2">
        <button onClick={save} className="px-3 py-1.5 rounded bg-orange-700 hover:bg-orange-600">Save</button>
        {canSuspend && !isOwn && (
          <button onClick={async () => { try { await identityService.setOrgStatus(org.id, org.status === 'suspended' ? 'active' : 'suspended'); onSaved(); } catch (e) { setErr(errorMessage(e)); } }}
            className="px-3 py-1.5 rounded bg-gray-700 hover:bg-gray-600">{org.status === 'suspended' ? 'Reactivate' : 'Suspend'}</button>
        )}
      </div>
    </div>
  );
};

const OrganisationsPage: React.FC = () => {
  const { user, can } = useAuth();
  const orgs = useApi(() => identityService.orgs(), []);
  const [sel, setSel] = useState<number | null>(user?.organisation_id ?? null);
  const [form, setForm] = useState({ slug: '', name: '', kind: 'forestry', contact_email: '', region: '' });
  const [err, setErr] = useState<string | null>(null);
  const create = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      setErr(null);
      const o = await identityService.createOrg({ ...form, contact_email: form.contact_email || undefined, region: form.region || undefined });
      setForm({ slug: '', name: '', kind: 'forestry', contact_email: '', region: '' }); orgs.reload(); setSel(o.id);
    } catch (ex) { setErr(errorMessage(ex)); }
  };
  const selected = orgs.data?.find((o) => o.id === sel);
  return (
    <div className="max-w-7xl mx-auto">
      <PageTitle eyebrow="Platform" title="Organisations" subtitle={can('orgs.read_all') ? 'All organisations on the platform' : 'Your organisation profile and settings'} />
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div>
          <Panel title="Directory">
            {orgs.loading && !orgs.data && <Loading />}
            {orgs.error && <ErrorBox message={orgs.error} />}
            <ul className="divide-y divide-gray-700 text-sm">{(orgs.data ?? []).map((o) => (
              <li key={o.id}><button onClick={() => setSel(o.id)} className={`w-full text-left py-2 px-1 hover:bg-gray-700/50 ${sel === o.id ? 'bg-gray-700/60' : ''}`}>
                {o.name} <span className="text-gray-500 font-mono">{o.slug}</span>
                <span className={`ml-2 px-2 py-0.5 rounded text-xs ${o.status === 'suspended' ? 'bg-red-800' : 'bg-green-800'}`}>{o.status}</span></button></li>
            ))}</ul>
          </Panel>
          {can('orgs.manage') && (
            <Panel title="Create organisation">
              <form onSubmit={create} className="space-y-2 text-sm">
                <input aria-label="Identifier" className={inputCls} required placeholder="Identifier (lowercase, e.g. tn-forest-dept)" value={form.slug} onChange={(e) => setForm({ ...form, slug: e.target.value })} />
                <input aria-label="Name" className={inputCls} required placeholder="Name" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
                <select aria-label="Organisation type" className={inputCls} value={form.kind} onChange={(e) => setForm({ ...form, kind: e.target.value })}>{KINDS.map((k) => <option key={k}>{k}</option>)}</select>
                <input aria-label="Contact email" className={inputCls} placeholder="Contact email" value={form.contact_email} onChange={(e) => setForm({ ...form, contact_email: e.target.value })} />
                <input aria-label="Region" className={inputCls} placeholder="Region" value={form.region} onChange={(e) => setForm({ ...form, region: e.target.value })} />
                {err && <ErrorBox message={err} />}
                <button className="px-3 py-1.5 rounded bg-orange-700 hover:bg-orange-600">Create</button>
              </form>
            </Panel>
          )}
        </div>
        <Panel title={selected ? selected.name : 'Organisation'}>
          {selected ? (can('org.settings') ? <OrgEditor key={selected.id} org={selected} onSaved={orgs.reload} canSuspend={can('orgs.manage')} isOwn={selected.id === user?.organisation_id} />
            : <div className="text-sm text-gray-400">Read-only view. {selected.region ?? ''}</div>) : <Empty>Select an organisation.</Empty>}
        </Panel>
      </div>
    </div>
  );
};

export default OrganisationsPage;
