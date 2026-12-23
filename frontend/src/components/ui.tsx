/* Shared page helpers. Visual components now come from the design system (src/design); the names below are kept so
   existing pages keep working while they are migrated. */
import React, { useCallback, useEffect, useRef, useState } from 'react';
import { errorMessage } from '../api';
import {
  Card, EmptyState, ErrorState, Kpi, LoadingState, Notice as DsNotice, PageHeader, StatusPill, Tone,
} from '../design';

function toDate(iso: string): Date {
  return new Date(iso.endsWith('Z') || iso.includes('+') ? iso : `${iso}Z`);
}

export function formatUtc(iso: string | null | undefined): string {
  if (!iso) return '—';
  const d = toDate(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return `${d.toISOString().slice(0, 16).replace('T', ' ')} UTC`;
}

export function formatLocal(iso: string | null | undefined): string {
  if (!iso) return '—';
  const d = toDate(iso);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleString();
}

/** "5 min ago" / "3 h ago" / date, for activity lists. */
export function formatRelative(iso: string | null | undefined): string {
  if (!iso) return '—';
  const d = toDate(iso);
  if (Number.isNaN(d.getTime())) return iso;
  const m = (Date.now() - d.getTime()) / 60000;
  if (m < 1) return 'just now';
  if (m < 60) return `${Math.round(m)} min ago`;
  if (m < 48 * 60) return `${Math.round(m / 60)} h ago`;
  return formatUtc(iso).slice(0, 10);
}

export function fmt(v: number | null | undefined, digits = 1, unit = ''): string {
  return v === null || v === undefined || Number.isNaN(v) ? 'N/A' : `${v.toFixed(digits)}${unit}`;
}

export const CONFIDENCE_COLORS: Record<string, string> = { high: '#ef4444', nominal: '#f59e0b', low: '#9ca3af' };
const CONF_TONE: Record<string, Tone> = { high: 'critical', nominal: 'warning', low: 'neutral' };

/** FIRMS confidence (data quality of the detection, not fire severity). */
export const ConfidenceBadge: React.FC<{ level: string | null; raw?: string | null }> = ({ level, raw }) => (
  <StatusPill tone={CONF_TONE[level ?? ''] ?? 'unavailable'} icon={null} title={raw ? `FIRMS confidence value: ${raw}` : 'FIRMS confidence'}>
    {level ?? 'unknown'}
  </StatusPill>
);

export const Panel: React.FC<{ title?: string; right?: React.ReactNode; children: React.ReactNode; className?: string }> = ({ title, right, children, className = '' }) => (
  <Card title={title} actions={right ? <div className="text-xs text-fg-muted">{right}</div> : undefined} className={`mb-4 ${className}`}>{children}</Card>
);

export const Loading: React.FC<{ label?: string }> = ({ label = 'Loading' }) => <LoadingState label={label} />;

export const ErrorBox: React.FC<{ message: string; onRetry?: () => void }> = ({ message, onRetry }) => <ErrorState message={message} onRetry={onRetry} />;

export const Empty: React.FC<{ children: React.ReactNode }> = ({ children }) => <EmptyState compact>{children}</EmptyState>;

export const Notice: React.FC<{ children: React.ReactNode; tone?: 'info' | 'warn' }> = ({ children, tone = 'info' }) => (
  <DsNotice tone={tone === 'warn' ? 'warning' : 'info'} className="mb-4">{children}</DsNotice>
);

export const Stat: React.FC<{ label: string; value: React.ReactNode; sub?: React.ReactNode }> = ({ label, value, sub }) => (
  <Kpi label={label} value={value} hint={sub} />
);

export const PageTitle: React.FC<{ title: string; subtitle?: string; actions?: React.ReactNode; eyebrow?: string }> = ({ title, subtitle, actions, eyebrow }) => (
  <PageHeader title={title} description={subtitle} actions={actions} eyebrow={eyebrow} />
);

/* ---------------------------------------------------------------- data fetching ------------------------------- */
/** Tiny shared cache: identical keys share one in-flight request and a recent result (avoids duplicate calls when the
 *  shell and a page ask for the same resource). Invalidate after writes with `invalidate(prefix)`. */
const cache = new Map<string, { data: unknown; at: number }>();
const inflight = new Map<string, Promise<unknown>>();
const listeners = new Set<(prefix: string) => void>();

export function invalidate(prefix = '') {
  for (const k of Array.from(cache.keys())) if (k.startsWith(prefix)) cache.delete(k);
  listeners.forEach((l) => l(prefix));
}
/** Drop everything (sign-out: never show one user's cached data to the next). */
export function clearApiCache() { cache.clear(); inflight.clear(); }

export interface ApiState<T> { data: T | null; error: string | null; loading: boolean; reload: () => Promise<void>; updatedAt: Date | null }

/** Fetch helper with loading/error state, optional polling (paused while the tab is hidden) and optional caching.
 *  Previous data stays visible while a refresh runs, so views do not flash. */
export function useApi<T>(fn: () => Promise<T>, deps: unknown[] = [], pollMs?: number, opts?: { key?: string; ttlMs?: number }): ApiState<T> {
  const key = opts?.key;
  const ttl = opts?.ttlMs ?? 15000;
  const cached = key ? cache.get(key) : undefined;
  const [data, setData] = useState<T | null>((cached?.data as T) ?? null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(!cached);
  const [updatedAt, setUpdatedAt] = useState<Date | null>(cached ? new Date(cached.at) : null);
  const fnRef = useRef(fn);
  fnRef.current = fn;
  const alive = useRef(true);

  const reload = useCallback(async (force = true) => {
    if (key && !force) {
      const c = cache.get(key);
      if (c && Date.now() - c.at < ttl) { setData(c.data as T); setUpdatedAt(new Date(c.at)); setLoading(false); return; }
    }
    setLoading(true);
    try {
      let p = key ? (inflight.get(key) as Promise<T> | undefined) : undefined;
      if (!p) {
        p = fnRef.current();
        if (key) { inflight.set(key, p); p.finally(() => inflight.delete(key)).catch(() => undefined); }
      }
      const d = await p;
      if (key) cache.set(key, { data: d, at: Date.now() });
      if (!alive.current) return;
      setData(d); setError(null); setUpdatedAt(new Date());
    } catch (e) {
      if (alive.current) setError(errorMessage(e));
    } finally {
      if (alive.current) setLoading(false);
    }
  }, [key, ttl]);

  useEffect(() => {
    alive.current = true;
    reload(false);
    let id: ReturnType<typeof setInterval> | undefined;
    const tick = () => { if (!document.hidden) reload(true); };
    if (pollMs) id = setInterval(tick, pollMs);
    const onVis = () => {
      if (!document.hidden && pollMs && updatedAtRef.current && Date.now() - updatedAtRef.current.getTime() > pollMs) reload(true);
    };
    document.addEventListener('visibilitychange', onVis);
    const onInvalidate = (prefix: string) => { if (key && key.startsWith(prefix)) reload(true); };
    listeners.add(onInvalidate);
    return () => { alive.current = false; if (id) clearInterval(id); document.removeEventListener('visibilitychange', onVis); listeners.delete(onInvalidate); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);

  const updatedAtRef = useRef(updatedAt);
  updatedAtRef.current = updatedAt;

  const publicReload = useCallback(() => reload(true), [reload]);
  return { data, error, loading, reload: publicReload, updatedAt };
}
