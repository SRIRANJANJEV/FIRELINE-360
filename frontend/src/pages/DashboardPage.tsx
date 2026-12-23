import React, { useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { Bar, BarChart, CartesianGrid, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { ArrowUpRight, Compass, Droplets, Thermometer, Wind } from 'lucide-react';
import { blackoutService } from '../api/services/blackout.service';
import { intelService } from '../api/services/intel.service';
import { opsService } from '../api/services/operations.service';
import { platformService, STATUS_LABEL, systemService } from '../api/services/platform.service';
import { identityService } from '../api/services/identity.service';
import apiClient from '../api';
import { useAuth } from '../auth/AuthContext';
import { formatRelative, formatUtc, useApi } from '../components/ui';
import { AlertSeverityPill, INCIDENT_FLOW, INCIDENT_TONE, ResourceStatusPill, StatusBadge } from '../components/status';
import {
  AsyncBlock, CHART, Card, ChartCard, EmptyState, Freshness, KindTag, Kpi, Notice, PageHeader, Segmented, StatusPill,
} from '../design';

const TONE_VAR: Record<string, string> = {
  neutral: 'var(--fg-subtle)', info: 'var(--info-fg)', advisory: 'var(--advisory-fg)', warning: 'var(--warning-fg)', critical: 'var(--critical-fg)',
  success: 'var(--success-fg)', unavailable: 'var(--muted-fg)',
};

/** Monthly satellite detections from the stored archive (real records only; months with no stored record are absent). */
const DetectionTrend: React.FC = () => {
  const [months, setMonths] = useState(36);
  const h = useApi(() => intelService.history(), [], undefined, { key: 'intel:history', ttlMs: 600000 });
  const series = useMemo(() => {
    const by: Record<string, number> = {};
    for (const r of h.data?.data ?? []) by[r.month] = (by[r.month] ?? 0) + r.detections;
    return Object.entries(by).sort(([a], [b]) => a.localeCompare(b)).slice(-months).map(([month, n]) => ({ month, n }));
  }, [h.data, months]);
  const first = series[0]?.month, last = series[series.length - 1]?.month;
  const sources = Array.from(new Set((h.data?.data ?? []).map((r) => r.source))).join(', ');
  return (
    <ChartCard title="Satellite detections per month" units="detections / month" range={first ? `${first} to ${last}` : undefined}
      freshness={h.data ? { f: h.data.freshness?.freshness ?? 'static', asOf: h.data.data_as_of } : null}
      loading={h.loading && !h.data} error={h.data ? null : h.error} onRetry={h.reload} empty={!!h.data && series.length === 0}
      emptyText="No stored detections." height={210} to="/history" toLabel="History"
      source={<>NASA FIRMS archive ({sources || '—'}). Unverified thermal anomalies; a detection is not a confirmed fire.</>}
      actions={<Segmented size="sm" label="Time range" value={months} onChange={setMonths} options={[{ value: 12, label: '12 mo' }, { value: 36, label: '36 mo' }, { value: 120, label: '10 y' }]} />}>
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={series} margin={{ top: 4, right: 4, left: -18, bottom: 0 }}>
          <CartesianGrid {...CHART.grid} vertical={false} />
          <XAxis dataKey="month" {...CHART.axis} interval="preserveStartEnd" minTickGap={24} />
          <YAxis {...CHART.axis} allowDecimals={false} width={44} />
          <Tooltip {...CHART.tooltip} formatter={(v) => [`${v} detections`, 'Month total']} />
          <Bar dataKey="n" fill="var(--kind-observation)" radius={[2, 2, 0, 0]} isAnimationActive={false} />
        </BarChart>
      </ResponsiveContainer>
    </ChartCard>
  );
};

const IncidentsByStatus: React.FC<{ counts: Record<string, number> | null; loading: boolean; error: string | null; reload: () => void }> = ({ counts, loading, error, reload }) => {
  const data = INCIDENT_FLOW.filter((s) => s !== 'archived').map((s) => ({ s, label: STATUS_LABEL[s], n: counts?.[s] ?? 0 }));
  const total = data.reduce((a, b) => a + b.n, 0);
  return (
    <ChartCard title="Incidents by lifecycle stage" units="incidents" range="Current, your organisation" loading={loading && !counts} error={counts ? null : error}
      onRetry={reload} empty={!!counts && total === 0} emptyText="No open incidents." height={210} to="/incidents" toLabel="Incidents"
      source="Incident records in this platform (human-entered)">
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={data} layout="vertical" margin={{ top: 0, right: 12, left: 8, bottom: 0 }}>
          <CartesianGrid {...CHART.grid} horizontal={false} />
          <XAxis type="number" {...CHART.axis} allowDecimals={false} />
          <YAxis type="category" dataKey="label" {...CHART.axis} width={124} />
          <Tooltip {...CHART.tooltip} formatter={(v) => [`${v}`, 'Incidents']} />
          <Bar dataKey="n" radius={[0, 2, 2, 0]} isAnimationActive={false}>
            {data.map((d) => <Cell key={d.s} fill={TONE_VAR[INCIDENT_TONE[d.s]]} />)}
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </ChartCard>
  );
};

const Conditions: React.FC = () => {
  const env = useApi(() => intelService.environment(), [], 300000, { key: 'intel:environment', ttlMs: 120000 });
  const wx = env.data?.data.weather;
  const v = (k: string) => wx?.variables[k]?.value;
  return (
    <Card title="Current conditions" subtitle={wx ? `${wx.nature} · ${wx.location.lat.toFixed(2)}, ${wx.location.lon.toFixed(2)}` : 'Open-Meteo model analysis'}
      actions={wx && <Freshness f={wx.freshness} age={wx.age_minutes} asOf={wx.valid_time} />} to="/intel/environment" toLabel="Trends" className="h-full">
      <AsyncBlock state={env} loading="kpis" compact empty={(e) => !e.data.weather} emptyText="No stored weather snapshot. Pull conditions from Data sources.">
        {() => (
          <>
            {wx!.freshness === 'stale' && <Notice tone="warning" className="mb-3">Not current: valid {formatUtc(wx!.valid_time)}. Values below are the last stored snapshot.</Notice>}
            <div className="grid grid-cols-2 gap-2">
              {[
                { icon: Thermometer, label: 'Temperature', value: v('temperature'), unit: '°C', d: 1 },
                { icon: Droplets, label: 'Rel. humidity', value: v('relative_humidity'), unit: '%', d: 0 },
                { icon: Wind, label: 'Wind speed', value: v('wind_speed'), unit: 'm/s', d: 1 },
                { icon: Compass, label: 'Wind from', value: v('wind_direction'), unit: '°', d: 0 },
              ].map(({ icon: Icon, label, value, unit, d }) => (
                <div key={label} className="rounded-md border border-line bg-surface-2 px-3 py-2">
                  <div className="flex items-center gap-1.5 text-2xs uppercase tracking-wider text-fg-subtle"><Icon size={12} aria-hidden />{label}</div>
                  <div className="mt-0.5 text-lg font-semibold tabular-nums">{value === null || value === undefined ? <span className="text-fg-subtle">—</span> : value.toFixed(d)}
                    <span className="ml-1 text-xs font-normal text-fg-muted">{unit}</span></div>
                </div>))}
            </div>
            <div className="mt-2 text-2xs text-fg-subtle">Valid {formatUtc(wx!.valid_time)}. Model grid analysis, not a station measurement.</div>
          </>)}
      </AsyncBlock>
    </Card>
  );
};

const Forecast: React.FC = () => {
  const nil = useApi(() => apiClient.get('/intel/nilgiris/status').then((r) => r.data), [], 300000, { key: 'intel:nilgiris:status', ttlMs: 120000 });
  const lastRun = nil.data?.data?.last_run;
  const byDate = lastRun?.summary?.by_date as Record<string, { above_threshold: number; n: number; max: number }> | undefined;
  return (
    <Card title="Risk forecast" subtitle={<span className="flex flex-wrap items-center gap-x-2"><KindTag kind="prediction" />Nilgiris · 0.25° cells</span>} to="/risk" toLabel="Risk">
      <AsyncBlock state={nil} compact empty={() => !lastRun} emptyText={<>No forecast run recorded yet. Run one from <Link to="/risk" className="text-accent">Risk intelligence</Link>.</>}>
        {() => (
          <>
            <div className="mb-2 flex flex-wrap items-center gap-1.5 text-xs text-fg-muted">
              <StatusPill tone={lastRun.status === 'ok' ? 'success' : 'warning'}>{lastRun.status}</StatusPill>
              <span>Run {formatRelative(lastRun.created_at)} · model v{lastRun.model_version}</span>
            </div>
            <ul className="divide-y divide-line text-[13px]">
              {Object.entries(byDate ?? {}).map(([d, x]) => (
                <li key={d} className="flex items-center justify-between py-1.5">
                  <span className="text-fg-muted">{d}</span>
                  <span><b className="tabular-nums">{x.above_threshold}</b><span className="text-fg-muted">/{x.n} cells ≥ threshold · max {(x.max * 100).toFixed(1)}%</span></span>
                </li>))}
            </ul>
            <div className="mt-2 text-2xs text-fg-subtle">Probability that a satellite detects a thermal anomaly, not a probability of fire.</div>
          </>)}
      </AsyncBlock>
    </Card>
  );
};

const Simulation: React.FC = () => {
  const sim = useApi(() => blackoutService.status(), [], undefined, { key: 'blackout:status', ttlMs: 600000 });
  return (
    <Card title="BLACKOUT simulation" subtitle={<span className="flex flex-wrap items-center gap-x-2"><KindTag kind="simulation" />Separate engine</span>} to="/blackout" toLabel="Open">
      <AsyncBlock state={sim} compact empty={(s) => !s.available} emptyText="BLACKOUT outputs not generated.">
        {(s) => (
          <div className="text-[13px]">
            <div className="flex items-center justify-between"><span className="text-fg-muted">Primary model</span><b>{s.primary_version}</b></div>
            {s.comparison && (
              <div className="mt-1 flex items-center justify-between"><span className="text-fg-muted">CAL01 mean PR-AUC <span className="text-2xs">(measured)</span></span>
                <b className="tabular-nums">{s.comparison.decision.v2_mean.toFixed(3)}</b></div>)}
            <div className="mt-2 text-2xs text-fg-subtle">BLIND01/BLIND02 outputs are unevaluated inference. Static dataset, works offline. Not real fires.</div>
          </div>)}
      </AsyncBlock>
    </Card>
  );
};

const DashboardPage: React.FC = () => {
  const { can, user } = useAuth();
  const incidents = useApi(() => platformService.incidents(), [], 60000, { key: 'incidents:all', ttlMs: 10000 });
  const thermal = useApi(() => intelService.thermal(24), [], 120000, { key: 'intel:thermal:24', ttlMs: 60000 });
  const resources = useApi(() => (can('resources.read') ? opsService.resources() : Promise.resolve(null)), [], 60000, { key: 'resources:all', ttlMs: 10000 });
  const alerts = useApi(() => opsService.alerts({ limit: 6 }), [], 60000);
  const sources = useApi(() => intelService.sources(), [], 300000, { key: 'intel:sources', ttlMs: 60000 });
  const monitoring = useApi(() => intelService.monitoring(), [], 300000, { key: 'intel:monitoring', ttlMs: 60000 });
  const sys = useApi(() => systemService.status(), [], 60000, { key: 'system:status', ttlMs: 10000 });
  const audit = useApi(() => (can('audit.read') ? identityService.audit({ limit: 8 }) : Promise.resolve(null)), [], 60000);

  const inc = incidents.data ?? [];
  const counts = incidents.data ? inc.reduce<Record<string, number>>((m, i) => ({ ...m, [i.status]: (m[i.status] ?? 0) + 1 }), {}) : null;
  const active = inc.filter((i) => ['confirmed', 'active_response', 'monitoring'].includes(i.status));
  const pending = inc.filter((i) => ['reported', 'under_investigation'].includes(i.status));
  const th = thermal.data?.data ?? [];
  const res = resources.data ?? [];
  const available = res.filter((r) => r.status === 'available').length;
  const committed = res.filter((r) => ['assigned', 'en_route', 'on_scene'].includes(r.status)).length;
  const staleSources = (sources.data?.data ?? []).filter((s) => s.status.freshness === 'stale');
  const recent = [...inc].sort((a, b) => (b.updated_at ?? b.created_at).localeCompare(a.updated_at ?? a.created_at)).slice(0, 6);
  const sysWarn = sys.data ? Object.values(sys.data.checks).filter((c) => c.status !== 'ok').length : 0;

  return (
    <div className="mx-auto max-w-[1600px]">
      <PageHeader eyebrow="Overview" title="Command overview"
        description={<>{user?.organisation?.name} · Every figure comes from stored records or a live provider and shows its age. Satellite detections are unverified until a person confirms an incident.</>} />

      <div className="mb-4 grid grid-cols-2 gap-2 md:grid-cols-3 xl:grid-cols-6">
        <Kpi label="Confirmed / active" value={incidents.data ? active.length : null} tone={active.length ? 'critical' : undefined} hint="Incidents, your organisation" to="/incidents" />
        <Kpi label="Awaiting verification" value={incidents.data ? pending.length : null} tone={pending.length ? 'warning' : undefined} hint="Reported or investigating" to="/incidents" />
        <Kpi label="Detections · 24 h" value={thermal.data ? th.length : null}
          hint={thermal.data ? `${th.filter((d) => d.confidence_level === 'high').length} high confidence · unverified` : thermal.error ? 'Unavailable' : undefined} to="/intel/satellite" />
        <Kpi label="Resources available" value={can('resources.read') ? (resources.data ? available : null) : '—'} tone={resources.data && available ? 'success' : undefined}
          hint={can('resources.read') ? `${committed} committed of ${res.length}` : 'Not available to your role'} to={can('resources.read') ? '/resources' : undefined} />
        <Kpi label="Unread alerts" value={alerts.data ? alerts.data.unread : null} tone={alerts.data?.unread ? 'warning' : undefined} hint="In-app only" to="/alerts" />
        <Kpi label="System" value={sys.data ? (sys.data.ready ? (sysWarn ? 'Degraded' : 'Ready') : 'Not ready') : sys.error ? 'Unknown' : null}
          tone={sys.data ? (sys.data.ready ? (sysWarn ? 'warning' : 'success') : 'critical') : undefined}
          hint={sys.data ? `${sysWarn} check${sysWarn === 1 ? '' : 's'} need${sysWarn === 1 ? "s" : ""} attention` : undefined} to="/system-health" />
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2 xl:grid-cols-12">
        <div className="lg:col-span-2 xl:col-span-8"><DetectionTrend /></div>
        <div className="lg:col-span-2 xl:col-span-4"><Conditions /></div>

        <div className="xl:col-span-5">
          <Card title="Recent incident activity" to="/incidents" toLabel="All incidents" bodyClassName="p-0" className="h-full">
            <AsyncBlock state={incidents} loading="table" empty={() => recent.length === 0} emptyText="No incidents visible to you.">
              {() => (
                <ul className="divide-y divide-line">
                  {recent.map((i) => (
                    <li key={i.id}>
                      <Link to={`/incidents/${i.id}`} className="flex items-center gap-3 px-4 py-2 hover:bg-surface-3">
                        <div className="min-w-0 flex-1">
                          <div className="truncate text-[13px] text-fg">{i.title}</div>
                          <div className="text-2xs text-fg-subtle"><span className="font-mono">{i.public_id}</span> · updated {formatRelative(i.updated_at ?? i.created_at)}</div>
                        </div>
                        <StatusBadge s={i.status} />
                      </Link>
                    </li>))}
                </ul>)}
            </AsyncBlock>
          </Card>
        </div>
        <div className="xl:col-span-4"><IncidentsByStatus counts={counts} loading={incidents.loading} error={incidents.error} reload={incidents.reload} /></div>
        <div className="flex flex-col gap-4 lg:col-span-2 xl:col-span-3"><Forecast /><Simulation /></div>

        <div className="xl:col-span-5">
          <Card title="Alerts" subtitle="In-app notifications (email/SMS/push not configured)" to="/alerts" toLabel="Alert centre" bodyClassName="p-0" className="h-full">
            <AsyncBlock state={alerts} empty={(a) => a.alerts.length === 0} emptyText="No alerts.">
              {(a) => (
                <ul className="divide-y divide-line">
                  {a.alerts.map((x) => (
                    <li key={x.id} className={`flex items-start gap-2.5 px-4 py-2 text-[13px] ${x.read_at ? 'text-fg-muted' : ''}`}>
                      <AlertSeverityPill s={x.severity} />
                      <div className="min-w-0 flex-1">
                        <div className="truncate">{x.title}{x.occurrences > 1 && <span className="text-fg-subtle"> ×{x.occurrences}</span>}</div>
                        <div className="text-2xs text-fg-subtle">{formatRelative(x.last_seen_at)}{x.verification === 'unverified_observation' && ' · unverified observation'}</div>
                      </div>
                    </li>))}
                </ul>)}
            </AsyncBlock>
          </Card>
        </div>
        <div className="xl:col-span-4">
          <Card title="Data source health" subtitle={staleSources.length ? `${staleSources.length} stale feed${staleSources.length > 1 ? 's' : ''}` : 'Freshness of every input'}
            to="/intel/sources" toLabel="Sources" className="h-full">
            <AsyncBlock state={sources} compact>
              {(env) => (
                <ul className="space-y-1.5">
                  {env.data.map((s) => (
                    <li key={s.id} className="flex items-center justify-between gap-2 text-[13px]">
                      <span className="min-w-0 truncate" title={s.name}>{s.name}</span>
                      <Freshness f={s.status.freshness} age={s.status.age_minutes ?? null} />
                    </li>))}
                </ul>)}
            </AsyncBlock>
          </Card>
        </div>
        <div className="lg:col-span-2 xl:col-span-3">
          <Card title="Model monitoring" subtitle={monitoring.data ? `Last ${monitoring.data.data.window_hours} h` : undefined} to="/intel/models" toLabel="Models" className="h-full">
            <AsyncBlock state={monitoring} compact empty={(m) => Object.keys(m.data.engines).length === 0}
              emptyText="No tracked prediction runs in this window. Monitoring starts when a forecast is run.">
              {(m) => (
                <ul className="space-y-2 text-[13px]">
                  {Object.entries(m.data.engines).map(([k, e]) => (
                    <li key={k} className="rounded-md border border-line bg-surface-2 px-3 py-2">
                      <div className="flex items-center justify-between"><span className="font-medium">{k}</span>
                        <StatusPill tone={e.failure_rate > 0 ? 'warning' : 'success'}>{(e.failure_rate * 100).toFixed(0)}% failed</StatusPill></div>
                      <div className="text-2xs text-fg-subtle">{e.runs} runs · {e.missing_input_runs} with missing inputs{e.drift?.flag ? ' · output shift flagged' : ''}</div>
                    </li>))}
                </ul>)}
            </AsyncBlock>
          </Card>
        </div>

        {can('resources.read') && (
          <div className="xl:col-span-5">
            <Card title="Resource coordination" subtitle="Status as last reported by people (no GPS tracking)" to="/resources" toLabel="Resources" bodyClassName="p-0" className="h-full">
              <AsyncBlock state={resources} empty={(r) => !r || r.length === 0} emptyText="No resources registered.">
                {() => (
                  <ul className="divide-y divide-line">
                    {res.slice(0, 6).map((r) => (
                      <li key={r.id} className="flex items-center gap-3 px-4 py-2 text-[13px]">
                        <div className="min-w-0 flex-1"><div className="truncate">{r.name}</div>
                          <div className="text-2xs text-fg-subtle">{r.kind}{r.open_assignment ? ` · ${r.open_assignment.incident_public_id ?? 'incident'}` : ''}</div></div>
                        <ResourceStatusPill s={r.status} />
                      </li>))}
                  </ul>)}
              </AsyncBlock>
            </Card>
          </div>)}
        {can('audit.read') && (
          <div className={can('resources.read') ? 'xl:col-span-7' : 'lg:col-span-2 xl:col-span-12'}>
            <Card title="Recent operational activity" subtitle="From the tamper-evident audit log" to="/admin" toLabel="Audit log" bodyClassName="p-0" className="h-full">
              <AsyncBlock state={audit} empty={(a) => !a || a.length === 0} emptyText="No audit entries.">
                {(a) => (
                  <ul className="divide-y divide-line">
                    {a!.map((x) => (
                      <li key={x.id} className="flex items-center gap-3 px-4 py-1.5 text-[13px]">
                        <code className="w-40 shrink-0 truncate font-mono text-xs text-fg-muted">{x.action}</code>
                        <span className="min-w-0 flex-1 truncate">{x.actor}{x.entity ? <span className="text-fg-subtle"> · {x.entity} {x.entity_id ?? ''}</span> : null}</span>
                        {x.outcome && x.outcome !== 'success' && <StatusPill tone="warning">{x.outcome}</StatusPill>}
                        <span className="shrink-0 text-2xs text-fg-subtle">{formatRelative(x.at)}</span>
                      </li>))}
                  </ul>)}
              </AsyncBlock>
            </Card>
          </div>)}
        {!can('resources.read') && !can('audit.read') && (
          <div className="lg:col-span-2 xl:col-span-12">
            <Card><EmptyState icon={ArrowUpRight} compact title="More panels are available to other roles">Resources and audit activity depend on your role's permissions.</EmptyState></Card>
          </div>)}
      </div>
    </div>
  );
};

export default DashboardPage;
