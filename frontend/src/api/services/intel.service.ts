import apiClient from '../index';

/** Standard /api/intel envelope. `data` keeps each engine's own payload; `quantity` says what the numbers mean. */
export interface Envelope<T> {
  kind: 'observation' | 'incident' | 'prediction' | 'simulation' | 'environment' | 'historical' | 'registry' | 'monitoring' | 'catalog' | 'geo';
  product: string; engine: string | null; model_version: string | null; quantity: string | null; generated_at: string; data_as_of: string | null;
  freshness: Freshness | null; provenance: Record<string, unknown>; uncertainty: Record<string, unknown>; limitations: string[];
  prediction_record_id?: number | null; data: T;
}
export interface Freshness { freshness: string; data_as_of?: string | null; age_minutes?: number | null; live_threshold_minutes?: number | null; [k: string]: unknown }

export interface PlaceResult { name: string; display_name: string; lat: number; lon: number; source: 'coordinates' | 'gazetteer' | 'openstreetmap'; in_model_region: boolean }
export interface PlaceSearch { query: string; results: PlaceResult[]; external: { used: boolean; error: string | null; provider?: string; attribution?: string }; note?: string }

export interface SourceRow {
  id: string; name: string; kind: string; provider: string; access: string; cadence: string; live_threshold_minutes: number | null;
  spatial_resolution: string; units: string; used_by: string[]; notes: string; limitations: string[];
  status: Freshness & { records?: number; missing_values?: number; stations?: number; ingestion?: { last_attempt: string | null; last_attempt_ok: boolean | null;
    last_success: string | null; last_error: string | null; failed_runs_total: number } };
}
export interface ThermalRow {
  id: number; reference: string; latitude: number; longitude: number; pixel_size_m: number | null; acquisition_time: string; ingested_at: string;
  source: string; satellite: string | null; instrument: string | null; confidence_level: string | null; confidence_raw: string | null;
  brightness_k: number | null; frp_mw: number | null; daynight: string | null; processing: string; verification_status: string; linked_incidents: string[];
}
export interface EnvValue { value: number | null; unit: string; status: string; quality?: number | null; observed_at?: string; freshness?: string; age_minutes?: number | null }
export interface Environment {
  query: { lat: number; lon: number; radius_km: number };
  weather: null | { source: string; nature: string; location: { lat: number; lon: number; distance_km: number; precision: string }; valid_time: string;
    freshness: string; age_minutes: number | null; variables: Record<string, EnvValue> };
  stations: { station_id: string; source_id: string; latitude: number; longitude: number; location_precision_m: number | null; distance_km: number;
    variables: Record<string, EnvValue> }[];
  terrain: Record<string, { available: boolean; reason?: string; endpoint?: string; note?: string }>;
  fuel: { available: boolean; reason: string };
}
export interface ModelEntry {
  id: number; engine: string; model_id: string; version: string; model_type: string; quantity: string | null; artifact_path: string | null;
  artifact_sha256: string | null; training_dataset_ref: unknown; trained_at: string | null; evaluation_metrics: unknown; validation_methodology: string | null;
  limitations: string[] | null; status: string; status_note: string | null; runtime_loaded: boolean; integrity: string; registered_at: string;
  last_verified_at: string | null; approved_at: string | null; recorded_predictions?: number;
}
export interface PredictionRun {
  id: number; created_at: string; engine: string; model_version: string; quantity: string; subject: string; status: string; duration_ms: number | null;
  error: string | null; input_hash: string; artifact_sha256: string | null; missing_inputs: unknown[]; input_freshness: Record<string, unknown>;
  summary: { distribution?: { n: number; mean: number; median: number; p90: number; max: number } | null; missing?: number; threshold?: number };
}
export interface Monitoring {
  window_hours: number;
  engines: Record<string, { runs: number; status_counts: Record<string, number>; failure_rate: number; last_run: PredictionRun; mean_duration_ms: number | null;
    model_versions: string[]; distribution_series: { at: string; mean: number; p90: number; n: number }[];
    drift: null | { latest_mean: number; trailing_median: number; robust_z: number; flag: boolean; note: string }; missing_input_runs: number }>;
  source_alerts: { source: string; freshness: string; age_minutes?: number | null }[];
}

export const intelService = {
  async sources(): Promise<Envelope<SourceRow[]>> { return (await apiClient.get('/intel/sources')).data; },
  async geoSearch(q: string): Promise<Envelope<PlaceSearch>> { return (await apiClient.get('/intel/geo/search', { params: { q }, timeout: 15000 })).data; },
  async runSource(id: string) { return (await apiClient.post(`/intel/sources/${id}/run`, null, { timeout: 120000 })).data; },
  async thermal(hours: number, confidence?: string, bbox?: string): Promise<Envelope<ThermalRow[]>> {
    return (await apiClient.get('/intel/observations/thermal', { params: { hours, confidence: confidence || undefined, bbox } })).data;
  },
  async history(): Promise<Envelope<{ month: string; source: string; detections: number }[]>> { return (await apiClient.get('/intel/observations/history')).data; },
  async environment(lat?: number, lon?: number, radius_km?: number): Promise<Envelope<Environment>> {
    return (await apiClient.get('/intel/environment', { params: { lat, lon, radius_km } })).data;
  },
  async series(variable: string, source: 'weather' | 'sensor', days: number, station_id?: string): Promise<Envelope<{ variable: string; unit: string | null;
    points: { t: string; value: number | null; status: string; station_id?: string; quality?: number | null }[] }>> {
    return (await apiClient.get('/intel/environment/series', { params: { variable, source, days, station_id: station_id || undefined } })).data;
  },
  async blackoutTerrain(): Promise<Envelope<Record<string, unknown>>> { return (await apiClient.get('/intel/environment/blackout-terrain')).data; },
  async nilgirisForecast(): Promise<Envelope<{ available: boolean; reason?: string; threshold?: number; cells?: { cell_id: string; lat_center?: number; lon_center?: number;
    predictions?: { date: string; probability: number | null; above_threshold?: boolean; note?: string }[]; error?: string }[] }>> {
    return (await apiClient.get('/intel/nilgiris/forecast', { timeout: 90000 })).data;
  },
  async models(): Promise<Envelope<ModelEntry[]>> { return (await apiClient.get('/intel/models')).data; },
  async decide(id: number, action: 'validate' | 'approve' | 'retire', note: string): Promise<ModelEntry> {
    return (await apiClient.post(`/intel/models/${id}/${action}`, { note })).data;
  },
  async sync() { return (await apiClient.post('/intel/models/sync')).data; },
  async monitoring(): Promise<Envelope<Monitoring>> { return (await apiClient.get('/intel/monitoring')).data; },
  async predictions(engine?: string): Promise<Envelope<PredictionRun[]>> { return (await apiClient.get('/intel/predictions', { params: { engine, limit: 100 } })).data; },
};

// ------------------------------------------------------------------ ML performance (stored, labelled evaluations)
export type EvalSplit = 'training' | 'validation' | 'test' | 'temporal_holdout' | 'spatial_holdout' | 'field_validation' | 'baseline';
export interface EvalSet {
  key: string; split: EvalSplit; label: string; dataset: string; available: boolean; reason?: string; note?: string;
  n?: number | null; positives?: number | null; negatives?: number | null; base_rate?: number | null; accuracy?: number | null;
  precision?: number | null; recall?: number | null; f1?: number | null; roc_auc?: number | null; pr_auc?: number | null; brier?: number | null;
  threshold?: number | null; confusion_matrix?: { tn: number; fp: number; fn: number; tp: number } | null;
}
export interface XY { x: number; y: number; threshold?: number }
export interface MlPerformance {
  model: { name: string; version: string; family: string; status: string; trained_at_utc: string; target: string; not_a: string; decision_threshold: number;
    decision_threshold_method: string; selection_protocol: string; test_set_note: string; acceptance_gate: Record<string, boolean>; known_limitations: string[];
    feature_columns: string[]; artifact_sha256: string | null };
  dataset: { period: { start: string; end: string }; region: { name: string; n_cells: number; grid_step_deg: number }; rows: number; positives: number;
    label_definition: string; label_caveat: string; feature_source: string; leakage_rule: string; split: Record<string, unknown> };
  evaluations: EvalSet[];
  uncertainty: { method: string; test_pr_auc_95ci: [number, number]; climatology_test_pr_auc: number; margin_over_climatology_95ci: [number, number] } | null;
  calibration: { curve: { mean_predicted: number; observed_rate: number }[] | null; split: string; ece: number | null; method: string | null };
  per_year_test: Record<string, { positives: number; pr_auc: number; climatology_pr_auc: number }> | null;
  per_cell: { test_cell_seen: Record<string, { positives: number; pr_auc: number }> | null;
    spatial_holdout: { cell: string; test_positives: number; pr_auc_cell_unseen: number; pr_auc_served_model_cell_seen: number }[] | null };
  curves: null | { split: string; split_label: string; rows: number; positives: number; negatives: number; generated_utc: string; generator: string;
    model_curves: { pr_auc: number; roc_auc: number; pr_curve: XY[]; roc_curve: XY[] }; climatology_curves: { pr_auc: number; roc_auc: number; pr_curve: XY[]; roc_curve: XY[] };
    threshold_sweep: { threshold: number; precision: number; recall: number; f1: number; flagged: number }[];
    score_distribution: { bin: string; lo: number; hi: number; positives: number; negatives: number }[];
    permutation_importance: { metric: string; baseline_pr_auc: number; features: { feature: string; pr_auc_drop_mean: number; pr_auc_drop_std: number }[] } };
  curves_unavailable_reason: string | null;
  validation_checks: null | { generated_utc: string; reproduced: boolean; features_consistent: boolean; no_split_overlap: boolean; covariate_shift_max_smd: number };
  health: { artifact_present: boolean; model_loaded: boolean; load_error: string | null; feature_schema_compatible: boolean; validated_flag: boolean;
    acceptance_gate_passed: boolean; inference_check: { ok: boolean; duration_ms?: number; detail: string };
    last_successful_prediction: { at: string; status: string; id: number } | null; last_failed_prediction: { at: string; id: number } | null;
    last_evaluation_utc: string | null; evaluation_age_days: number | null };
  monitoring: { window_days: number; runs: number | null; failure_rate: number | null; missing_input_runs: number | null; mean_duration_ms: number | null;
    output_drift: { latest_mean: number; trailing_median: number; robust_z: number; flag: boolean; note: string } | null;
    output_series: { at: string; mean: number; p90: number; n: number }[];
    inputs: { available: boolean; reason?: string; date?: string; cells_with_inputs?: number; cells_missing_inputs?: number; reference?: string; note?: string;
      features?: { feature: string; live_mean: number; reference_mean: number | null; reference_std: number | null; z: number | null; flag: boolean }[] } };
  generated_at_utc: string;
}
export const mlPerformanceService = {
  async get(): Promise<Envelope<MlPerformance>> { return (await apiClient.get('/intel/ml/performance', { timeout: 30000 })).data; },
};
