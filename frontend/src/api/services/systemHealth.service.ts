import apiClient from '../index';

export type HealthState = 'HEALTHY' | 'DEGRADED' | 'UNAVAILABLE' | 'UNKNOWN';
export interface Probe { ok: boolean; status_code: number | null; duration_ms: number | null; error: string | null; probed_at?: string; cached?: boolean; probe_age_s?: number; [k: string]: unknown }
export interface Feed {
  last_run_utc: string | null; last_run_ok: boolean | null; last_success_utc: string | null; last_failure_utc: string | null; last_error: string | null;
  last_success: { source: string; fetched: number; inserted: number; duplicates: number } | null; runs_24h: number; failures_24h: number;
}
export interface Component { status: HealthState; detail: string; [k: string]: unknown }
export interface FirmsComponent extends Component {
  probe: Probe & { quota?: { limit: number; used: number; interval: string } }; configured_sources: string[]; feed: Feed; feed_age_minutes: number | null;
  latest_acquisition_utc: string | null; latest_ingested_utc: string | null; observations_by_source: { source: string; detections: number; latest_acquisition_utc: string | null }[];
  recent_observations: { acquired_utc: string; latitude: number; longitude: number; source: string; satellite: string | null; instrument: string | null; confidence: string | null; frp_mw: number | null; daynight: string | null }[];
  note: string;
}
export interface WeatherComponent extends Component { probe: Probe & { sample?: { time_utc: string; temperature_c: number } | null }; feed: Feed; feed_age_minutes: number | null }
export interface OllamaComponent extends Component {
  model: string; base_url_is_local: boolean; probe: Probe & { model_installed?: boolean; models_installed?: number };
  inference: { last_success_utc: string | null; last_success_ms: number | null; last_failure_utc: string | null; last_failure_reason: string | null; successes: number; failures: number };
  note: string;
}
export interface TaskRow { task: string; status: HealthState; last_execution_utc: string | null; last_success_utc: string | null; failures_24h: number | null; runs_24h: number | null; expected_every_hours: number; next_scheduled_utc: string | null; scheduler: string }
export interface HealthDashboard {
  overall: HealthState; generated_at_utc: string; duration_ms: number; probe_ttl_seconds: number;
  components: { application: Component; database: Component; authentication: Component; ml_inference: Component; blackout: Component;
    nasa_firms: FirmsComponent; open_meteo: WeatherComponent; ollama: OllamaComponent; backups: Component };
  tasks: TaskRow[]; history: { at: string; overall: HealthState; components: Record<string, HealthState> }[]; history_note: string; rules: Record<HealthState, string>;
}
export const systemHealthService = {
  async get(refresh = false): Promise<HealthDashboard> { return (await apiClient.get('/system/health-dashboard', { params: refresh ? { refresh: true } : undefined, timeout: 30000 })).data; },
};
