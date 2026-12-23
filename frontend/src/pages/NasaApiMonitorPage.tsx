import React, { useState, useEffect, useMemo } from 'react';
import { RadioTower, RefreshCw, Download, ChevronDown, ChevronUp, X, Filter, Map as MapIcon } from 'lucide-react';
import { firmsMonitorService, FirmsDetection, FirmsHealth, FirmsMonitorResponse } from '../api/services/firmsMonitor.service';
import { useAuth } from '../auth/AuthContext';
import { formatUtc, useApi } from '../components/ui';
import { AsyncBlock, Button, Card, DescList, EmptyState, ErrorState, Freshness, Input, KindTag, Notice, PageHeader, Select, StatusPill, Segmented, cx } from '../design';
import LocationSelector, { Location } from '../components/LocationSelector';
import L from 'leaflet';
import { CircleMarker, MapContainer, TileLayer, Tooltip, useMap } from 'react-leaflet';
import 'leaflet/dist/leaflet.css';

const SOURCES = [
  { value: 'VIIRS_NOAA20_NRT', label: 'VIIRS NOAA-20 (NRT)' },
  { value: 'VIIRS_NOAA21_NRT', label: 'VIIRS NOAA-21 (NRT)' },
  { value: 'MODIS_NRT', label: 'MODIS (Terra/Aqua NRT)' },
  { value: 'VIIRS_SNPP_NRT', label: 'VIIRS Suomi-NPP (NRT)' },
  { value: 'VIIRS_NOAA20_SP', label: 'VIIRS NOAA-20 (SP)' },
  { value: 'VIIRS_NOAA21_SP', label: 'VIIRS NOAA-21 (SP)' },
  { value: 'MODIS_SP', label: 'MODIS (SP)' },
];

const DAY_RANGES = [
  { value: 1, label: '1 day' },
  { value: 2, label: '2 days' },
  { value: 3, label: '3 days' },
  { value: 5, label: '5 days' },
];

const CONFIDENCE_OPTIONS = ['all', 'high', 'nominal', 'low'];

const NasaApiMonitorPage: React.FC = () => {
  const { can } = useAuth();
  const [source, setSource] = useState('VIIRS_NOAA20_NRT');
  const [dayRange, setDayRange] = useState(1);
  const [selectedLocation, setSelectedLocation] = useState<Location | null>(null);
  const [confidenceFilter, setConfidenceFilter] = useState('all');
  const [showDiagnostics, setShowDiagnostics] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [autoRefresh, setAutoRefresh] = useState(false);
  const [autoRefreshInterval, setAutoRefreshInterval] = useState(60);

  const health = useApi(() => firmsMonitorService.health(), [], 300000);
  const fetchResult = useApi(() => firmsMonitorService.fetch({
    source,
    bbox: selectedLocation ? calculateBbox(selectedLocation) : undefined,
    day_range: dayRange,
  }), [source, selectedLocation, dayRange], 0);

  const filteredDetections = useMemo(() => {
    if (!fetchResult.data?.detections) return [];
    if (confidenceFilter === 'all') return fetchResult.data.detections;
    return fetchResult.data.detections.filter(d => d.confidence_level === confidenceFilter);
  }, [fetchResult.data, confidenceFilter]);

  const handleRefresh = async () => {
    setRefreshing(true);
    await fetchResult.reload();
    setRefreshing(false);
  };

  useEffect(() => {
    if (!autoRefresh) return;
    const interval = setInterval(() => {
      fetchResult.reload();
    }, autoRefreshInterval * 1000);
    return () => clearInterval(interval);
  }, [autoRefresh, autoRefreshInterval, fetchResult]);

  const handleExportCSV = () => {
    if (!filteredDetections.length) return;
    const headers = ['latitude', 'longitude', 'brightness_temperature', 'frp', 'acquisition_date', 'acquisition_time', 'satellite', 'instrument', 'confidence_level', 'daynight'];
    const rows = filteredDetections.map(d => headers.map(h => String(d[h as keyof FirmsDetection] ?? '')));
    const csv = [headers.join(','), ...rows.map(r => r.join(','))].join('\n');
    const blob = new Blob([csv], { type: 'text/csv' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `firms_${source}_${dayRange}d_${new Date().toISOString().slice(0, 10)}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const calculateBbox = (loc: Location): string => {
    const r = loc.radiusKm || 50;
    const latDeg = r / 111;
    const lonDeg = r / (111 * Math.cos(loc.lat * Math.PI / 180));
    return `${(loc.lon - lonDeg).toFixed(4)},${(loc.lat - latDeg).toFixed(4)},${(loc.lon + lonDeg).toFixed(4)},${(loc.lat + latDeg).toFixed(4)}`;
  };

  const MapMarkers: React.FC<{ detections: FirmsDetection[] }> = ({ detections }) => {
    const map = useMap();
    useEffect(() => {
      if (detections.length > 0) {
        const bounds = L.latLngBounds(detections.map(d => [d.latitude, d.longitude]));
        map.fitBounds(bounds, { padding: [50, 50] });
      }
    }, [detections, map]);

    return (
      <>
        {detections.map((d, i) => (
          <CircleMarker
            key={i}
            center={[d.latitude, d.longitude]}
            radius={8}
            pathOptions={{
              color: d.confidence_level === 'high' ? '#ef4444' : d.confidence_level === 'nominal' ? '#f59e0b' : '#9ca3af',
              fillColor: d.confidence_level === 'high' ? '#ef4444' : d.confidence_level === 'nominal' ? '#f59e0b' : '#9ca3af',
              fillOpacity: 0.6,
              weight: 2,
            }}
          >
            <Tooltip>
              <div className="text-xs">
                <div>Lat: {d.latitude.toFixed(4)}, Lon: {d.longitude.toFixed(4)}</div>
                <div>Brightness: {d.brightness_temperature ?? 'N/A'} K</div>
                <div>FRP: {d.frp ?? 'N/A'} MW</div>
                <div>Confidence: {d.confidence_level}</div>
                <div>Satellite: {d.satellite}</div>
                <div>Acquired: {d.acquisition_datetime}</div>
              </div>
            </Tooltip>
          </CircleMarker>
        ))}
      </>
    );
  };

  const DiagnosticsPanel: React.FC<{ data: FirmsMonitorResponse }> = ({ data }) => (
    <div className="space-y-3">
      <div className="rounded-md bg-surface-2 p-3">
        <div className="mb-2 text-xs font-semibold uppercase tracking-wider text-fg-subtle">API Request</div>
        <DescList items={[
          ['Source', data.source_label],
          ['Bounding box', selectedLocation ? calculateBbox(selectedLocation) : health.data?.default_bbox || 'N/A'],
          ['Day range', `${dayRange} day${dayRange > 1 ? 's' : ''}`],
          ['From cache', data.from_cache ? 'Yes' : 'No'],
        ]} cols={2} />
      </div>
      <div className="rounded-md bg-surface-2 p-3">
        <div className="mb-2 text-xs font-semibold uppercase tracking-wider text-fg-subtle">API Response</div>
        <DescList items={[
          ['Status', data.status ? `${data.status}` : 'N/A'],
          ['Duration', data.duration_ms ? `${data.duration_ms.toFixed(0)} ms` : 'N/A'],
          ['Records returned', data.detections_count],
          ['Records skipped', data.rows_skipped],
          ['Retryable', data.diagnostics.retryable ? 'Yes' : 'No'],
          ['Retry after', data.diagnostics.retry_after_seconds ? `${data.diagnostics.retry_after_seconds}s` : 'N/A'],
        ]} cols={2} />
      </div>
      {data.error && (
        <div className="rounded-md bg-critical/10 p-3">
          <div className="mb-1 text-xs font-semibold uppercase tracking-wider text-critical">Error</div>
          <div className="text-xs text-critical">{data.error}</div>
        </div>
      )}
      <div className="rounded-md bg-surface-2 p-3">
        <div className="mb-2 text-xs font-semibold uppercase tracking-wider text-fg-subtle">Raw Response (JSON)</div>
        <pre className="max-h-48 overflow-auto rounded bg-surface-3 p-2 text-2xs text-fg-mono">
          {JSON.stringify(data, null, 2)}
        </pre>
      </div>
    </div>
  );

  return (
    <div className="mx-auto max-w-[1600px]">
      <PageHeader
        eyebrow="NASA FIRMS"
        title="API Monitor"
        description="Direct NASA FIRMS API integration for live satellite thermal anomaly detection data. All requests pass through the backend."
        actions={
          <div className="flex items-center gap-2">
            <Button size="sm" icon={RefreshCw} onClick={handleRefresh} loading={refreshing}>Refresh</Button>
            <Button size="sm" icon={Download} onClick={handleExportCSV} disabled={!filteredDetections.length}>Export CSV</Button>
          </div>
        }
      />

      {/* API Health */}
      <Card title="API Connection Status" className="mb-4">
        <AsyncBlock state={health} compact empty={(h) => !h}>
          {(h) => (
            <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
              <div>
                <div className="text-2xs uppercase tracking-wider text-fg-subtle">Configured</div>
                <StatusPill tone={h.configured ? 'success' : 'critical'}>
                  {h.configured ? 'Yes' : 'No'}
                </StatusPill>
              </div>
              <div>
                <div className="text-2xs uppercase tracking-wider text-fg-subtle">Default Bbox</div>
                <div className="text-sm font-mono">{h.default_bbox}</div>
              </div>
              <div>
                <div className="text-2xs uppercase tracking-wider text-fg-subtle">Cache TTL</div>
                <div className="text-sm">{h.cache_ttl_seconds}s</div>
              </div>
              <div>
                <div className="text-2xs uppercase tracking-wider text-fg-subtle">Timeout</div>
                <div className="text-sm">{h.timeout_seconds}s</div>
              </div>
            </div>
          )}
        </AsyncBlock>
      </Card>

      {/* Controls */}
      <Card className="mb-4">
        <div className="flex flex-wrap items-end gap-4">
          <div className="flex-1 min-w-[200px]">
            <label className="mb-1 block text-xs font-medium text-fg-muted">Satellite Source</label>
            <Select value={source} onChange={(e) => setSource(e.target.value)}>
              {SOURCES.map(s => <option key={s.value} value={s.value}>{s.label}</option>)}
            </Select>
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium text-fg-muted">Time Range</label>
            <Segmented value={dayRange} onChange={setDayRange} options={DAY_RANGES.map(d => ({ value: d.value, label: d.label }))} label="Time range" />
          </div>
          <div className="flex-1 min-w-[200px]">
            <label className="mb-1 block text-xs font-medium text-fg-muted">Location Filter</label>
            <LocationSelector onLocationChange={setSelectedLocation} currentLocation={selectedLocation} />
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium text-fg-muted">Confidence</label>
            <Select value={confidenceFilter} onChange={(e) => setConfidenceFilter(e.target.value)}>
              {CONFIDENCE_OPTIONS.map(c => <option key={c} value={c}>{c === 'all' ? 'All' : c}</option>)}
            </Select>
          </div>
          <div className="flex items-center gap-2">
            <label className="flex items-center gap-2 text-xs">
              <input type="checkbox" checked={autoRefresh} onChange={(e) => setAutoRefresh(e.target.checked)} />
              Auto-refresh
            </label>
            {autoRefresh && (
              <Select value={String(autoRefreshInterval)} onChange={(e) => setAutoRefreshInterval(Number(e.target.value))}>
                <option value="30">30s</option>
                <option value="60">1m</option>
                <option value="300">5m</option>
              </Select>
            )}
          </div>
        </div>
      </Card>

      {/* Results */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 mb-4">
        {/* Data Table */}
        <Card title={`Raw NASA FIRMS Data (${filteredDetections.length} records)`} className="lg:col-span-1">
          <AsyncBlock state={fetchResult} loading="table" empty={() => !fetchResult.data || fetchResult.data.detections_count === 0} emptyText="No detections returned from NASA FIRMS API.">
            {() => (
              <>
                {fetchResult.data && (
                  <div className="mb-3 flex items-center gap-2 text-xs text-fg-subtle">
                    <span>Fetched: {formatUtc(fetchResult.data.fetched_at)}</span>
                    <span>|</span>
                    <span>Latest observation: {fetchResult.data.latest_observation ? formatUtc(fetchResult.data.latest_observation) : 'N/A'}</span>
                    <span>|</span>
                    <span>Skipped: {fetchResult.data.rows_skipped}</span>
                  </div>
                )}
                <div className="max-h-[400px] overflow-auto rounded-md border border-line">
                  <table className="w-full text-xs">
                    <thead className="bg-surface-2 sticky top-0">
                      <tr>
                        <th className="px-2 py-1 text-left font-medium text-fg-muted">Lat</th>
                        <th className="px-2 py-1 text-left font-medium text-fg-muted">Lon</th>
                        <th className="px-2 py-1 text-left font-medium text-fg-muted">Brightness (K)</th>
                        <th className="px-2 py-1 text-left font-medium text-fg-muted">FRP (MW)</th>
                        <th className="px-2 py-1 text-left font-medium text-fg-muted">Date</th>
                        <th className="px-2 py-1 text-left font-medium text-fg-muted">Time</th>
                        <th className="px-2 py-1 text-left font-medium text-fg-muted">Satellite</th>
                        <th className="px-2 py-1 text-left font-medium text-fg-muted">Confidence</th>
                      </tr>
                    </thead>
                    <tbody>
                      {filteredDetections.map((d, i) => (
                        <tr key={i} className="border-b border-line hover:bg-surface-2">
                          <td className="px-2 py-1">{d.latitude.toFixed(4)}</td>
                          <td className="px-2 py-1">{d.longitude.toFixed(4)}</td>
                          <td className="px-2 py-1">{d.brightness_temperature ?? 'N/A'}</td>
                          <td className="px-2 py-1">{d.frp ?? 'N/A'}</td>
                          <td className="px-2 py-1">{d.acquisition_date}</td>
                          <td className="px-2 py-1">{d.acquisition_time}</td>
                          <td className="px-2 py-1">{d.satellite ?? 'N/A'}</td>
                          <td className="px-2 py-1">
                            <StatusPill tone={d.confidence_level === 'high' ? 'critical' : d.confidence_level === 'nominal' ? 'warning' : 'neutral'}>
                              {d.confidence_level ?? 'N/A'}
                            </StatusPill>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </>
            )}
          </AsyncBlock>
        </Card>

        {/* Map */}
        <Card title="Map Visualization" className="lg:col-span-1 h-[500px]">
          <div className="h-full">
            <MapContainer center={[11.5, 76.5]} zoom={8} style={{ height: '100%', width: '100%' }}>
              <TileLayer attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors' url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png" />
              {fetchResult.data?.detections && <MapMarkers detections={filteredDetections} />}
            </MapContainer>
          </div>
        </Card>
      </div>

      {/* Diagnostics */}
      <Card>
        <button
          type="button"
          onClick={() => setShowDiagnostics(!showDiagnostics)}
          className="flex items-center gap-2 text-sm font-medium text-fg"
        >
          {showDiagnostics ? <ChevronUp size={16} /> : <ChevronDown size={16} />}
          API Diagnostics
        </button>
        {showDiagnostics && fetchResult.data && (
          <div className="mt-4">
            <DiagnosticsPanel data={fetchResult.data} />
          </div>
        )}
      </Card>
    </div>
  );
};

export default NasaApiMonitorPage;
