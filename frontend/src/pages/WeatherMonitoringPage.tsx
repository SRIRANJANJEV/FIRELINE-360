import React from 'react';
import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { weatherService } from '../api/services/weather.service';
import { ErrorBox, Loading, PageTitle, Panel, Stat, fmt, formatUtc, useApi } from '../components/ui';

const WeatherMonitoringPage: React.FC = () => {
  const current = useApi(() => weatherService.current(), [], 600000);
  const forecast = useApi(() => weatherService.forecast(48), [], 1800000);
  const c = current.data;

  return (
    <div className="max-w-7xl mx-auto">
      <PageTitle eyebrow="Monitor" title="Weather" subtitle="Open-Meteo model data for the Nilgiris centre point (11.5°N, 76.5°E)" />
      <Panel title="Current conditions" right={c ? `Valid ${formatUtc(c.timestamp)} · ${c.source}` : undefined}>
        {current.loading && !c && <Loading />}
        {current.error && <ErrorBox message={current.error} onRetry={current.reload} />}
        {c && (
          <div className="grid grid-cols-2 md:grid-cols-5 gap-4">
            <Stat label="Temperature" value={fmt(c.temperature, 1, ' °C')} sub={c.description ?? undefined} />
            <Stat label="Relative humidity" value={fmt(c.humidity, 0, ' %')} />
            <Stat label="Wind" value={fmt(c.wind_speed, 1, ' km/h')} sub={c.wind_direction !== null ? `from ${c.wind_direction}°` : undefined} />
            <Stat label="Precipitation" value={fmt(c.precipitation, 1, ' mm')} />
            <Stat label="Grid point" value={`${c.latitude.toFixed(2)}, ${c.longitude.toFixed(2)}`} />
          </div>
        )}
      </Panel>

      <Panel title="Next 48 hours (forecast, UTC)">
        {forecast.loading && !forecast.data && <Loading />}
        {forecast.error && <ErrorBox message={forecast.error} onRetry={forecast.reload} />}
        {forecast.data && (
          <>
            <div className="h-72">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={forecast.data.hourly}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#374151" />
                  <XAxis dataKey="time" tick={{ fill: '#9ca3af', fontSize: 11 }} tickFormatter={(t: string) => t.slice(5, 13).replace('T', ' ')} minTickGap={30} />
                  <YAxis yAxisId="l" tick={{ fill: '#9ca3af', fontSize: 11 }} />
                  <YAxis yAxisId="r" orientation="right" domain={[0, 100]} tick={{ fill: '#9ca3af', fontSize: 11 }} />
                  <Tooltip contentStyle={{ background: '#1f2937', border: '1px solid #374151' }} />
                  <Legend />
                  <Line yAxisId="l" type="monotone" dataKey="temperature" name="Temp °C" stroke="#f97316" dot={false} />
                  <Line yAxisId="l" type="monotone" dataKey="wind_speed" name="Wind km/h" stroke="#60a5fa" dot={false} />
                  <Line yAxisId="r" type="monotone" dataKey="humidity" name="RH %" stroke="#34d399" dot={false} />
                </LineChart>
              </ResponsiveContainer>
            </div>
            <div className="overflow-x-auto mt-4">
              <table className="min-w-full text-sm">
                <thead className="bg-gray-700 text-gray-300">
                  <tr>{['Time (UTC)', 'Temp °C', 'RH %', 'Wind km/h', 'Precip mm', 'Precip prob %', 'Conditions'].map((h) => <th key={h} className="px-3 py-2 text-left font-medium">{h}</th>)}</tr>
                </thead>
                <tbody className="divide-y divide-gray-700">
                  {forecast.data.hourly.filter((_, i) => i % 3 === 0).map((h) => (
                    <tr key={h.time}>
                      <td className="px-3 py-1.5 whitespace-nowrap">{h.time.replace('T', ' ')}</td>
                      <td className="px-3 py-1.5">{fmt(h.temperature)}</td>
                      <td className="px-3 py-1.5">{fmt(h.humidity, 0)}</td>
                      <td className="px-3 py-1.5">{fmt(h.wind_speed)}</td>
                      <td className="px-3 py-1.5">{fmt(h.precipitation)}</td>
                      <td className="px-3 py-1.5">{fmt(h.precipitation_probability, 0)}</td>
                      <td className="px-3 py-1.5">{h.description ?? '—'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
      </Panel>
    </div>
  );
};

export default WeatherMonitoringPage;
