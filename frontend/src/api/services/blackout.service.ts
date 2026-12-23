import apiClient from '../index';

export type Target = 'burning_now' | 'affected_now' | 'new_affected_3' | 'new_affected_6';
export const TARGETS: Target[] = ['burning_now', 'affected_now', 'new_affected_3', 'new_affected_6'];
export type Version = 'v1' | 'v2';

export interface BlackoutMetrics {
  n: number; positives: number; base_rate: number; pr_auc: number | null; roc_auc: number | null; brier?: number | null;
  precision: number; recall: number; f1: number; threshold: number; tp: number; fp: number; fn: number; tn: number;
}

export interface VersionComparison {
  targets: Record<Target, {
    v1_forward_pr_auc: Record<string, number>; v2_forward_pr_auc: Record<string, number>; v1_mean: number; v2_mean: number;
    base_rate: Record<string, number>; v2_pooled_at_forward_thresholds: { precision: number; recall: number; f1: number; brier: number };
    v2_seed_stability_max_abs_diff: number;
  }>;
  decision: { rule: string; v1_mean: number; v2_mean: number; affected_now_delta: number; adopt_v2: boolean; caveat: string };
  v2_config: Record<string, number>;
}

export interface BlackoutStatus {
  available: boolean;
  reason?: string;
  primary_version?: Version;
  version_labels?: Record<Version, string>;
  comparison?: VersionComparison | null;
  generated_at_utc?: string;
  validation?: string;
  training_population?: string;
  blind_note?: string;
  transition_model?: { validation: string; selection: { chosen: string }; per_model_mean: Record<string, { pr_auc: number; roc_auc: number; brier: number }> };
  targets?: Record<Target, {
    stage: number; chosen: string;
    forward: Record<string, { pr_auc: number; roc_auc: number; f1: number; base_rate: number }>;
    spatial: Record<string, { pr_auc: number; roc_auc: number; f1: number; base_rate: number }>;
    final: { threshold: number; forward_oof_calibrated_metrics: BlackoutMetrics };
  }>;
}

export interface ScenarioInfo {
  scenario_id: string; split: string; has_labels: boolean; initial_ignition_cell: string;
  checkpoints: { cutoff_step: number; cutoff_minute: number; prediction_available: boolean }[];
}

export interface WindHistoryPoint { event_step: number; wind_from_deg: number; wind_ms_median: number | null; n_packets: number }

export interface SourceStat {
  available: number; valid: number; mean_quality: number | null; mean_latency: number | null; last_event_step: number | null;
  sensor_type?: string; description?: string;
}

export interface StationWind {
  station_id: string; x_m: number; y_m: number; u: number; v: number; wind_ms: number; wind_from: number; age_steps: number | null; direction_fallback: boolean;
}

export interface Spread {
  label: string; ignition_rc: [number, number]; affected_centroid_rc: [number, number] | null; new6_centroid_rc: [number, number] | null;
  bearing_ignition_to_affected: number | null; bearing_affected_to_new6: number | null;
  truth_affected_centroid_rc?: [number, number] | null; truth_bearing_ignition_to_affected?: number | null;
}

export interface Assignment {
  unit_id: string; status: string; target_cells?: string[]; anchor_cell?: string; travel_min?: number;
  arrival_minute?: number; available_again_minute?: number; predicted_risk_covered?: number; available_at_min?: number; location?: string;
}

export interface CheckpointData {
  scenario_id: string; cutoff_step: number; cutoff_minute: number; grid_size: number; version: Version; version_label: string;
  observed: { label: string; max_reading_last6: number[]; hot_ever: number[]; cells_observed_last6: number; cells_hot_ever: number };
  wind_field: { label: string; stations: StationWind[] };
  spread?: Spread;
  meta: {
    weather: { latest_event_step: number | null; wind_from_now: number | null; wind_from_12_steps_earlier: number | null; wind_shift_12: number | null;
      wind_ms_now: number | null; wind_ms_change_12: number | null; stations_reporting: number; packets_available: number; mean_latency_steps: number | null;
      history: WindHistoryPoint[] };
    thermal_available_packets: number; thermal_valid_packets: number; thermal_cells_observed_last6: number;
    by_source: Record<string, SourceStat>;
  } | null;
  prediction: { type: string; burnable: number[]; probability: Record<Target, number[]>; binary: Record<Target, number[]>; counts: Record<Target, number> } | null;
  prediction_unavailable_reason?: string;
  ground_truth: ({ label: string; counts: Record<Target, number> } & Record<Target, number[]>) | null;
  checkpoint_metrics?: Record<Target, BlackoutMetrics | null>;
  resources?: { method: string; disclaimer: string; plan: { cutoff_minute: number; candidate_cells: number; min_probability: number; assignments: Assignment[] } | null;
    units: { unit_id: string; start_cell: string; speed_m_per_min: number; capacity_cells: number; cooldown_min: number }[] };
}

export interface PolicyResult {
  policy: string; predicted_risk_covered: number; high_risk_cells_total: number; high_risk_cells_uncovered: number;
  total_travel_km: number; utilisation: number | null; deployments: number; mean_arrival_min: number | null; burned_area_and_containment: string;
  assignment_conflicts_in_final_plan?: number; conflicts_resolved_during_planning?: number;
}

export interface Benchmark {
  note: string; version: Version; results: Record<string, Record<string, PolicyResult>>; travel_penalty_note?: string;
  recommendations: Record<string, {
    coverage_gain_pct_global_vs_nearest: number | null; travel_ratio_global_vs_nearest: number | null; guidance: string;
    balanced_policy?: { policy: string; coverage_vs_nearest_pct: number; coverage_share_of_global_pct: number; travel_share_of_global_pct: number };
  }>;
  what_if: { label: string; protocol: string; by_scenario: Record<string, {
    expected_new6_no_intervention_total: number; expected_cells_spared: Record<string, Record<string, number>> }> } | null;
}

export interface Analysis {
  available: Record<string, boolean>;
  robustness: { by_sector: Record<Version, Record<Target, Record<string, { recall: number; precision: number; positives: number }>>> } | null;
  physics_v2: { diagnostic_mean_over_30_66: Record<string, Record<Target, number>>; sectors: string[] } | null;
}

const vp = (v?: Version) => ({ params: v ? { version: v } : {} });

export const blackoutService = {
  async benchmark(v?: Version): Promise<Benchmark> { return (await apiClient.get('/blackout/benchmark', vp(v))).data; },
  async analysis(): Promise<Analysis> { return (await apiClient.get('/blackout/analysis')).data; },
  async status(): Promise<BlackoutStatus> { return (await apiClient.get('/blackout/status')).data; },
  async scenarios(): Promise<{ scenarios: ScenarioInfo[] }> { return (await apiClient.get('/blackout/scenarios')).data; },
  async checkpoint(s: string, c: number, v?: Version): Promise<CheckpointData> { return (await apiClient.get(`/blackout/${s}/${c}`, vp(v))).data; },
};
