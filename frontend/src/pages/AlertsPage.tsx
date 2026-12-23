import React, { useState } from 'react';
import { Link } from 'react-router-dom';
import { BellOff, CheckCheck, Mail, MessageSquareOff, RefreshCw, Smartphone } from 'lucide-react';
import { errorMessage } from '../api';
import { AlertItem, opsService } from '../api/services/operations.service';
import { formatRelative, formatUtc, useApi } from '../components/ui';
import { AlertSeverityPill } from '../components/status';
import {
  AsyncBlock, Badge, Button, Card, Checkbox, ErrorState, Field, Notice, PageHeader, Segmented, Select, StatusPill, cx, useToast,
} from '../design';

const VER: Record<string, string> = { unverified_observation: 'Unverified observation', human_confirmed: 'Confirmed by authorised personnel', system: 'System', not_applicable: '' };

const AlertRow: React.FC<{ a: AlertItem; act: (fn: () => Promise<unknown>, done?: string) => void }> = ({ a, act }) => (
  <li className={cx('flex gap-3 px-4 py-3', !a.read_at && 'bg-accent-soft/30')}>
    <div className="pt-0.5"><AlertSeverityPill s={a.severity} /></div>
    <div className="min-w-0 flex-1">
      <div className="flex flex-wrap items-center gap-x-2 text-[13px]">
        {!a.read_at && <span className="h-1.5 w-1.5 rounded-full bg-accent" aria-hidden />}
        <span className={a.read_at ? 'text-fg-muted' : 'font-medium text-fg'}>{!a.read_at && <span className="sr-only">Unread: </span>}{a.title}</span>
        {a.occurrences > 1 && <Badge title="Repeated occurrences grouped into this alert">×{a.occurrences}</Badge>}
      </div>
      {a.message && <div className="mt-0.5 text-[13px] text-fg-muted">{a.message}</div>}
      <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-2xs text-fg-subtle">
        <span>{a.type.replace(/_/g, ' ')}</span><span>source {a.source}</span>
        <span title={formatUtc(a.first_seen_at)}>first {formatRelative(a.first_seen_at)}</span>
        <span title={formatUtc(a.last_seen_at)}>last {formatRelative(a.last_seen_at)}</span>
        {VER[a.verification] && <StatusPill tone={a.verification === 'unverified_observation' ? 'info' : a.verification === 'human_confirmed' ? 'success' : 'neutral'} icon={null}>{VER[a.verification]}</StatusPill>}
        {a.incident_id && <Link className="text-accent" to={`/incidents/${a.incident_id}`}>Open incident</Link>}
        {a.acknowledged_at && <StatusPill tone="success">Acknowledged {formatRelative(a.acknowledged_at)}</StatusPill>}
      </div>
    </div>
    <div className="flex shrink-0 flex-col gap-1">
      {!a.read_at && <Button size="sm" variant="ghost" onClick={() => act(() => opsService.readAlert(a.id))}>Mark read</Button>}
      {!a.acknowledged_at && <Button size="sm" onClick={() => act(() => opsService.ackAlert(a.id), 'Alert acknowledged')}>Acknowledge</Button>}
    </div>
  </li>
);

const AlertsPage: React.FC = () => {
  const toast = useToast();
  const [view, setView] = useState<'all' | 'unread'>('all');
  const [type, setType] = useState('');
  const list = useApi(() => opsService.alerts({ unread_only: view === 'unread', type: type || undefined, limit: 200 }), [view, type], 60000);
  const prefs = useApi(() => opsService.prefs(), []);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [draft, setDraft] = useState<{ min: string; muted: string[] } | null>(null);
  const act = async (fn: () => Promise<unknown>, done?: string, key?: string) => {
    setBusy(key ?? null);
    try { setErr(null); await fn(); list.reload(); if (done) toast('success', done); } catch (e) { setErr(errorMessage(e)); } finally { setBusy(null); }
  };
  const p = draft ?? (prefs.data ? { min: prefs.data.min_severity, muted: prefs.data.muted_types } : null);

  return (
    <div className="mx-auto max-w-[1400px]">
      <PageHeader eyebrow="Overview" title="Alerts" description="De-duplicated alerts from incidents, satellite observations, data feeds and models."
        actions={<>
          <Button size="sm" icon={CheckCheck} loading={busy === 'all'} onClick={() => act(() => opsService.readAll(), 'All alerts marked read', 'all')}>Mark all read</Button>
          <Button size="sm" icon={RefreshCw} loading={busy === 'check'} onClick={() => act(() => opsService.refreshAlerts(), 'Alert checks completed', 'check')}>Check now</Button>
        </>} />
      <Notice tone="warning" className="mb-4">Satellite-detection alerts are unverified observations, not confirmed emergencies. Repeated detections of the same place on the same day are grouped into one alert.</Notice>
      {err && <div className="mb-4"><ErrorState message={err} title="Action not completed" /></div>}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-[1fr_300px]">
        <Card title="Alert history" subtitle={list.data ? `${list.data.unread} unread` : undefined} bodyClassName="p-0"
          actions={(
            <div className="flex flex-wrap items-center gap-2">
              <Segmented size="sm" label="Show" value={view} onChange={setView} options={[{ value: 'all', label: 'All' }, { value: 'unread', label: 'Unread' }]} />
              <Select aria-label="Alert type" className="h-7 w-40 text-xs" value={type} onChange={(e) => setType(e.target.value)}>
                <option value="">All types</option>{(prefs.data?.types ?? []).map((t) => <option key={t} value={t}>{t.replace(/_/g, ' ')}</option>)}</Select>
            </div>)}>
          <AsyncBlock state={list} loading="table" empty={(d) => d.alerts.length === 0} emptyText={view === 'unread' ? 'No unread alerts.' : 'No alerts match.'}>
            {(d) => <ul className="divide-y divide-line">{d.alerts.map((a) => <AlertRow key={a.id} a={a} act={(fn, done) => act(fn, done)} />)}</ul>}
          </AsyncBlock>
        </Card>
        <div className="space-y-4">
          <Card title="Notification preferences" subtitle="Applies to your in-app alert list">
            <AsyncBlock state={prefs} compact>
              {(pr) => p && (
                <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); act(async () => { await opsService.setPrefs(p.min, p.muted); setDraft(null); prefs.reload(); }, 'Preferences saved', 'prefs'); }}>
                  <Field label="Minimum severity">
                    <Select value={p.min} onChange={(e) => setDraft({ ...p, min: e.target.value })}>{pr.severities.map((s) => <option key={s} value={s}>{s}</option>)}</Select>
                  </Field>
                  <fieldset className="space-y-1.5">
                    <legend className="mb-1 text-xs font-medium text-fg-muted">Show these alert types</legend>
                    {pr.types.map((t) => (
                      <Checkbox key={t} label={t.replace(/_/g, ' ')} checked={!p.muted.includes(t)}
                        onChange={(e) => setDraft({ ...p, muted: e.target.checked ? p.muted.filter((x) => x !== t) : [...p.muted, t] })} />))}
                  </fieldset>
                  <Button type="submit" variant="primary" className="w-full" loading={busy === 'prefs'} disabled={!draft}>Save preferences</Button>
                </form>)}
            </AsyncBlock>
          </Card>
          <Card title="Delivery channels">
            <ul className="space-y-2 text-[13px]">
              <li className="flex items-center justify-between"><span className="flex items-center gap-2"><BellOff size={14} className="text-fg-subtle" aria-hidden />In-app</span><StatusPill tone="success">Active</StatusPill></li>
              <li className="flex items-center justify-between"><span className="flex items-center gap-2"><Mail size={14} className="text-fg-subtle" aria-hidden />Email</span><StatusPill tone="unavailable">Not configured</StatusPill></li>
              <li className="flex items-center justify-between"><span className="flex items-center gap-2"><MessageSquareOff size={14} className="text-fg-subtle" aria-hidden />SMS</span><StatusPill tone="unavailable">Not configured</StatusPill></li>
              <li className="flex items-center justify-between"><span className="flex items-center gap-2"><Smartphone size={14} className="text-fg-subtle" aria-hidden />Push</span><StatusPill tone="unavailable">Not configured</StatusPill></li>
            </ul>
            <div className="mt-3 text-2xs text-fg-subtle">Email, SMS and push delivery are unavailable until a delivery provider is configured and tested. Do not rely on FIRELINE 360 to notify anyone outside the application.</div>
          </Card>
        </div>
      </div>
    </div>
  );
};

export default AlertsPage;
