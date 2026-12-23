import React, { useState } from 'react';
import { errorMessage } from '../api';
import { identityService, Role, ROLE_LABEL } from '../api/services/identity.service';
import { useAuth } from '../auth/AuthContext';
import { Empty, ErrorBox, Loading, Notice, PageTitle, Panel, formatUtc, useApi } from '../components/ui';
import { inputCls } from './LoginPage';

const ROLES: Role[] = ['super_admin', 'org_admin', 'analyst', 'field_operator', 'observer'];
const RANK: Record<Role, number> = { super_admin: 50, org_admin: 40, analyst: 30, field_operator: 20, observer: 10 };
const STATUS_CLS: Record<string, string> = { active: 'bg-green-800', pending: 'bg-amber-700', deactivated: 'bg-gray-600' };

const OneTimeCode: React.FC<{ title: string; code: string; path: string; hours: number }> = ({ title, code, path, hours }) => (
  <Notice tone="warn">
    <div className="font-semibold mb-1">{title} — shown once, valid {hours} h</div>
    <div className="font-mono break-all bg-gray-950 rounded p-2 my-1 select-all">{code}</div>
    Deliver it through a trusted channel. The user opens <span className="font-mono">{path}</span> and sets their own password.
  </Notice>
);

const UserDetail: React.FC<{ id: number; onChanged: () => void }> = ({ id, onChanged }) => {
  const { user: me, can } = useAuth();
  const d = useApi(() => identityService.user(id), [id]);
  const [err, setErr] = useState<string | null>(null);
  const [code, setCode] = useState<{ title: string; code: string; path: string; hours: number } | null>(null);
  if (d.loading && !d.data) return <Loading />;
  if (d.error) return <ErrorBox message={d.error} />;
  if (!d.data || !me) return null;
  const u = d.data.user;
  const manageable = can('users.manage') && u.id !== me.id && (me.role === 'super_admin' || RANK[u.role] < RANK[me.role]);
  const act = async (fn: () => Promise<unknown>) => { try { setErr(null); await fn(); d.reload(); onChanged(); } catch (e) { setErr(errorMessage(e)); } };
  return (
    <div className="space-y-3 text-sm">
      <div><div className="font-semibold text-base">{u.display_name}</div><div className="text-gray-400">{u.email} · {u.job_title ?? '—'} · {u.phone ?? ''}</div></div>
      <div className="flex flex-wrap gap-3 text-gray-300">
        <span>Role <b>{ROLE_LABEL[u.role]}</b></span><span>Status <b>{u.status}</b></span>
        <span>Last login {formatUtc(u.last_login_at)}</span><span>Active sessions {d.data.active_sessions}</span>
        {u.locked_until && <span className="text-red-300">Locked until {formatUtc(u.locked_until)}</span>}
      </div>
      {err && <ErrorBox message={err} />}
      {code && <OneTimeCode {...code} />}
      {manageable && (
        <div className="flex flex-wrap gap-2 items-center">
          <select aria-label={`Role for ${u.display_name}`} className="bg-gray-900 border border-gray-700 rounded px-2 py-1" value={u.role}
            onChange={(e) => act(() => identityService.setRole(u.id, e.target.value as Role))}>
            {ROLES.filter((r) => me.role === 'super_admin' || (RANK[r] <= RANK[me.role] && r !== 'super_admin')).map((r) => <option key={r} value={r}>{ROLE_LABEL[r]}</option>)}
          </select>
          {u.status === 'active' && <button onClick={() => act(() => identityService.setUserStatus(u.id, 'deactivated'))} className="px-2 py-1 rounded bg-gray-700 hover:bg-gray-600">Deactivate</button>}
          {u.status === 'deactivated' && <button onClick={() => act(() => identityService.setUserStatus(u.id, 'active'))} className="px-2 py-1 rounded bg-gray-700 hover:bg-gray-600">Reactivate</button>}
          {u.status !== 'deactivated' && (
            <button onClick={() => act(async () => {
              const r = await identityService.resetToken(u.id);
              setCode({ title: r.purpose === 'activation' ? 'Activation code' : 'Password reset code', code: r.token, path: r.path, hours: r.expires_hours });
            })} className="px-2 py-1 rounded bg-gray-700 hover:bg-gray-600">{u.status === 'pending' ? 'New activation code' : 'Issue reset code'}</button>
          )}
        </div>
      )}
      <div>
        <div className="font-semibold mb-1">Permissions</div>
        <div className="flex flex-wrap gap-1">{d.data.permissions.map((p) => <span key={p} className="px-2 py-0.5 rounded bg-gray-700 text-xs font-mono">{p}</span>)}</div>
      </div>
      <div>
        <div className="font-semibold mb-1">Activity (latest 50)</div>
        <ul className="space-y-0.5 max-h-72 overflow-auto">{d.data.activity.map((a) => (
          <li key={a.id} className={a.outcome && a.outcome !== 'success' ? 'text-red-300' : ''}>
            <span className="text-gray-500">{formatUtc(a.at)}</span> {a.action} {a.entity_id ? `· ${a.entity} ${a.entity_id}` : ''} {a.outcome !== 'success' ? `(${a.outcome})` : ''}
          </li>))}</ul>
      </div>
    </div>
  );
};

const UsersPage: React.FC = () => {
  const { user: me, can } = useAuth();
  const [q, setQ] = useState('');
  const users = useApi(() => identityService.users(q ? { q } : undefined), [q]);
  const orgs = useApi(() => (me?.role === 'super_admin' ? identityService.orgs() : Promise.resolve([])), [me?.role]);
  const [sel, setSel] = useState<number | null>(null);
  const [form, setForm] = useState<{ email: string; display_name: string; role: Role; job_title: string; organisation_id: string }>(
    { email: '', display_name: '', role: 'observer', job_title: '', organisation_id: '' });
  const [err, setErr] = useState<string | null>(null);
  const [code, setCode] = useState<{ title: string; code: string; path: string; hours: number } | null>(null);
  if (!me) return null;
  const create = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      setErr(null);
      const r = await identityService.createUser({ email: form.email, display_name: form.display_name, role: form.role, job_title: form.job_title || undefined,
        organisation_id: form.organisation_id ? Number(form.organisation_id) : undefined });
      setCode({ title: `Activation code for ${r.user.email}`, code: r.activation_token, path: '/activate', hours: r.activation_expires_hours });
      setForm({ email: '', display_name: '', role: 'observer', job_title: '', organisation_id: '' }); users.reload(); setSel(r.user.id);
    } catch (ex) { setErr(errorMessage(ex)); }
  };
  return (
    <div className="max-w-7xl mx-auto">
      <PageTitle eyebrow="Platform" title="Users" subtitle={me.role === 'super_admin' ? 'All users across organisations' : `Users of ${me.organisation?.name ?? 'your organisation'}`} />
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div>
          <Panel title="Directory" right={<input aria-label="Search name or email" className="bg-gray-900 border border-gray-700 rounded px-2 py-1 text-sm" placeholder="Search name or email" value={q} onChange={(e) => setQ(e.target.value)} />}>
            {users.error && <ErrorBox message={users.error} />}
            {users.data && users.data.length === 0 && <Empty>No users.</Empty>}
            <table className="min-w-full text-sm">
              <thead className="bg-gray-700 text-gray-300"><tr>{['Name', 'Role', 'Status', 'Last login'].map((x) => <th key={x} className="px-2 py-1 text-left">{x}</th>)}</tr></thead>
              <tbody className="divide-y divide-gray-700">{(users.data ?? []).map((u) => (
                <tr key={u.id} onClick={() => setSel(u.id)} className={`cursor-pointer hover:bg-gray-700/50 ${sel === u.id ? 'bg-gray-700/60' : ''}`}>
                  <td className="px-2 py-1">{u.display_name}<div className="text-xs text-gray-500">{u.email}</div></td>
                  <td className="px-2 py-1">{ROLE_LABEL[u.role]}</td>
                  <td className="px-2 py-1"><span className={`px-2 py-0.5 rounded text-xs ${STATUS_CLS[u.status ?? ''] ?? 'bg-gray-600'}`}>{u.status}</span></td>
                  <td className="px-2 py-1 text-gray-400">{formatUtc(u.last_login_at)}</td>
                </tr>
              ))}</tbody>
            </table>
          </Panel>
          {can('users.manage') && (
            <Panel title="Invite user">
              <form onSubmit={create} className="space-y-2 text-sm">
                <input aria-label="Email" className={inputCls} required type="email" placeholder="Email" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} />
                <input aria-label="Display name" className={inputCls} required placeholder="Display name" value={form.display_name} onChange={(e) => setForm({ ...form, display_name: e.target.value })} />
                <input aria-label="Job title" className={inputCls} placeholder="Job title" value={form.job_title} onChange={(e) => setForm({ ...form, job_title: e.target.value })} />
                <select aria-label="Role" className={inputCls} value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value as Role })}>
                  {ROLES.filter((r) => me.role === 'super_admin' || (RANK[r] <= RANK[me.role] && r !== 'super_admin')).map((r) => <option key={r} value={r}>{ROLE_LABEL[r]}</option>)}
                </select>
                {me.role === 'super_admin' && (
                  <select aria-label="Organisation" className={inputCls} value={form.organisation_id} onChange={(e) => setForm({ ...form, organisation_id: e.target.value })}>
                    <option value="">My organisation</option>{(orgs.data ?? []).map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}
                  </select>
                )}
                {err && <ErrorBox message={err} />}
                <button className="px-3 py-1.5 rounded bg-orange-700 hover:bg-orange-600">Create pending account</button>
              </form>
              {code && <div className="mt-3"><OneTimeCode {...code} /></div>}
            </Panel>
          )}
        </div>
        <Panel title="User details">{sel ? <UserDetail key={sel} id={sel} onChanged={users.reload} /> : <Empty>Select a user.</Empty>}</Panel>
      </div>
    </div>
  );
};

export default UsersPage;
