import React, { useState } from 'react';
import { platformService } from '../api/services/platform.service';
import { downloadFile } from '../api';
import ReportCenter from '../components/ReportCenter';
import { Empty, ErrorBox, Loading, Notice, PageTitle, Panel, Stat, fmt, formatUtc, useApi } from '../components/ui';

const ReportsPage: React.FC = () => {
  const [days, setDays] = useState(7);
  const report = useApi(() => platformService.report(days), [days]);
  const r = report.data;

  const downloadJson = () => {
    if (!r) return;
    const url = URL.createObjectURL(new Blob([JSON.stringify(r, null, 2)], { type: 'application/json' }));
    const a = document.createElement('a');
    a.href = url;
    a.download = `fireline360_report_${days}d.json`;
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div className="max-w-6xl mx-auto">
      <PageTitle eyebrow="Operate" title="Reports" subtitle="Downloadable reports and the regional situation summary" />
      <ReportCenter />
      <h2 className="text-lg font-semibold mb-3">Regional situation summary</h2>
      <div className="flex items-center gap-3 mb-4 text-sm flex-wrap">
        <label className="text-gray-400">Period</label>
        <select aria-label="Summary period" value={days} onChange={(e) => setDays(Number(e.target.value))} className="bg-gray-800 border border-gray-700 rounded px-2 py-1">
          {[1, 7, 30, 90, 365].map((n) => <option key={n} value={n}>Last {n} day{n > 1 ? 's' : ''}</option>)}
        </select>
        <button onClick={downloadJson} disabled={!r} className="px-3 py-1 rounded bg-gray-700 hover:bg-gray-600 disabled:opacity-50">Download JSON</button>
        <button onClick={() => downloadFile('/reports/fires.csv', `fireline360_detections_${days}d.csv`, { days })} className="px-3 py-1 rounded bg-gray-700 hover:bg-gray-600">Download detections CSV</button>
      </div>
      {report.loading && !r && <Loading />}
      {report.error && <ErrorBox message={report.error} onRetry={report.reload} />}
      {r && (
        <>
          <Notice tone="warn">{r.disclaimer}</Notice>
          <div className="text-xs text-gray-400 mb-4">Generated {formatUtc(r.report_generated_utc)} · {r.region.name} bbox {r.region.bbox} · {formatUtc(r.period.from_utc)} → {formatUtc(r.period.to_utc)}</div>
          <div className="grid grid-cols-2 md:grid-cols-4 gap-4 mb-6">
            <Stat label="Satellite detections" value={r.satellite_detections.count} sub={Object.entries(r.satellite_detections.by_confidence_level).map(([k, v]) => `${k} ${v}`).join(' · ') || undefined} />
            <Stat label="Weather snapshots" value={r.weather.snapshots} sub={r.weather.temperature_range_c ? `${r.weather.temperature_range_c[0]}–${r.weather.temperature_range_c[1]} °C` : undefined} />
            <Stat label="Heuristic indicator" value={r.current_heuristic_assessment.available ? r.current_heuristic_assessment.risk_level : 'N/A'} sub="rule-based, from latest stored weather" />
            <Stat label="ML model" value={r.ml_status.model_loaded ? 'Validated' : 'Not available'} sub={r.ml_status.model_loaded ? `${r.ml_status.model_name}` : undefined} />
          </div>
          <Panel title="Detections by day (UTC)">
            {Object.keys(r.satellite_detections.by_day).length === 0 ? <Empty>No stored detections in this period.</Empty> : (
              <div className="flex flex-wrap gap-2 text-sm">{Object.entries(r.satellite_detections.by_day).map(([d, n]) => <span key={d} className="bg-gray-700 rounded px-2 py-1">{d}: <b>{n}</b></span>)}</div>
            )}
          </Panel>
          <Panel title="Strongest detections (by fire radiative power)">
            {r.satellite_detections.top_frp.length === 0 ? <Empty>None.</Empty> : (
              <table className="min-w-full text-sm"><thead className="bg-gray-700 text-gray-300"><tr>{['Acquired', 'Lat, Lon', 'FRP (MW)', 'Confidence', 'Product'].map((h) => <th key={h} className="px-3 py-2 text-left font-medium">{h}</th>)}</tr></thead>
                <tbody className="divide-y divide-gray-700">{r.satellite_detections.top_frp.map((f) => (
                  <tr key={f.id}><td className="px-3 py-1.5">{formatUtc(f.detection_time_utc)}</td><td className="px-3 py-1.5">{f.latitude.toFixed(4)}, {f.longitude.toFixed(4)}</td>
                    <td className="px-3 py-1.5">{fmt(f.frp_mw)}</td><td className="px-3 py-1.5">{f.confidence_level}</td><td className="px-3 py-1.5">{f.source}</td></tr>
                ))}</tbody></table>
            )}
          </Panel>
          <Panel title="Data sources">
            <div className="text-sm text-gray-300 space-y-1">
              <div>NASA FIRMS — last success {formatUtc(r.ingestion.firms.last_success_utc)}{r.ingestion.firms.last_attempt_ok === false && <span className="text-red-400"> · last attempt failed: {r.ingestion.firms.last_error}</span>}</div>
              <div>Open-Meteo — last success {formatUtc(r.ingestion.weather.last_success_utc)}</div>
            </div>
          </Panel>
        </>
      )}
    </div>
  );
};

export default ReportsPage;
