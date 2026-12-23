import React, { useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { Play, Search } from 'lucide-react';
import { intelService, ThermalRow } from '../api/services/intel.service';
import { platformService } from '../api/services/platform.service';
import { useAuth } from '../auth/AuthContext';
import { EnvelopeFooter } from '../components/intel';
import { ConfidenceBadge, formatRelative, formatUtc, useApi } from '../components/ui';
import { StatusBadge } from '../components/status';
import {
  AsyncBlock, Button, ButtonLink, CHART, Card, ChartCard, Column, DataTable, DescList, Dialog, EmptyState, ErrorState, Field, Freshness, Input, KindTag,
  Kpi, LoadingState, Notice, PageHeader, Segmented, Select, StatusPill, Tabs,
} from '../design';

type Tab = 'thermal' | 'incidents' | 'predicted' | 'history';
const WINDOWS = [{ value: 24, label: '24 h' }, { value: 72, label: '72 h' }, { value: 168, label: '7 d' }, { value: 720, label: '30 d' }, { value: 2160, label: '90 d' }, { value: 8760, label: '1 y' }];

const DetectionDialog: React.FC<{ d: ThermalRow | null; onClose: () => void }> = ({ d, onClose }) => {
  const { can } = useAuth();
  if (!d) return null;
  return (
    <Dialog open onClose={onClose} title="Satellite thermal anomaly" description={`Reference ${d.reference}`}
      footer={<>
        <Button onClick={onClose}>Close</Button>
        {can('incidents.create') && <ButtonLink variant="primary" to={`/incidents?from_detection=${encodeURIComponent(d.reference)}&lat=${d.latitude}&lon=${d.longitude}`}>Open incident from this observation</ButtonLink>}
      </>}>
      <Notice tone="warning" className="mb-3">Unverified observation, not a confirmed fire. The heat source can be anywhere within the ~{d.pixel_size_m ?? '?'} m pixel; clouds and overpass timing cause misses.</Notice>
      <DescList cols={2} items={[
        ['Acquired (UTC)', formatUtc(d.acquisition_time)], ['Ingested', formatUtc(d.ingested_at)],
        ['Sensor', `${d.instrument ?? '—'} ${d.satellite ?? ''}`], ['Source product', d.source],
        ['Pixel centre', `${d.latitude.toFixed(4)}, ${d.longitude.toFixed(4)}`], ['Pixel size', d.pixel_size_m ? `~${d.pixel_size_m} m` : '—'],
        ['FIRMS confidence', <span key="c"><ConfidenceBadge level={d.confidence_level} raw={d.confidence_raw} /> <span className="text-fg-subtle">({d.confidence_raw ?? '—'})</span></span>],
        ['Fire radiative power', d.frp_mw == null ? '—' : `${d.frp_mw} MW`], ['Brightness', d.brightness_k == null ? '—' : `${d.brightness_k} K`],
        ['Day / night', d.daynight ?? '—'], ['Processing', d.processing],
        ['Incident link', d.verification_status === 'linked_to_incident' ? `Evidence for ${d.linked_incidents.join(', ')}` : 'Not linked to your incidents'],
      ]} />
    </Dialog>
  );
};

const Thermal: React.FC = () => {
  const [hours, setHours] = useState(72);
  const [conf, setConf] = useState('');
  const [q, setQ] = useState('');
  const [from, setFrom] = useState('');
  const [to, setTo] = useState('');
  const [sel, setSel] = useState<ThermalRow | null>(null);
  const d = useApi(() => intelService.thermal(hours, conf), [hours, conf]);
  const rows = useMemo(() => {
    const n = q.trim().toLowerCase();
    return (d.data?.data ?? []).filter((r) => (!n || [r.reference, r.satellite, r.instrument, r.source].some((x) => x?.toLowerCase().includes(n)))
      && (!from || r.acquisition_time.slice(0, 10) >= from) && (!to || r.acquisition_time.slice(0, 10) <= to));
  }, [d.data, q, from, to]);
  const cols: Column<ThermalRow>[] = [
    { key: 'acq', header: 'Acquired (UTC)', sort: (r) => r.acquisition_time, cell: (r) => <span className="whitespace-nowrap">{formatUtc(r.acquisition_time).replace(' UTC', '')}</span> },
    { key: 'src', header: 'Sensor', hideBelow: 'md', sort: (r) => r.source, cell: (r) => <span>{r.instrument} {r.satellite}<span className="block text-2xs text-fg-subtle">{r.source}</span></span> },
    { key: 'loc', header: 'Pixel centre', cell: (r) => <span className="font-mono text-xs">{r.latitude.toFixed(3)}, {r.longitude.toFixed(3)}</span> },
    { key: 'conf', header: 'Confidence', sort: (r) => ({ high: 3, nominal: 2, low: 1 } as Record<string, number>)[r.confidence_level ?? ''] ?? 0, cell: (r) => <ConfidenceBadge level={r.confidence_level} raw={r.confidence_raw} /> },
    { key: 'frp', header: 'FRP (MW)', align: 'right', hideBelow: 'sm', sort: (r) => r.frp_mw, cell: (r) => r.frp_mw ?? '—' },
    { key: 'status', header: 'Verification', hideBelow: 'lg', cell: (r) => (r.verification_status === 'linked_to_incident'
      ? <StatusPill tone="advisory" icon={null}>Evidence for {r.linked_incidents.join(', ')}</StatusPill> : <StatusPill tone="info" icon={null}>Unverified</StatusPill>) },
  ];
  const th = d.data?.data ?? [];
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-2 md:grid-cols-4">
        <Kpi label="Detections in window" value={d.data ? th.length : null} hint="Unverified anomalies" />
        <Kpi label="High confidence" value={d.data ? th.filter((r) => r.confidence_level === 'high').length : null} hint="FIRMS data quality, not severity" />
        <Kpi label="Linked to incidents" value={d.data ? th.filter((r) => r.verification_status === 'linked_to_incident').length : null} hint="Attached as evidence" />
        <Kpi label="Newest detection" value={d.data?.data_as_of ? formatRelative(d.data.data_as_of) : d.data ? 'None' : null}
          hint={d.data?.freshness ? <Freshness f={d.data.freshness.freshness} age={d.data.freshness.age_minutes ?? null} /> : undefined} />
      </div>
      <Card title="Thermal detections" subtitle="NASA FIRMS · click a row for details"
        actions={<Segmented size="sm" label="Time window" value={hours} onChange={setHours} options={WINDOWS} />}>
        <div className="mb-3 grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-4">
          <Field label="Search">
            <div className="relative"><Search size={14} className="pointer-events-none absolute left-2 top-1/2 -translate-y-1/2 text-fg-subtle" aria-hidden />
              <Input aria-label="Search detections" className="pl-7" placeholder="Reference, satellite, product" value={q} onChange={(e) => setQ(e.target.value)} /></div>
          </Field>
          <Field label="Confidence"><Select value={conf} onChange={(e) => setConf(e.target.value)}><option value="">Any</option>{['low', 'nominal', 'high'].map((c) => <option key={c} value={c}>{c}</option>)}</Select></Field>
          <Field label="From date (UTC)"><Input type="date" value={from} onChange={(e) => setFrom(e.target.value)} /></Field>
          <Field label="To date (UTC)"><Input type="date" value={to} onChange={(e) => setTo(e.target.value)} /></Field>
        </div>
        <AsyncBlock state={d} loading="table">
          {(env) => (
            <>
              <DataTable rows={rows} columns={cols} rowKey={(r) => r.id} onRowClick={setSel} pageSize={25} caption="Satellite thermal detections"
                initialSort={{ key: 'acq', dir: 'desc' }}
                empty={th.length === 0 ? 'No detections in this window. That is not evidence that there is no fire.' : 'No detections match these filters.'} />
              <EnvelopeFooter env={env} />
            </>)}
        </AsyncBlock>
      </Card>
      <DetectionDialog d={sel} onClose={() => setSel(null)} />
    </div>
  );
};

const Incidents: React.FC = () => {
  const d = useApi(() => platformService.incidents(), [], undefined, { key: 'incidents:all', ttlMs: 10000 });
  const rows = (d.data ?? []).filter((i) => ['confirmed', 'active_response', 'monitoring'].includes(i.status));
  return (
    <Card title="Confirmed incidents" subtitle="Verified by authorised personnel, with a stated basis" actions={<KindTag kind="incident" />} bodyClassName="p-0">
      <div className="px-4 pt-3"><Notice tone="info">Only incidents that a person with confirmation authority has confirmed. Satellite detections appear here only as evidence.</Notice></div>
      <AsyncBlock state={d} empty={() => rows.length === 0} emptyText="No confirmed incidents visible to you.">
        {() => (
          <ul className="mt-2 divide-y divide-line">{rows.map((i) => (
            <li key={i.id}><Link to={`/incidents/${i.id}`} className="flex items-center gap-3 px-4 py-2.5 text-[13px] hover:bg-surface-3">
              <StatusBadge s={i.status} /><span className="font-mono text-xs text-fg-muted">{i.public_id}</span><span className="min-w-0 flex-1 truncate">{i.title}</span>
              <span className="text-2xs text-fg-subtle">confirmed {formatUtc(i.confirmed_at)}</span></Link></li>))}</ul>)}
      </AsyncBlock>
    </Card>
  );
};

const Predicted: React.FC = () => {
  const [go, setGo] = useState(false);
  const d = useApi(() => (go ? intelService.nilgirisForecast() : Promise.resolve(null)), [go]);
  return (
    <Card title="Predicted detection likelihood" subtitle="Nilgiris ML model · 0.25° cells · next days" actions={<KindTag kind="prediction" />}>
      {!go ? (
        <EmptyState icon={Play} title="Run a forecast on request" action={<Button variant="primary" icon={Play} onClick={() => setGo(true)}>Run forecast</Button>}>
          A forecast fetches current Open-Meteo inputs for every cell and is recorded for monitoring, so it runs only when you ask.
        </EmptyState>
      ) : d.loading && !d.data ? <LoadingState variant="table" rows={6} label="Running the forecast (fetching Open-Meteo inputs)" />
        : !d.data ? <ErrorState message={d.error ?? 'Forecast failed'} onRetry={d.reload} />
          : !d.data.data.available ? <Notice tone="warning">Forecast unavailable: {d.data.data.reason}</Notice> : (
            <>
              <div className="overflow-x-auto rounded-md border border-line">
                <table className="w-full text-[13px]">
                  <thead className="bg-surface-2"><tr><th className="px-3 py-2 text-left text-2xs font-semibold uppercase tracking-wider text-fg-subtle">Cell (0.25°)</th>
                    {(d.data.data.cells?.[0]?.predictions ?? []).map((p) => <th key={p.date} className="px-3 py-2 text-right text-2xs font-semibold uppercase tracking-wider text-fg-subtle">{p.date}</th>)}</tr></thead>
                  <tbody>{(d.data.data.cells ?? []).map((c) => (
                    <tr key={c.cell_id} className="border-t border-line">
                      <td className="px-3 py-1.5">{c.cell_id} <span className="text-2xs text-fg-subtle">{c.lat_center}, {c.lon_center}</span></td>
                      {(c.predictions ?? []).map((p) => (
                        <td key={p.date} className="px-3 py-1.5 text-right tabular-nums">
                          {p.probability === null ? <span className="text-fg-subtle">missing input</span>
                            : <span className={p.above_threshold ? 'font-semibold text-warning' : ''}>{(p.probability * 100).toFixed(1)}%{p.above_threshold && <span className="sr-only"> (at or above threshold)</span>}</span>}</td>))}
                      {c.error && <td className="px-3 py-1.5 text-critical">{c.error}</td>}</tr>))}</tbody>
                </table>
              </div>
              <div className="mt-2 text-xs text-fg-muted">Bold = at or above the decision threshold ({d.data.data.threshold?.toFixed(3)}). Run record #{d.data.prediction_record_id}.</div>
              <EnvelopeFooter env={d.data} />
            </>)}
    </Card>
  );
};

const History: React.FC = () => {
  const d = useApi(() => intelService.history(), [], undefined, { key: 'intel:history', ttlMs: 600000 });
  const byMonth: Record<string, Record<string, number | string>> = {};
  const sources = new Set<string>();
  for (const r of d.data?.data ?? []) { (byMonth[r.month] ??= { month: r.month })[r.source] = r.detections; sources.add(r.source); }
  const data = Object.values(byMonth).slice(-60);
  return (
    <ChartCard title="Historical satellite detections by month" units="detections / month" range={data.length ? `${data[0].month} to ${data[data.length - 1].month} (last 60 stored months)` : undefined}
      freshness={d.data ? { f: d.data.freshness?.freshness ?? 'static' } : null} loading={d.loading && !d.data} error={d.data ? null : d.error} onRetry={d.reload}
      empty={!!d.data && data.length === 0} height={300} actions={<KindTag kind="historical" />}
      footer={d.data ? <EnvelopeFooter env={d.data} /> : undefined}>
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={data} margin={{ top: 4, right: 4, left: -18, bottom: 0 }}>
          <CartesianGrid {...CHART.grid} vertical={false} /><XAxis dataKey="month" {...CHART.axis} minTickGap={24} /><YAxis {...CHART.axis} width={44} />
          <Tooltip {...CHART.tooltip} /><Legend wrapperStyle={{ fontSize: 11 }} />
          {[...sources].map((s, i) => <Bar key={s} dataKey={s} stackId="a" fill={CHART.series[i % CHART.series.length]} isAnimationActive={false} />)}
        </BarChart>
      </ResponsiveContainer>
    </ChartCard>
  );
};

const SatelliteIntelPage: React.FC = () => {
  const [tab, setTab] = useState<Tab>('thermal');
  return (
    <div className="mx-auto max-w-[1600px]">
      <PageHeader eyebrow="Monitor" title="Satellite intelligence"
        description="Observations, confirmed incidents, predictions and history: four different kinds of information, kept separate." />
      <Notice tone="warning" className="mb-4">A satellite thermal anomaly is not a verified wildfire. It becomes part of an incident only when a person attaches it as evidence, and an incident is confirmed only by authorised personnel.</Notice>
      <Tabs label="Information type" value={tab} onChange={setTab} className="mb-4" tabs={[
        { value: 'thermal', label: <><KindTag kind="observation" /> Thermal detections</> },
        { value: 'incidents', label: <><KindTag kind="incident" /> Confirmed incidents</> },
        { value: 'predicted', label: <><KindTag kind="prediction" /> Predicted activity</> },
        { value: 'history', label: <><KindTag kind="historical" /> History</> },
      ]} />
      <div role="tabpanel">{tab === 'thermal' && <Thermal />}{tab === 'incidents' && <Incidents />}{tab === 'predicted' && <Predicted />}{tab === 'history' && <History />}</div>
    </div>
  );
};

export default SatelliteIntelPage;
