// Types mirror backend responses (backend/app/api/routes/*). Times are UTC ISO strings.

export type ConfidenceLevel = 'low' | 'nominal' | 'high';

export interface FireDetection {
  id: number;
  latitude: number;
  longitude: number;
  detection_time: string;
  source: string;
  satellite: string | null;
  instrument: string | null;
  satellite_source: string;
  confidence: number | null;
  confidence_raw: string | null;
  confidence_level: ConfidenceLevel | null;
  brightness_temperature: number | null; // Kelvin
  frp: number | null; // MW
  daynight: string | null;
  version: string | null;
  description: string | null;
  ingested_at: string | null;
}

export interface SourceIngestion {
  source: string;
  ok: boolean;
  error: string | null;
  fetched: number;
  inserted: number;
  duplicates: number;
  from_cache: boolean;
  fetched_at: string;
}

export interface IngestionSummary {
  configured: boolean;
  error?: string;
  day_range?: number;
  bbox?: string;
  sources: SourceIngestion[];
  all_ok?: boolean;
  inserted?: number;
}

export interface Provenance {
  source: string;
  official_url: string;
  data_type: string;
  validation_status?: string;
  absence_note?: string;
}

export interface LiveFiresResponse {
  ingestion: IngestionSummary;
  detections: FireDetection[];
  provenance: Provenance;
}

export interface IngestionState {
  last_success_utc: string | null;
  last_attempt_utc: string | null;
  last_attempt_ok: boolean | null;
  last_error: string | null;
}

export interface FireStats {
  period_days: number;
  total_detections: number;
  daily: { date: string; count: number }[];
  by_source: Record<string, number>;
  by_confidence_level: Record<string, number>;
  by_daynight: Record<string, number>;
  frp_mw: { sum: number; max: number | null; mean: number | null };
  first_detection_utc: string | null;
  last_detection_utc: string | null;
  ingestion: IngestionState;
  note: string;
}

export interface CurrentWeather {
  latitude: number;
  longitude: number;
  timestamp: string;
  temperature: number | null;
  humidity: number | null;
  wind_speed: number | null;
  wind_direction: number | null;
  precipitation: number | null;
  description: string | null;
  source: string;
}

export interface HourlyPoint {
  time: string;
  temperature: number | null;
  humidity: number | null;
  wind_speed: number | null;
  wind_direction: number | null;
  precipitation: number | null;
  precipitation_probability: number | null;
  description: string | null;
}

export interface ForecastResponse {
  latitude: number;
  longitude: number;
  source: string;
  hourly: HourlyPoint[];
}

export interface WeatherRecord {
  id: number;
  latitude: number;
  longitude: number;
  timestamp: string;
  temperature: number | null;
  humidity: number | null;
  wind_speed: number | null;
  wind_direction: number | null;
  precipitation: number | null;
  description: string | null;
}

export interface HeuristicAssessment {
  assessment_type: 'heuristic';
  available: boolean;
  risk_level: string | null;
  risk_score: number | null;
  contributing_factors?: string[];
  reason?: string;
  method: string;
}

export interface Metrics {
  n: number;
  positives: number;
  base_rate: number;
  pr_auc: number;
  roc_auc: number | null;
  brier: number;
  threshold: number;
  precision: number;
  recall: number;
  f1: number;
  confusion_matrix: { tn: number; fp: number; fn: number; tp: number };
}

export interface ModelStatus {
  model_loaded: boolean;
  validated: boolean;
  model_name: string | null;
  model_version: string | null;
  model_family?: string | null;
  trained_at_utc: string | null;
  quantity_label?: string;
  selection_protocol?: string | null;
  decision_threshold_method?: string | null;
  target: string | null;
  decision_threshold: number | null;
  test_metrics: Metrics | null;
  climatology_test_metrics: Metrics | null;
  known_limitations: string[];
  prediction_mode: string;
  reason_unavailable: string | null;
}

export interface RiskOverview {
  assessment_timestamp: string;
  location: { latitude: number; longitude: number; region: string };
  weather: (CurrentWeather & { age_minutes: number }) | { available: false; error: string };
  heuristic_assessment: HeuristicAssessment;
  ml_status: ModelStatus;
  satellite_detections_48h: { stored_count: number; high_confidence: number; note: string };
}

export interface MlCellPrediction { date: string; probability: number | null; above_threshold?: boolean; note?: string }

export interface MlForecast {
  available: boolean;
  reason?: string;
  generated_at_utc?: string;
  threshold?: number;
  interpretation?: string;
  quantity_label?: string;
  weather_source?: string;
  model: ModelStatus;
  cells: {
    cell_id: string;
    lat_center: number;
    lon_center: number;
    bounds: { south: number; west: number; north: number; east: number };
    predictions: MlCellPrediction[];
    error?: string;
  }[];
}

export interface DashboardSummary {
  generated_at_utc: string;
  region: { name: string; bbox: string };
  detections: {
    total_stored: number;
    last_24h: number;
    last_7d: number;
    last_24h_by_confidence: Record<string, number>;
    latest_detection_utc: string | null;
    note: string;
  };
  latest_weather: (WeatherRecord & { age_minutes: number; source: string }) | null;
  heuristic_assessment: HeuristicAssessment;
  ml_status: ModelStatus;
  ingestion: { firms: IngestionState; weather: IngestionState };
  firms_configured: boolean;
}

export interface ChatResponse {
  response: string;
  mode: 'ollama' | 'cloud_fallback' | 'data_only' | 'safety';
  model: string | null;
  ollama_unavailable_reason: string | null;
  disclaimer: string;
  timestamp: string;
}

export interface SourceStatus {
  firms: IngestionState & { configured: boolean; live_sources: string[] };
  weather: IngestionState & { provider: string };
  ollama: { base_url: string; model: string; reachable: boolean; model_installed: boolean };
  cloud_fallback: { enabled: boolean; provider: string };
  ml: ModelStatus;
}

export interface ReportSummary {
  report_generated_utc: string;
  period: { days: number; from_utc: string; to_utc: string };
  region: { name: string; bbox: string };
  satellite_detections: {
    count: number;
    by_day: Record<string, number>;
    by_source: Record<string, number>;
    by_confidence_level: Record<string, number>;
    top_frp: { id: number; detection_time_utc: string; latitude: number; longitude: number; frp_mw: number; confidence_level: string; source: string }[];
  };
  weather: {
    snapshots: number;
    temperature_range_c: [number, number] | null;
    humidity_range_pct: [number, number] | null;
    latest: { timestamp_utc: string; temperature: number; humidity: number; wind_speed: number; precipitation: number } | null;
  };
  current_heuristic_assessment: HeuristicAssessment;
  ml_status: ModelStatus;
  ingestion: { firms: IngestionState; weather: IngestionState };
  disclaimer: string;
}
