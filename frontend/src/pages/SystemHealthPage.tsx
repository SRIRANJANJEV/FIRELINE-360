import React, { useState } from 'react';
import { Link } from 'react-router-dom';
import { RefreshCw } from 'lucide-react';
import { errorMessage } from '../api';
import { systemHealthService } from '../api/services/systemHealth.service';
import { ollamaService, type OllamaModel, type OllamaStatus } from '../api/services/ollama.service';
import type { Component, Feed, HealthDashboard, HealthState, Probe } from '../api/services/systemHealth.service';
import { AsyncBlock, Button, Card, DescList, Notice, PageHeader, StatusPill, Select, cx } from '../design';
import type { Tone } from '../design';
import { formatUtc, useApi } from '../components/ui';
import { VERSION } from '../version';

const TONE: Record<HealthState, Tone> = { HEALTHY: 'success', DEGRADED: 'warning', UNAVAILABLE: 'critical', UNKNOWN: 'neutral' };
const DOT: Record<HealthState, string> = { HEALTHY: 'bg-success', DEGRADED: 'bg-warning', UNAVAILABLE: 'bg-critical', UNKNOWN: 'bg-fg-subtle' };
const LABEL: Record<string, string> = {
  application: 'Application', backend: 'Backend API', frontend: 'Frontend', database: 'Database', authentication: 'Authentication',
  ml_inference: 'ML inference (Nilgiris)', blackout: 'BLACKOUT engine', nasa_firms: 'NASA FIRMS API', open_meteo: 'Open-Meteo API',
  ollama: 'Ollama (local AI)', backups: 'Backups',
};

const State: React.FC<{ s: HealthState }> = ({ s }) => <StatusPill tone={TONE[s]}>{s}</StatusPill>;
const ms = (v: unknown) => (typeof v === 'number' ? `${Math.round(v)} ms` : '—');
const ago = (iso: string | null | undefined) => {
  if (!iso) return 'never';
  const m = (Date.now() - Date.parse(iso.endsWith('Z') ? iso : `${iso}Z`)) / 60000;
  if (m < 1) return 'just now';
  if (m < 90) return `${Math.round(m)} min ago`;
  if (m < 48 * 60) return `${(m / 60).toFixed(1)} h ago`;
  return `${Math.round(m / 1440)} days ago`;
};

const ProbeList: React.FC<{ p: Probe }> = ({ p }) => (
  <DescList cols={2} items={[
    ['Connection', p.ok ? 'Answered' : 'Failed'],
    ['HTTP status', p.status_code ?? '—'],
    ['Response time', ms(p.duration_ms)],
    ['Checked', p.probed_at ? `${ago(p.probed_at)}${p.cached && (p.probe_age_s ?? 0) > 5 ? ' (cached)' : ''}` : '—'],
  ]} />
);

const FeedList: React.FC<{ f: Feed; age: number | null }> = ({ f, age }) => (
  <DescList cols={2} items={[
    ['Last successful retrieval', f.last_success_utc ? `${formatUtc(f.last_success_utc)} · ${ago(f.last_success_utc)}` : 'never'],
    ['Last failed retrieval', f.last_failure_utc ? `${formatUtc(f.last_failure_utc)} · ${ago(f.last_failure_utc)}` : 'none recorded'],
    ['Records (last success)', f.last_success ? `${f.last_success.fetched} fetched · ${f.last_success.inserted} new · ${f.last_success.duplicates} duplicates` : '—'],
    ['Runs / failures (24 h)', `${f.runs_24h} / ${f.failures_24h}`],
    ['Data freshness', age === null ? 'no data' : age < 90 ? `${Math.round(age)} min old` : `${(age / 60).toFixed(1)} h old`],
    ['Last error', f.last_error ?? 'none'],
  ]} />
);

const ComponentCard: React.FC<{ id: string; c: Component; children?: React.ReactNode; className?: string }> = ({ id, c, children, className }) => (
  <Card className={className} title={LABEL[id] ?? id} actions={<State s={c.status} />}>
    <p className="text-[13px] text-fg-muted">{c.detail}</p>
    {children && <div className="mt-3">{children}</div>}
  </Card>
);

const Body: React.FC<{ d: HealthDashboard; backendVersion: string; ollamaStatus: OllamaStatus | null; ollamaModels: OllamaModel[]; selectedModel: string; setSelectedModel: (v: string) => void; onRefreshOllama: () => void; onSelectModel: () => void; refreshingOllama: boolean; ollamaErr: string | null }> = ({ d, backendVersion, ollamaStatus, ollamaModels, selectedModel, setSelectedModel, onRefreshOllama, onSelectModel, refreshingOllama, ollamaErr }) => {
  const c = d.components;
  const frontend: Component = backendVersion === VERSION
    ? { status: 'HEALTHY', detail: `This page was served and rendered (build ${VERSION}, matches the API).` }
    : { status: 'DEGRADED', detail: `Frontend build ${VERSION} does not match API ${backendVersion}; reload or redeploy.` };
  const overview: [string, Component][] = [
    ['application', c.application], ['backend', { status: c.application.status, detail: c.application.detail }], ['frontend', frontend],
    ['database', c.database], ['authentication', c.authentication], ['ml_inference', c.ml_inference], ['blackout', c.blackout],
    ['nasa_firms', c.nasa_firms], ['open_meteo', c.open_meteo], ['ollama', c.ollama], ['backups', c.backups],
  ];
  const f = c.nasa_firms;
  const db = c.database as Component & { schema_version?: number; schema_expected?: number; size_bytes?: number; wal_bytes?: number; journal_mode?: string; query_ms?: number;
    integrity?: { check: string; result: string; checked_at?: string; duration_ms: number } };
  const bk = c.backups as Component & { files?: number; verified?: number; latest_verified?: { created_at: string; age_hours: number; schema_version: number } | null };
  const ml = c.ml_inference as Component & { last_successful_prediction?: { at: string } | null; evaluation_age_days?: number | null };
  const o = c.ollama;
  const hist = d.history.slice(-48);

  return (
    <div className="space-y-5">
      <section aria-label="Overall status" className="rounded-lg border border-line bg-surface p-4 shadow-card">
        <div className="flex flex-wrap items-center gap-3">
          <span className={cx('h-3 w-3 rounded-full', DOT[d.overall])} aria-hidden />
          <h2 className="text-base font-semibold text-fg">Platform {d.overall.toLowerCase()}</h2>
          <span className="text-xs text-fg-subtle">Checked {formatUtc(d.generated_at_utc)} in {Math.round(d.duration_ms)} ms · external probes cached {d.probe_ttl_seconds / 60} min</span>
        </div>
        <ul className="mt-3 grid gap-2 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
          {overview.map(([id, comp]) => (
            <li key={id} className="flex items-start gap-2 rounded-md border border-line bg-surface-2 px-3 py-2">
              <span className={cx('mt-1.5 h-2 w-2 shrink-0 rounded-full', DOT[comp.status])} aria-hidden />
              <div className="min-w-0">
                <div className="flex items-center gap-2 text-[13px] font-medium text-fg">{LABEL[id]}<span className="text-2xs font-semibold text-fg-subtle">{comp.status}</span></div>
                <div className="truncate text-xs text-fg-subtle" title={comp.detail}>{comp.detail}</div>
              </div>
            </li>))}
        </ul>
        <p className="mt-3 text-xs text-fg-subtle">
          {Object.entries(d.rules).map(([k, v]) => <span key={k} className="mr-3"><b className="font-semibold">{k}</b>: {v}</span>)}
        </p>
      </section>

      <h2 className="text-sm font-semibold uppercase tracking-wider text-fg-subtle">External APIs</h2>
      <div className="grid gap-4 xl:grid-cols-3">
        <ComponentCard id="nasa_firms" c={f} className="xl:col-span-3">
          <div className="grid gap-4 lg:grid-cols-2">
            <div className="space-y-3">
              <ProbeList p={f.probe} />
              {f.probe.quota && <p className="text-xs text-fg-subtle">Key quota: {f.probe.quota.used} of {f.probe.quota.limit} transactions used per {f.probe.quota.interval}. The key itself is never shown.</p>}
              {f.probe.error && <Notice tone="critical">{f.probe.error}</Notice>}
              <FeedList f={f.feed} age={f.feed_age_minutes} />
              <DescList cols={2} items={[
                ['Configured sources', f.configured_sources.join(', ')],
                ['Latest acquisition (satellite)', f.latest_acquisition_utc ? `${formatUtc(f.latest_acquisition_utc)} · ${ago(f.latest_acquisition_utc)}` : 'none stored'],
              ]} />
            </div>
            <div className="min-w-0 space-y-3">
              <table className="w-full text-[13px]">
                <caption className="mb-1 text-left text-xs font-semibold text-fg-muted">Stored observations by product</caption>
                <thead className="bg-surface-2 text-2xs uppercase tracking-wider text-fg-subtle"><tr><th scope="col" className="px-2 py-1 text-left font-medium">Product</th><th scope="col" className="px-2 py-1 text-right font-medium">Detections</th><th scope="col" className="px-2 py-1 text-left font-medium">Latest</th></tr></thead>
                <tbody>{f.observations_by_source.map((s) => (
                  <tr key={s.source} className="border-t border-line"><td className="px-2 py-1 font-mono text-xs">{s.source}</td><td className="px-2 py-1 text-right tabular-nums">{s.detections.toLocaleString()}</td><td className="px-2 py-1 text-xs">{formatUtc(s.latest_acquisition_utc)}</td></tr>))}</tbody>
              </table>
              <details className="rounded-md border border-line">
                <summary className="cursor-pointer px-3 py-2 text-[13px] font-medium text-fg">Latest {f.recent_observations.length} retrieved observations</summary>
                <div className="overflow-x-auto">
                  <table className="w-full min-w-[560px] text-xs">
                    <thead className="bg-surface-2 text-2xs uppercase tracking-wider text-fg-subtle"><tr>{['Acquired (UTC)', 'Lat', 'Lon', 'Satellite', 'Confidence', 'FRP MW', 'D/N'].map((h) => <th key={h} scope="col" className="px-2 py-1 text-left font-medium">{h}</th>)}</tr></thead>
                    <tbody>{f.recent_observations.map((r, i) => (
                      <tr key={i} className="border-t border-line"><td className="px-2 py-1">{formatUtc(r.acquired_utc)}</td><td className="px-2 py-1 tabular-nums">{r.latitude.toFixed(4)}</td><td className="px-2 py-1 tabular-nums">{r.longitude.toFixed(4)}</td>
                        <td className="px-2 py-1">{r.instrument} {r.satellite}</td><td className="px-2 py-1">{r.confidence ?? '—'}</td><td className="px-2 py-1 tabular-nums">{r.frp_mw ?? '—'}</td><td className="px-2 py-1">{r.daynight ?? '—'}</td></tr>))}</tbody>
                  </table>
                </div>
              </details>
              <p className="text-xs text-fg-subtle">{f.note} <Link className="text-accent hover:underline" to="/nasa-api-monitor">Run a live FIRMS query</Link></p>
            </div>
          </div>
        </ComponentCard>

        <ComponentCard id="open_meteo" c={c.open_meteo}>
          <div className="space-y-3">
            <ProbeList p={c.open_meteo.probe} />
            {c.open_meteo.probe.sample && <p className="text-xs text-fg-subtle">Probe answer: {c.open_meteo.probe.sample.temperature_c} °C at {c.open_meteo.probe.sample.time_utc} UTC (region centre).</p>}
            <FeedList f={c.open_meteo.feed} age={c.open_meteo.feed_age_minutes} />
          </div>
        </ComponentCard>

        <ComponentCard id="ollama" c={o}>
          <div className="space-y-3">
            <DescList cols={2} items={[
              ['Connection', o.probe.ok ? 'Answered' : 'Failed'], ['Response time', ms(o.probe.duration_ms)],
              ['Ollama version', ollamaStatus?.ollama_version ?? '—'], ['Installed models', ollamaStatus?.model_count ?? o.probe.models_installed ?? 0],
              ['Selected model', o.selected_model ?? o.model ?? 'None'], ['Selection reason', o.selection_reason ?? 'Auto-selected'],
              ['Endpoint', o.base_url_is_local ? 'Local (this machine)' : 'Remote host'],
              ['Last successful inference', o.inference.last_success_utc ? `${ago(o.inference.last_success_utc)} · ${ms(o.inference.last_success_ms)}` : 'none since start'],
              ['Last failure', o.inference.last_failure_utc ? `${ago(o.inference.last_failure_utc)} · ${o.inference.last_failure_reason}` : 'none since start'],
              ['Answers / failures', `${o.inference.successes} / ${o.inference.failures} since start`],
            ]} />
            {ollamaErr && <Notice tone="critical">{ollamaErr}</Notice>}
            {o.probe.error && <Notice tone="warning">{o.probe.error}. The rest of the platform keeps working; the assistant answers with platform data only.</Notice>}
            <div className="flex gap-2 mt-2">
              <Button size="sm" icon={RefreshCw} loading={refreshingOllama} onClick={onRefreshOllama}>Refresh Models</Button>
              {ollamaModels.length > 0 && (
                <Select value={selectedModel} onChange={(e) => setSelectedModel(e.target.value)} className="w-64">
                  <option value="">Select model…</option>
                  {ollamaModels.map(m => <option key={m.name} value={m.name}>{m.display_name} ({m.size_gb.toFixed(1)} GB)</option>)}
                </Select>
              )}
              {selectedModel && <Button size="sm" onClick={onSelectModel}>Set Active</Button>}
            </div>
            {ollamaModels.length > 0 && (
              <details className="mt-2 rounded-md border border-line">
                <summary className="cursor-pointer px-3 py-2 text-[13px] font-medium text-fg">Installed models ({ollamaModels.length})</summary>
                <div className="max-h-48 overflow-y-auto">
                  <table className="w-full text-xs">
                    <thead className="bg-surface-2 text-2xs uppercase tracking-wider text-fg-subtle">
                      <tr><th className="px-2 py-1 text-left">Model</th><th className="px-2 py-1 text-right">Size</th><th className="px-2 py-1 text-left">Type</th></tr>
                    </thead>
                    <tbody>
                      {ollamaModels.map((m) => (
                        <tr key={m.name} className="border-t border-line">
                          <td className="px-2 py-1 font-mono">{m.display_name}</td>
                          <td className="px-2 py-1 text-right">{m.size_gb.toFixed(1)} GB</td>
                          <td className="px-2 py-1">{m.is_coding ? 'Coding' : m.is_general ? 'General' : 'Other'}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </details>
            )}
          </div>
        </ComponentCard>

        <ComponentCard id="backups" c={bk}>
          <DescList cols={2} items={[
            ['Backup files', bk.files ?? '—'], ['Verified', bk.verified ?? '—'],
            ['Last verified backup', bk.latest_verified ? `${formatUtc(bk.latest_verified.created_at)} · ${bk.latest_verified.age_hours} h old` : 'none'],
            ['Schema in backup', bk.latest_verified ? `v${bk.latest_verified.schema_version}` : '—'],
          ]} />
        </ComponentCard>
      </div>

      <h2 className="text-sm font-semibold uppercase tracking-wider text-fg-subtle">Platform internals</h2>
      <div className="grid gap-4 lg:grid-cols-3">
        <ComponentCard id="database" c={db}>
          <DescList cols={2} items={[
            ['Engine', String(db.backend ?? '—')], ['Query time', ms(db.query_ms)],
            ['Schema', db.schema_version != null ? `v${db.schema_version} (expected v${db.schema_expected})` : '—'],
            ['Integrity', db.integrity ? `${db.integrity.result} · ${ago(db.integrity.checked_at)}` : 'not checked'],
            ['Storage', db.size_bytes != null ? `${(db.size_bytes / 2 ** 20).toFixed(1)} MiB` : '—'],
            ['WAL', db.journal_mode ? `${db.journal_mode}${db.wal_bytes != null ? ` · ${(db.wal_bytes / 2 ** 20).toFixed(1)} MiB` : ''}` : '—'],
          ]} />
          <p className="mt-2 text-xs text-fg-subtle">Integrity uses the read-only PRAGMA quick_check; nothing is repaired or modified.</p>
        </ComponentCard>
        <ComponentCard id="ml_inference" c={ml}>
          <DescList items={[
            ['Last successful prediction', ml.last_successful_prediction ? formatUtc(ml.last_successful_prediction.at) : 'none recorded'],
            ['Evaluation age', ml.evaluation_age_days != null ? `${ml.evaluation_age_days} days` : '—'],
          ]} />
          <Link to="/ml-performance" className="mt-2 inline-block text-xs text-accent hover:underline">Open ML performance</Link>
        </ComponentCard>
        <div className="space-y-4">
          <ComponentCard id="authentication" c={c.authentication}>
            <DescList cols={2} items={[['Users', String(c.authentication.users ?? '—')], ['Active sessions', String(c.authentication.active_sessions ?? '—')]]} />
          </ComponentCard>
          <ComponentCard id="blackout" c={c.blackout} />
        </div>
      </div>

      <Card title="Background tasks" subtitle="Scheduled outside the API (Task Scheduler / systemd timers); status is derived from recorded runs, so the next run time is not known here." padded={false}>
        <div className="overflow-x-auto">
          <table className="w-full min-w-[720px] text-[13px]">
            <thead className="bg-surface-2 text-2xs uppercase tracking-wider text-fg-subtle"><tr>{['Task', 'Status', 'Last execution', 'Last success', 'Runs / failures 24 h', 'Expected', 'Next run'].map((h) => <th key={h} scope="col" className="px-3 py-2 text-left font-medium">{h}</th>)}</tr></thead>
            <tbody>{d.tasks.map((t) => (
              <tr key={t.task} className="border-t border-line">
                <th scope="row" className="px-3 py-2 text-left font-medium">{t.task}<div className="text-xs font-normal text-fg-subtle">{t.scheduler}</div></th>
                <td className="px-3 py-2"><State s={t.status} /></td>
                <td className="px-3 py-2 text-xs">{t.last_execution_utc ? ago(t.last_execution_utc) : 'never'}</td>
                <td className="px-3 py-2 text-xs">{t.last_success_utc ? ago(t.last_success_utc) : 'never'}</td>
                <td className="px-3 py-2 tabular-nums">{t.runs_24h ?? '—'} / {t.failures_24h ?? '—'}</td>
                <td className="px-3 py-2 text-xs">every {t.expected_every_hours} h</td>
                <td className="px-3 py-2 text-xs text-fg-subtle">{t.next_scheduled_utc ? formatUtc(t.next_scheduled_utc) : 'not known (external scheduler)'}</td>
              </tr>))}</tbody>
          </table>
        </div>
      </Card>

      <Card title="Health history" subtitle={d.history_note}>
        {hist.length < 2 ? <p className="text-sm text-fg-subtle">History builds up while this server runs (one point per minute at most).</p> : (
          <div className="overflow-x-auto">
            <table className="text-xs">
              <tbody>{Object.keys(hist[hist.length - 1].components).map((k) => (
                <tr key={k}>
                  <th scope="row" className="whitespace-nowrap pr-3 text-left font-medium text-fg-muted">{LABEL[k] ?? k}</th>
                  {hist.map((h, i) => <td key={i} className="p-px"><span title={`${formatUtc(h.at)}: ${h.components[k]}`} className={cx('block h-3 w-2 rounded-sm', DOT[h.components[k]])} /></td>)}
                </tr>))}</tbody>
            </table>
            <p className="mt-1 text-xs text-fg-subtle">{formatUtc(hist[0].at)} → {formatUtc(hist[hist.length - 1].at)}</p>
          </div>)}
      </Card>
    </div>
  );
};

const SystemHealthPage: React.FC = () => {
  const [refreshing, setRefreshing] = useState(false);
  const [refreshErr, setRefreshErr] = useState<string | null>(null);
  const st = useApi(() => systemHealthService.get(false), [], 60000);
  const [forced, setForced] = useState<HealthDashboard | null>(null);
  const data = forced && st.data && Date.parse(forced.generated_at_utc) >= Date.parse(st.data.generated_at_utc) ? forced : st.data;
  
  // Ollama discovery state
  const [ollamaStatus, setOllamaStatus] = useState<OllamaStatus | null>(null);
  const [ollamaModels, setOllamaModels] = useState<OllamaModel[]>([]);
  const [refreshingOllama, setRefreshingOllama] = useState(false);
  const [ollamaErr, setOllamaErr] = useState<string | null>(null);
  const [selectedModel, setSelectedModel] = useState<string>('');
  
  const refresh = async () => {
    setRefreshing(true); setRefreshErr(null);
    try { setForced(await systemHealthService.get(true)); } catch (e) { setRefreshErr(errorMessage(e)); } finally { setRefreshing(false); }
  };

  const refreshOllama = async () => {
    setRefreshingOllama(true); setOllamaErr(null);
    try {
      await ollamaService.refreshDiscovery();
      const [status, models] = await Promise.all([ollamaService.getStatus(), ollamaService.getModels()]);
      setOllamaStatus(status);
      setOllamaModels(models.models);
      setSelectedModel(status.selected_model || '');
    } catch (e) { setOllamaErr(errorMessage(e)); } finally { setRefreshingOllama(false); }
  };

  const selectModel = async () => {
    if (!selectedModel) return;
    setOllamaErr(null);
    try {
      await ollamaService.setSelectedModel(selectedModel);
      await refreshOllama();
    } catch (e) { setOllamaErr(errorMessage(e)); }
  };

  // Load Ollama status on mount
  React.useEffect(() => {
    const loadOllama = async () => {
      try {
        const [status, models] = await Promise.all([ollamaService.getStatus(), ollamaService.getModels()]);
        setOllamaStatus(status);
        setOllamaModels(models.models);
        setSelectedModel(status.selected_model || '');
      } catch (e) { /* Ignore if Ollama not available */ }
    };
    loadOllama();
  }, []);

  const backendVersion = data ? String(data.components.application.version ?? '') : '';
  return (
    <div>
      <PageHeader eyebrow="Platform" title="System health"
        description="Whether the platform and each integration actually work right now. Every status comes from a real check, never from configuration alone."
        actions={<><Button icon={RefreshCw} loading={refreshing} onClick={refresh}>Re-check now</Button>
          <Link to="/system" className="text-xs text-fg-muted hover:text-accent">Configuration & security details</Link></>} />
      {refreshErr && <Notice tone="critical" className="mb-3">{refreshErr}</Notice>}
      <AsyncBlock state={{ ...st, data }} loading="kpis">{(d) => <Body d={d} backendVersion={backendVersion} 
        ollamaStatus={ollamaStatus} ollamaModels={ollamaModels} selectedModel={selectedModel} setSelectedModel={setSelectedModel}
        onRefreshOllama={refreshOllama} onSelectModel={selectModel} refreshingOllama={refreshingOllama} ollamaErr={ollamaErr} />}</AsyncBlock>
    </div>
  );
};

export default SystemHealthPage;
