import React, { useState } from 'react';
import { errorMessage } from '../api';
import { identityService, ROLE_LABEL } from '../api/services/identity.service';
import { useAuth } from '../auth/AuthContext';
import { ErrorBox, PageTitle, Panel, formatUtc, useApi } from '../components/ui';
import { inputCls } from './LoginPage';

const AccountPage: React.FC = () => {
  const { user, reload } = useAuth();
  const sessions = useApi(() => identityService.sessions(), []);
  const [profile, setProfile] = useState({ display_name: user?.display_name ?? '', job_title: user?.job_title ?? '', phone: user?.phone ?? '' });
  const [pw, setPw] = useState({ current: '', next: '', repeat: '' });
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  if (!user) return null;

  const run = async (fn: () => Promise<unknown>, ok: string) => {
    try { await fn(); setMsg({ ok: true, text: ok }); } catch (e) { setMsg({ ok: false, text: errorMessage(e) }); }
  };

  return (
    <div className="max-w-5xl mx-auto">
      <PageTitle eyebrow="Account" title="My account" subtitle={`${user.email} · ${ROLE_LABEL[user.role]} · ${user.organisation?.name ?? ''}`} />
      {msg && <div className={`text-sm rounded p-2 mb-4 border ${msg.ok ? 'bg-green-950 border-green-800 text-green-200' : 'bg-red-950 border-red-800 text-red-200'}`}>{msg.text}</div>}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <Panel title="Profile">
          <form className="space-y-2" onSubmit={(e) => { e.preventDefault(); run(async () => { await identityService.updateProfile(profile); await reload(); }, 'Profile saved.'); }}>
            <input aria-label="Display name" className={inputCls} placeholder="Display name" value={profile.display_name} onChange={(e) => setProfile({ ...profile, display_name: e.target.value })} />
            <input aria-label="Job title" className={inputCls} placeholder="Job title" value={profile.job_title} onChange={(e) => setProfile({ ...profile, job_title: e.target.value })} />
            <input aria-label="Phone" className={inputCls} placeholder="Phone" value={profile.phone} onChange={(e) => setProfile({ ...profile, phone: e.target.value })} />
            <button className="px-3 py-1.5 rounded bg-orange-700 hover:bg-orange-600 text-sm">Save profile</button>
          </form>
          <div className="text-xs text-gray-400 mt-3">Last sign-in {formatUtc(user.last_login_at)}. Role and organisation are managed by your administrator.</div>
        </Panel>
        <Panel title="Change password">
          <form className="space-y-2" onSubmit={(e) => {
            e.preventDefault();
            if (pw.next !== pw.repeat) { setMsg({ ok: false, text: 'New passwords do not match.' }); return; }
            run(async () => { const r = await identityService.changePassword(pw.current, pw.next); setPw({ current: '', next: '', repeat: '' }); sessions.reload(); return r; },
              'Password changed. Your other sessions were signed out.');
          }}>
            <input aria-label="Current password" className={inputCls} type="password" autoComplete="current-password" placeholder="Current password" value={pw.current} onChange={(e) => setPw({ ...pw, current: e.target.value })} />
            <input aria-label="New password" className={inputCls} type="password" autoComplete="new-password" placeholder="New password" value={pw.next} onChange={(e) => setPw({ ...pw, next: e.target.value })} />
            <input aria-label="Repeat new password" className={inputCls} type="password" autoComplete="new-password" placeholder="Repeat new password" value={pw.repeat} onChange={(e) => setPw({ ...pw, repeat: e.target.value })} />
            <button className="px-3 py-1.5 rounded bg-orange-700 hover:bg-orange-600 text-sm">Change password</button>
          </form>
        </Panel>
      </div>
      <Panel title="Sessions">
        {sessions.error && <ErrorBox message={sessions.error} />}
        <table className="min-w-full text-sm">
          <thead className="bg-gray-700 text-gray-300"><tr>{['Started', 'Last used', 'IP', 'Client', 'State', ''].map((x) => <th key={x} className="px-2 py-1 text-left">{x}</th>)}</tr></thead>
          <tbody className="divide-y divide-gray-700">{(sessions.data ?? []).map((s) => (
            <tr key={s.id}>
              <td className="px-2 py-1">{formatUtc(s.created_at)}</td><td className="px-2 py-1">{formatUtc(s.last_used_at)}</td><td className="px-2 py-1">{s.ip ?? '—'}</td>
              <td className="px-2 py-1 text-gray-400 truncate max-w-[14rem]">{s.user_agent ?? '—'}</td>
              <td className="px-2 py-1">{s.revoked_at ? `ended (${s.revoked_reason})` : s.id === user.session?.id ? 'this session' : 'active'}</td>
              <td className="px-2 py-1">{!s.revoked_at && s.id !== user.session?.id && (
                <button onClick={() => run(async () => { await identityService.revokeSession(s.id); sessions.reload(); }, 'Session signed out.')} className="text-orange-400 hover:underline">Sign out</button>)}</td>
            </tr>
          ))}</tbody>
        </table>
      </Panel>
    </div>
  );
};

export default AccountPage;
