import apiClient from '../index';

export interface FirmsHealth {
  configured: boolean;
  map_key_present: boolean;
  live_sources: string[];
  cache_ttl_seconds: number;
  timeout_seconds: number;
  default_bbox: string;
  available_sources: string[];
}

export interface FirmsMonitorRequest {
  source: string;
  bbox?: string;
  day_range: number;
  start_date?: string;
}

export interface FirmsMonitorResponse {
  source: string;
  source_label: string;
  ok: boolean;
  error?: string;
  status?: number;
  duration_ms?: number;
  from_cache: boolean;
  fetched_at: string;
  detections_count: number;
  rows_skipped: number;
  latest_observation?: string;
  detections: FirmsDetection[];
  diagnostics: {
    retryable: boolean;
    retry_after_seconds?: number;
  };
}

export interface FirmsDetection {
  latitude: number;
  longitude: number;
  brightness_temperature: number | null;
  frp: number | null;
  acquisition_date: string;
  acquisition_time: string;
  acquisition_datetime: string;
  satellite: string | null;
  instrument: string | null;
  confidence_raw: string;
  confidence_level: string | null;
  confidence_numeric: number | null;
  daynight: string | null;
  version: string | null;
}

export const firmsMonitorService = {
  // The API wraps payloads in the standard /api/intel envelope ({ data, kind, provenance, ... }); unwrap here so the page
  // works with the payload directly.
  async health(): Promise<FirmsHealth> {
    return (await apiClient.get('/intel/firms/health')).data.data;
  },

  async fetch(request: FirmsMonitorRequest): Promise<FirmsMonitorResponse> {
    return (await apiClient.post('/intel/firms/fetch', request)).data.data;
  },
};
