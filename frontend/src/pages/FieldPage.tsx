import React, { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { CloudOff, RefreshCw } from 'lucide-react';
import { IncidentStatus, STATUS_LABEL } from '../api/services/platform.service';
import { useAuth } from '../auth/AuthContext';
import { useOnline } from '../components/TopNav';
import { formatUtc } from '../components/ui';
import * as F from '../field/store';
import { StatusBadge } from '../components/status';

const ago = (iso: string | null) => { if (!iso) return 'never'; const m = (Date.now() - Date.parse(iso)) / 60000; return m < 1 ? 'just now' : m < 120 ? `${Math.round(m)} min ago` : `${Math.round(m / 60)} h ago`; };

function useField(): F.FieldData {
  const [d, setD] = useState(F.load());
  useEffect(() => { const h = () => setD(F.load()); window.addEventListener('fireline-field', h); window.addEventListener('storage', h);
    return () => { window.removeEventListener('fireline-field', h); window.removeEventListener('storage', h); }; }, []);
  return d;
}

/** Mobile-first field interface. Works from the last synchronised copy when offline; updates queue until they can be sent. */
const FieldPage: React.FC<{ offlineMode?: boolean }> = ({ offlineMode = false }) => {
  const { user, can } = useAuth();
  const online = useOnline();
  const d = useField();
  const [sel, setSel] = useState<number | null>(null);
  const [syncing, setSyncing] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const profile = F.loadProfile();
  const canSync = !!user && online && !offlineMode;

  const doSync = useCallback(async () => {
    if (!user) return;
    setSyncing(true); setMsg(null);
    try {
      const r = await F.sync(user.id);
      setMsg(r.offline ? 'Could not reach the server; updates stay queued.' :
        `Synchronised: ${r.sent} sent, ${r.conflicts} conflict(s), ${r.failed} rejected, ${r.refreshed} incidents refreshed.`);
    } finally { setSyncing(false); }
  }, [user]);
  useEffect(() => { if (canSync) doSync(); }, [canSync, doSync]);

  const inc = d.incidents.find((x) => x.incident.id === sel) ?? null;
  const queued = d.queue.filter((q) => q.state === 'queued');
  const problems = d.queue.filter((q) => q.state !== 'queued');
  const pendingFor = (id: number) => d.queue.filter((q) => q.incidentId === id);
  const mayNote = offlineMode ? true : can('incidents.note');

  return (
    <div className="max-w-xl mx-auto pb-16">
      <div className="sticky top-0 z-10 bg-gray-900 pb-2">
        <div className="flex items-center justify-between gap-2 py-2">
          <h1 className="text-xl font-bold">Field mode</h1>
          <button onClick={doSync} disabled={!canSync || syncing} className="flex items-center gap-1 px-3 py-2 rounded bg-orange-700 hover:bg-orange-600 disabled:opacity-40 text-sm"
            aria-label="Synchronise now"><RefreshCw size={16} className={syncing ? 'animate-spin' : ''} /> Sync</button>
        </div>
        <div role="status" className={`rounded p-2 text-sm border ${online && !offlineMode ? 'bg-gray-800 border-gray-700' : 'bg-amber-950 border-amber-800 text-amber-200'}`}>
          {online && !offlineMode && d.lastAttemptReachedServer === false ? (
            <span className="flex items-start gap-2 text-amber-300"><CloudOff size={16} className="mt-0.5 shrink-0" />
              <span>Server unreachable (last attempt {ago(d.lastAttemptAt ?? null)}). Showing the copy synchronised {ago(d.syncedAt)}; changes stay queued and are sent automatically when you sync again.</span></span>
          ) : online && !offlineMode ? <>Online · last synchronised {ago(d.syncedAt)}</> : (
            <span className="flex items-start gap-2"><CloudOff size={16} className="mt-0.5 shrink-0" />
              <span>{offlineMode ? 'Offline copy (not signed in).' : 'You are offline.'} Showing incidents as synchronised {ago(d.syncedAt)} ({formatUtc(d.syncedAt)}). Live data is not available; changes are queued on this device.</span></span>)}
          <div className="text-xs mt-1">{queued.length} update(s) waiting to send{problems.length ? ` · ${problems.length} need attention` : ''}</div>
        </div>
        {msg && <div className="text-xs text-gray-400 mt-1">{msg}</div>}
      </div>

      {problems.length > 0 && (
        <section className="bg-gray-800 rounded-lg p-3 mb-3 border border-red-800" aria-label="Updates needing attention">
          <h2 className="font-semibold mb-1">Needs your attention</h2>
          {problems.map((q) => (
            <div key={q.ref} className="text-sm border-t border-gray-700 py-2">
              <div><b>{q.incidentLabel}</b>: {q.kind === 'status' ? `change to ${STATUS_LABEL[q.toStatus!]}` : 'note'} · {q.state === 'conflict' ? 'CONFLICT' : 'rejected'}</div>
              <div className="text-xs text-red-300">{q.error}</div>
              <div className="flex gap-2 mt-1">
                {q.state === 'failed' && (
                  <button onClick={() => F.updateQueue((all) => all.map((x) => (x.ref === q.ref ? { ...x, state: 'queued', error: undefined } : x)))}
                    className="px-2 py-1 rounded bg-gray-700 text-xs">Retry</button>)}
                <button onClick={() => { if (window.confirm('Discard this change permanently? It has not been sent.')) F.updateQueue((all) => all.filter((x) => x.ref !== q.ref)); }}
                  className="px-2 py-1 rounded bg-gray-700 text-xs">Discard my change</button>
                {q.state === 'conflict' && q.kind === 'status' && (
                  <button onClick={() => { const cur = d.incidents.find((x) => x.incident.id === q.incidentId)?.incident.status;
                    F.updateQueue((all) => all.map((x) => (x.ref === q.ref ? { ...x, state: 'queued', error: undefined, expectedStatus: cur } : x))); }}
                    className="px-2 py-1 rounded bg-gray-700 text-xs">Re-apply on the current status</button>)}
              </div>
              {q.state === 'conflict' && <div className="text-[11px] text-gray-400">Sync first to see the current status before re-applying.</div>}
            </div>))}
        </section>)}

      {!inc ? (
        <section aria-label="Your incidents">
          {d.incidents.length === 0 ? <div className="text-gray-400 text-sm py-6 text-center">{d.syncedAt ? 'No incidents in your synchronised copy.' : 'Nothing synchronised to this device yet.'}</div> : (
            <ul className="space-y-2">{d.incidents.map((x) => (
              <li key={x.incident.id}>
                <button onClick={() => setSel(x.incident.id)} className="w-full text-left bg-gray-800 rounded-lg p-3 border border-gray-700 hover:border-orange-600">
                  <div className="flex items-center justify-between gap-2"><span className="font-mono text-xs">{x.incident.public_id}</span><StatusBadge s={x.incident.status} /></div>
                  <div className="font-medium">{x.incident.title}</div>
                  <div className="text-xs text-gray-400">{x.incident.location_name ?? ''} {x.incident.latitude != null ? `${x.incident.latitude}, ${x.incident.longitude}` : ''}
                    {pendingFor(x.incident.id).length ? ` · ${pendingFor(x.incident.id).length} pending` : ''}</div>
                </button></li>))}</ul>)}
        </section>
      ) : (
        <section aria-label={`Incident ${inc.incident.public_id}`} className="space-y-3">
          <button onClick={() => setSel(null)} className="text-orange-400 text-sm">← All incidents</button>
          <div className="bg-gray-800 rounded-lg p-3 border border-gray-700">
            <div className="flex justify-between"><span className="font-mono text-xs">{inc.incident.public_id}</span><StatusBadge s={inc.incident.status} /></div>
            <h2 className="text-lg font-semibold">{inc.incident.title}</h2>
            <div className="text-sm text-gray-400">{inc.incident.location_name ?? ''} {inc.incident.latitude != null ? `${inc.incident.latitude}, ${inc.incident.longitude}` : 'no coordinates'}</div>
            <div className="text-xs text-gray-500">Status as of the last sync ({ago(d.syncedAt)}).</div>
            {!offlineMode && online && <Link to={`/incidents/${inc.incident.id}`} className="text-xs text-orange-400">Open full workspace →</Link>}
          </div>
          {inc.allowed_transitions.length > 0 && (
            <div className="bg-gray-800 rounded-lg p-3 border border-gray-700">
              <div className="text-sm font-semibold mb-2">Change status</div>
              <div className="flex flex-wrap gap-2">{inc.allowed_transitions.map((s) => (
                <button key={s} onClick={() => { F.enqueue({ incidentId: inc.incident.id, incidentLabel: inc.incident.public_id ?? '', kind: 'status', toStatus: s, expectedStatus: inc.incident.status });
                  if (canSync) doSync(); }} className="px-3 py-2 rounded bg-gray-700 hover:bg-gray-600 text-sm">→ {STATUS_LABEL[s as IncidentStatus]}</button>))}</div>
              <div className="text-xs text-gray-400 mt-1">Queued with the status you see now; if someone changed it meanwhile, you will be asked to resolve the conflict.</div>
            </div>)}
          {mayNote && (
            <div className="bg-gray-800 rounded-lg p-3 border border-gray-700">
              <label htmlFor="fnote" className="text-sm font-semibold">Field observation (draft saved on this device)</label>
              <textarea id="fnote" rows={4} className="w-full mt-1 bg-gray-900 border border-gray-700 rounded p-2 text-base" value={d.drafts[inc.incident.id] ?? ''}
                onChange={(e) => F.setDraft(inc.incident.id, e.target.value)} />
              <button disabled={!(d.drafts[inc.incident.id] ?? '').trim()} onClick={() => {
                F.enqueue({ incidentId: inc.incident.id, incidentLabel: inc.incident.public_id ?? '', kind: 'note', note: d.drafts[inc.incident.id], noteKind: 'field_observation' });
                F.setDraft(inc.incident.id, ''); if (canSync) doSync(); }}
                className="mt-2 w-full py-2 rounded bg-orange-700 hover:bg-orange-600 disabled:opacity-40">Queue observation</button>
            </div>)}
          <div className="bg-gray-800 rounded-lg p-3 border border-gray-700">
            <div className="text-sm font-semibold mb-1">Timeline</div>
            <ol className="text-sm space-y-1">
              {pendingFor(inc.incident.id).map((q) => (
                <li key={q.ref} className="text-amber-300">⏳ {q.state === 'queued' ? 'pending' : q.state}: {q.kind === 'note' ? q.note : `→ ${STATUS_LABEL[q.toStatus!]}`}</li>))}
              {[...inc.events].reverse().map((e) => (
                <li key={e.id}><span className="text-gray-500 text-xs">{formatUtc(e.created_at)}</span> {e.kind === 'status_change' ? `${e.from_status} → ${e.to_status}` : e.kind.replace('_', ' ')}
                  {e.note ? ` · ${e.note}` : ''}</li>))}
            </ol>
          </div>
        </section>
      )}
      {offlineMode && <div className="mt-4 text-sm"><Link to="/login" className="text-orange-400">Sign in to synchronise →</Link></div>}
      {!profile && offlineMode && <div className="text-xs text-gray-400 mt-2">No offline profile on this device.</div>}
    </div>
  );
};

export default FieldPage;
