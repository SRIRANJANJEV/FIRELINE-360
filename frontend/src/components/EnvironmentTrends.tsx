import React, { useState } from 'react';
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { intelService } from '../api/services/intel.service';
import { Empty, ErrorBox, Loading, Panel, useApi } from './ui';

const VARS = ['temperature', 'relative_humidity', 'wind_speed', 'wind_direction', 'precipitation'];
const SENSOR_VARS = [...VARS, 'fuel_moisture', 'soil_moisture', 'wind_gust', 'pressure', 'solar_radiation', 'pm2_5'];

/** Time-based analysis from stored values only. Missing points stay gaps (connectNulls=false). */
const EnvironmentTrends: React.FC<{ stations: string[] }> = ({ stations }) => {
  const [source, setSource] = useState<'weather' | 'sensor'>('weather');
  const [variable, setVariable] = useState('temperature');
  const [days, setDays] = useState(7);
  const [station, setStation] = useState('');
  const d = useApi(() => intelService.series(variable, source, days, station), [variable, source, days, station]);
  const pts = (d.data?.data.points ?? []).map((p) => ({ ...p, label: p.t.slice(5, 16).replace('T', ' ') }));
  const missing = pts.filter((p) => p.value === null).length;
  const sel = 'bg-gray-900 border border-gray-700 rounded px-2 py-1 text-sm';
  return (
    <Panel title="Trends" right={
      <div className="flex flex-wrap gap-2">
        <select aria-label="Source" className={sel} value={source} onChange={(e) => { setSource(e.target.value as 'weather' | 'sensor'); setStation(''); }}>
          <option value="weather">Weather snapshots</option><option value="sensor">Stations / IoT</option></select>
        <select aria-label="Variable" className={sel} value={variable} onChange={(e) => setVariable(e.target.value)}>
          {(source === 'weather' ? VARS : SENSOR_VARS).map((v) => <option key={v} value={v}>{v.replace(/_/g, ' ')}</option>)}</select>
        {source === 'sensor' && <select aria-label="Station" className={sel} value={station} onChange={(e) => setStation(e.target.value)}>
          <option value="">All stations</option>{stations.map((s) => <option key={s}>{s}</option>)}</select>}
        <select aria-label="Period" className={sel} value={days} onChange={(e) => setDays(Number(e.target.value))}>
          {[1, 7, 30, 90].map((n) => <option key={n} value={n}>{n} d</option>)}</select>
      </div>}>
      {d.loading && !d.data ? <Loading /> : d.error ? <ErrorBox message={d.error} onRetry={d.reload} /> : pts.length === 0 ? (
        <Empty>No stored values for this selection. Nothing is interpolated.</Empty>) : (
        <>
          <div className="h-60"><ResponsiveContainer width="100%" height="100%">
            <LineChart data={pts}><CartesianGrid strokeDasharray="3 3" stroke="#374151" />
              <XAxis dataKey="label" tick={{ fill: '#9ca3af', fontSize: 10 }} minTickGap={30} />
              <YAxis tick={{ fill: '#9ca3af', fontSize: 11 }} label={{ value: d.data?.data.unit ?? '', angle: -90, fill: '#9ca3af', fontSize: 11, dx: -10 }} />
              <Tooltip contentStyle={{ background: '#1f2937', border: '1px solid #374151' }} />
              <Line dataKey="value" stroke="#2dd4bf" dot={pts.length < 60} connectNulls={false} isAnimationActive={false} name={variable} />
            </LineChart></ResponsiveContainer></div>
          <div className="text-xs text-gray-400">{pts.length} stored values{missing ? `, ${missing} missing (shown as gaps)` : ''} · unit {d.data?.data.unit ?? '—'} · {String(d.data?.provenance?.nature ?? d.data?.provenance?.source ?? '')}</div>
        </>)}
    </Panel>
  );
};

export default EnvironmentTrends;
