import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import L from 'leaflet';
import { CircleMarker, MapContainer, Marker, Polyline, Rectangle, TileLayer, Tooltip, useMap, useMapEvents } from 'react-leaflet';
import 'leaflet/dist/leaflet.css';
import { Link } from 'react-router-dom';
import { Crosshair, Layers, ListFilter, Maximize2, Minimize2, Play, X } from 'lucide-react';
import apiClient, { errorMessage } from '../api';
import { intelService, ThermalRow } from '../api/services/intel.service';
import { opsService, Resource } from '../api/services/operations.service';
import { Incident, platformService } from '../api/services/platform.service';
import { useAuth } from '../auth/AuthContext';
import { formatUtc, useApi } from '../components/ui';
import { ResourceStatusPill, SeverityPill, StatusBadge } from '../components/status';
import {
  Button, ButtonLink, Checkbox, DescList, ErrorState, Freshness, IconButton, KindTag, Notice, Segmented, cx,
} from '../design';
import LocationSelector, { inModelRegion } from '../components/LocationSelector';
import type { Location } from '../components/LocationSelector';

const CENTER: [number, number] = [11.45, 76.6];
/* Canvas paths cannot use CSS variables, so the map uses fixed colours that work on both themes' tiles. */
const C = { obs: '#1fb3d6', obsHi: '#0f86a8', inc: '#e5484d', incPending: '#f5a524', incMon: '#3b82f6', pred: '#f0712c', wind: '#5b8def', wx: '#21a68d', region: '#8a97a8' };
const CONF_COLOR: Record<string, string> = { high: '#0c6f8c', nominal: '#1fb3d6', low: '#8fd8ea' };
const RES_COLOR: Record<string, string> = { available: '#2fb36b', assigned: '#f5a524', en_route: '#9b7cf0', on_scene: '#e5484d', out_of_service: '#8a97a8' };

interface WeatherRow { id: number; latitude: number; longitude: number; timestamp: string; temperature: number | null; humidity: number | null;
  wind_speed: number | null; wind_direction: number | null; precipitation: number | null }
interface ForecastRun { id: number; created_at: string; model_version: string; status: string; summary: { values?: Record<string, (number | null)[]>; threshold?: number; by_date?: Record<string, unknown> } }

type Layer = 'thermal' | 'incidents' | 'risk' | 'weather' | 'wind' | 'resources';
type Sel = { kind: 'thermal'; d: ThermalRow } | { kind: 'incident'; d: Incident } | { kind: 'resource'; d: Resource } | { kind: 'weather'; d: WeatherRow }
  | { kind: 'risk'; cell: string; values: (number | null)[]; run: ForecastRun } | { kind: 'cluster'; items: ThermalRow[] } | null;

const esc = (s: string) => s.replace(/[&<>"']/g, (ch) => `&#${ch.charCodeAt(0)};`);
const square = (color: string, label = '') => L.divIcon({ className: '', iconSize: [16, 16], iconAnchor: [8, 8],
  html: `<div style="width:14px;height:14px;background:${color};border:2px solid #fff;border-radius:2px;box-shadow:0 0 0 1px rgba(0,0,0,.6)" aria-label="${esc(label)}"></div>` });
const triangle = (color: string, label = '') => L.divIcon({ className: '', iconSize: [16, 16], iconAnchor: [8, 8],
  html: `<div aria-label="${esc(label)}" style="width:0;height:0;border-left:8px solid transparent;border-right:8px solid transparent;border-bottom:14px solid ${color};filter:drop-shadow(0 0 1px #000)"></div>` });
const clusterIcon = (n: number) => L.divIcon({ className: '', iconSize: [34, 34], iconAnchor: [17, 17],
  html: `<div aria-label="${n} detections" style="width:34px;height:34px;border-radius:50%;background:rgba(31,179,214,.85);border:2px solid #fff;box-shadow:0 0 0 1px rgba(0,0,0,.5);color:#062a35;font:600 11px/30px system-ui;text-align:center">${n > 999 ? '999+' : n}</div>` });

/** Downwind arrow: wind FROM `deg` blows TOWARD deg+180. Length scales with speed (m/s). */
function windArrow(lat: number, lon: number, fromDeg: number, ms: number): [number, number][][] {
  const toward = ((fromDeg + 180) % 360) * Math.PI / 180;
  const len = Math.min(0.12, 0.01 + ms * 0.006);
  const lat2 = lat + len * Math.cos(toward), lon2 = lon + len * Math.sin(toward) / Math.cos(lat * Math.PI / 180);
  const head = (a: number) => [lat2 - len * 0.3 * Math.cos(toward + a), lon2 - len * 0.3 * Math.sin(toward + a) / Math.cos(lat * Math.PI / 180)] as [number, number];
  return [[[lat, lon], [lat2, lon2]], [head(0.5), [lat2, lon2], head(-0.5)]];
}

/** Screen-space grid clustering of detections (no extra dependency). Individual points are shown from zoom 11 or
 *  when there are few of them; clusters show counts and zoom in on click. Positions are never altered: a cluster
 *  marker sits at the mean of its members and is labelled as a group. */
function clusterDetections(map: L.Map | null, pts: ThermalRow[], zoom: number) {
  if (!map || zoom >= 11 || pts.length <= 150) return { singles: pts, clusters: [] as { lat: number; lon: number; items: ThermalRow[] }[] };
  const cell = 46;
  const grid = new Map<string, ThermalRow[]>();
  for (const p of pts) {
    const q = map.project([p.latitude, p.longitude], zoom);
    const k = `${Math.floor(q.x / cell)}:${Math.floor(q.y / cell)}`;
    const a = grid.get(k); if (a) a.push(p); else grid.set(k, [p]);
  }
  const singles: ThermalRow[] = []; const clusters: { lat: number; lon: number; items: ThermalRow[] }[] = [];
  grid.forEach((items) => {
    if (items.length < 3) singles.push(...items);
    else clusters.push({ lat: items.reduce((s, p) => s + p.latitude, 0) / items.length, lon: items.reduce((s, p) => s + p.longitude, 0) / items.length, items });
  });
  return { singles, clusters };
}

const MapState: React.FC<{ onChange: (b: L.LatLngBounds, z: number, m: L.Map) => void; onMapClick?: (lat: number, lon: number) => void }> = ({ onChange, onMapClick }) => {
  const map = useMapEvents({ 
    moveend: () => onChange(map.getBounds(), map.getZoom(), map), 
    zoomend: () => onChange(map.getBounds(), map.getZoom(), map),
    click: (e) => onMapClick?.(e.latlng.lat, e.latlng.lng)
  });
  useEffect(() => { onChange(map.getBounds(), map.getZoom(), map); }, [map, onChange]);
  return null;
};
const FlyTo: React.FC<{ to: { c: [number, number]; z?: number; bounds?: L.LatLngBoundsExpression } | null }> = ({ to }) => {
  const m = useMap();
  useEffect(() => { if (!to) return; if (to.bounds) m.flyToBounds(to.bounds, { padding: [30, 30] }); else m.flyTo(to.c, to.z ?? Math.max(m.getZoom(), 11)); }, [to, m]);
  return null;
};
const InvalidateOnResize: React.FC<{ dep: unknown }> = ({ dep }) => { const m = useMap(); useEffect(() => { const t = setTimeout(() => m.invalidateSize(), 120); return () => clearTimeout(t); }, [dep, m]); return null; };

const LayerRow: React.FC<{ checked: boolean; onChange: () => void; label: string; kind: string; count?: number; note?: string; disabled?: boolean; swatch: React.ReactNode }> = (
  { checked, onChange, label, kind, count, note, disabled, swatch },
) => (
  <label className={cx('flex cursor-pointer items-start gap-2.5 rounded-md px-2 py-1.5 hover:bg-surface-3', disabled && 'cursor-not-allowed opacity-60')}>
    <input type="checkbox" className="mt-1 h-3.5 w-3.5 accent-[var(--accent)]" checked={checked} onChange={onChange} disabled={disabled} aria-label={`Show ${label}`} />
    <span className="mt-0.5 w-4 shrink-0" aria-hidden>{swatch}</span>
    <span className="min-w-0 flex-1">
      <span className="flex items-center justify-between gap-2"><span className="text-[13px] text-fg">{label}</span>
        {count !== undefined && <span className="text-2xs tabular-nums text-fg-subtle">{count.toLocaleString()}</span>}</span>
      <span className="flex items-center gap-1.5"><KindTag kind={kind} className="!text-[9px]" />{note && <span className="truncate text-2xs text-fg-subtle">{note}</span>}</span>
    </span>
  </label>
);

const InteractiveFireMapPage: React.FC = () => {
  const { can } = useAuth();
  const wrap = useRef<HTMLDivElement>(null);
  const [hours, setHours] = useState(72);
  const [on, setOn] = useState<Record<Layer, boolean>>({ thermal: true, incidents: true, risk: false, weather: true, wind: true, resources: true });
  const [selectedLocation, setSelectedLocation] = useState<Location | null>(null);
  const [centerCoords, setCenterCoords] = useState<[number, number]>(CENTER);
  
  // Calculate bbox from selected location and radius
  const locationBbox = useMemo(() => {
    if (!selectedLocation) return null;
    const r = selectedLocation.radiusKm || 50;
    // Approximate conversion: 1 degree lat ≈ 111 km, lon varies with latitude
    const latDeg = r / 111;
    const lonDeg = r / (111 * Math.cos(selectedLocation.lat * Math.PI / 180));
    return `${(selectedLocation.lon - lonDeg).toFixed(4)},${(selectedLocation.lat - latDeg).toFixed(4)},${(selectedLocation.lon + lonDeg).toFixed(4)},${(selectedLocation.lat + latDeg).toFixed(4)}`;
  }, [selectedLocation]);

  const thermal = useApi(() => intelService.thermal(hours, undefined, locationBbox || undefined), [hours, locationBbox], 120000);
  const incidents = useApi(() => platformService.incidents(), [], 60000, { key: 'incidents:all', ttlMs: 10000 });
  const weather = useApi(() => apiClient.get<WeatherRow[]>('/weather', { params: { limit: 50 } }).then((r) => r.data), [], 300000);
  const env = useApi(() => intelService.environment(selectedLocation?.lat, selectedLocation?.lon, selectedLocation?.radiusKm || 300), [selectedLocation], 300000);
  const resources = useApi(() => (can('resources.read') ? opsService.resources() : Promise.resolve([])), [], 60000, { key: 'resources:all', ttlMs: 10000 });
  const risk = useApi(() => apiClient.get('/intel/nilgiris/history', { params: { limit: 1, include_values: true } }).then((r) => (r.data.data[0] ?? null) as ForecastRun | null), []);
  const layers = useApi(() => apiClient.get('/intel/geo/layers').then((r) => r.data), [], undefined, { key: 'intel:geo:layers', ttlMs: 600000 });
  const [view, setView] = useState<{ b: L.LatLngBounds | null; z: number; m: L.Map | null }>({ b: null, z: 9, m: null });
  const onView = useCallback((b: L.LatLngBounds, z: number, m: L.Map) => setView({ b, z, m }), []);
  const [filterToView, setFilterToView] = useState(true);
  const [sel, setSel] = useState<Sel>(null);
  const [fly, setFly] = useState<{ c: [number, number]; z?: number; bounds?: L.LatLngBoundsExpression } | null>(null);
  const [runErr, setRunErr] = useState<string | null>(null);
  const [running, setRunning] = useState(false);
  const [panel, setPanel] = useState(() => window.innerWidth >= 1024);
  const [full, setFull] = useState(false);

  // Update map center when location changes
  useEffect(() => {
    if (selectedLocation) {
      setCenterCoords([selectedLocation.lat, selectedLocation.lon]);
      setFly({ c: [selectedLocation.lat, selectedLocation.lon], z: 10 });
    }
  }, [selectedLocation]);

  useEffect(() => {
    const f = () => setFull(document.fullscreenElement === wrap.current);
    document.addEventListener('fullscreenchange', f);
    return () => document.removeEventListener('fullscreenchange', f);
  }, []);
  const toggleFull = () => { if (document.fullscreenElement) document.exitFullscreen(); else wrap.current?.requestFullscreen?.(); };

  const region = useMemo(() => (layers.data?.provenance?.nilgiris_region_bbox ?? '76.0,11.0,77.0,12.0').split(',').map(Number) as number[], [layers.data]);
  const regionBounds: L.LatLngBoundsExpression = [[region[1], region[0]], [region[3], region[2]]];
  const inView = (lat: number | null | undefined, lon: number | null | undefined) => lat != null && lon != null && (!filterToView || !view.b || view.b.contains([lat, lon]));
  const thAll = thermal.data?.data ?? [];
  const th = thAll.filter((d) => inView(d.latitude, d.longitude));
  const inc = (incidents.data ?? []).filter((i) => inView(i.latitude, i.longitude));
  const res = (resources.data ?? []).filter((r) => inView(r.latitude, r.longitude));
  const resUnlocated = (resources.data ?? []).filter((r) => r.latitude == null).length;
  const wx = (weather.data ?? []).filter((w, i, arr) => arr.findIndex((x) => x.latitude === w.latitude && x.longitude === w.longitude) === i);
  const stations = env.data?.data.stations ?? [];
  const { singles, clusters } = useMemo(() => clusterDetections(view.m, thAll.filter((d) => d.latitude != null), view.z), [view.m, view.z, thAll]);

  const runForecast = async () => {
    setRunning(true); setRunErr(null);
    try { await intelService.nilgirisForecast(); risk.reload(); setOn((o) => ({ ...o, risk: true })); } catch (e) { setRunErr(errorMessage(e)); } finally { setRunning(false); }
  };
  const toggle = (k: Layer) => setOn((o) => ({ ...o, [k]: !o[k] }));
  const errors = [thermal.error && `Satellite detections: ${thermal.error}`, incidents.error && `Incidents: ${incidents.error}`, weather.error && `Weather: ${weather.error}`].filter(Boolean) as string[];

  const handleMapClick = (lat: number, lon: number) => {
    const loc: Location = {
      name: `Selected (${lat.toFixed(4)}, ${lon.toFixed(4)})`,
      lat,
      lon,
      source: 'click',
      radiusKm: selectedLocation?.radiusKm || 50,
    };
    setSelectedLocation(loc);
  };

  const handleLocationChange = (loc: Location | null) => {
    setSelectedLocation(loc);
  };

  return (
    <div ref={wrap} className="relative h-full w-full bg-canvas">
      <h1 className="sr-only">Operational map</h1>
      <MapContainer center={centerCoords} zoom={9} preferCanvas zoomControl={false} style={{ height: '100%', width: '100%', zIndex: 0 }} aria-label="Operational map">
        <TileLayer attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors' url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png" />
        <MapState onChange={onView} onMapClick={handleMapClick} />
        <FlyTo to={fly} />
        <InvalidateOnResize dep={`${full}-${panel}`} />
        <Rectangle bounds={regionBounds} pathOptions={{ color: C.region, weight: 1, fill: false, dashArray: '2 6' }}>
          <Tooltip sticky>Nilgiris model region</Tooltip></Rectangle>
        {on.risk && risk.data?.summary.values && Object.entries(risk.data.summary.values).map(([cid, vals]) => {
          const m = /r(\d+)c(\d+)/.exec(cid); if (!m) return null;
          const s = region[1] + Number(m[1]) * 0.25, w = region[0] + Number(m[2]) * 0.25;
          const p = vals[0];
          return (
            <Rectangle key={cid} bounds={[[s, w], [s + 0.25, w + 0.25]]} eventHandlers={{ click: () => setSel({ kind: 'risk', cell: cid, values: vals, run: risk.data! }) }}
              pathOptions={{ color: C.pred, weight: 1.5, dashArray: '6 4', fillColor: C.pred, fillOpacity: p == null ? 0 : Math.min(0.55, 0.05 + p * 1.5) }}>
              <Tooltip sticky>{cid}: {p == null ? 'missing input' : `${(p * 100).toFixed(1)}% detection likelihood (prediction)`}</Tooltip>
            </Rectangle>);
        })}
        {on.wind && [...wx.filter((w) => w.wind_direction != null && w.wind_speed != null).map((w) => ({ key: `w${w.id}`, lat: w.latitude, lon: w.longitude, dir: w.wind_direction!, ms: w.wind_speed! / 3.6 })),
          ...stations.filter((s) => s.variables.wind_direction?.value != null).map((s) => ({ key: `s${s.station_id}`, lat: s.latitude, lon: s.longitude, dir: s.variables.wind_direction.value!, ms: s.variables.wind_speed?.value ?? 2 }))]
          .map((v) => windArrow(v.lat, v.lon, v.dir, v.ms).map((seg, i) => <Polyline key={`${v.key}-${i}`} positions={seg} pathOptions={{ color: C.wind, weight: 2.5 }} />))}
        {on.weather && wx.map((w) => (
          <CircleMarker key={w.id} center={[w.latitude, w.longitude]} radius={6} pathOptions={{ color: C.wx, fillOpacity: 0.3 }} eventHandlers={{ click: () => setSel({ kind: 'weather', d: w }) }}>
            <Tooltip>{w.temperature ?? '—'} °C · {w.humidity ?? '—'}% RH · {formatUtc(w.timestamp)}</Tooltip></CircleMarker>))}
        {selectedLocation && (
          <CircleMarker center={[selectedLocation.lat, selectedLocation.lon]} radius={10} pathOptions={{ color: '#8b5cf6', weight: 3, fillColor: '#8b5cf6', fillOpacity: 0.3 }}>
            <Tooltip sticky>
              <div className="text-xs">
                <div className="font-semibold">{selectedLocation.name}</div>
                <div>{selectedLocation.lat.toFixed(4)}, {selectedLocation.lon.toFixed(4)}</div>
                <div className="text-fg-subtle">Radius: {selectedLocation.radiusKm} km</div>
              </div>
            </Tooltip>
          </CircleMarker>
        )}
        {on.thermal && singles.map((d) => (
          <CircleMarker key={d.id} center={[d.latitude, d.longitude]} radius={Math.min(12, 4 + (d.frp_mw ?? 0) / 5)}
            pathOptions={{ color: C.obsHi, weight: 1, fillColor: CONF_COLOR[d.confidence_level ?? 'low'] ?? CONF_COLOR.low, fillOpacity: 0.85 }}
            eventHandlers={{ click: () => setSel({ kind: 'thermal', d }) }}><Tooltip>Thermal anomaly · {d.confidence_level} · {formatUtc(d.acquisition_time)}</Tooltip></CircleMarker>))}
        {on.thermal && clusters.map((c, i) => (
          <Marker key={`c${i}`} position={[c.lat, c.lon]} icon={clusterIcon(c.items.length)}
            eventHandlers={{ click: () => { setSel({ kind: 'cluster', items: c.items }); setFly({ c: [c.lat, c.lon], z: Math.min(view.z + 2, 13) }); } }}>
            <Tooltip>{c.items.length} detections grouped at this zoom</Tooltip></Marker>))}
        {on.incidents && inc.map((i) => (
          <Marker key={i.id} position={[i.latitude!, i.longitude!]} icon={square(['active_response', 'confirmed'].includes(i.status) ? C.inc : i.status === 'monitoring' ? C.incMon : C.incPending, i.public_id ?? '')}
            eventHandlers={{ click: () => setSel({ kind: 'incident', d: i }) }}><Tooltip>{i.public_id} · {i.status.replace(/_/g, ' ')}</Tooltip></Marker>))}
        {on.resources && res.map((r) => (
          <Marker key={r.id} position={[r.latitude!, r.longitude!]} icon={triangle(RES_COLOR[r.status], r.name)} eventHandlers={{ click: () => setSel({ kind: 'resource', d: r }) }}>
            <Tooltip>{r.name} · {r.status.replace(/_/g, ' ')} (last reported)</Tooltip></Marker>))}
      </MapContainer>

      {/* toolbar */}
      <div className="absolute left-3 top-3 z-[650] flex flex-col gap-1.5">
        <div className="flex gap-1.5 rounded-lg border border-line bg-surface p-1 shadow-pop">
          <LocationSelector onLocationChange={handleLocationChange} currentLocation={selectedLocation} />
          <IconButton label={panel ? 'Hide layers panel' : 'Show layers panel'} icon={Layers} onClick={() => setPanel((p) => !p)} className={panel ? 'bg-surface-3 text-fg' : ''} />
          <IconButton label="Zoom to Nilgiris region" icon={Crosshair} onClick={() => setFly({ c: CENTER, bounds: regionBounds })} />
          <IconButton label={full ? 'Exit full screen' : 'Full screen'} icon={full ? Minimize2 : Maximize2} onClick={toggleFull} />
        </div>
        <div className="flex flex-col overflow-hidden rounded-lg border border-line bg-surface shadow-pop">
          <button type="button" aria-label="Zoom in" className="h-8 w-[38px] text-lg text-fg hover:bg-surface-3" onClick={() => view.m?.zoomIn()}>+</button>
          <button type="button" aria-label="Zoom out" className="h-8 w-[38px] border-t border-line text-lg text-fg hover:bg-surface-3" onClick={() => view.m?.zoomOut()}>−</button>
        </div>
      </div>

      {/* layers panel */}
      {panel && (
        <aside aria-label="Map layers and filters"
          className="fl-in absolute bottom-3 left-3 top-[128px] z-[500] flex w-[296px] max-w-[calc(100%-24px)] flex-col overflow-hidden rounded-lg border border-line bg-surface shadow-pop">
          <div className="flex items-center justify-between border-b border-line px-3 py-2">
            <div className="flex items-center gap-2 text-[13px] font-semibold"><ListFilter size={15} aria-hidden /> Layers & filters</div>
            <IconButton size="sm" label="Close layers panel" icon={X} onClick={() => setPanel(false)} />
          </div>
          <div className="flex-1 space-y-3 overflow-y-auto p-2">
            <div className="px-2">
              <div className="mb-1 text-2xs font-semibold uppercase tracking-wider text-fg-subtle">Detection time window</div>
              <Segmented size="sm" label="Detection time window" value={hours} onChange={setHours}
                options={[{ value: 24, label: '24 h' }, { value: 72, label: '72 h' }, { value: 168, label: '7 d' }, { value: 720, label: '30 d' }, { value: 2160, label: '90 d' }, { value: 8760, label: '1 y' }]} />
            </div>
            <div>
              <LayerRow checked={on.thermal} onChange={() => toggle('thermal')} label="Satellite thermal anomalies" kind="observation" count={th.length} note="unverified"
                swatch={<span className="block h-3 w-3 rounded-full" style={{ background: C.obs }} />} />
              <LayerRow checked={on.incidents} onChange={() => toggle('incidents')} label="Incidents" kind="incident" count={inc.length} note="human-declared"
                swatch={<span className="block h-3 w-3 rounded-[2px] border-2 border-white" style={{ background: C.inc }} />} />
              <LayerRow checked={on.risk} onChange={() => toggle('risk')} label="Detection-likelihood cells" kind="prediction"
                note={risk.data ? `run ${formatUtc(risk.data.created_at)}` : 'no run recorded'} swatch={<span className="block h-3 w-3 border-2 border-dashed" style={{ borderColor: C.pred }} />} />
              {can('engine.read') && (
                <div className="ml-[52px] mb-1">
                  <Button size="sm" icon={Play} onClick={runForecast} loading={running}>{running ? 'Running forecast…' : 'Run new forecast'}</Button>
                  {runErr && <div className="mt-1 text-2xs text-critical">{runErr}</div>}
                </div>)}
              <LayerRow checked={on.weather} onChange={() => toggle('weather')} label="Weather points" kind="environment" count={wx.length} note="model analysis"
                swatch={<span className="block h-3 w-3 rounded-full border-2" style={{ borderColor: C.wx }} />} />
              <LayerRow checked={on.wind} onChange={() => toggle('wind')} label="Wind vectors" kind="environment" note="arrows point downwind"
                swatch={<span className="mt-1.5 block h-0.5 w-4" style={{ background: C.wind }} />} />
              {can('resources.read') && (
                <LayerRow checked={on.resources} onChange={() => toggle('resources')} label="Resources" kind="registry" count={res.length}
                  note={resUnlocated ? `${resUnlocated} without location` : 'last reported'} swatch={<span className="block h-0 w-0 border-x-[6px] border-b-[10px] border-x-transparent" style={{ borderBottomColor: RES_COLOR.available }} />} />)}
            </div>
            <div className="space-y-1.5 border-t border-line px-2 pt-2.5">
              <div className="text-2xs font-semibold uppercase tracking-wider text-fg-subtle">Unavailable layers</div>
              <div className="text-xs text-fg-muted"><b className="text-fg">Terrain</b>: no elevation model integrated for this region.</div>
              <div className="text-xs text-fg-muted"><b className="text-fg">Fire-spread simulation</b>: the BLACKOUT grid is not georeferenced, so it is not drawn here. <Link className="text-accent" to="/blackout">Open the simulation</Link>.</div>
            </div>
            <div className="border-t border-line px-2 pt-2.5">
              <Checkbox checked={filterToView} onChange={(e) => setFilterToView(e.target.checked)} label="Count only what is in view" description="Applies to counts and the list below" />
            </div>
            <div className="border-t border-line px-2 pt-2.5 text-xs text-fg-muted" aria-label="Legend">
              <div className="mb-1 text-2xs font-semibold uppercase tracking-wider text-fg-subtle">Legend</div>
              <ul className="space-y-1">
                <li>Thermal anomaly at pixel centre; size ≈ fire radiative power; darker = higher FIRMS confidence. Numbered circles group nearby detections.</li>
                <li>Incident square: <span style={{ color: C.inc }}>■</span> confirmed/active · <span style={{ color: C.incPending }}>■</span> reported/investigating · <span style={{ color: C.incMon }}>■</span> monitoring</li>
                <li>Dashed cells: predicted detection likelihood, not a fire boundary.</li>
                <li>Resource triangle colour = last reported status.</li>
              </ul>
            </div>
            <div className="border-t border-line px-2 pt-2.5">
              <div className="mb-1 text-2xs font-semibold uppercase tracking-wider text-fg-subtle">{filterToView ? 'Incidents in view' : 'All incidents'} ({inc.length})</div>
              {inc.length === 0 ? <div className="text-xs text-fg-subtle">None with coordinates.</div> : (
                <ul className="max-h-48 space-y-px overflow-auto">{inc.map((i) => (
                  <li key={i.id}><button type="button" className="flex w-full items-center justify-between gap-2 rounded px-1.5 py-1 text-left text-xs hover:bg-surface-3"
                    onClick={() => { setSel({ kind: 'incident', d: i }); setFly({ c: [i.latitude!, i.longitude!] }); }}>
                    <span className="truncate">{i.public_id} {i.title}</span><StatusBadge s={i.status} /></button></li>))}</ul>)}
            </div>
            <div className="px-2 pb-1 text-2xs text-fg-subtle">Base map © OpenStreetMap (needs internet).{thermal.data && <> Thermal feed: <Freshness f={thermal.data.freshness?.freshness} age={thermal.data.freshness?.age_minutes ?? null} /></>}</div>
          </div>
        </aside>)}

      {/* status strip */}
      <div className="pointer-events-none absolute right-3 top-3 z-[500] flex max-w-[60%] flex-col items-end gap-1.5">
        {selectedLocation && (
          <div className="pointer-events-auto rounded-lg border border-line bg-surface px-2.5 py-1.5 text-xs shadow-pop">
            <div className="flex items-center gap-2">
              <span className="font-semibold text-fg">{selectedLocation.name}</span>
              <span className="text-fg-subtle">{selectedLocation.lat.toFixed(4)}, {selectedLocation.lon.toFixed(4)}</span>
              <span className="text-fg-muted">±{selectedLocation.radiusKm} km</span>
            </div>
            {thermal.data && (
              <div className="mt-1 flex items-center gap-2 text-fg-subtle">
                <span>Data from: {String(thermal.data.provenance?.provider ?? 'NASA FIRMS')}</span>
                <Freshness f={thermal.data.freshness?.freshness} age={thermal.data.freshness?.age_minutes ?? null} />
              </div>
            )}
            {!inModelRegion(selectedLocation.lat, selectedLocation.lon) && (
              <div className="mt-1 max-w-xs text-warning">Outside the Nilgiris ML model region (76–77°E, 11–12°N): satellite detections and weather are shown, but there is no ML risk forecast here.</div>
            )}
          </div>
        )}
        <div className="pointer-events-auto flex flex-wrap items-center justify-end gap-1.5 rounded-lg border border-line bg-surface px-2.5 py-1.5 text-xs shadow-pop">
          <KindTag kind="observation" /><b className="tabular-nums">{th.length}</b>
          <span className="text-line-strong">|</span><KindTag kind="incident" /><b className="tabular-nums">{inc.length}</b>
          {can('resources.read') && <><span className="text-line-strong">|</span><span className="text-fg-muted">Resources</span><b className="tabular-nums">{res.length}</b></>}
          <span className="text-fg-subtle">{filterToView ? 'in view' : 'total'}</span>
        </div>
        {thermal.data && thAll.length === 0 && (
          <div className="pointer-events-auto max-w-sm rounded-md bg-surface shadow-pop"><Notice tone="info">No satellite detections in the last {hours < 168 ? `${hours} h` : `${hours / 24} days`}. That is not evidence that there is no fire.</Notice></div>)}
        {errors.map((e) => <div key={e} className="pointer-events-auto w-80 rounded-md bg-surface shadow-pop"><ErrorState compact message={e} onRetry={() => { thermal.reload(); incidents.reload(); weather.reload(); }} /></div>)}
      </div>

      {/* detail panel */}
      {sel && (
        <aside aria-label="Selected feature details"
          className="fl-in absolute bottom-3 right-3 z-[600] w-[340px] max-w-[calc(100%-24px)] max-h-[70%] overflow-y-auto rounded-lg border border-line bg-surface shadow-pop">
          <div className="sticky top-0 flex items-center justify-between border-b border-line bg-surface px-3 py-2">
            <KindTag kind={sel.kind === 'thermal' || sel.kind === 'cluster' ? 'observation' : sel.kind === 'risk' ? 'prediction' : sel.kind === 'weather' ? 'environment' : sel.kind === 'resource' ? 'registry' : 'incident'} />
            <IconButton size="sm" label="Close details" icon={X} onClick={() => setSel(null)} />
          </div>
          <div className="space-y-3 p-3 text-[13px]">
            {sel.kind === 'thermal' && (
              <>
                <div className="font-semibold">Satellite thermal anomaly</div>
                <Notice tone="warning">Unverified. Not a confirmed fire. The heat source can be anywhere within the ~{sel.d.pixel_size_m ?? '?'} m pixel.</Notice>
                <DescList cols={2} items={[
                  ['Acquired', formatUtc(sel.d.acquisition_time)], ['Ingested', formatUtc(sel.d.ingested_at)],
                  ['Sensor', `${sel.d.instrument ?? '—'} ${sel.d.satellite ?? ''}`], ['Source', sel.d.source],
                  ['Confidence', `${sel.d.confidence_level ?? '—'} (${sel.d.confidence_raw ?? '—'})`], ['FRP', sel.d.frp_mw == null ? '—' : `${sel.d.frp_mw} MW`],
                  ['Brightness', sel.d.brightness_k == null ? '—' : `${sel.d.brightness_k} K`], ['Position', `${sel.d.latitude.toFixed(4)}, ${sel.d.longitude.toFixed(4)}`],
                ]} />
                <div className="text-xs text-fg-muted">{sel.d.verification_status === 'linked_to_incident' ? `Evidence for ${sel.d.linked_incidents.join(', ')}` : 'Not linked to any of your incidents.'}
                  <div className="font-mono text-2xs text-fg-subtle">{sel.d.reference}</div></div>
                {can('incidents.create') && <ButtonLink size="sm" variant="primary" to={`/incidents?from_detection=${encodeURIComponent(sel.d.reference)}&lat=${sel.d.latitude}&lon=${sel.d.longitude}`}>Open incident from this observation</ButtonLink>}
              </>)}
            {sel.kind === 'cluster' && (
              <>
                <div className="font-semibold">{sel.items.length} grouped detections</div>
                <div className="text-xs text-fg-muted">Zoomed in; individual detections appear from zoom level 11. Unverified anomalies.</div>
                <ul className="max-h-48 divide-y divide-line overflow-auto text-xs">{sel.items.slice(0, 50).map((d) => (
                  <li key={d.id}><button type="button" className="flex w-full justify-between gap-2 py-1 text-left hover:text-accent" onClick={() => { setSel({ kind: 'thermal', d }); setFly({ c: [d.latitude, d.longitude], z: 12 }); }}>
                    <span>{formatUtc(d.acquisition_time)}</span><span className="text-fg-subtle">{d.confidence_level}</span></button></li>))}</ul>
              </>)}
            {sel.kind === 'incident' && (
              <>
                <div className="flex flex-wrap items-center gap-2"><span className="font-mono text-xs text-fg-muted">{sel.d.public_id}</span><StatusBadge s={sel.d.status} /><SeverityPill s={sel.d.severity} /></div>
                <div className="font-semibold">{sel.d.title}</div>
                <DescList cols={2} items={[['Location', sel.d.location_name ?? '—'], ['Coordinates', `${sel.d.latitude}, ${sel.d.longitude}`],
                  ['Observed', formatUtc(sel.d.observation_time)], ['Source', sel.d.source.replace(/_/g, ' ')]]} />
                <ButtonLink size="sm" variant="primary" to={`/incidents/${sel.d.id}`}>Open incident workspace</ButtonLink>
              </>)}
            {sel.kind === 'resource' && (
              <>
                <div className="flex items-center justify-between gap-2"><div className="font-semibold">{sel.d.name}</div><ResourceStatusPill s={sel.d.status} /></div>
                <DescList cols={2} items={[['Type', sel.d.kind], ['Call sign', sel.d.call_sign ?? '—'],
                  ['Location reported', formatUtc(sel.d.location_updated_at)], ['Location source', sel.d.location_source ?? 'unknown'],
                  ['Assignment', sel.d.open_assignment ? sel.d.open_assignment.incident_public_id ?? `incident #${sel.d.open_assignment.incident_id}` : 'None']]} />
                <div className="text-2xs text-fg-subtle">Position and status are as last reported by a person; there is no live tracking.</div>
                <ButtonLink size="sm" to="/resources">Resource management</ButtonLink>
              </>)}
            {sel.kind === 'weather' && (
              <>
                <div className="font-semibold">Weather snapshot <span className="text-xs font-normal text-fg-muted">(model analysis)</span></div>
                <DescList cols={2} items={[['Valid', formatUtc(sel.d.timestamp)], ['Temperature', sel.d.temperature == null ? 'missing' : `${sel.d.temperature} °C`],
                  ['Humidity', sel.d.humidity == null ? 'missing' : `${sel.d.humidity} %`], ['Wind', sel.d.wind_speed == null ? 'missing' : `${(sel.d.wind_speed / 3.6).toFixed(1)} m/s from ${sel.d.wind_direction ?? '—'}°`],
                  ['Rain', sel.d.precipitation == null ? 'missing' : `${sel.d.precipitation} mm`]]} />
              </>)}
            {sel.kind === 'risk' && (
              <>
                <div className="font-semibold">Forecast cell {sel.cell}</div>
                <div className="text-xs text-fg-muted">Run #{sel.run.id} · model {sel.run.model_version} · {formatUtc(sel.run.created_at)}</div>
                <ul className="divide-y divide-line">{Object.keys(sel.run.summary.by_date ?? {}).map((d, i) => (
                  <li key={d} className="flex justify-between py-1"><span className="text-fg-muted">{d}</span><b>{sel.values[i] == null ? 'missing input' : `${(sel.values[i]! * 100).toFixed(1)}%`}</b></li>))}</ul>
                <Notice tone="info">Probability of a satellite detection somewhere in this ~28 km cell on that day. Not a fire boundary or spread prediction.</Notice>
              </>)}
          </div>
        </aside>)}
    </div>
  );
};

export default InteractiveFireMapPage;
