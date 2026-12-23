/**
 * Offline field store (localStorage). Holds the last synchronised copy of the user's incidents, local drafts and a queue
 * of updates. It never fabricates server data: everything shown offline is labelled with when it was synchronised.
 *
 * Queue semantics:
 * - note / field observation: sent with a client_ref; the server applies each client_ref once (safe to retry).
 * - status change: sent with expected_status = the status the user saw; the server answers 409 if it changed meanwhile,
 *   which becomes a visible conflict the user resolves. Nothing is overwritten silently.
 * The store is cleared on sign-out.
 */
import apiClient from '../api';
import type { IncidentDetail, IncidentStatus } from '../api/services/platform.service';

const KEY = 'fireline_field_v1';
const PROFILE = 'fireline_offline_profile';

export interface QueueItem {
  ref: string; incidentId: number; incidentLabel: string; kind: 'note' | 'status'; createdAt: string;
  note?: string; noteKind?: 'note' | 'field_observation'; toStatus?: IncidentStatus; expectedStatus?: IncidentStatus;
  state: 'queued' | 'conflict' | 'failed'; error?: string;
}
export interface FieldData { userId: number | null; syncedAt: string | null; lastAttemptAt?: string | null; lastAttemptReachedServer?: boolean; incidents: IncidentDetail[]; queue: QueueItem[]; drafts: Record<number, string> }
export interface OfflineProfile { id: number; display_name: string; role: string; organisation: string | null }

const empty = (): FieldData => ({ userId: null, syncedAt: null, incidents: [], queue: [], drafts: {} });

export function load(): FieldData {
  try { return { ...empty(), ...JSON.parse(localStorage.getItem(KEY) || '{}') }; } catch { return empty(); }
}
export function save(d: FieldData) { localStorage.setItem(KEY, JSON.stringify(d)); window.dispatchEvent(new Event('fireline-field')); }
export function clearAll() { localStorage.removeItem(KEY); localStorage.removeItem(PROFILE); }
export function saveProfile(p: OfflineProfile) { localStorage.setItem(PROFILE, JSON.stringify(p)); }
export function loadProfile(): OfflineProfile | null { try { return JSON.parse(localStorage.getItem(PROFILE) || 'null'); } catch { return null; } }

export function newRef(): string {
  const r = crypto.getRandomValues(new Uint32Array(2));
  return `fld-${Date.now().toString(36)}-${r[0].toString(36)}${r[1].toString(36)}`;
}

export function enqueue(item: Omit<QueueItem, 'ref' | 'createdAt' | 'state'>) {
  const d = load();
  d.queue.push({ ...item, ref: newRef(), createdAt: new Date().toISOString(), state: 'queued' });
  save(d);
}

export function updateQueue(fn: (q: QueueItem[]) => QueueItem[]) { const d = load(); d.queue = fn(d.queue); save(d); }
export function setDraft(incidentId: number, text: string) { const d = load(); d.drafts[incidentId] = text; save(d); }

/** Transient = the update could not reach a working server (no response, proxy 5xx, timeout, rate limit).
 *  Transient failures keep the item queued; only a definite rejection by the server marks it for attention. */
function isTransient(e: unknown) {
  const r = (e as { response?: { status: number } })?.response;
  return !r || r.status >= 500 || r.status === 408 || r.status === 429;
}

/** Flush queued updates in order, then refresh the cached incidents. Returns a summary. Stops early when offline. */
export async function sync(userId: number): Promise<{ sent: number; conflicts: number; failed: number; refreshed: number; offline: boolean }> {
  const out = { sent: 0, conflicts: 0, failed: 0, refreshed: 0, offline: false };
  let d = load();
  if (d.userId !== null && d.userId !== userId) { d = { ...empty() }; save(d); } // another user's copy is never mixed in
  for (const item of d.queue.filter((q) => q.state === 'queued')) {
    try {
      if (item.kind === 'note') {
        await apiClient.post(`/incidents/${item.incidentId}/notes`, { note: item.note, kind: item.noteKind ?? 'note', client_ref: item.ref });
      } else {
        await apiClient.post(`/incidents/${item.incidentId}/status`, { status: item.toStatus, expected_status: item.expectedStatus });
      }
      updateQueue((q) => q.filter((x) => x.ref !== item.ref));
      out.sent += 1;
    } catch (e) {
      if (isTransient(e)) { out.offline = true; return out; }
      const resp = (e as { response: { status: number; data?: { detail?: unknown } } }).response;
      const detail = resp.data?.detail as { conflict?: boolean; message?: string } | string | undefined;
      const conflict = resp.status === 409;
      const msg = typeof detail === 'string' ? detail : detail?.message ?? `HTTP ${resp.status}`;
      updateQueue((q) => q.map((x) => (x.ref === item.ref ? { ...x, state: conflict ? 'conflict' : 'failed', error: msg } : x)));
      if (conflict) { out.conflicts += 1; } else { out.failed += 1; }
    }
  }
  try {
    const list = (await apiClient.get('/incidents', { params: { limit: 50 } })).data as { id: number; status: string }[];
    const keep = list.filter((i) => !['archived'].includes(i.status)).slice(0, 25);
    const details: IncidentDetail[] = [];
    for (const i of keep) details.push((await apiClient.get(`/incidents/${i.id}`)).data);
    const cur = load();
    save({ ...cur, userId, syncedAt: new Date().toISOString(), incidents: details });
    out.refreshed = details.length;
  } catch (e) {
    if (isTransient(e)) out.offline = true;
  }
  const cur = load();
  save({ ...cur, lastAttemptAt: new Date().toISOString(), lastAttemptReachedServer: !out.offline });
  return out;
}
