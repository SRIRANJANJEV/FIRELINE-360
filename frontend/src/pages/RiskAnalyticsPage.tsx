import React from 'react';
import { riskService } from '../api/services/risk.service';
import { Metrics } from '../api/interfaces';
import { ErrorBox, Loading, Notice, PageTitle, Panel, Stat, fmt, formatUtc, useApi } from '../components/ui';

const LEVEL_CLS: Record<string, string> = { Low: 'text-green-400', Moderate: 'text-yellow-400', High: 'text-orange-400', 'Very High': 'text-red-400' };

const MetricsTable: React.FC<{ rows: { name: string; m: Metrics | null }[] }> = ({ rows }) => (
  <table className="min-w-full text-sm">
    <thead className="bg-gray-700 text-gray-300">
      <tr>{['', 'PR-AUC', 'Base rate', 'ROC-AUC', 'Precision', 'Recall', 'F1', 'Brier', 'TP / FP / FN'].map((h) => <th key={h} className="px-3 py-2 text-left font-medium whitespace-nowrap">{h}</th>)}</tr>
    </thead>
    <tbody className="divide-y divide-gray-700">
      {rows.map(({ name, m }) => m && (
        <tr key={name}>
          <td className="px-3 py-1.5 font-medium">{name}</td>
          <td className="px-3 py-1.5">{m.pr_auc.toFixed(3)}</td>
          <td className="px-3 py-1.5">{m.base_rate.toFixed(4)}</td>
          <td className="px-3 py-1.5">{m.roc_auc !== null ? m.roc_auc.toFixed(3) : 'N/A'}</td>
          <td className="px-3 py-1.5">{m.precision.toFixed(3)}</td>
          <td className="px-3 py-1.5">{m.recall.toFixed(3)}</td>
          <td className="px-3 py-1.5">{m.f1.toFixed(3)}</td>
          <td className="px-3 py-1.5">{m.brier.toFixed(4)}</td>
          <td className="px-3 py-1.5 whitespace-nowrap">{m.confusion_matrix.tp} / {m.confusion_matrix.fp} / {m.confusion_matrix.fn}</td>
        </tr>
      ))}
    </tbody>
  </table>
);

const RiskAnalyticsPage: React.FC = () => {
  const overview = useApi(() => riskService.overview(), [], 600000);
  const ml = useApi(() => riskService.mlForecast(), [], 1800000);
  const o = overview.data;
  const h = o?.heuristic_assessment;
  const status = ml.data?.model ?? o?.ml_status;

  const topCells = (ml.data?.cells ?? [])
    .flatMap((c) => (c.predictions ?? []).map((p) => ({ ...p, cell: c.cell_id, lat: c.lat_center, lon: c.lon_center })))
    .filter((p) => p.probability !== null)
    .sort((a, b) => (b.probability ?? 0) - (a.probability ?? 0));

  return (
    <div className="max-w-7xl mx-auto">
      <PageTitle eyebrow="Analyse" title="Risk intelligence" subtitle="Heuristic fire-weather indicator and validated ML output, shown separately" />

      <Panel title="1 · Heuristic fire-weather assessment" right={o ? `Assessed ${formatUtc(o.assessment_timestamp)}` : undefined}>
        {overview.loading && !o && <Loading />}
        {overview.error && <ErrorBox message={overview.error} onRetry={overview.reload} />}
        {o && h && (
          <>
            <Notice>{h.method}. It is an indicator of fire-favourable weather, not a prediction of fire occurrence.</Notice>
            <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
              <div className="bg-gray-700/60 rounded-lg p-4">
                <div className="text-gray-400 text-xs uppercase mb-1">Level</div>
                <div className={`text-4xl font-bold ${LEVEL_CLS[h.risk_level ?? ''] ?? 'text-gray-400'}`}>{h.available ? h.risk_level : 'N/A'}</div>
                <div className="text-sm text-gray-400 mt-1">{h.available ? `score ${h.risk_score?.toFixed(2)} (0–1)` : h.reason}</div>
              </div>
              <div className="bg-gray-700/60 rounded-lg p-4 md:col-span-2">
                <div className="text-gray-400 text-xs uppercase mb-2">Contributing factors</div>
                {h.contributing_factors?.length ? (
                  <ul className="list-disc list-inside text-sm space-y-1">{h.contributing_factors.map((f) => <li key={f}>{f}</li>)}</ul>
                ) : <div className="text-sm text-gray-400">None of the thresholds are exceeded.</div>}
                {'temperature' in o.weather && (
                  <div className="text-xs text-gray-500 mt-3">Inputs: Open-Meteo {formatUtc(o.weather.timestamp)} · {fmt(o.weather.temperature, 1, ' °C')}, RH {fmt(o.weather.humidity, 0, '%')}, wind {fmt(o.weather.wind_speed, 1, ' km/h')}, precip {fmt(o.weather.precipitation, 1, ' mm')}</div>
                )}
              </div>
            </div>
            <div className="text-xs text-gray-500 mt-3">Stored satellite detections in last 48 h: {o.satellite_detections_48h.stored_count} ({o.satellite_detections_48h.high_confidence} high confidence). {o.satellite_detections_48h.note}</div>
          </>
        )}
      </Panel>

      <Panel title="2 · ML: probability of a satellite thermal detection (validated model)">
        {ml.loading && !ml.data && <Loading label="Loading model status and grid predictions…" />}
        {ml.error && <ErrorBox message={ml.error} onRetry={ml.reload} />}
        {status && !status.model_loaded && (
          <Notice tone="warn">No validated ML model is being served: {status.reason_unavailable ?? ml.data?.reason}</Notice>
        )}
        {status?.model_loaded && (
          <>
            <Notice>{status.target}. {ml.data?.interpretation ?? ''}</Notice>
            <div className="grid grid-cols-2 md:grid-cols-4 gap-4 mb-4">
              <Stat label="Model" value={<span className="text-lg break-words">{(status.model_family ?? status.model_name ?? '—').replace(/_/g, ' ')}</span>} sub={<span className="break-all">{`v${status.model_version} · ${status.model_name} · trained ${formatUtc(status.trained_at_utc)}`}</span>} />
              <Stat label="Test PR-AUC" value={status.test_metrics?.pr_auc.toFixed(3) ?? '—'} sub={`base rate ${status.test_metrics?.base_rate.toFixed(4)}`} />
              <Stat label="Test ROC-AUC" value={status.test_metrics?.roc_auc?.toFixed(3) ?? '—'} />
              <Stat label="Decision threshold" value={status.decision_threshold?.toFixed(3) ?? '—'} sub={status.decision_threshold_method ?? 'chosen on validation data'} />
            </div>
            <div className="overflow-x-auto mb-4">
              <MetricsTable rows={[{ name: `${status.model_name} (test years)`, m: status.test_metrics }, { name: 'Climatology baseline (test years)', m: status.climatology_test_metrics }]} />
            </div>
            {ml.data?.available ? (
              <>
                <h3 className="font-semibold mb-2">Cells with the highest satellite-detection probability (today and tomorrow, UTC)</h3>
                <div className="text-xs text-gray-400 mb-2">{ml.data.quantity_label ?? 'Probability of a satellite thermal detection, not of a confirmed wildfire.'} Model selection: {status.selection_protocol ?? 'validation data only'}.</div>
                <div className="overflow-x-auto">
                  <table className="min-w-full text-sm">
                    <thead className="bg-gray-700 text-gray-300"><tr>{['Date (UTC)', 'Cell', 'Centre', 'P(satellite detection)', 'Above threshold'].map((x) => <th key={x} className="px-3 py-2 text-left font-medium">{x}</th>)}</tr></thead>
                    <tbody className="divide-y divide-gray-700">
                      {topCells.slice(0, 10).map((p) => (
                        <tr key={`${p.cell}-${p.date}`}>
                          <td className="px-3 py-1.5">{p.date}</td>
                          <td className="px-3 py-1.5">{p.cell}</td>
                          <td className="px-3 py-1.5">{p.lat.toFixed(3)}, {p.lon.toFixed(3)}</td>
                          <td className="px-3 py-1.5">{((p.probability ?? 0) * 100).toFixed(1)}%</td>
                          <td className="px-3 py-1.5">{p.above_threshold ? 'Yes' : 'No'}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <div className="text-xs text-gray-500 mt-2">Weather inputs: {ml.data.weather_source}. Generated {formatUtc(ml.data.generated_at_utc)}.</div>
              </>
            ) : ml.data && <ErrorBox message={`Grid prediction unavailable: ${ml.data.reason}`} onRetry={ml.reload} />}
            {status.known_limitations.length > 0 && (
              <div className="mt-4 text-sm"><div className="font-semibold mb-1">Known limitations</div>
                <ul className="list-disc list-inside text-gray-400 space-y-0.5">{status.known_limitations.map((l) => <li key={l}>{l}</li>)}</ul>
              </div>
            )}
          </>
        )}
      </Panel>
    </div>
  );
};

export default RiskAnalyticsPage;
