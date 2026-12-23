import apiClient from '../index';
import { DashboardSummary, ReportSummary, SourceStatus } from '../interfaces';

export interface EngineInfo {
  key: string; name: string; domain?: string; status: string; model_version?: string | null; quantities?: string[];
  validation?: string; limitations?: string[]; api?: string[]; error?: string;
}
export interface PlatformInfo {
  product: string; platform_version: string; architecture: string; time_convention: string;
  auth: { enabled: boolean; note: string }; writes_enabled: boolean;
  schema: { applied: number[]; latest: number; up_to_date: boolean; migrations: { version: number; name: string }[] };
  engines: EngineInfo[]; disclaimer: string;
}
export type IncidentStatus = 'draft' | 'reported' | 'under_investigation' | 'confirmed' | 'active_response' | 'monitoring' | 'resolved' | 'archived';
export const STATUS_LABEL: Record<IncidentStatus, string> = {
  draft: 'Draft', reported: 'Reported', under_investigation: 'Under investigation', confirmed: 'Confirmed', active_response: 'Active response',
  monitoring: 'Monitoring', resolved: 'Resolved', archived: 'Archived',
};
export interface Incident {
  id: number; public_id: string | null; organisation_id: number; title: string; status: IncidentStatus; severity: string;
  latitude: number | null; longitude: number | null; location_name: string | null; observation_time: string | null; description: string | null;
  source: string; source_ref: string | null; created_by: string; created_by_user_id: number | null; responsible_user_id: number | null;
  confirmed_by_user_id: number | null; confirmed_at: string | null; created_at: string; updated_at: string;
  verification_status: VerificationStatus; verification_by_user_id: number | null; verification_at: string | null; verification_basis: string | null;
}
export type VerificationStatus = 'unreviewed' | 'under_review' | 'field_verified' | 'not_verified';
export const VERIFICATION_LABEL: Record<VerificationStatus, string> = {
  unreviewed: 'Unreviewed', under_review: 'Under review', field_verified: 'Field verified', not_verified: 'Not verified',
};
export interface IncidentEvent { id: number; kind: string; from_status: string | null; to_status: string | null; note: string | null; actor: string; actor_user_id: number | null; created_at: string }
export interface Evidence { id: number; kind: string; reference: string; description: string | null; observed_at: string | null; added_by_user_id: number; created_at: string }
export interface IncidentDetail {
  incident: Incident; responsible_name: string | null; confirmed_by_name: string | null; events: IncidentEvent[]; evidence: Evidence[];
  allowed_transitions: IncidentStatus[]; can: Record<string, boolean>;
  allowed_verification: VerificationStatus[]; verification_by_name: string | null;
}
export interface IncidentCreate {
  title: string; status: 'draft' | 'reported'; severity: string; latitude?: number | null; longitude?: number | null; location_name?: string;
  observation_time?: string | null; description?: string; source: string; source_ref?: string;
}

export const platformService = {
  // ---- existing (unchanged) ----
  async health(): Promise<{ status: string; database: boolean; timestamp: string }> {
    return (await apiClient.get('/health', { timeout: 5000 })).data;
  },
  async sources(): Promise<SourceStatus> {
    return (await apiClient.get('/status/sources')).data;
  },
  async dashboard(): Promise<DashboardSummary> {
    return (await apiClient.get('/dashboard/summary')).data;
  },
  async report(days = 7): Promise<ReportSummary> {
    return (await apiClient.get('/reports/summary', { params: { days } })).data;
  },
  reportCsvUrl(days = 7): string {
    return `${apiClient.defaults.baseURL}/reports/fires.csv?days=${days}`;
  },
  // ---- platform layer ----
  async info(): Promise<PlatformInfo> { return (await apiClient.get('/platform/info')).data; },
  async incidents(params?: { status?: string; q?: string }): Promise<Incident[]> { return (await apiClient.get('/incidents', { params })).data; },
  async incident(id: number): Promise<IncidentDetail> { return (await apiClient.get(`/incidents/${id}`)).data; },
  async createIncident(body: IncidentCreate): Promise<Incident> { return (await apiClient.post('/incidents', body)).data; },
  async setIncidentStatus(id: number, status: IncidentStatus, note?: string): Promise<Incident> {
    return (await apiClient.post(`/incidents/${id}/status`, { status, note })).data;
  },
  async setVerification(id: number, status: VerificationStatus, note?: string, expected_status?: VerificationStatus): Promise<Incident> {
    return (await apiClient.post(`/incidents/${id}/verification`, { status, note, expected_status })).data;
  },
  async addIncidentNote(id: number, note: string, kind: 'note' | 'field_observation' = 'note'): Promise<IncidentEvent> {
    return (await apiClient.post(`/incidents/${id}/notes`, { note, kind })).data;
  },
  async addEvidence(id: number, body: { kind: string; reference: string; description?: string }): Promise<Evidence> {
    return (await apiClient.post(`/incidents/${id}/evidence`, body)).data;
  },
  async assign(id: number, responsible_user_id: number | null): Promise<Incident> {
    return (await apiClient.post(`/incidents/${id}/assign`, { responsible_user_id })).data;
  },
  async recordResource(id: number, body: { resource: string; action: string; note?: string }): Promise<IncidentEvent> {
    return (await apiClient.post(`/incidents/${id}/resources`, body)).data;
  },
};

export interface ReadinessCheck { status: 'ok' | 'warn' | 'fail'; critical: boolean; detail?: string }
export interface IngestionState { last_success_utc: string | null; last_attempt_utc: string | null; last_attempt_ok: boolean | null; last_error: string | null }
export interface SystemStatus {
  ready: boolean; version: string; release_channel: string; started_at: string; uptime_seconds: number;
  runtime: { python: string; os: string; database_backend: string; workers: number };
  schema: { applied: number; latest: number }; checks: Record<string, ReadinessCheck>;
  ingestion: { firms: IngestionState; weather: IngestionState }; timestamp: string;
  backups?: { ok: boolean; error?: string; max_age_hours: number; files: number; verified: number; note: string; backup_dir?: string;
    latest_verified: null | { created_at: string; age_hours: number; schema_version: number | null; label: string | null; file?: string } };
  security?: { api_docs_exposed: boolean; hsts_enabled: boolean; auth_cookie_secure: boolean; self_registration: boolean; engine_reads_public: boolean;
    rate_limit_per_minute: number; password_hash_cost_n: number; log_format: string; allowed_origins: string[]; backup_signing?: boolean;
    file_permissions?: { ok: boolean; remediation: string | null; items: { path: string; checked: boolean; ok?: boolean; mode?: string; broad_access?: { principal: string; write: boolean }[] }[] } };
}
export const systemService = {
  async status(): Promise<SystemStatus> { return (await apiClient.get('/system/status', { timeout: 15000 })).data; },
};
