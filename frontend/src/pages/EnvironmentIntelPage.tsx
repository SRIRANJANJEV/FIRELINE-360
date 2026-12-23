import React, { useState } from 'react';
import { EnvValue, intelService } from '../api/services/intel.service';
import { EnvelopeFooter, FreshnessBadge } from '../components/intel';
import EnvironmentTrends from '../components/EnvironmentTrends';
import { Empty, ErrorBox, Loading, Notice, PageTitle, Panel, formatUtc, useApi } from '../components/ui';

const LABEL: Record<string, string> = {
  temperature: 'Temperature', relative_humidity: 'Relative humidity', wind_speed: 'Wind speed', wind_direction: 'Wind from', precipitation: 'Rainfall',
  fuel_moisture: 'Fuel moisture', soil_moisture: 'Soil moisture', wind_gust: 'Wind gust', pressure: 'Pressure', solar_radiation: 'Solar radiation',
  pm2_5: 'PM2.5', surface_temperature: 'Surface temperature',
};

const Value: React.FC<{ v: EnvValue }> = ({ v }) => (v.value === null
  ? <span className="text-gray-500 italic">missing</span>
  : <span>{v.unit === 'fraction' ? `${(v.value * 100).toFixed(0)}%` : `${v.value} ${v.unit === 'degC' ? '°C' : v.unit === 'percent' ? '%' : v.unit === 'deg_from' ? '°' : v.unit}`}</span>);

const EnvironmentIntelPage: React.FC = () => {
  const [q, setQ] = useState({ lat: 11.4, lon: 76.7, radius: 50 });
  const [form, setForm] = useState(q);
  const env = useApi(() => intelService.environment(q.lat, q.lon, q.radius), [q]);
  const terrain = useApi(() => intelService.blackoutTerrain(), []);
  const d = env.data?.data;
  return (
    <div className="max-w-7xl mx-auto">
      <PageTitle eyebrow="Monitor" title="Conditions & trends" subtitle="Weather, station and sensor observations with source, time and freshness for every value." />
      <form className="flex flex-wrap gap-2 items-end text-sm mb-4" onSubmit={(e) => { e.preventDefault(); setQ(form); }}>
        {(['lat', 'lon', 'radius'] as const).map((k) => (
          <label key={k} className="text-gray-400">{k === 'radius' ? 'Radius km' : k === 'lat' ? 'Latitude' : 'Longitude'}
            <input className="block bg-gray-900 border border-gray-700 rounded px-2 py-1 w-28 text-white" value={form[k]} onChange={(e) => setForm({ ...form, [k]: Number(e.target.value) })} /></label>))}
        <button className="px-3 py-1.5 rounded bg-orange-700 hover:bg-orange-600">Update</button>
      </form>
      {env.loading && !env.data && <Loading />}
      {env.error && <ErrorBox message={env.error} onRetry={env.reload} />}
      {d && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
          <Panel title="Weather (model analysis)" right={d.weather ? <FreshnessBadge f={d.weather.freshness} age={d.weather.age_minutes} /> : undefined}>
            {d.weather ? (
              <>
                <div className="text-xs text-gray-400 mb-2">{d.weather.nature} · valid {formatUtc(d.weather.valid_time)} · {d.weather.location.distance_km} km away · {d.weather.location.precision}</div>
                {d.weather.freshness === 'stale' && <Notice tone="warn">This is the latest stored snapshot, not current conditions.</Notice>}
                <table className="text-sm"><tbody>{Object.entries(d.weather.variables).map(([k, v]) => (
                  <tr key={k}><td className="pr-4 py-0.5 text-gray-400">{LABEL[k] ?? k}</td><td><Value v={v} /></td></tr>))}</tbody></table>
              </>
            ) : <Empty>No stored weather snapshot within {q.radius} km. Nothing is estimated in its place.</Empty>}
          </Panel>
          <Panel title={`Stations & IoT sensors within ${q.radius} km`}>
            {d.stations.length === 0 ? <Empty>No station or sensor observations in range.</Empty> : d.stations.map((s) => (
              <div key={s.station_id} className="mb-3 text-sm">
                <div className="font-semibold">{s.station_id} <span className="text-gray-500 font-normal">· {s.source_id} · {s.distance_km} km · location precision {s.location_precision_m ? `${s.location_precision_m} m` : 'not declared'}</span></div>
                <table className="text-sm mt-1"><tbody>{Object.entries(s.variables).map(([k, v]) => (
                  <tr key={k}><td className="pr-4 py-0.5 text-gray-400">{LABEL[k] ?? k}</td><td className="pr-3"><Value v={v} /></td>
                    <td className="pr-3 text-xs text-gray-500">{formatUtc(v.observed_at)}{v.quality !== null && v.quality !== undefined ? ` · quality ${v.quality}` : ''}</td>
                    <td><FreshnessBadge f={v.freshness} age={v.age_minutes} /></td></tr>))}</tbody></table>
              </div>))}
          </Panel>
          <Panel title="Terrain & fuel">
            <ul className="text-sm space-y-1">
              <li>Nilgiris region terrain: {d.terrain.nilgiris?.available ? 'available' : <span className="text-amber-300">not available. {d.terrain.nilgiris?.reason}</span>}</li>
              <li>Fuel moisture (real region): <span className="text-amber-300">{d.fuel.reason}</span></li>
            </ul>
            {terrain.data && (
              <div className="mt-3 text-sm">
                <div className="font-semibold mb-1">BLACKOUT competition grid (unreferenced local grid)</div>
                <pre className="text-xs bg-gray-900 rounded p-2 overflow-auto max-h-56">{JSON.stringify((({ cleaning, ...rest }) => rest)(terrain.data.data as Record<string, unknown>), null, 1)}</pre>
              </div>
            )}
          </Panel>
          <Panel title="About these values"><EnvelopeFooter env={env.data!} /></Panel>
        </div>
      )}
      <EnvironmentTrends stations={(d?.stations ?? []).map((s) => s.station_id)} />
    </div>
  );
};

export default EnvironmentIntelPage;
