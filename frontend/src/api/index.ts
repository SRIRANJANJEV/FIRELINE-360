// Central API client. In development Vite proxies /api to the native backend (127.0.0.1:8000).
//
// Authentication: the short-lived access token is kept in memory only (never in localStorage). The refresh token lives
// in an httpOnly, SameSite=Strict cookie set by the backend, so page scripts cannot read it. On a 401 the client tries
// one silent refresh, then retries the request once; if that fails the app returns to the login screen.
import axios, { AxiosError, AxiosInstance, InternalAxiosRequestConfig } from 'axios';

const apiClient: AxiosInstance = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL || '/api',
  timeout: 45000,
  headers: { 'Content-Type': 'application/json' },
  withCredentials: true,
});

let accessToken: string | null = null;
let onSessionLost: (() => void) | null = null;
let refreshing: Promise<string | null> | null = null;
/** Why the last silent refresh failed: 'network' (server unreachable) or 'auth' (no/expired session). */
export let lastRefreshFailure: 'network' | 'auth' | null = null;

export function setAccessToken(token: string | null) { accessToken = token; }
export function getAccessToken() { return accessToken; }
export function setSessionLostHandler(fn: (() => void) | null) { onSessionLost = fn; }

/** Exchange the refresh cookie for a new access token. Shared by concurrent callers. */
export function refreshAccessToken(): Promise<string | null> {
  if (!refreshing) {
    refreshing = axios
      .post(`${apiClient.defaults.baseURL}/auth/refresh`, null, { withCredentials: true, timeout: 15000 })
      .then((r) => { accessToken = r.data.access_token; lastRefreshFailure = null; return accessToken; })
      .catch((e: AxiosError) => { accessToken = null; lastRefreshFailure = e.response && e.response.status < 500 ? 'auth' : 'network'; return null; })
      .finally(() => { refreshing = null; });
  }
  return refreshing;
}

apiClient.interceptors.request.use((cfg) => {
  if (accessToken) cfg.headers.set('Authorization', `Bearer ${accessToken}`);
  return cfg;
});

const NO_RETRY = ['/auth/login', '/auth/refresh', '/auth/activate', '/auth/reset', '/auth/register', '/auth/forgot'];

apiClient.interceptors.response.use(undefined, async (error: AxiosError) => {
  const cfg = error.config as (InternalAxiosRequestConfig & { _retried?: boolean }) | undefined;
  if (error.response?.status === 401 && cfg && !cfg._retried && !NO_RETRY.some((p) => cfg.url?.includes(p))) {
    cfg._retried = true;
    const t = await refreshAccessToken();
    if (t) {
      cfg.headers.set('Authorization', `Bearer ${t}`);
      return apiClient.request(cfg);
    }
    onSessionLost?.();
  }
  return Promise.reject(error);
});

const STATUS_TEXT: Record<number, string> = {
  400: 'The request was not accepted',
  401: 'Your session has expired. Sign in again',
  403: 'Your role does not have permission for this action',
  404: 'Not found, or not visible to your organisation',
  408: 'The server took too long to respond',
  409: 'This record was changed by someone else. Reload and try again',
  413: 'The request is too large',
  422: 'Some values are not valid',
  429: 'Too many requests. Wait a minute and try again',
  502: 'The server cannot be reached through the proxy',
  503: 'The service is temporarily unavailable',
  504: 'The server did not respond in time',
};

/** Human-readable message for any API error. Uses FastAPI's `detail` when it is a readable message and appends the
 *  server request ID for 5xx errors so support can find the log entry. Never includes stack traces. */
export function errorMessage(err: unknown): string {
  const e = err as AxiosError<{ detail?: unknown; request_id?: string }>;
  if (e?.response) {
    const status = e.response.status;
    const detail = e.response.data?.detail;
    if (Array.isArray(detail)) {
      return `${STATUS_TEXT[422]}: ${detail.map((d: { loc?: unknown[]; msg?: string }) => `${(d.loc ?? []).slice(-1)[0] ?? ''} ${d.msg ?? ''}`.trim()).join('; ')}`;
    }
    const base = STATUS_TEXT[status] ?? (status >= 500 ? 'The server had a problem' : `Request failed (HTTP ${status})`);
    const text = typeof detail === 'string' && detail && detail !== 'Internal server error' ? detail : '';
    const rid = e.response.data?.request_id ?? e.response.headers?.['x-request-id'];
    const ref = status >= 500 && rid ? ` (reference ${String(rid).slice(0, 12)})` : '';
    return `${text && status < 500 ? text : base}${text && status >= 500 ? `: ${text}` : ''}${ref}`;
  }
  if (e?.code === 'ECONNABORTED') return 'The request timed out. Check the connection and retry';
  if (e?.request) return 'The server cannot be reached. Check your connection or the service status';
  return String((err as Error)?.message ?? err);
}

/** Download an authenticated file (anchors cannot send the bearer token). */
export async function downloadFile(path: string, filename: string, params?: Record<string, unknown>) {
  const r = await apiClient.get(path, { params, responseType: 'blob' });
  const url = URL.createObjectURL(r.data as Blob);
  const a = document.createElement('a');
  a.href = url; a.download = filename; a.click();
  URL.revokeObjectURL(url);
}

export default apiClient;
