import React, { useEffect, useMemo, useRef, useState } from 'react';
import { CartesianGrid, Legend, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { blackoutService, CheckpointData, PolicyResult, Target, TARGETS, Version } from '../api/services/blackout.service';
import { Empty, fmt, useApi } from '../components/ui';
import { Card, Checkbox, ErrorState, Field, KindTag, Kpi, LoadingState, Notice, PageHeader, Select, StatusPill, Tabs } from '../design';

const LABEL: Record<Target, string> = {
  burning_now: 'Burning now', affected_now: 'Affected now', new_affected_3: 'New affected ≤ 3 steps (30 min)', new_affected_6: 'New affected ≤ 6 steps (60 min)',
};
const SHORT: Record<Target, string> = { burning_now: 'Burning', affected_now: 'Affected', new_affected_3: 'New ≤3', new_affected_6: 'New ≤6' };
// One colour per kind of information, used everywhere on this page.
const C = {
  empty: '#1f2937', rock: '#4b5563', pred: '249,115,22', obs: '34,211,238', truth: '#facc15',
  tp: '#22c55e', fp: '#ef4444', fn: '#3b82f6', unit: '#f9fafb', wind: '#60a5fa', advance: '#e879f9',
};
const PX = 7;
const POLICY_LABEL: Record<string, string> = {
  nearest: 'nearest (baseline)', greedy_current: 'greedy_current', global_marginal: 'global_marginal', hungarian: 'hungarian (optimal assignment)',
  'hungarian_penalty_0.5': 'hungarian + travel penalty 0.5 (balanced)', hungarian_penalty_1: 'hungarian + travel penalty 1', hungarian_penalty_2: 'hungarian + travel penalty 2',
};

type Mode = 'probability' | 'binary' | 'compare' | 'observed' | 'truth';

function cellOf(id: string, n: number) { const k = parseInt(id.slice(1), 10); return { r: Math.floor(k / n), c: k % n }; }
const compass = (deg: number | null | undefined) => (deg === null || deg === undefined ? 'N/A'
  : `${Math.round(deg)}° (${['N', 'NE', 'E', 'SE', 'S', 'SW', 'W', 'NW'][Math.round(deg / 45) % 8]})`);

const GridCanvas: React.FC<{
  data: CheckpointData; target: Target; mode: Mode; showUnits: boolean; showWind: boolean; showHot: boolean; title: string; subtitle?: string;
}> = ({ data, target, mode, showUnits, showWind, showHot, title, subtitle }) => {
  const ref = useRef<HTMLCanvasElement>(null);
  const n = data.grid_size;
  useEffect(() => {
    const ctx = ref.current?.getContext('2d');
    if (!ctx) return;
    const X = (c: number) => c * PX + PX / 2; const Y = (r: number) => (n - 1 - r) * PX + PX / 2; // row 0 at the bottom (grid north up)
    ctx.fillStyle = '#111827'; ctx.fillRect(0, 0, n * PX, n * PX);
    const pred = data.prediction; const truth = data.ground_truth; const obs = data.observed;
    const burnable = pred?.burnable;
    for (let k = 0; k < n * n; k++) {
      const r = Math.floor(k / n), c = k % n;
      let color = C.empty;
      if (burnable && burnable[k] === 0) color = C.rock;
      if (mode === 'observed') {
        const v = obs.max_reading_last6[k];
        if (v > 0) color = `rgba(${C.obs},${Math.min(1, 0.2 + v)})`;
      } else if (mode === 'truth') {
        if (truth && truth[target][k]) color = C.truth;
      } else if (pred) {
        if (mode === 'probability') {
          const p = pred.probability[target][k];
          if (p > 0.01) color = `rgba(${C.pred},${Math.min(1, 0.15 + p)})`;
        } else if (mode === 'binary') {
          if (pred.binary[target][k]) color = `rgb(${C.pred})`;
        } else if (mode === 'compare' && truth) {
          const pr = pred.binary[target][k], t = truth[target][k];
          color = pr && t ? C.tp : pr && !t ? C.fp : !pr && t ? C.fn : color;
        }
      }
      ctx.fillStyle = color; ctx.fillRect(c * PX, (n - 1 - r) * PX, PX - 0.5, PX - 0.5);
      if (showHot && mode !== 'observed' && obs.hot_ever[k]) { ctx.fillStyle = `rgb(${C.obs})`; ctx.fillRect(c * PX + 2.5, (n - 1 - r) * PX + 2.5, 2, 2); }
    }
    const arrow = (x0: number, y0: number, x1: number, y1: number, color: string, w = 1.5) => {
      ctx.strokeStyle = color; ctx.fillStyle = color; ctx.lineWidth = w;
      ctx.beginPath(); ctx.moveTo(x0, y0); ctx.lineTo(x1, y1); ctx.stroke();
      const a = Math.atan2(y1 - y0, x1 - x0);
      ctx.beginPath(); ctx.moveTo(x1, y1); ctx.lineTo(x1 - 6 * Math.cos(a - 0.45), y1 - 6 * Math.sin(a - 0.45)); ctx.lineTo(x1 - 6 * Math.cos(a + 0.45), y1 - 6 * Math.sin(a + 0.45)); ctx.fill();
    };
    if (showWind) {
      for (const s of data.wind_field.stations) {
        const c = s.x_m / 100, r = s.y_m / 100; const L = Math.min(18, 1.4 * s.wind_ms);
        const sp = Math.hypot(s.u, s.v) || 1;
        arrow(X(c), Y(r), X(c) + (L * s.u) / sp, Y(r) - (L * s.v) / sp, s.direction_fallback ? 'rgba(96,165,250,0.4)' : C.wind, 1.2);
      }
    }
    const sp = data.spread;
    if (sp) {
      const [ir, ic] = sp.ignition_rc;
      ctx.strokeStyle = C.unit; ctx.lineWidth = 2;
      ctx.beginPath(); ctx.moveTo(X(ic) - 4, Y(ir) - 4); ctx.lineTo(X(ic) + 4, Y(ir) + 4); ctx.moveTo(X(ic) + 4, Y(ir) - 4); ctx.lineTo(X(ic) - 4, Y(ir) + 4); ctx.stroke();
      if (mode !== 'observed' && mode !== 'truth' && sp.affected_centroid_rc && sp.bearing_affected_to_new6 !== null) {
        const [ar, ac] = sp.affected_centroid_rc; const b = (sp.bearing_affected_to_new6 * Math.PI) / 180;
        arrow(X(ac), Y(ar), X(ac) + 12 * PX * Math.sin(b) / 1.5, Y(ar) - 12 * PX * Math.cos(b) / 1.5, C.advance, 2.5);
      }
    }
    if (showUnits && mode !== 'observed' && mode !== 'truth') {
      for (const a of data.resources?.plan?.assignments ?? []) {
        if (!a.target_cells) continue;
        ctx.strokeStyle = C.unit; ctx.lineWidth = 1;
        for (const cid of a.target_cells) { const { r, c } = cellOf(cid, n); ctx.strokeRect(c * PX, (n - 1 - r) * PX, PX - 0.5, PX - 0.5); }
        const { r, c } = cellOf(a.anchor_cell!, n);
        ctx.fillStyle = C.unit; ctx.font = 'bold 11px sans-serif'; ctx.fillText(a.unit_id, c * PX + PX, (n - 1 - r) * PX);
      }
    }
  }, [data, target, mode, showUnits, showWind, showHot, n]);
  return (
    <div>
      <div className="text-sm font-semibold">{title}</div>
      {subtitle && <div className="text-xs text-gray-400 mb-1 max-w-[28rem]">{subtitle}</div>}
      <canvas ref={ref} width={n * PX} height={n * PX} className="rounded border border-gray-700" />
    </div>
  );
};

const Swatch: React.FC<{ color: string; label: string; dot?: boolean }> = ({ color, label, dot }) => (
  <span className="inline-flex items-center gap-1 mr-3 mb-1">
    <span style={{ background: color, width: dot ? 6 : 12, height: dot ? 6 : 12, display: 'inline-block', borderRadius: dot ? 6 : 2 }} />{label}
  </span>
);

const Legend2: React.FC<{ mode: Mode }> = ({ mode }) => (
  <div className="text-xs text-gray-300 flex flex-wrap">
    {mode === 'observed' && <Swatch color={`rgb(${C.obs})`} label="OBSERVED thermal reading (last 6 steps, brighter = hotter)" />}
    {(mode === 'probability' || mode === 'binary') && <Swatch color={`rgb(${C.pred})`} label="PREDICTION (brighter = higher probability)" />}
    {mode === 'truth' && <Swatch color={C.truth} label="GROUND TRUTH (CAL01 labels only)" />}
    {mode === 'compare' && <><Swatch color={C.tp} label="correct (TP)" /><Swatch color={C.fp} label="false alarm (FP)" /><Swatch color={C.fn} label="missed (FN)" /></>}
    {mode !== 'observed' && <Swatch color={`rgb(${C.obs})`} label="observed hot reading (≥ 0.5) at any time ≤ cutoff" dot />}
    <Swatch color={C.wind} label="station wind (toward)" /><Swatch color={C.advance} label="predicted advance (affected → 6-step forecast centroid)" />
    <Swatch color={C.unit} label="✕ ignition · outlined cells = unit assignments" /><Swatch color={C.rock} label="unburnable (rock)" />
  </div>
);

const WindArrow: React.FC<{ from: number | null; size?: number }> = ({ from, size = 72 }) => {
  if (from === null || from === undefined) return <span className="text-gray-500">N/A</span>;
  return (
    <svg width={size} height={size} viewBox="-32 -32 64 64">
      <circle r="28" fill="none" stroke="#4b5563" />
      <text y="-20" textAnchor="middle" fontSize="8" fill="#9ca3af">N</text>
      <g transform={`rotate(${(from + 180) % 360})`}><line y1="18" y2="-18" stroke={C.wind} strokeWidth="3" /><polygon points="0,-24 -6,-12 6,-12" fill={C.wind} /></g>
    </svg>
  );
};


const Th: React.FC<{ cols: string[] }> = ({ cols }) => (
  <thead className="bg-gray-700 text-gray-300"><tr>{cols.map((h) => <th key={h} className="px-2 py-1.5 text-left font-medium">{h}</th>)}</tr></thead>
);

type BTab = 'workspace' | 'evaluation' | 'policies' | 'limitations';

const BlackoutPage: React.FC = () => {
  const status = useApi(() => blackoutService.status(), [], undefined, { key: 'blackout:status', ttlMs: 600000 });
  const scen = useApi(() => blackoutService.scenarios(), [], undefined, { key: 'blackout:scenarios', ttlMs: 600000 });
  const analysis = useApi(() => blackoutService.analysis(), [], undefined, { key: 'blackout:analysis', ttlMs: 600000 });
  const [tab, setTab] = useState<BTab>('workspace');
  const [scenario, setScenario] = useState('BLIND01');
  const [cutoff, setCutoff] = useState(42);
  const [version, setVersion] = useState<Version | null>(null);
  const [target, setTarget] = useState<Target>('affected_now');
  const [mode, setMode] = useState<Mode>('probability');
  const [showUnits, setShowUnits] = useState(true);
  const [showWind, setShowWind] = useState(true);
  const [showHot, setShowHot] = useState(false);
  const [sideBySide, setSideBySide] = useState(false);
  const primary = status.data?.primary_version ?? 'v1';
  const ver: Version = version ?? primary;
  const other: Version = ver === 'v2' ? 'v1' : 'v2';
  const cp = useApi(() => blackoutService.checkpoint(scenario, cutoff, ver), [scenario, cutoff, ver]);
  const cpOther = useApi(() => (sideBySide ? blackoutService.checkpoint(scenario, cutoff, other) : Promise.resolve(null)), [scenario, cutoff, other, sideBySide]);
  const bench = useApi(() => blackoutService.benchmark(ver), [ver]);
  const info = useMemo(() => scen.data?.scenarios.find((s) => s.scenario_id === scenario), [scen.data, scenario]);
  const d = cp.data;
  const isCal = scenario === 'CAL01';
  const wind = d?.meta?.weather;
  const cmp = status.data?.comparison;
  const labels = status.data?.version_labels;
  useEffect(() => { if (!isCal && (mode === 'compare' || mode === 'truth')) setMode('probability'); }, [isCal, mode]);

  const benchRows: PolicyResult[] = bench.data?.results[scenario] ? Object.values(bench.data.results[scenario]) : [];
  const near = bench.data?.results[scenario]?.nearest; const bal = bench.data?.results[scenario]?.['hungarian_penalty_0.5']; const glob = bench.data?.results[scenario]?.global_marginal;
  const evidence = isCal ? <StatusPill tone="success" icon={null}>Evaluated against CAL01 labels (out-of-sample)</StatusPill>
    : <StatusPill tone="warning" icon={null}>Unvalidated inference (blind scenario, no labels)</StatusPill>;

  return (
    <div className="mx-auto max-w-[1600px]">
      <PageHeader eyebrow="Analyse · independent engine" title="BLACKOUT simulation"
        description={<>PS1 competition pipeline “The Blackout: Wind Shift” (Team VISION X), separate from the Nilgiris engine. 64 × 64 grid of 100 m cells · 1 step = 10 min · ignition at step 0 in cell C2015.</>}
        meta={<><KindTag kind="simulation" /><span>Static competition dataset · works offline</span></>} />
      <Notice tone="warning" className="mb-4" title="Competition simulation data, not real fires">
        Only CAL01 has labels. CAL01 maps are out-of-sample (forward-chaining) predictions with the truth shown separately; BLIND01/BLIND02 maps are unevaluated predictions.
        Every checkpoint uses only packets with available_step ≤ cutoff.
      </Notice>
      {status.error && <div className="mb-4"><ErrorState message={status.error} onRetry={status.reload} /></div>}
      {status.data && !status.data.available && <Notice tone="warning" className="mb-4">{status.data.reason}</Notice>}

      <Tabs label="BLACKOUT sections" value={tab} onChange={setTab} className="mb-4" tabs={[
        { value: 'workspace', label: <><KindTag kind="prediction" /> Simulation workspace</> },
        { value: 'evaluation', label: <><KindTag kind="measured" /> Measured evaluation</> },
        { value: 'policies', label: <><KindTag kind="hypothetical" /> Resource policies</> },
        { value: 'limitations', label: 'Limitations' },
      ]} />

      {tab === 'workspace' && (
        <div className="space-y-4" role="tabpanel">
          <Card title="Scenario and view" subtitle="Choose the scenario, checkpoint, model and layer">
            <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-5">
              <Field label="Scenario">
                <Select value={scenario} onChange={(e) => setScenario(e.target.value)}>
                  {(scen.data?.scenarios ?? []).map((s) => <option key={s.scenario_id} value={s.scenario_id}>{s.scenario_id} ({s.has_labels ? 'labelled' : 'blind'})</option>)}
                </Select>
              </Field>
              <Field label="Checkpoint">
                <Select value={cutoff} onChange={(e) => setCutoff(Number(e.target.value))}>
                  {(info?.checkpoints ?? []).map((c) => <option key={c.cutoff_step} value={c.cutoff_step}>step {c.cutoff_step} ({c.cutoff_minute} min)</option>)}
                </Select>
              </Field>
              <Field label="Model">
                <Select value={ver} onChange={(e) => setVersion(e.target.value as Version)}>
                  <option value="v2">v2 optimised{primary === 'v2' ? ' (primary)' : ''}</option><option value="v1">v1 baseline{primary === 'v1' ? ' (primary)' : ''}</option>
                </Select>
              </Field>
              <Field label="Layer">
                <Select value={target} onChange={(e) => setTarget(e.target.value as Target)}>{TARGETS.map((t) => <option key={t} value={t}>{LABEL[t]}</option>)}</Select>
              </Field>
              <Field label="View">
                <Select value={mode} onChange={(e) => setMode(e.target.value as Mode)}>
                  <option value="observed">Observed thermal detections</option>
                  <option value="probability">Predicted probability</option><option value="binary">Predicted cells (thresholded)</option>
                  {isCal && <option value="truth">CAL01 ground truth</option>}
                  {isCal && <option value="compare">Prediction vs CAL01 truth</option>}
                </Select>
              </Field>
            </div>
            <div className="mt-3 flex flex-wrap gap-x-5 gap-y-2">
              <Checkbox label="Wind" checked={showWind} onChange={(e) => setShowWind(e.target.checked)} />
              <Checkbox label="Response units" checked={showUnits} onChange={(e) => setShowUnits(e.target.checked)} />
              <Checkbox label="Observed hot cells" checked={showHot} onChange={(e) => setShowHot(e.target.checked)} />
              <Checkbox label={`Show ${other} alongside`} checked={sideBySide} onChange={(e) => setSideBySide(e.target.checked)} />
            </div>
          </Card>

          {cp.loading && !d && <LoadingState variant="chart" label="Loading checkpoint" />}
          {cp.error && !d && <ErrorState message={cp.error} onRetry={cp.reload} />}
          {d && (
            <>
              <Card title={`${scenario} · step ${d.cutoff_step} (${d.cutoff_minute} min) · ${mode === 'observed' ? 'observations' : LABEL[target]}`}
                subtitle={d.version_label} actions={mode === 'observed' ? <KindTag kind="observation" /> : mode === 'truth' ? <KindTag kind="measured" /> : evidence}>
                {!d.prediction && mode !== 'observed' && <Notice tone="warning" className="mb-3">{d.prediction_unavailable_reason}</Notice>}
                <div className="flex flex-wrap gap-6">
                  <GridCanvas data={d} target={target} mode={mode} showUnits={showUnits} showWind={showWind} showHot={showHot}
                    title={mode === 'observed' ? 'OBSERVED · thermal packets available at the cutoff' : mode === 'truth' ? 'GROUND TRUTH · CAL01 labels'
                      : `PREDICTION · ${d.version.toUpperCase()} · ${isCal ? 'out-of-sample' : 'blind, unevaluated'}`}
                    subtitle={mode === 'observed' ? d.observed.label : undefined} />
                  {sideBySide && cpOther.data && mode !== 'observed' && mode !== 'truth' && (
                    <GridCanvas data={cpOther.data} target={target} mode={mode} showUnits={false} showWind={false} showHot={showHot}
                      title={`PREDICTION · ${cpOther.data.version.toUpperCase()} (for comparison)`} />
                  )}
                  {!sideBySide && isCal && d.ground_truth && mode !== 'truth' && mode !== 'observed' && (
                    <GridCanvas data={d} target={target} mode="truth" showUnits={false} showWind={false} showHot={false} title="GROUND TRUTH · CAL01 labels" />
                  )}
                  <div className="min-w-[16rem] flex-1 space-y-3 text-[13px]">
                    <Legend2 mode={mode} />
                    {d.prediction && (
                      <table className="text-[13px]"><tbody>
                        <tr className="text-fg-subtle"><td className="pr-3">Cells</td><td className="pr-3">predicted ({d.version})</td>{d.ground_truth && <td>truth</td>}</tr>
                        {TARGETS.map((t) => (
                          <tr key={t}><td className="pr-3 text-fg-muted">{LABEL[t]}</td><td className="pr-3 font-medium text-accent">{d.prediction!.counts[t]}</td>
                            {d.ground_truth && <td className="font-medium text-warning">{d.ground_truth.counts[t]}</td>}</tr>
                        ))}
                        <tr><td className="pr-3 text-fg-muted">Observed hot cells (ever)</td><td className="font-medium text-info">{d.observed.cells_hot_ever}</td></tr>
                      </tbody></table>
                    )}
                    {d.checkpoint_metrics?.[target] && (
                      <div className="rounded-md border border-success-line bg-success-bg p-3">
                        <div className="mb-1 flex items-center gap-2 font-semibold"><KindTag kind="measured" /> Out-of-sample metrics at this checkpoint ({d.version})</div>
                        <div>PR-AUC {fmt(d.checkpoint_metrics[target]!.pr_auc, 3)} (base rate {fmt(d.checkpoint_metrics[target]!.base_rate, 3)})</div>
                        <div>Precision {fmt(d.checkpoint_metrics[target]!.precision, 3)} · Recall {fmt(d.checkpoint_metrics[target]!.recall, 3)} · F1 {fmt(d.checkpoint_metrics[target]!.f1, 3)}</div>
                      </div>
                    )}
                  </div>
                </div>
              </Card>

              <Card title="Wind-shift intelligence" subtitle="Observed wind packets up to the cutoff; spread bearings are associations, not causal estimates">
                <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
                  <div className="space-y-3 text-[13px]">
                    {wind ? (
                      <div className="flex items-center gap-4">
                        <WindArrow from={wind.wind_from_now} />
                        <div className="space-y-1">
                          <div>Now: from <b>{compass(wind.wind_from_now)}</b> at {fmt(wind.wind_ms_now, 1, ' m/s')}</div>
                          <div>12 steps earlier: from {compass(wind.wind_from_12_steps_earlier)}</div>
                          <div>Shift: <b>{fmt(wind.wind_shift_12, 0, '°')}</b> · speed change {fmt(wind.wind_ms_change_12, 1, ' m/s')}</div>
                          <div className="text-xs text-fg-subtle">{wind.stations_reporting} stations · {wind.packets_available} packets · latency {fmt(wind.mean_latency_steps, 1)} steps</div>
                        </div>
                      </div>
                    ) : <Empty>No weather metadata.</Empty>}
                    {d.spread && (
                      <table className="text-[13px]"><tbody>
                        <tr><td className="pr-3 text-fg-muted">Wind blows toward (observed)</td><td>{compass(wind?.wind_from_now !== null && wind?.wind_from_now !== undefined ? (wind.wind_from_now + 180) % 360 : null)}</td></tr>
                        <tr><td className="pr-3 text-fg-muted">Predicted spread so far (ignition → affected centroid)</td><td className="text-accent">{compass(d.spread.bearing_ignition_to_affected)}</td></tr>
                        <tr><td className="pr-3 text-fg-muted">Predicted advance next 60 min</td><td className="text-advisory">{compass(d.spread.bearing_affected_to_new6)}</td></tr>
                        {d.spread.truth_bearing_ignition_to_affected !== undefined && <tr><td className="pr-3 text-fg-muted">Truth spread so far (CAL01)</td><td className="text-warning">{compass(d.spread.truth_bearing_ignition_to_affected)}</td></tr>}
                      </tbody></table>
                    )}
                    <div className="text-xs text-fg-subtle">Grid bearings: 0° = grid north (+row), 90° = grid east (+col).</div>
                  </div>
                  <div className="h-56 lg:col-span-2">
                    {wind && <ResponsiveContainer width="100%" height="100%">
                      <LineChart data={wind.history} margin={{ top: 4, right: 8, left: -12, bottom: 12 }}>
                        <CartesianGrid stroke="var(--chart-grid)" strokeDasharray="3 3" />
                        <XAxis dataKey="event_step" stroke="var(--chart-axis)" fontSize={11} label={{ value: 'event step (observed packets only)', fill: 'var(--chart-axis)', fontSize: 11, dy: 14 }} />
                        <YAxis yAxisId="d" domain={[0, 360]} stroke="var(--chart-axis)" fontSize={11} label={{ value: '°', fill: 'var(--chart-axis)', fontSize: 11, position: 'insideTopLeft' }} />
                        <YAxis yAxisId="s" orientation="right" stroke="var(--chart-axis)" fontSize={11} label={{ value: 'm/s', fill: 'var(--chart-axis)', fontSize: 11, position: 'insideTopRight' }} />
                        <Tooltip contentStyle={{ background: 'var(--surface)', border: '1px solid var(--line-strong)', borderRadius: 6, fontSize: 12 }} /><Legend wrapperStyle={{ fontSize: 11 }} />
                        <ReferenceLine yAxisId="d" x={d.cutoff_step} stroke="var(--accent)" label={{ value: 'cutoff', fill: 'var(--accent)', fontSize: 10 }} />
                        <Line yAxisId="d" dataKey="wind_from_deg" name="Wind from (°)" stroke={C.wind} dot={false} isAnimationActive={false} />
                        <Line yAxisId="s" dataKey="wind_ms_median" name="Speed (m/s)" stroke="var(--kind-environment)" dot={false} isAnimationActive={false} />
                      </LineChart>
                    </ResponsiveContainer>}
                  </div>
                </div>
              </Card>

              <Card title="Response units at this checkpoint" subtitle={`Decision support · plan from greedy_current · ${d.version}`} actions={<KindTag kind="hypothetical" />}>
                {d.resources?.plan ? (
                  <>
                    <div className="mb-2 text-xs text-fg-muted">{d.resources.disclaimer} Candidates: {d.resources.plan.candidate_cells} cells with predicted probability ≥ {d.resources.plan.min_probability}.</div>
                    <div className="overflow-x-auto rounded-md border border-line">
                      <table className="min-w-full text-[13px]"><Th cols={['Unit', 'Speed', 'Capacity', 'Status', 'Anchor', 'Cells', 'Travel', 'Arrival (min)', 'Available again', 'Predicted risk covered']} />
                        <tbody className="divide-y divide-line">{d.resources.plan.assignments.map((a) => {
                          const u = d.resources!.units.find((x) => x.unit_id === a.unit_id);
                          return (<tr key={a.unit_id}><td className="px-2 py-1.5 font-semibold">{a.unit_id}</td><td className="px-2 py-1.5">{u?.speed_m_per_min} m/min</td><td className="px-2 py-1.5">{u?.capacity_cells}</td>
                            <td className="px-2 py-1.5">{a.status}</td><td className="px-2 py-1.5">{a.anchor_cell ?? a.location ?? '—'}</td>
                            <td className="px-2 py-1.5">{a.target_cells?.length ?? 0}</td><td className="px-2 py-1.5">{a.travel_min !== undefined ? `${a.travel_min} min` : '—'}</td>
                            <td className="px-2 py-1.5">{a.arrival_minute ?? '—'}</td><td className="px-2 py-1.5">{a.available_again_minute ?? a.available_at_min ?? '—'}</td><td className="px-2 py-1.5">{a.predicted_risk_covered ?? '—'}</td></tr>);
                        })}</tbody></table>
                    </div>
                  </>
                ) : <Empty>No allocation for this checkpoint.</Empty>}
              </Card>

              {d.meta && (
                <Card title="Sensors" subtitle="Thermal sources from sensor_sources.csv" actions={<KindTag kind="observation" />}>
                  <div className="overflow-x-auto rounded-md border border-line">
                    <table className="min-w-full text-[13px]"><Th cols={['Source', 'Type', 'Available', 'Valid', 'Mean quality', 'Mean latency', 'Last event']} />
                      <tbody className="divide-y divide-line">{Object.entries(d.meta.by_source).map(([s, v]) => (
                        <tr key={s} title={v.description}><td className="px-2 py-1.5">{s}</td><td className="px-2 py-1.5 text-fg-muted">{v.sensor_type ?? '—'}</td><td className="px-2 py-1.5">{v.available}</td><td className="px-2 py-1.5">{v.valid}</td>
                          <td className="px-2 py-1.5">{fmt(v.mean_quality, 2)}</td><td className="px-2 py-1.5">{fmt(v.mean_latency, 1)} steps</td><td className="px-2 py-1.5">{v.last_event_step ?? '—'}</td></tr>
                      ))}</tbody></table>
                  </div>
                </Card>
              )}
            </>
          )}
        </div>
      )}

      {tab === 'evaluation' && (
        <div className="space-y-4" role="tabpanel">
          <Notice tone="success" icon={null} title="Measured results">Computed against the CAL01 labels at forward checkpoints 30/42/54/66 (out-of-sample, forward-chaining). There are no measured results for BLIND01/BLIND02.</Notice>
          {cmp ? (
            <>
              <div className="grid grid-cols-2 gap-2 lg:grid-cols-3">
                <Kpi label="Mean forward PR-AUC (4 targets)" value={fmt(cmp.decision.v2_mean, 3)} hint={`v2 optimised · v1 baseline ${fmt(cmp.decision.v1_mean, 3)}`} />
                <Kpi label="Affected-now PR-AUC" value={fmt(cmp.targets.affected_now.v2_mean, 3)} hint={`F1 ${fmt(cmp.targets.affected_now.v2_pooled_at_forward_thresholds.f1, 3)} at forward thresholds · v1 ${fmt(cmp.targets.affected_now.v1_mean, 3)}`} />
                <Kpi label="New affected ≤ 6 steps PR-AUC" value={fmt(cmp.targets.new_affected_6.v2_mean, 3)} hint={`v1 ${fmt(cmp.targets.new_affected_6.v1_mean, 3)} · base rate ≈ ${fmt(cmp.targets.new_affected_6.base_rate['42'], 3)}`} />
              </div>
              <Card title="Prediction models: v1 baseline vs v2 optimised" subtitle="Forward PR-AUC per checkpoint (30 / 42 / 54 / 66)" actions={<KindTag kind="measured" />}>
                <div className="overflow-x-auto rounded-md border border-line">
                  <table className="min-w-full text-[13px]"><Th cols={['Target', 'Base rate (42)', 'v1 30 / 42 / 54 / 66', 'v1 mean', 'v2 30 / 42 / 54 / 66', 'v2 mean', 'v2 F1 (forward thr.)', 'Δ mean']} />
                    <tbody className="divide-y divide-line">{TARGETS.map((t) => {
                      const v = cmp.targets[t];
                      const row = (o: Record<string, number>) => ['30', '42', '54', '66'].map((k) => fmt(o[k], 3)).join(' / ');
                      return (<tr key={t}><td className="px-2 py-1.5">{LABEL[t]}</td><td className="px-2 py-1.5">{fmt(v.base_rate['42'], 3)}</td>
                        <td className="px-2 py-1.5 text-fg-muted">{row(v.v1_forward_pr_auc)}</td><td className="px-2 py-1.5">{fmt(v.v1_mean, 3)}</td>
                        <td className="px-2 py-1.5 text-fg-muted">{row(v.v2_forward_pr_auc)}</td><td className="px-2 py-1.5 font-semibold">{fmt(v.v2_mean, 3)}</td>
                        <td className="px-2 py-1.5">{fmt(v.v2_pooled_at_forward_thresholds.f1, 3)}</td>
                        <td className={`px-2 py-1.5 ${v.v2_mean >= v.v1_mean ? 'text-success' : 'text-critical'}`}>{v.v2_mean >= v.v1_mean ? '+' : ''}{fmt(v.v2_mean - v.v1_mean, 3)}</td></tr>);
                    })}</tbody></table>
                </div>
                <div className="mt-2 text-xs text-fg-muted">{cmp.decision.rule} Outcome: {cmp.decision.adopt_v2 ? 'v2 adopted as primary' : 'v1 kept'}. {cmp.decision.caveat}
                  {' '}{labels && <>v1 = {labels.v1}; v2 = {labels.v2}.</>}</div>
              </Card>
            </>
          ) : <Card><Empty>v2 comparison not generated (run python -m app.competition.blackout.pipeline_v2).</Empty></Card>}
          {analysis.data?.robustness && (
            <Card title={`Directional robustness · ${LABEL[target]}`} subtitle="Recall by sector around the ignition, CAL01 forward checkpoints" actions={<KindTag kind="measured" />}>
              <div className="overflow-x-auto rounded-md border border-line">
                <table className="min-w-full text-[13px]"><Th cols={['Version', ...Object.keys(analysis.data.robustness.by_sector.v1[target])]} />
                  <tbody className="divide-y divide-line">{(['v1', 'v2'] as Version[]).map((v) => (
                    <tr key={v}><td className="px-2 py-1.5">{v}</td>{Object.values(analysis.data!.robustness!.by_sector[v][target]).map((x, i) => (
                      <td key={i} className={`px-2 py-1.5 ${x.recall < 0.5 ? 'font-medium text-critical' : ''}`}>{fmt(x.recall, 2)}{x.recall < 0.5 && <span className="sr-only"> (below 0.5)</span>}</td>))}</tr>
                  ))}</tbody></table>
              </div>
              <div className="mt-1 text-xs text-fg-subtle">Recall at the deployed thresholds; values below 0.5 are highlighted. Sectors are grid directions from C2015. The layer selector on the workspace tab changes the target.</div>
            </Card>
          )}
        </div>
      )}

      {tab === 'policies' && (
        <div className="space-y-4" role="tabpanel">
          <Notice tone="advisory" title="Hypothetical: decision-support comparisons, not outcomes">
            Policies are scored by how much <i>predicted</i> risk they cover and by logistics. Burned area and containment are not measured; the what-if table depends entirely on an assumed effectiveness.
          </Notice>
          {near && glob && bal && (
            <Card title={`Allocation policies on ${scenario}`} subtitle={`${ver} predictions, all checkpoints, identical inputs`} actions={<KindTag kind="hypothetical" />}>
              <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
                {[['Baseline · nearest', near], ['Balanced · hungarian + travel penalty 0.5', bal], ['Max coverage · global_marginal', glob]].map(([lbl, r]) => {
                  const x = r as PolicyResult;
                  return (<div key={lbl as string} className="rounded-md border border-line bg-surface-2 p-3 text-[13px]">
                    <div className="mb-1 font-semibold">{lbl as string}</div>
                    <div>Predicted risk covered <b>{x.predicted_risk_covered}</b></div>
                    <div>High-risk cells uncovered {x.high_risk_cells_uncovered} / {x.high_risk_cells_total}</div>
                    <div>Travel {x.total_travel_km} km · mean arrival {x.mean_arrival_min ?? '—'} min</div>
                  </div>);
                })}
              </div>
              <div className="mt-2 text-xs text-fg-muted">Balanced vs nearest: {bal && near ? `+${fmt((bal.predicted_risk_covered / near.predicted_risk_covered - 1) * 100, 0)}% predicted risk covered` : 'N/A'}
                {bal && glob ? `, at ${fmt((bal.total_travel_km / glob.total_travel_km) * 100, 0)}% of global_marginal's travel.` : '.'}</div>
            </Card>
          )}
          <Card title={`Resource policy benchmark · ${scenario}`} subtitle={`${ver} predictions · scenario selected on the workspace tab`} actions={<KindTag kind="hypothetical" />}>
            {bench.loading && !bench.data && <LoadingState variant="table" />}
            {bench.error && <ErrorState message={bench.error} onRetry={bench.reload} />}
            {benchRows.length > 0 && (
              <>
                <div className="overflow-x-auto rounded-md border border-line">
                  <table className="min-w-full text-[13px]"><Th cols={['Policy', 'Predicted risk covered', 'High-risk uncovered', 'Travel (km)', 'Mean arrival (min)', 'Utilisation', 'Deployments', 'Conflicts in plan']} />
                    <tbody className="divide-y divide-line">{benchRows.map((r) => (
                      <tr key={r.policy}><td className="px-2 py-1.5">{POLICY_LABEL[r.policy] ?? r.policy}</td><td className="px-2 py-1.5">{r.predicted_risk_covered}</td>
                        <td className="px-2 py-1.5">{r.high_risk_cells_uncovered} / {r.high_risk_cells_total}</td><td className="px-2 py-1.5">{r.total_travel_km}</td>
                        <td className="px-2 py-1.5">{r.mean_arrival_min ?? '—'}</td><td className="px-2 py-1.5">{r.utilisation ?? '—'}</td><td className="px-2 py-1.5">{r.deployments}</td>
                        <td className="px-2 py-1.5">{r.assignment_conflicts_in_final_plan ?? '—'}</td></tr>
                    ))}</tbody></table>
                </div>
                <div className="mt-2 text-xs text-fg-muted">{bench.data?.recommendations[scenario]?.guidance} {bench.data?.travel_penalty_note}</div>
              </>
            )}
          </Card>
          {bench.data?.what_if?.by_scenario[scenario] && (
            <Card title="What-if: expected cells spared" subtitle="Depends entirely on an assumed effectiveness; not a measured outcome" actions={<KindTag kind="hypothetical" />}>
              <Notice tone="warning" className="mb-3">{bench.data.what_if.label}</Notice>
              <div className="overflow-x-auto rounded-md border border-line">
                <table className="min-w-full text-[13px]"><Th cols={['Policy', 'Assumed effectiveness 50%', 'Assumed effectiveness 100%']} />
                  <tbody className="divide-y divide-line">{Object.entries(bench.data.what_if.by_scenario[scenario].expected_cells_spared).map(([p, v]) => (
                    <tr key={p}><td className="px-2 py-1.5">{POLICY_LABEL[p] ?? p}</td><td className="px-2 py-1.5">{fmt(v['spared_e0.5'], 1)}</td><td className="px-2 py-1.5">{fmt(v['spared_e1.0'], 1)}</td></tr>
                  ))}</tbody></table>
              </div>
              <div className="mt-1 text-xs text-fg-subtle">Out of {fmt(bench.data.what_if.by_scenario[scenario].expected_new6_no_intervention_total, 0)} cells the v2 ensemble expects to become newly affected within 60 min, summed over checkpoints.</div>
            </Card>
          )}
        </div>
      )}

      {tab === 'limitations' && (
        <Card title="Limitations" subtitle="Read before trusting any number">
          <ul className="list-disc space-y-1.5 pl-5 text-[13px] text-fg">
            <li>One labelled scenario (CAL01). Blind performance is unknown; v1 and v2 were compared on the same CAL01 checkpoints (no untouched labelled holdout).</li>
            <li>v2 assumes the organisers' fire follows 8-neighbour spread with the historical transition probabilities; no spotting (long-range embers). Wind is persisted after the cutoff.</li>
            <li>v2 is a Monte-Carlo estimate (400 runs): PR-AUC moves by up to ≈ 0.03 with a different random seed.</li>
            <li>Short-horizon forecasts remain the weakest targets (new ≤ 3 steps PR-AUC ≈ 0.26). v2 rarely flags 6-step growth south of the ignition on CAL01.</li>
            <li>Resource metrics are predicted-risk coverage and logistics. Burned area and containment time are not measured; the what-if table depends entirely on an assumed effectiveness.</li>
            <li>The official scoring rule is not in the dataset; thresholds maximise F1.</li>
            <li>The grid is not georeferenced, so BLACKOUT outputs are never drawn on the operational map.</li>
          </ul>
        </Card>
      )}
    </div>
  );
};

export default BlackoutPage;
