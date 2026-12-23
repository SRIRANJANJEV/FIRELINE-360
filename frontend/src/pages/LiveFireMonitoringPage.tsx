import React, { useState } from 'react';
import { fireService } from '../api/services/fires.service';
import { ConfidenceBadge, Empty, ErrorBox, Loading, Notice, PageTitle, Panel, fmt, formatUtc, useApi } from '../components/ui';

const LiveFireMonitoringPage: React.FC = () => {
  const [dayRange, setDayRange] = useState(1);
  const live = useApi(() => fireService.live(dayRange), [dayRange], 600000);
  const d = live.data;

  return (
    <div className="max-w-7xl mx-auto">
      <PageTitle eyebrow="Monitor" title="Detection feed" subtitle="NASA FIRMS near-real-time satellite detections for the Nilgiris bounding box" />
      <div className="flex items-center gap-3 mb-4 text-sm">
        <label className="text-gray-400">Window</label>
        <select aria-label="Detection period" value={dayRange} onChange={(e) => setDayRange(Number(e.target.value))} className="bg-gray-800 border border-gray-700 rounded px-2 py-1">
          {[1, 2, 3, 4, 5].map((n) => <option key={n} value={n}>Last {n} day{n > 1 ? 's' : ''}</option>)}
        </select>
        <button onClick={live.reload} disabled={live.loading} className="px-3 py-1 rounded bg-gray-700 hover:bg-gray-600 disabled:opacity-50">
          {live.loading ? 'Fetching…' : 'Refresh'}
        </button>
      </div>

      <Notice tone="warn">
        These are satellite thermal anomalies, not confirmed wildfires. Missing detections do not mean there is no fire:
        clouds, smoke, overpass timing and sensor limits can hide fires. Verify on the ground before acting.
      </Notice>

      {live.loading && !d && <Loading label="Querying NASA FIRMS…" />}
      {live.error && <ErrorBox message={live.error} onRetry={live.reload} />}
      {d && (
        <>
          <Panel title="Feed status">
            {!d.ingestion.configured ? (
              <div className="text-amber-300 text-sm">{d.ingestion.error}</div>
            ) : (
              <div className="grid grid-cols-1 md:grid-cols-3 gap-3 text-sm">
                {d.ingestion.sources.map((s) => (
                  <div key={s.source} className="bg-gray-700/50 rounded p-3">
                    <div className="font-semibold">{s.source}</div>
                    {s.ok ? (
                      <div className="text-gray-300">{s.fetched} returned · {s.inserted} new · {s.duplicates} already stored{s.from_cache ? ' · cached' : ''}</div>
                    ) : (
                      <div className="text-red-400">Failed: {s.error}</div>
                    )}
                    <div className="text-gray-500 text-xs">Fetched {formatUtc(s.fetched_at)}</div>
                  </div>
                ))}
              </div>
            )}
          </Panel>

          <Panel title="Detections" right={`${d.detections.length} record(s)`}>
            {d.detections.length === 0 ? (
              <Empty>No detections returned for this window. This is not evidence that no fire exists.</Empty>
            ) : (
              <div className="overflow-x-auto">
                <table className="min-w-full text-sm">
                  <thead className="bg-gray-700 text-gray-300">
                    <tr>
                      {['Acquired (UTC)', 'Product', 'Satellite / instrument', 'Lat, Lon', 'Confidence', 'Brightness (K)', 'FRP (MW)', 'Day/Night'].map((h) => (
                        <th key={h} className="px-3 py-2 text-left font-medium whitespace-nowrap">{h}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-gray-700">
                    {d.detections.map((f) => (
                      <tr key={f.id} className="hover:bg-gray-700/40">
                        <td className="px-3 py-2 whitespace-nowrap">{formatUtc(f.detection_time)}</td>
                        <td className="px-3 py-2">{f.source}</td>
                        <td className="px-3 py-2">{f.satellite_source}</td>
                        <td className="px-3 py-2 whitespace-nowrap">{f.latitude.toFixed(4)}, {f.longitude.toFixed(4)}</td>
                        <td className="px-3 py-2"><ConfidenceBadge level={f.confidence_level} raw={f.confidence_raw} /></td>
                        <td className="px-3 py-2">{fmt(f.brightness_temperature, 1)}</td>
                        <td className="px-3 py-2">{fmt(f.frp, 1)}</td>
                        <td className="px-3 py-2">{f.daynight === 'D' ? 'Day' : f.daynight === 'N' ? 'Night' : '—'}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            <div className="text-xs text-gray-500 mt-3">Source: {d.provenance.source} ({d.provenance.official_url}) · {d.provenance.validation_status}</div>
          </Panel>
        </>
      )}
    </div>
  );
};

export default LiveFireMonitoringPage;
