import apiClient, { downloadFile } from '../index';

export type ResourceStatus = 'available' | 'assigned' | 'en_route' | 'on_scene' | 'out_of_service';
export interface Assignment {
  id: number; resource_id: number; incident_id: number; status: 'assigned' | 'en_route' | 'on_scene' | 'released' | 'cancelled'; decision: string;
  assigned_by_user_id: number; recommendation: Record<string, unknown> | null; note: string | null; created_at: string; updated_at: string | null;
  closed_at: string | null; incident_public_id?: string | null; incident_title?: string | null; resource_name?: string | null;
}
export interface Resource {
  id: number; organisation_id: number; name: string; kind: string; call_sign: string | null; status: ResourceStatus; capacity_value: number | null;
  capacity_unit: string | null; speed_kmh: number | null; latitude: number | null; longitude: number | null; location_updated_at: string | null;
  location_source: string | null; home_base: string | null; notes: string | null; updated_at: string | null; open_assignment: Assignment | null;
  assignment_history?: Assignment[];
}
export interface Recommendation {
  kind: 'recommendation'; decision_required: true; incident_id: number; method?: string; reason?: string; limitations?: string[];
  candidates: { resource_id: number; name: string; kind: string; capacity?: string | null; distance_km: number | null; travel_minutes_estimate: number | null;
    location_age_minutes?: number | null; note?: string }[];
}
export interface AlertItem {
  id: number; type: string; severity: 'info' | 'advisory' | 'warning' | 'critical'; source: string; title: string; message: string | null;
  verification: string; organisation_id: number | null; incident_id: number | null; related_ref: unknown; occurrences: number;
  first_seen_at: string; last_seen_at: string; read_at: string | null; acknowledged_at: string | null; ack_note: string | null;
}
export interface ReportType { type: string; label: string; permission: string; needs: string | null; allowed: boolean }

export const opsService = {
  async resources(): Promise<Resource[]> { return (await apiClient.get('/resources')).data; },
  async resource(id: number): Promise<Resource> { return (await apiClient.get(`/resources/${id}`)).data; },
  async createResource(body: Partial<Resource>): Promise<Resource> { return (await apiClient.post('/resources', body)).data; },
  async updateResource(id: number, body: Record<string, unknown>): Promise<Resource> { return (await apiClient.post(`/resources/${id}`, body)).data; },
  async recommendations(incidentId: number): Promise<Recommendation> { return (await apiClient.get(`/incidents/${incidentId}/resource-recommendations`)).data; },
  async incidentAssignments(incidentId: number): Promise<Assignment[]> { return (await apiClient.get(`/incidents/${incidentId}/assignments`)).data; },
  async assign(incidentId: number, resource_id: number, note?: string, recommendation?: Record<string, unknown>): Promise<Assignment> {
    return (await apiClient.post(`/incidents/${incidentId}/assignments`, { resource_id, note, recommendation })).data;
  },
  async assignmentStatus(id: number, status: string, note?: string): Promise<Assignment> {
    return (await apiClient.post(`/assignments/${id}/status`, { status, note })).data;
  },
  async assignments(openOnly = false): Promise<Assignment[]> { return (await apiClient.get('/assignments', { params: { open_only: openOnly } })).data; },
  async alerts(params?: { unread_only?: boolean; type?: string; limit?: number }): Promise<{ alerts: AlertItem[]; unread: number; note: string }> {
    return (await apiClient.get('/alerts', { params })).data;
  },
  async readAlert(id: number) { return (await apiClient.post(`/alerts/${id}/read`)).data; },
  async ackAlert(id: number, note?: string) { return (await apiClient.post(`/alerts/${id}/acknowledge`, { note })).data; },
  async readAll() { return (await apiClient.post('/alerts/read-all')).data; },
  async refreshAlerts() { return (await apiClient.post('/alerts/refresh')).data; },
  async prefs(): Promise<{ min_severity: string; muted_types: string[]; types: string[]; severities: string[] }> { return (await apiClient.get('/alerts/preferences')).data; },
  async setPrefs(min_severity: string, muted_types: string[]) { return (await apiClient.post('/alerts/preferences', { min_severity, muted_types })).data; },
  async reportCatalog(): Promise<ReportType[]> { return (await apiClient.get('/reports/catalog')).data; },
  async downloadReport(type: string, format: 'json' | 'csv' | 'html', params: Record<string, unknown>) {
    return downloadFile(`/reports/generate/${type}`, `fireline360_${type}_${new Date().toISOString().slice(0, 19).replace(/[:T]/g, '')}.${format}`, { ...params, format });
  },
};
