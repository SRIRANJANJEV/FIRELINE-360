import React from 'react';
import { Link } from 'react-router-dom';
import { CheckCircle2, CircleAlert, RefreshCw, XCircle } from 'lucide-react';
import { SystemStatus, systemService } from '../api/services/platform.service';
import { intelService } from '../api/services/intel.service';
import { useAuth } from '../auth/AuthContext';
import { formatRelative, formatUtc, useApi } from '../components/ui';
import {
  AsyncBlock, Button, Card, DescList, Freshness, Kpi, Notice, PageHeader, StatusPill, Tone,
} from '../design';

const CHECK_LABEL: Record<string, string> = {
  database: 'Database read/write', schema: 'Database schema', disk: 'Disk space', nilgiris_model: 'Nilgiris ML model',
  blackout_outputs: 'BLACKOUT data & outputs', firms_key: 'NASA FIRMS access key', file_permissions: 'File permissions (database, backups, .env)',
};
const CHECK_TONE: Record<string, Tone> = { ok: 'success', warn: 'warning', fail: 'critical' };
const CHECK_ICON = { ok: CheckCircle2, warn: CircleAlert, fail: XCircle };

function uptime(s: number): string {
  const d = Math.floor(s / 86400), h = Math.floor((s % 86400) / 3600), m = Math.floor((s % 3600) / 60);
  return d ? `${d} d ${h} h` : h ? `${h} h ${m} min` : `${m} min`;
}

const Ingestion: React.FC<{ name: string; st: SystemStatus['ingestion']['firms'] }> = ({ name, st }) => (
  <div className="rounded-md border border-line bg-surface-2 p-3">
    <div className="flex items-center justify-between gap-2">
      <div className="text-[13px] font-medium">{name}</div>
      {st.last_attempt_ok === null ? <StatusPill tone="unavailable">Never run</StatusPill>
        : st.last_attempt_ok ? <StatusPill tone="success">Last attempt OK</StatusPill> : <StatusPill tone="critical">Last attempt failed</StatusPill>}
    </div>
    <DescList className="mt-2" cols={2} items={[
      ['Last success', st.last_success_utc ? <span title={formatUtc(st.last_success_utc)}>{formatRelative(st.last_success_utc)}</span> : 'Never'],
      ['Last attempt', st.last_attempt_utc ? <span title={formatUtc(st.last_attempt_utc)}>{formatRelative(st.last_attempt_utc)}</span> : 'Never'],
    ]} />
    {st.last_error && <div className="mt-2 break-words text-xs text-critical">{st.last_error}</div>}
  </div>
);

const SystemStatusPage: React.FC = () => {
  const { can } = useAuth();
  const sys = useApi(() => systemService.status(), [], 30000, { key: 'system:status', ttlMs: 10000 });
  const sources = useApi(() => intelService.sources(), [], 120000, { key: 'intel:sources', ttlMs: 60000 });
  const models = useApi(() => intelService.models(), [], 300000, { key: 'intel:models', ttlMs: 60000 });

  return (
    <div className="mx-auto max-w-[1400px]">
      <PageHeader eyebrow="Platform" title="System status"
        description="Live readiness of this FIRELINE 360 installation: API, database, models, data feeds and version. Refreshed every 30 seconds."
        actions={<Button icon={RefreshCw} size="sm" onClick={() => { sys.reload(); sources.reload(); models.reload(); }} loading={sys.loading && !!sys.data}>Refresh</Button>}
        meta={sys.updatedAt && <span>Checked {sys.updatedAt.toLocaleTimeString()}</span>} />

      <AsyncBlock state={sys} loading="kpis">
        {(s) => {
          const fails = Object.values(s.checks).filter((c) => c.status === 'fail').length;
          const warns = Object.values(s.checks).filter((c) => c.status === 'warn').length;
          return (
            <>
              <div className="mb-4 grid grid-cols-2 gap-2 lg:grid-cols-4">
                <Kpi label="Overall" value={s.ready ? (warns ? 'Ready, degraded' : 'Ready') : 'Not ready'} tone={s.ready ? (warns ? 'warning' : 'success') : 'critical'}
                  hint={`${fails} critical failure${fails === 1 ? '' : 's'} · ${warns} warning${warns === 1 ? '' : 's'}`} />
                <Kpi label="Version" value={s.version} hint={s.release_channel} />
                <Kpi label="Uptime" value={uptime(s.uptime_seconds)} hint={`Since ${formatUtc(s.started_at)}`} />
                <Kpi label="Database schema" value={`v${s.schema.applied}`} tone={s.schema.applied === s.schema.latest ? undefined : 'critical'}
                  hint={s.schema.applied === s.schema.latest ? 'Up to date' : `Expected v${s.schema.latest}`} />
              </div>

              <div className="grid grid-cols-1 gap-4 xl:grid-cols-3">
                <Card title="Readiness checks" subtitle="Critical checks decide whether the service is ready; warnings mean reduced capability" className="xl:col-span-2">
                  <ul className="divide-y divide-line">
                    {Object.entries(s.checks).map(([k, c]) => {
                      const Icon = CHECK_ICON[c.status];
                      return (
                        <li key={k} className="flex items-center gap-3 py-2.5">
                          <Icon size={17} className={c.status === 'ok' ? 'text-success' : c.status === 'warn' ? 'text-warning' : 'text-critical'} aria-hidden />
                          <div className="min-w-0 flex-1">
                            <div className="text-[13px] font-medium">{CHECK_LABEL[k] ?? k}</div>
                            <div className="text-xs text-fg-muted">{c.detail}</div>
                          </div>
                          <span className="hidden text-2xs uppercase tracking-wider text-fg-subtle sm:inline">{c.critical ? 'Critical' : 'Non-critical'}</span>
                          <StatusPill tone={CHECK_TONE[c.status]}>{c.status === 'ok' ? 'OK' : c.status === 'warn' ? 'Warning' : 'Failed'}</StatusPill>
                        </li>);
                    })}
                  </ul>
                </Card>
                <Card title="Runtime">
                  <DescList items={[
                    ['API', <StatusPill tone="success" key="a">Responding</StatusPill>],
                    ['Database engine', `${s.runtime.database_backend} (single worker)`],
                    ['Python', s.runtime.python],
                    ['Server OS', s.runtime.os],
                    ['Server time', formatUtc(s.timestamp)],
                  ]} />
                  <Notice tone="info" className="mt-4">Single-process deployment: no high availability. See the production deployment guide for scaling limits.</Notice>
                </Card>
              </div>

              <div className="mt-4 grid grid-cols-1 gap-4 lg:grid-cols-2">
                <Card title="Live feed ingestion" subtitle="Last provider pulls recorded by this server" to={can('engine.read') ? '/intel/sources' : undefined} toLabel="Data sources">
                  <div className="grid gap-3 sm:grid-cols-2">
                    <Ingestion name="NASA FIRMS (satellite)" st={s.ingestion.firms} />
                    <Ingestion name="Open-Meteo (weather)" st={s.ingestion.weather} />
                  </div>
                </Card>
                <Card title="Data source freshness" to="/intel/sources" toLabel="Details">
                  <AsyncBlock state={sources} compact>
                    {(env) => (
                      <ul className="divide-y divide-line">
                        {env.data.map((src) => (
                          <li key={src.id} className="flex items-center justify-between gap-3 py-1.5 text-[13px]">
                            <span className="min-w-0 truncate">{src.name}</span>
                            <Freshness f={src.status.freshness} age={src.status.age_minutes ?? null} />
                          </li>))}
                      </ul>)}
                  </AsyncBlock>
                </Card>
              </div>

              {s.backups && (
                <div className="mt-4">
                  <Card title="Backups" subtitle={`A verified backup newer than ${s.backups.max_age_hours} h is expected`}
                    actions={s.backups.ok ? <StatusPill tone="success">Recent verified backup</StatusPill> : <StatusPill tone="warning">No recent verified backup</StatusPill>}>
                    {s.backups.error ? <Notice tone="warning">Backup status could not be read ({s.backups.error}).</Notice> : (
                      <DescList cols={2} items={[
                        ['Latest verified backup', s.backups.latest_verified ? <span title={formatUtc(s.backups.latest_verified.created_at)}>{formatRelative(s.backups.latest_verified.created_at)} ({s.backups.latest_verified.age_hours} h)</span> : 'None'],
                        ['Label / schema', s.backups.latest_verified ? `${s.backups.latest_verified.label ?? '—'} · v${s.backups.latest_verified.schema_version ?? '?'}` : '—'],
                        ['Backup files', `${s.backups.files} (${s.backups.verified} verified with manifest)`],
                        ...(s.backups.backup_dir ? [['Directory (admins)', <code key="d" className="break-all text-xs">{s.backups.backup_dir}</code>] as [React.ReactNode, React.ReactNode]] : []),
                      ]} />)}
                    <div className="mt-3 text-2xs text-fg-subtle">{s.backups.note} Take one with <code>cli backup</code> or scripts\backup.ps1.</div>
                  </Card>
                </div>)}

              <div className="mt-4 grid grid-cols-1 gap-4 lg:grid-cols-2">
                <Card title="Model availability" to="/intel/models" toLabel="Registry">
                  <AsyncBlock state={models} compact empty={(m) => m.data.length === 0} emptyText="No models registered.">
                    {(env) => (
                      <ul className="divide-y divide-line">
                        {env.data.map((m) => (
                          <li key={m.id} className="flex items-center justify-between gap-3 py-1.5 text-[13px]">
                            <span className="min-w-0 truncate">{m.engine} · {m.model_id} <span className="text-fg-subtle">v{m.version}</span></span>
                            <span className="flex shrink-0 gap-1.5">
                              <StatusPill tone={m.runtime_loaded ? 'success' : 'unavailable'}>{m.runtime_loaded ? 'Serving' : 'Not loaded'}</StatusPill>
                              {m.runtime_loaded && <StatusPill tone={m.integrity === 'ok' ? 'success' : 'critical'} icon={null}>hash {m.integrity}</StatusPill>}
                            </span>
                          </li>))}
                      </ul>)}
                  </AsyncBlock>
                </Card>
                {s.security ? (
                  <Card title="Security configuration" subtitle="Visible to platform administrators only. Secrets are never shown.">
                    <DescList cols={2} items={[
                      ['API documentation', s.security.api_docs_exposed ? <StatusPill tone="warning" key="d">Exposed</StatusPill> : <StatusPill tone="success" key="d">Disabled</StatusPill>],
                      ['HSTS', s.security.hsts_enabled ? <StatusPill tone="success" key="h">Enabled</StatusPill> : <StatusPill tone="warning" key="h">Off (enable behind HTTPS)</StatusPill>],
                      ['Secure cookie', s.security.auth_cookie_secure ? <StatusPill tone="success" key="c">Secure</StatusPill> : <StatusPill tone="warning" key="c">Not secure-only</StatusPill>],
                      ['Self-registration', s.security.self_registration ? 'Enabled (approval required)' : 'Disabled'],
                      ['Public engine reads', s.security.engine_reads_public ? <StatusPill tone="critical" key="p">Public</StatusPill> : 'Sign-in required'],
                      ['Rate limit', `${s.security.rate_limit_per_minute} requests/min per IP`],
                      ['Password hashing', `scrypt N=${s.security.password_hash_cost_n.toLocaleString()}`],
                      ['Log format', s.security.log_format],
                      ['Backup signing', s.security.backup_signing ? <StatusPill tone="success" key="b">HMAC signed</StatusPill> : 'Off (set BACKUP_SIGNING_KEY)'],
                    ]} />
                    {s.security.file_permissions && !s.security.file_permissions.ok && (
                      <Notice tone="warning" className="mt-4" title="Files readable by other accounts on this server">
                        <ul className="mt-1 space-y-0.5 text-xs">
                          {s.security.file_permissions.items.filter((i) => i.broad_access && i.broad_access.length).map((i) => (
                            <li key={i.path}><code className="break-all">{i.path}</code>: {i.broad_access!.map((b) => `${b.principal}${b.write ? ' (write)' : ' (read)'}`).join(', ')}</li>))}
                        </ul>
                        <div className="mt-1 text-xs">{s.security.file_permissions.remediation}</div>
                      </Notice>)}
                    {(s.security.api_docs_exposed || !s.security.auth_cookie_secure || !s.security.hsts_enabled) && (
                      <Notice tone="warning" className="mt-4">This configuration is suitable for local development. For production use HTTPS with
                        HSTS_ENABLED=true, AUTH_COOKIE_SECURE=true and EXPOSE_API_DOCS=false.</Notice>)}
                  </Card>
                ) : (
                  <Card title="Security configuration">
                    <Notice tone="info">Security settings are visible to platform administrators. <Link to="/roles" className="underline">See roles</Link>.</Notice>
                  </Card>)}
              </div>
            </>);
        }}
      </AsyncBlock>
    </div>
  );
};

export default SystemStatusPage;
