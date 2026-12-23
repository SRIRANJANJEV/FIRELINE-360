import apiClient from '../index';

export type Role = 'super_admin' | 'org_admin' | 'analyst' | 'field_operator' | 'observer';
export const ROLE_LABEL: Record<Role, string> = {
  super_admin: 'Super admin', org_admin: 'Organisation admin', analyst: 'Analyst', field_operator: 'Field operator', observer: 'Observer',
};

export interface Org {
  id: number; slug: string; name: string; kind: string; status: string | null; contact_email: string | null; region: string | null;
  settings_json: string | null; created_at: string; updated_at: string | null;
}
export interface UserRow {
  id: number; organisation_id: number; email: string; display_name: string; role: Role; status: string | null; job_title: string | null;
  phone: string | null; last_login_at: string | null; locked_until: string | null; created_at: string;
}
export interface Me extends UserRow { permissions: string[]; organisation: Org | null; session?: { id: number; access_expires_at: string } }
export interface AuditRow {
  id: number; at: string; actor: string; actor_user_id: number | null; organisation_id: number | null; action: string; entity: string;
  entity_id: string | null; outcome: string | null; ip: string | null; request_id: string | null; detail: string | null;
}
export interface SessionRow {
  id: number; created_at: string; last_used_at: string | null; access_expires_at: string; refresh_expires_at: string; revoked_at: string | null;
  revoked_reason: string | null; ip: string | null; user_agent: string | null;
}
export interface RoleMatrix { roles: { key: Role; label: string; rank: number }[]; permissions: Record<string, string>; grants: Record<Role, string[]> }

export const identityService = {
  async login(email: string, password: string): Promise<{ access_token: string; user: Me }> {
    return (await apiClient.post('/auth/login', { email, password })).data;
  },
  async logout() { await apiClient.post('/auth/logout'); },
  async me(): Promise<Me> { return (await apiClient.get('/auth/me')).data; },
  async updateProfile(body: { display_name?: string; job_title?: string; phone?: string }): Promise<Me> {
    return (await apiClient.post('/auth/me/profile', body)).data;
  },
  async changePassword(current_password: string, new_password: string) {
    return (await apiClient.post('/auth/me/password', { current_password, new_password })).data;
  },
  async sessions(): Promise<SessionRow[]> { return (await apiClient.get('/auth/me/sessions')).data; },
  async revokeSession(id: number) { await apiClient.post(`/auth/me/sessions/${id}/revoke`); },
  async redeem(kind: 'activate' | 'reset', token: string, password: string) {
    return (await apiClient.post(`/auth/${kind}`, { token, password })).data;
  },
  async forgot(email: string): Promise<{ message: string }> { return (await apiClient.post('/auth/forgot', { email })).data; },

  async orgs(): Promise<Org[]> { return (await apiClient.get('/orgs')).data; },
  async org(id: number): Promise<Org & { settings: Record<string, unknown>; user_counts: Record<string, number> }> {
    return (await apiClient.get(`/orgs/${id}`)).data;
  },
  async createOrg(body: { slug: string; name: string; kind: string; contact_email?: string; region?: string }): Promise<Org> {
    return (await apiClient.post('/orgs', body)).data;
  },
  async updateOrg(id: number, body: { name?: string; contact_email?: string; region?: string; settings?: Record<string, unknown> }): Promise<Org> {
    return (await apiClient.post(`/orgs/${id}`, body)).data;
  },
  async setOrgStatus(id: number, status: 'active' | 'suspended'): Promise<Org> { return (await apiClient.post(`/orgs/${id}/status`, { status })).data; },

  async users(params?: { q?: string; status?: string; organisation_id?: number }): Promise<UserRow[]> {
    return (await apiClient.get('/users', { params })).data;
  },
  async user(id: number): Promise<{ user: UserRow; permissions: string[]; active_sessions: number; activity: AuditRow[] }> {
    return (await apiClient.get(`/users/${id}`)).data;
  },
  async createUser(body: { email: string; display_name: string; role: Role; job_title?: string; organisation_id?: number }):
    Promise<{ user: UserRow; activation_token: string; activation_expires_hours: number; note: string }> {
    return (await apiClient.post('/users', body)).data;
  },
  async setRole(id: number, role: Role): Promise<UserRow> { return (await apiClient.post(`/users/${id}/role`, { role })).data; },
  async setUserStatus(id: number, status: 'active' | 'deactivated'): Promise<UserRow> { return (await apiClient.post(`/users/${id}/status`, { status })).data; },
  async resetToken(id: number): Promise<{ purpose: string; token: string; expires_hours: number; path: string; note: string }> {
    return (await apiClient.post(`/users/${id}/reset-token`)).data;
  },

  async roles(): Promise<RoleMatrix> { return (await apiClient.get('/roles')).data; },
  async audit(params?: { entity?: string; action?: string; limit?: number }): Promise<AuditRow[]> { return (await apiClient.get('/audit', { params })).data; },
  async verifyAudit(): Promise<{ valid: boolean; checked: number; first_invalid_id: number | null }> { return (await apiClient.get('/audit/verify')).data; },
};
