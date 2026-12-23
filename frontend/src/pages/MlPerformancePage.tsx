import React, { useMemo, useState } from 'react';
import {
  Bar, BarChart, CartesianGrid, Legend, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from 'recharts';
import { CheckCircle2, XCircle } from 'lucide-react';
import { mlPerformanceService } from '../api/services/intel.service';
import type { EvalSet, EvalSplit, MlPerformance } from '../api/services/intel.service';
import {
  AsyncBlock, Badge, Card, CHART, ChartCard, DescList, Kpi, Notice, PageHeader, Segmented, StatusPill, cx,
} from '../design';
import { formatUtc, useApi } from '../components/ui';

const MODEL = 'var(--kind-prediction)';
const BASE = 'var(--kind-historical)';

const SPLIT_LABEL: Record<EvalSplit, string> = {
  training: 'Training', validation: 'Validation', test: 'Test', temporal_holdout: 'Temporal holdout', spatial_holdout: 'Spatial holdout',
  field_validation: 'Field validation', baseline: 'Baseline',
};

const pct = (v: number | null | undefined, d = 1) => (v === null || v === undefined ? null : `${(v * 100).toFixed(d)}%`);
const num = (v: number | null | undefined, d = 3) => (v === null || v === undefined ? null : v.toFixed(d));
const int = (v: number | null | undefined) => (v === null || v === undefined ? null : v.toLocaleString());

/** A metric value or an explicit reason. Never renders 0 for a missing metric. */
const MetricValue: React.FC<{ v: string | null; reason?: string }> = ({ v, reason }) =>
  v === null ? <span className="text-xs font-normal text-fg-subtle" title={reason}>Not evaluated</span> : <>{v}</>;

const SplitTag: React.FC<{ split: EvalSplit }> = ({ split }) => (
  <Badge className={cx(split === 'temporal_holdout' || split === 'test' ? 'border-kind-prediction/40 text-kind-prediction' : '')}>{SPLIT_LABEL[split]}</Badge>
);

const Check: React.FC<{ ok: boolean | null | undefined; label: string; detail?: React.ReactNode }> = ({ ok, label, detail }) => (
  <li className="flex items-start gap-2 py-1.5 text-[13px]">
    {ok ? <CheckCircle2 size={16} className="mt-0.5 shrink-0 text-success" aria-label="Pass" /> : <XCircle size={16} className="mt-0.5 shrink-0 text-critical" aria-label="Fail" />}
    <div className="min-w-0"><div className="text-fg">{label}</div>{detail && <div className="text-xs text-fg-subtle">{detail}</div>}</div>
  </li>
);

const ConfusionMatrix: React.FC<{ e: EvalSet }> = ({ e }) => {
  const cm = e.confusion_matrix;
  if (!cm) return <div className="text-sm text-fg-subtle">Not evaluated.</div>;
  const cell = (label: string, v: number, good: boolean) => (
    <div className={cx('rounded-md border px-3 py-3 text-center', good ? 'border-success/40 bg-success/10' : 'border-line bg-surface-2')}>
      <div className="text-2xs uppercase tracking-wider text-fg-subtle">{label}</div>
      <div className="text-lg font-semibold tabular-nums text-fg">{v.toLocaleString()}</div>
    </div>);
  return (
    <div>
      <div className="grid grid-cols-[auto_1fr_1fr] items-center gap-2 text-xs">
        <div />
        <div className="text-center font-medium text-fg-muted">Predicted: detection</div>
        <div className="text-center font-medium text-fg-muted">Predicted: none</div>
        <div className="pr-1 text-right font-medium text-fg-muted">Actual: detection</div>
        {cell('True positive', cm.tp, true)}
        {cell('False negative', cm.fn, false)}
        <div className="pr-1 text-right font-medium text-fg-muted">Actual: none</div>
        {cell('False positive', cm.fp, false)}
        {cell('True negative', cm.tn, true)}
      </div>
      <p className="mt-2 text-xs text-fg-subtle">At the operating threshold {num(e.threshold)} · {e.label} · {int(e.n)} cell-days.</p>
    </div>
  );
};

const MetricsTable: React.FC<{ rows: EvalSet[] }> = ({ rows }) => (
  <div className="overflow-x-auto">
    <table className="w-full min-w-[760px] text-[13px]">
      <caption className="sr-only">Evaluation metrics by dataset split</caption>
      <thead className="bg-surface-2 text-2xs uppercase tracking-wider text-fg-subtle">
        <tr>{['Evaluation', 'Split', 'Rows', 'Positives', 'PR-AUC', 'ROC-AUC', 'Precision', 'Recall', 'F1', 'Accuracy', 'Brier'].map((h) =>
          <th key={h} scope="col" className="px-3 py-2 text-left font-medium">{h}</th>)}</tr>
      </thead>
      <tbody>
        {rows.map((e) => (
          <tr key={e.key} className="border-t border-line align-top">
            <th scope="row" className="px-3 py-2 text-left font-medium text-fg">
              {e.label}<div className="max-w-xs text-xs font-normal text-fg-subtle">{e.available ? e.dataset : e.reason}</div>
            </th>
            <td className="px-3 py-2"><SplitTag split={e.split} /></td>
            {e.available ? <>
              <td className="px-3 py-2 tabular-nums">{int(e.n) ?? '—'}</td>
              <td className="px-3 py-2 tabular-nums">{int(e.positives) ?? '—'}</td>
              {[num(e.pr_auc), num(e.roc_auc), pct(e.precision), pct(e.recall), num(e.f1), pct(e.accuracy), num(e.brier, 4)].map((v, i) =>
                <td key={i} className="px-3 py-2 tabular-nums">{v ?? <span className="text-xs text-fg-subtle">n/a</span>}</td>)}
            </> : <td colSpan={9} className="px-3 py-2 text-xs text-fg-subtle">{e.key === 'field' ? 'Insufficient evaluation data' : 'Not evaluated'}</td>}
          </tr>))}
      </tbody>
    </table>
  </div>
);

const CurveChart: React.FC<{ model: { x: number; y: number }[]; base: { x: number; y: number }[]; xLabel: string; yLabel: string; diagonal?: boolean; baseLabel: string }> = (
  { model, base, xLabel, yLabel, diagonal, baseLabel },
) => (
  <ResponsiveContainer width="100%" height="100%">
    <LineChart margin={{ top: 8, right: 16, bottom: 18, left: 4 }}>
      <CartesianGrid {...CHART.grid} />
      <XAxis type="number" dataKey="x" domain={[0, 1]} tickCount={6} {...CHART.axis} label={{ value: xLabel, position: 'insideBottom', offset: -10, fontSize: 11, fill: 'var(--fg-subtle)' }} />
      <YAxis type="number" dataKey="y" domain={[0, 1]} tickCount={6} {...CHART.axis} width={36} label={{ value: yLabel, angle: -90, position: 'insideLeft', fontSize: 11, fill: 'var(--fg-subtle)' }} />
      <Tooltip {...CHART.tooltip} formatter={(v) => Number(v).toFixed(3)} labelFormatter={(l) => `${xLabel} ${Number(l).toFixed(3)}`} />
      <Legend wrapperStyle={{ fontSize: 12 }} verticalAlign="top" height={24} />
      {diagonal && <ReferenceLine segment={[{ x: 0, y: 0 }, { x: 1, y: 1 }]} stroke="var(--chart-axis)" strokeDasharray="4 4" ifOverflow="extendDomain" />}
      <Line data={base} dataKey="y" name={baseLabel} stroke={BASE} strokeWidth={2} dot={false} isAnimationActive={false} />
      <Line data={model} dataKey="y" name="Served model" stroke={MODEL} strokeWidth={2} dot={false} isAnimationActive={false} />
    </LineChart>
  </ResponsiveContainer>
);

const Body: React.FC<{ d: MlPerformance }> = ({ d }) => {
  const test = d.evaluations.find((e) => e.key === 'test');
  const val = d.evaluations.find((e) => e.key === 'validation');
  const clim = d.evaluations.find((e) => e.key === 'climatology');
  const [cmKey, setCmKey] = useState<'test' | 'validation'>('test');
  const cmSet = cmKey === 'test' ? test : val;
  const c = d.curves;
  const SHORT: Record<string, string> = { validation: 'Validation', test: 'Test', climatology: 'Climatology (test)', spatial: 'Spatial holdout' };
  const comparison = d.evaluations.filter((e) => e.available && e.pr_auc != null).map((e) => ({ name: SHORT[e.key] ?? e.label, 'PR-AUC': e.pr_auc, 'ROC-AUC': e.roc_auc }));
  const years = Object.entries(d.per_year_test ?? {}).map(([y, v]) => ({ year: y, model: v.pr_auc, climatology: v.climatology_pr_auc, positives: v.positives }));
  const dist = (c?.score_distribution ?? []).map((b) => ({ bin: b.bin, 'Detection cell-days': c ? b.positives / c.positives : 0, 'No-detection cell-days': c ? b.negatives / c.negatives : 0, pos: b.positives, neg: b.negatives }));
  const calib = (d.calibration.curve ?? []).map((p) => ({ x: p.mean_predicted, y: p.observed_rate }));
  const imp = (c?.permutation_importance.features ?? []).slice(0, 10);
  const h = d.health;
  const gate = d.model.acceptance_gate ?? {};

  return (
    <div className="space-y-5">
      <Notice tone="warning" title="What these numbers measure">
        Skill at predicting whether a <b>satellite</b> (VIIRS S-NPP) records a thermal anomaly in a ~28 km cell on a given day, in the Nilgiris grid only.
        Labels are satellite detections, not field-verified fires. {d.dataset.label_caveat}
      </Notice>

      {/* identity + headline (test = temporal holdout) */}
      <section aria-label="Model summary" className="grid grid-cols-2 gap-3 md:grid-cols-4 xl:grid-cols-6">
        <Kpi label="Model" value={<span className="block min-w-0 truncate text-base" title={d.model.name}>{d.model.name}</span>} hint={`v${d.model.version} · ${d.model.family.replace(/_/g, ' ')}`} />
        <Kpi label="Status" value={d.model.status === 'served' ? 'Served' : 'Unavailable'} tone={d.model.status === 'served' ? 'success' : 'critical'}
          hint={gate.passed ? 'Acceptance gate passed' : 'Acceptance gate not passed'} />
        <Kpi label="PR-AUC · test" value={num(test?.pr_auc)} hint={d.uncertainty ? `95% CI ${num(d.uncertainty.test_pr_auc_95ci[0])}–${num(d.uncertainty.test_pr_auc_95ci[1])}` : 'no CI'} />
        <Kpi label="Climatology · test" value={num(clim?.pr_auc)} hint="Same rows; the bar to beat" />
        <Kpi label="ROC-AUC · test" value={num(test?.roc_auc)} hint={`Base rate ${pct(test?.base_rate)}`} />
        <Kpi label="F1 · test" value={num(test?.f1)} hint={`Precision ${pct(test?.precision)} · recall ${pct(test?.recall)}`} />
        <Kpi label="Test rows" value={int(test?.n)} hint={`${int(test?.positives)} positive · ${int(test?.negatives)} negative`} />
        <Kpi label="Accuracy · test" value={pct(test?.accuracy)} hint={`Misleading here: predicting “none” always scores ${pct(1 - (test?.base_rate ?? 0))}`} tone="warning" />
        <Kpi label="Spatial holdout PR-AUC" value={num(d.evaluations.find((e) => e.key === 'spatial')?.pr_auc)} hint="Cells the model never saw" tone="warning" />
        <Kpi label="Field validation" value={<span className="text-sm font-normal text-fg-subtle">Insufficient data</span>} hint="No field-verified labels yet" />
        <Kpi label="Trained" value={<span className="text-sm">{formatUtc(d.model.trained_at_utc)}</span>} hint="Development years ≤ 2023" />
        <Kpi label="Last evaluated" value={<span className="text-sm">{formatUtc(h.last_evaluation_utc)}</span>} hint={h.evaluation_age_days != null ? `${h.evaluation_age_days} days ago` : undefined} />
      </section>

      <Card title="All evaluations, by dataset split" subtitle="Every figure comes from a stored evaluation artifact. Unavailable evaluations are shown as such, never as 0." padded={false}>
        <MetricsTable rows={d.evaluations} />
        <div className="border-t border-line px-4 py-2 text-xs text-fg-subtle">
          Selection: {d.model.selection_protocol}. Threshold: {d.model.decision_threshold_method}. {d.model.test_set_note}
        </div>
      </Card>

      <div className="grid gap-4 lg:grid-cols-2">
        <ChartCard title="Precision–recall curve" range={c?.split_label} height={260} empty={!c} emptyText={d.curves_unavailable_reason}
          source={c && `${c.rows.toLocaleString()} test cell-days, ${c.positives} with a detection; ${c.generator}`}>
          {c && <CurveChart model={c.model_curves.pr_curve} base={c.climatology_curves.pr_curve} xLabel="Recall" yLabel="Precision"
            baseLabel={`Climatology (${num(c.climatology_curves.pr_auc)})`} />}
        </ChartCard>
        <ChartCard title="ROC curve" range={c?.split_label} height={260} empty={!c} emptyText={d.curves_unavailable_reason}
          source={c && `Model ROC-AUC ${num(c.model_curves.roc_auc)}; dashed line = no skill`}>
          {c && <CurveChart model={c.model_curves.roc_curve} base={c.climatology_curves.roc_curve} xLabel="False positive rate" yLabel="True positive rate" diagonal
            baseLabel={`Climatology (${num(c.climatology_curves.roc_auc)})`} />}
        </ChartCard>

        <Card title="Confusion matrix" subtitle="Counts at the operating threshold"
          actions={<Segmented value={cmKey} onChange={(v) => setCmKey(v as 'test' | 'validation')} label="Evaluation"
            options={[{ value: 'test', label: 'Test' }, { value: 'validation', label: 'Validation' }]} />}>
          {cmSet ? <ConfusionMatrix e={cmSet} /> : <div className="text-sm text-fg-subtle">Not evaluated.</div>}
        </Card>

        <ChartCard title="Model comparison across evaluations" units="score 0–1" height={240} empty={comparison.length === 0}
          source="Validation = rolling-origin out-of-fold 2017–2023; test = years ≥ 2024; spatial = leave-one-cell-out on test years">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={comparison} margin={{ top: 8, right: 8, bottom: 4, left: 0 }} barGap={2}>
              <CartesianGrid {...CHART.grid} vertical={false} />
              <XAxis dataKey="name" {...CHART.axis} interval={0} tick={{ fontSize: 10 }} />
              <YAxis domain={[0, 1]} {...CHART.axis} width={32} />
              <Tooltip {...CHART.tooltip} formatter={(v) => (v == null ? 'not computed' : Number(v).toFixed(3))} />
              <Legend wrapperStyle={{ fontSize: 12 }} verticalAlign="top" height={24} />
              <Bar dataKey="PR-AUC" fill={MODEL} radius={[4, 4, 0, 0]} maxBarSize={28} isAnimationActive={false} />
              <Bar dataKey="ROC-AUC" fill={BASE} radius={[4, 4, 0, 0]} maxBarSize={28} isAnimationActive={false} />
            </BarChart>
          </ResponsiveContainer>
        </ChartCard>

        <ChartCard title="Threshold vs precision and recall" range={c?.split_label} height={250} empty={!c} emptyText={d.curves_unavailable_reason}
          source={`Operating threshold ${num(d.model.decision_threshold)} (chosen on validation data, not test)`}>
          {c && (
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={c.threshold_sweep} margin={{ top: 8, right: 16, bottom: 18, left: 4 }}>
                <CartesianGrid {...CHART.grid} />
                <XAxis type="number" dataKey="threshold" domain={[0, 0.6]} {...CHART.axis} label={{ value: 'Decision threshold', position: 'insideBottom', offset: -10, fontSize: 11, fill: 'var(--fg-subtle)' }} />
                <YAxis domain={[0, 1]} {...CHART.axis} width={32} />
                <Tooltip {...CHART.tooltip} formatter={(v) => Number(v).toFixed(3)} labelFormatter={(l) => `Threshold ${l}`} />
                <Legend wrapperStyle={{ fontSize: 12 }} verticalAlign="top" height={24} />
                <ReferenceLine x={d.model.decision_threshold} stroke="var(--fg-subtle)" strokeDasharray="4 4" label={{ value: 'operating', fontSize: 10, fill: 'var(--fg-subtle)', position: 'insideTopRight' }} />
                <Line dataKey="precision" name="Precision" stroke={MODEL} strokeWidth={2} dot={false} isAnimationActive={false} />
                <Line dataKey="recall" name="Recall" stroke="var(--kind-observation)" strokeWidth={2} dot={false} isAnimationActive={false} />
                <Line dataKey="f1" name="F1" stroke={BASE} strokeWidth={2} strokeDasharray="5 3" dot={false} isAnimationActive={false} />
              </LineChart>
            </ResponsiveContainer>)}
        </ChartCard>

        <ChartCard title="Prediction distribution by outcome" units="share of each class" range={c?.split_label} height={250} empty={!c} emptyText={d.curves_unavailable_reason}
          source="Each class sums to 100%; a skilful model puts detection cell-days in the higher bins">
          {c && (
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={dist} margin={{ top: 8, right: 8, bottom: 4, left: 0 }} barGap={2}>
                <CartesianGrid {...CHART.grid} vertical={false} />
                <XAxis dataKey="bin" {...CHART.axis} tick={{ fontSize: 10 }} interval={0} />
                <YAxis tickFormatter={(v) => `${Math.round(v * 100)}%`} {...CHART.axis} width={38} />
                <Tooltip {...CHART.tooltip} formatter={(v, n, p) => [`${(Number(v) * 100).toFixed(1)}% (${(n === 'Detection cell-days' ? p.payload.pos : p.payload.neg).toLocaleString()})`, n]} />
                <Legend wrapperStyle={{ fontSize: 12 }} verticalAlign="top" height={24} />
                <Bar dataKey="Detection cell-days" fill={MODEL} radius={[4, 4, 0, 0]} maxBarSize={22} isAnimationActive={false} />
                <Bar dataKey="No-detection cell-days" fill={BASE} radius={[4, 4, 0, 0]} maxBarSize={22} isAnimationActive={false} />
              </BarChart>
            </ResponsiveContainer>)}
        </ChartCard>

        <ChartCard title="Calibration (reliability)" range="Temporal holdout (test years)" height={250} empty={calib.length === 0}
          source={`Expected calibration error ${d.calibration.ece != null ? d.calibration.ece.toFixed(4) : 'not evaluated'} · ${d.calibration.method ?? ''}`}>
          <ResponsiveContainer width="100%" height="100%">
            <LineChart margin={{ top: 8, right: 16, bottom: 18, left: 4 }}>
              <CartesianGrid {...CHART.grid} />
              <XAxis type="number" dataKey="x" domain={[0, 0.25]} {...CHART.axis} label={{ value: 'Mean predicted probability', position: 'insideBottom', offset: -10, fontSize: 11, fill: 'var(--fg-subtle)' }} />
              <YAxis type="number" dataKey="y" domain={[0, 0.25]} {...CHART.axis} width={40} />
              <Tooltip {...CHART.tooltip} formatter={(v) => Number(v).toFixed(4)} labelFormatter={(l) => `Predicted ${Number(l).toFixed(4)}`} />
              <ReferenceLine segment={[{ x: 0, y: 0 }, { x: 0.25, y: 0.25 }]} stroke="var(--chart-axis)" strokeDasharray="4 4" />
              <Line data={calib} dataKey="y" name="Observed detection rate" stroke={MODEL} strokeWidth={2} dot={{ r: 4, strokeWidth: 2, fill: 'var(--surface)' }} isAnimationActive={false} />
            </LineChart>
          </ResponsiveContainer>
        </ChartCard>

        <ChartCard title="Feature importance" units="drop in test PR-AUC when shuffled" height={260} empty={imp.length === 0} emptyText={d.curves_unavailable_reason}
          source={c && `Permutation importance, 5 repeats, seed 0, on the test split (baseline PR-AUC ${num(c.permutation_importance.baseline_pr_auc)})`}>
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={imp} layout="vertical" margin={{ top: 4, right: 16, bottom: 4, left: 8 }}>
              <CartesianGrid {...CHART.grid} horizontal={false} />
              <XAxis type="number" {...CHART.axis} />
              <YAxis type="category" dataKey="feature" {...CHART.axis} width={110} tick={{ fontSize: 11 }} />
              <Tooltip {...CHART.tooltip} formatter={(v, _n, p) => [`${Number(v).toFixed(4)} ± ${p.payload.pr_auc_drop_std.toFixed(4)}`, 'PR-AUC drop']} />
              <Bar dataKey="pr_auc_drop_mean" fill={MODEL} radius={[0, 4, 4, 0]} maxBarSize={14} isAnimationActive={false} />
            </BarChart>
          </ResponsiveContainer>
        </ChartCard>

        <ChartCard title="Skill by test year" units="PR-AUC" height={230} empty={years.length === 0}
          source="Temporal holdout, per calendar year; the margin over climatology narrows in 2026">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={years} margin={{ top: 8, right: 8, bottom: 4, left: 0 }} barGap={2}>
              <CartesianGrid {...CHART.grid} vertical={false} />
              <XAxis dataKey="year" {...CHART.axis} />
              <YAxis domain={[0, 0.5]} {...CHART.axis} width={32} />
              <Tooltip {...CHART.tooltip} formatter={(v) => Number(v).toFixed(3)} />
              <Legend wrapperStyle={{ fontSize: 12 }} verticalAlign="top" height={24} />
              <Bar dataKey="model" name="Served model" fill={MODEL} radius={[4, 4, 0, 0]} maxBarSize={28} isAnimationActive={false} />
              <Bar dataKey="climatology" name="Climatology" fill={BASE} radius={[4, 4, 0, 0]} maxBarSize={28} isAnimationActive={false} />
            </BarChart>
          </ResponsiveContainer>
        </ChartCard>

        <Card title="Model health" subtitle="Checked when this page loaded">
          <ul className="divide-y divide-line">
            <Check ok={h.artifact_present} label="Model artifact present" detail={d.model.artifact_sha256 ? `sha256 ${d.model.artifact_sha256.slice(0, 16)}…` : undefined} />
            <Check ok={h.model_loaded} label="Model loaded by the inference service" detail={h.load_error ?? undefined} />
            <Check ok={h.feature_schema_compatible} label="Feature schema matches the live pipeline" detail={`${d.model.feature_columns.length} features`} />
            <Check ok={h.inference_check.ok} label="Inference available" detail={`${h.inference_check.detail}${h.inference_check.duration_ms != null ? ` · ${h.inference_check.duration_ms} ms` : ''}`} />
            <Check ok={h.acceptance_gate_passed} label="Acceptance gate" detail={Object.entries(gate).filter(([k]) => k !== 'passed').map(([k, v]) => `${k.replace(/_/g, ' ')}: ${v ? 'yes' : 'no'}`).join(' · ')} />
            <Check ok={!!d.validation_checks?.reproduced} label="Recorded test metrics reproduce exactly" detail={d.validation_checks ? `checked ${formatUtc(d.validation_checks.generated_utc)}` : 'not checked'} />
            <Check ok={!!d.validation_checks?.no_split_overlap} label="No overlap between development and test periods" />
          </ul>
          <DescList className="mt-3" cols={2} items={[
            ['Last successful prediction', h.last_successful_prediction ? formatUtc(h.last_successful_prediction.at) : 'None recorded'],
            ['Last failed prediction', h.last_failed_prediction ? formatUtc(h.last_failed_prediction.at) : 'None recorded'],
          ]} />
        </Card>
      </div>

      <Card title="Model monitoring" subtitle={`Live inference in the last ${d.monitoring.window_days} days. Statistical shift is a prompt to look, not proof of degradation.`}>
        <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
          <Kpi label="Recorded runs" value={int(d.monitoring.runs) ?? <span className="text-sm font-normal text-fg-subtle">None</span>} />
          <Kpi label="Failure rate" value={d.monitoring.failure_rate != null ? pct(d.monitoring.failure_rate) : null} hint={d.monitoring.runs ? undefined : 'No runs recorded'} />
          <Kpi label="Runs with missing inputs" value={int(d.monitoring.missing_input_runs)} hint={d.monitoring.runs ? undefined : 'No runs recorded'} />
          <Kpi label="Output shift" value={d.monitoring.output_drift ? (d.monitoring.output_drift.flag ? 'Look' : 'Normal') : null}
            tone={d.monitoring.output_drift?.flag ? 'warning' : undefined} hint={d.monitoring.output_drift ? `robust z ${d.monitoring.output_drift.robust_z}` : 'Needs ≥ 6 runs'} />
        </div>
        <h3 className="mt-4 text-[13px] font-semibold text-fg">Live input features vs training (same calendar month)</h3>
        {d.monitoring.inputs.available ? (
          <div className="mt-2 overflow-x-auto">
            <table className="w-full min-w-[560px] text-[13px]">
              <thead className="bg-surface-2 text-2xs uppercase tracking-wider text-fg-subtle">
                <tr>{['Feature', 'Live mean', 'Training mean', 'Training SD', 'z', ''].map((x) => <th key={x} scope="col" className="px-3 py-1.5 text-left font-medium">{x}</th>)}</tr>
              </thead>
              <tbody>{d.monitoring.inputs.features!.map((f) => (
                <tr key={f.feature} className="border-t border-line">
                  <td className="px-3 py-1.5 font-mono text-xs">{f.feature}</td>
                  <td className="px-3 py-1.5 tabular-nums">{f.live_mean.toFixed(2)}</td>
                  <td className="px-3 py-1.5 tabular-nums">{f.reference_mean?.toFixed(2) ?? '—'}</td>
                  <td className="px-3 py-1.5 tabular-nums">{f.reference_std?.toFixed(2) ?? '—'}</td>
                  <td className="px-3 py-1.5 tabular-nums">{f.z ?? '—'}</td>
                  <td className="px-3 py-1.5">{f.flag && <StatusPill tone="warning">shifted</StatusPill>}</td>
                </tr>))}</tbody>
            </table>
            <p className="mt-2 text-xs text-fg-subtle">{d.monitoring.inputs.date} · {d.monitoring.inputs.cells_with_inputs} cells with inputs, {d.monitoring.inputs.cells_missing_inputs} with missing inputs. {d.monitoring.inputs.note}</p>
          </div>
        ) : <p className="mt-1 text-sm text-fg-subtle">{d.monitoring.inputs.reason} Open Risk intelligence to run a live forecast.</p>}
      </Card>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Dataset and methodology">
          <DescList items={[
            ['Target', d.model.target], ['Not', d.model.not_a],
            ['Labels', d.dataset.label_definition], ['Features', `${d.dataset.feature_source}; ${d.dataset.leakage_rule}`],
            ['Period', `${d.dataset.period.start} to ${d.dataset.period.end} · ${int(d.dataset.rows)} cell-days, ${int(d.dataset.positives)} positive`],
            ['Region', `${d.dataset.region.name}, ${d.dataset.region.n_cells} cells of ${d.dataset.region.grid_step_deg}°`],
          ]} />
        </Card>
        <Card title="Known limitations">
          <ul className="list-disc space-y-1.5 pl-5 text-[13px] text-fg">
            {d.model.known_limitations.map((l) => <li key={l}>{l}</li>)}
            <li>At cells the model never saw, PR-AUC falls to {num(d.evaluations.find((e) => e.key === 'spatial')?.pr_auc)}; do not use it outside the trained grid.</li>
            <li>No field-verified ground truth exists yet; field accuracy is unknown.</li>
          </ul>
        </Card>
      </div>
    </div>
  );
};

const MlPerformancePage: React.FC = () => {
  const st = useApi(() => mlPerformanceService.get(), [], undefined, { key: 'ml-performance', ttlMs: 60000 });
  const d = st.data?.data;
  const header = useMemo(() => d && <><Badge>v{d.model.version}</Badge><span>Generated {formatUtc(d.generated_at_utc)}</span></>, [d]);
  return (
    <div>
      <PageHeader eyebrow="Analyse" title="ML performance" meta={header}
        description="Measured performance of the served Nilgiris detection-likelihood model. Every metric is labelled with the data it was computed on." />
      <AsyncBlock state={{ ...st, data: d ?? null }} loading="kpis">{(x) => <Body d={x} />}</AsyncBlock>
    </div>
  );
};

export default MlPerformancePage;
