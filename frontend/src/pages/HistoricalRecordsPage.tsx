import React, { useMemo, useState } from 'react';
import { Bar, BarChart, CartesianGrid, Cell, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { fireService } from '../api/services/fires.service';
import { CONFIDENCE_COLORS, ConfidenceBadge, Empty, ErrorBox, Loading, Notice, PageTitle, Panel, Stat, fmt, formatUtc, useApi } from '../components/ui';

const HistoricalRecordsPage: React.FC = () => {
  const [days, setDays] = useState(90);
  const [level, setLevel] = useState('');
  const stats = useApi(() => fireService.stats(days), [days]);
  const rows = useApi(() => fireService.list({ days, confidence_level: level || undefined, limit: 500 }), [days, level]);
  const s = stats.data;
  const monthly = days > 120;
  const chartData = useMemo(() => {
    if (!s) return [];
    if (!monthly) return s.daily.map((d) => ({ label: d.date.slice(5), count: d.count }));
    const m = new Map<string, number>();
    s.daily.forEach((d) => m.set(d.date.slice(0, 7), (m.get(d.date.slice(0, 7)) ?? 0) + d.count));
    return Array.from(m, ([label, count]) => ({ label, count }));
  }, [s, monthly]);

  return (
    <div className="max-w-7xl mx-auto">
      <PageTitle eyebrow="Analyse" title="Historical analysis" subtitle="All FIRMS detections stored by this installation (from previous ingestions)" />
      <div className="flex items-center gap-3 mb-4 text-sm flex-wrap">
        <label className="text-gray-400">Period</label>
        <select aria-label="Period" value={days} onChange={(e) => setDays(Number(e.target.value))} className="bg-gray-800 border border-gray-700 rounded px-2 py-1">
          {[7, 30, 90, 365, 3650, 5475].map((n) => <option key={n} value={n}>Last {n} days</option>)}
        </select>
        <label className="text-gray-400">Confidence</label>
        <select aria-label="Confidence level" value={level} onChange={(e) => setLevel(e.target.value)} className="bg-gray-800 border border-gray-700 rounded px-2 py-1">
          <option value="">All</option><option value="high">High</option><option value="nominal">Nominal</option><option value="low">Low</option>
        </select>
      </div>
      <Notice>History only contains what this installation has ingested. Days with no stored records may simply not have been fetched; they are not evidence of no fire.</Notice>
      {stats.error && <ErrorBox message={stats.error} onRetry={stats.reload} />}
      {stats.loading && !s && <Loading />}
      {s && (
        <>
          <div className="grid grid-cols-2 md:grid-cols-4 gap-4 mb-6">
            <Stat label="Detections" value={s.total_detections} sub={`${formatUtc(s.first_detection_utc)} → ${formatUtc(s.last_detection_utc)}`} />
            <Stat label="Total FRP" value={fmt(s.frp_mw.sum, 0, ' MW')} sub={`max ${fmt(s.frp_mw.max, 1, ' MW')}`} />
            <Stat label="Day / night" value={`${s.by_daynight.day ?? 0} / ${s.by_daynight.night ?? 0}`} />
            <Stat label="Last FIRMS ingestion" value={s.ingestion.last_success_utc ? formatUtc(s.ingestion.last_success_utc).slice(0, 10) : 'never'} sub={formatUtc(s.ingestion.last_success_utc)} />
          </div>
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
            <Panel title={monthly ? 'Detections per month (UTC)' : 'Detections per day (UTC)'} className="lg:col-span-2">
              {s.total_detections === 0 ? <Empty>No stored detections in this period.</Empty> : (
                <div className="h-64"><ResponsiveContainer width="100%" height="100%">
                  <BarChart data={chartData}><CartesianGrid strokeDasharray="3 3" stroke="#374151" />
                    <XAxis dataKey="label" tick={{ fill: '#9ca3af', fontSize: 11 }} minTickGap={20} />
                    <YAxis allowDecimals={false} tick={{ fill: '#9ca3af', fontSize: 11 }} />
                    <Tooltip contentStyle={{ background: '#1f2937', border: '1px solid #374151' }} /><Bar dataKey="count" fill="#f97316" name="Detections" />
                  </BarChart></ResponsiveContainer></div>
              )}
            </Panel>
            <Panel title="By confidence">
              {s.total_detections === 0 ? <Empty>—</Empty> : (
                <div className="h-64"><ResponsiveContainer width="100%" height="100%"><PieChart>
                  <Pie data={Object.entries(s.by_confidence_level).map(([name, value]) => ({ name, value }))} dataKey="value" nameKey="name" outerRadius={90} label>
                    {Object.keys(s.by_confidence_level).map((k) => <Cell key={k} fill={CONFIDENCE_COLORS[k] ?? '#6b7280'} />)}
                  </Pie><Tooltip contentStyle={{ background: '#1f2937', border: '1px solid #374151' }} />
                </PieChart></ResponsiveContainer></div>
              )}
              <div className="text-xs text-gray-400 mt-2">By product: {Object.entries(s.by_source).map(([k, v]) => `${k} ${v}`).join(' · ') || '—'}</div>
            </Panel>
          </div>
        </>
      )}
      <Panel title="Records" right={rows.data ? `showing ${rows.data.length} (max 500)` : undefined}>
        {rows.error && <ErrorBox message={rows.error} onRetry={rows.reload} />}
        {rows.loading && !rows.data && <Loading />}
        {rows.data && (rows.data.length === 0 ? <Empty>No records match.</Empty> : (
          <div className="overflow-x-auto max-h-[28rem]"><table className="min-w-full text-sm">
            <thead className="bg-gray-700 text-gray-300 sticky top-0"><tr>{['Acquired (UTC)', 'Product', 'Lat, Lon', 'Confidence', 'FRP (MW)', 'Ingested'].map((h) => <th key={h} className="px-3 py-2 text-left font-medium">{h}</th>)}</tr></thead>
            <tbody className="divide-y divide-gray-700">{rows.data.map((f) => (
              <tr key={f.id}><td className="px-3 py-1.5 whitespace-nowrap">{formatUtc(f.detection_time)}</td><td className="px-3 py-1.5">{f.source}</td>
                <td className="px-3 py-1.5 whitespace-nowrap">{f.latitude.toFixed(4)}, {f.longitude.toFixed(4)}</td>
                <td className="px-3 py-1.5"><ConfidenceBadge level={f.confidence_level} raw={f.confidence_raw} /></td>
                <td className="px-3 py-1.5">{fmt(f.frp)}</td><td className="px-3 py-1.5 whitespace-nowrap">{formatUtc(f.ingested_at)}</td></tr>
            ))}</tbody></table></div>
        ))}
      </Panel>
    </div>
  );
};

export default HistoricalRecordsPage;
