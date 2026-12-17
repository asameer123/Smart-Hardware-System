/* CRM API client — real backend only.
   Dev: Vite proxies /api → :8000. Built admin served from :8080 → API on :8000.
   Session keys are shared with the storefront on the same origin. */

export class ApiError extends Error {
  code: string;
  status: number;
  fields: Record<string, unknown>;
  constructor(message: string, opts: { code?: string; status?: number; fields?: Record<string, unknown> } = {}) {
    super(message);
    this.name = 'ApiError';
    this.code = opts.code ?? 'REQUEST_FAILED';
    this.status = opts.status ?? 0;
    this.fields = opts.fields ?? {};
  }
}

function resolveApiBase(): string {
  // Runtime override (e.g. E2E against an isolated backend) wins over build-time config.
  const runtimeOverride = typeof window !== 'undefined' ? (window as any).SMART_HARDWARE_API_BASE : '';
  if (runtimeOverride) return String(runtimeOverride).replace(/\/+$/, '');
  const override = (import.meta.env.VITE_API_BASE as string | undefined) ?? '';
  if (override) return override.replace(/\/+$/, '');
  if (typeof window !== 'undefined') {
    const { protocol, hostname, port } = window.location;
    if (port === '8080') return `${protocol}//${hostname}:8000/api/v1`;
    if (port === '5173') return '/api/v1'; // Vite dev proxy
  }
  return '/api/v1';
}

export const API_BASE = resolveApiBase();

const ACCESS_KEY = 'access_token';
const REFRESH_KEY = 'refresh_token';
const USER_KEY = 'sh_user';

export function getAccessToken(): string {
  return localStorage.getItem(ACCESS_KEY) ?? '';
}
export function getRefreshToken(): string {
  return localStorage.getItem(REFRESH_KEY) ?? '';
}
export function isLoggedIn(): boolean {
  return !!getAccessToken();
}

export interface SessionUser {
  id?: number;
  name?: string;
  email?: string;
  phone?: string;
  role?: string;
  is_crm_staff?: boolean;
  is_superuser?: boolean;
  [key: string]: unknown;
}

export function getStoredUser(): SessionUser {
  try {
    const parsed = JSON.parse(localStorage.getItem(USER_KEY) ?? '{}');
    if (parsed && typeof parsed === 'object') return parsed as SessionUser;
  } catch { /* ignore */ }
  return {};
}

export function setSession(data: { access?: string; refresh?: string; user?: SessionUser }): void {
  if (data.access) localStorage.setItem(ACCESS_KEY, data.access);
  if (data.refresh) localStorage.setItem(REFRESH_KEY, data.refresh);
  if (data.user) {
    const merged = { ...getStoredUser(), ...data.user };
    localStorage.setItem(USER_KEY, JSON.stringify(merged));
    localStorage.setItem('user_name', String(merged.name ?? ''));
    localStorage.setItem('user_email', String(merged.email ?? ''));
    localStorage.setItem('user_phone', String(merged.phone ?? ''));
    localStorage.setItem('user_role', String(merged.role ?? 'customer'));
  }
}

export function clearSession(): void {
  [ACCESS_KEY, REFRESH_KEY, USER_KEY, 'user_name', 'user_email', 'user_phone', 'user_role']
    .forEach((k) => localStorage.removeItem(k));
}

const AUTH_SKIP = ['/auth/login/', '/auth/refresh/', '/auth/logout/'];

function normalizePath(path: string): string {
  let clean = path.trim();
  if (!clean.startsWith('/')) clean = `/${clean}`;
  const [pathname, query] = clean.split('?');
  const withSlash = pathname.endsWith('/') ? pathname : `${pathname}/`;
  return query ? `${withSlash}?${query}` : withSlash;
}

export function buildQuery(params: Record<string, unknown> = {}): string {
  const search = new URLSearchParams();
  Object.entries(params).forEach(([key, value]) => {
    if (value === undefined || value === null || value === '') return;
    if (Array.isArray(value)) {
      if (value.length) search.set(key, value.join(','));
    } else {
      search.set(key, String(value));
    }
  });
  const qs = search.toString();
  return qs ? `?${qs}` : '';
}

async function parseError(response: Response): Promise<ApiError> {
  let data: any = null;
  try { data = await response.json(); } catch { data = null; }
  const envelope = data?.error;
  if (envelope) {
    return new ApiError(envelope.message ?? 'Request failed.', {
      code: envelope.code ?? 'REQUEST_FAILED',
      status: response.status,
      fields: envelope.fields ?? {},
    });
  }
  const message = typeof data?.detail === 'string' ? data.detail : 'Request failed.';
  return new ApiError(message, { code: response.status === 429 ? 'THROTTLED' : 'REQUEST_FAILED', status: response.status });
}

let refreshInFlight: Promise<string> | null = null;

async function refreshAccessToken(): Promise<string> {
  const refresh = getRefreshToken();
  if (!refresh) throw new ApiError('Your session has expired. Please sign in again.', { code: 'UNAUTHENTICATED', status: 401 });
  if (!refreshInFlight) {
    refreshInFlight = (async () => {
      let response: Response;
      try {
        response = await fetch(`${API_BASE}/auth/refresh/`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
          body: JSON.stringify({ refresh }),
        });
      } catch {
        throw new ApiError('Cannot reach the server.', { code: 'NETWORK_ERROR', status: 0 });
      }
      if (!response.ok) throw await parseError(response);
      const data = await response.json();
      setSession({ access: data.access, refresh: data.refresh ?? refresh });
      return data.access as string;
    })().finally(() => { refreshInFlight = null; });
  }
  return refreshInFlight;
}

export interface ApiFetchOptions {
  method?: string;
  body?: unknown;
  auth?: boolean;
  raw?: boolean;
  retryOnAuth?: boolean;
}

export async function apiFetch(path: string, options: ApiFetchOptions = {}): Promise<any> {
  const { method = 'GET', body, auth = true, raw = false, retryOnAuth = true } = options;
  const url = `${API_BASE}${normalizePath(path)}`;
  const isForm = typeof FormData !== 'undefined' && body instanceof FormData;
  const headers: Record<string, string> = { Accept: raw ? '*/*' : 'application/json' };
  if (body !== undefined && body !== null && !isForm) headers['Content-Type'] = 'application/json';
  if (auth) {
    const token = getAccessToken();
    if (token) headers.Authorization = `Bearer ${token}`;
  }
  const init: RequestInit = { method, headers };
  if (body !== undefined && body !== null) init.body = isForm ? (body as FormData) : JSON.stringify(body);

  let response: Response;
  try {
    response = await fetch(url, init);
  } catch {
    throw new ApiError('Cannot reach the server. Check your connection and try again.', { code: 'NETWORK_ERROR', status: 0 });
  }

  if (response.status === 401 && auth && retryOnAuth && !AUTH_SKIP.some((p) => path.startsWith(p))) {
    const hadSession = !!getAccessToken() || !!getRefreshToken();
    try {
      await refreshAccessToken();
      return apiFetch(path, { ...options, retryOnAuth: false });
    } catch {
      if (hadSession) clearSession();
      throw new ApiError('Your session has expired. Please sign in again.', { code: 'UNAUTHENTICATED', status: 401 });
    }
  }
  if (!response.ok) throw await parseError(response);
  if (response.status === 204) return null;
  if (raw) return response.text();
  const text = await response.text();
  if (!text) return null;
  try { return JSON.parse(text); } catch { return text; }
}

export interface Paginated<T = any> { count: number; next: string | null; previous: string | null; results: T[] }

export function extractResults(response: any): any[] {
  if (Array.isArray(response)) return response;
  if (response && Array.isArray(response.results)) return response.results;
  return [];
}

const api = {
  // Auth
  login: (email: string, password: string) => apiFetch('/auth/login/', { method: 'POST', auth: false, body: { email, password } })
    .then((d) => { setSession(d); return d; }),
  logout: async () => {
    try { await apiFetch('/auth/logout/', { method: 'POST', body: { refresh: getRefreshToken() } }); }
    catch { /* best-effort */ }
    clearSession();
  },
  me: () => apiFetch('/auth/me/').then((d) => { if (d && typeof d === 'object') setSession({ user: d }); return d; }),

  // Generic CRM resource helpers
  list: (resource: string, params: Record<string, unknown> = {}) => apiFetch(`/crm/${resource}/${buildQuery(params)}`),
  get: (resource: string, id: number | string) => apiFetch(`/crm/${resource}/${id}/`),
  create: (resource: string, body: unknown) => apiFetch(`/crm/${resource}/`, { method: 'POST', body }),
  update: (resource: string, id: number | string, body: unknown) => apiFetch(`/crm/${resource}/${id}/`, { method: 'PATCH', body }),
  remove: (resource: string, id: number | string) => apiFetch(`/crm/${resource}/${id}/`, { method: 'DELETE' }),
  action: (resource: string, id: number | string, action: string, body: unknown = {}) =>
    apiFetch(`/crm/${resource}/${id}/${action}/`, { method: 'POST', body }),
  collectionAction: (resource: string, action: string, body: unknown = {}) =>
    apiFetch(`/crm/${resource}/${action}/`, { method: 'POST', body }),

  // Public/catalog (for pickers)
  categories: () => apiFetch('/categories/', { auth: false }),
  brands: () => apiFetch('/brands/', { auth: false }),
  notifications: (params: Record<string, unknown> = {}) => apiFetch(`/notifications/${buildQuery(params)}`),

  // Dashboard / analytics / finance
  dashboard: () => apiFetch('/crm/dashboard/'),
  analyticsSummary: () => apiFetch('/crm/analytics/summary/'),
  salesAnalytics: (params: Record<string, unknown> = {}) => apiFetch(`/crm/analytics/sales/${buildQuery(params)}`),
  topProducts: (params: Record<string, unknown> = {}) => apiFetch(`/crm/analytics/top-products/${buildQuery(params)}`),
  inventoryHealth: () => apiFetch('/crm/analytics/inventory-health/'),
  financeSummary: (params: Record<string, unknown> = {}) => apiFetch(`/crm/finance/summary/${buildQuery(params)}`),

  // CMS + settings
  getCms: () => apiFetch('/crm/cms/'),
  updateCms: (body: unknown) => apiFetch('/crm/cms/', { method: 'PATCH', body }),
  getSiteSettings: () => apiFetch('/crm/settings/'),
  updateSiteSettings: (body: unknown) => apiFetch('/crm/settings/', { method: 'PATCH', body }),

  // Invoice (HTML, authenticated)
  getInvoiceHtml: (orderId: number | string) => apiFetch(`/crm/orders/${orderId}/invoice/`, { raw: true }),
};

export default api;

/* ---------------- formatting helpers ---------------- */

export function formatCurrency(value: unknown): string {
  const n = Number.parseFloat(String(value ?? ''));
  if (!Number.isFinite(n)) return 'NPR 0.00';
  return `NPR ${n.toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

export function formatDate(value: unknown): string {
  if (!value) return '—';
  const d = new Date(String(value));
  return Number.isNaN(d.getTime()) ? '—' : d.toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' });
}

export function formatDateTime(value: unknown): string {
  if (!value) return '—';
  const d = new Date(String(value));
  return Number.isNaN(d.getTime()) ? '—' : d.toLocaleString('en-GB', { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' });
}

export const ROLE_LABELS: Record<string, string> = {
  owner: 'Owner',
  store_admin: 'Store Admin',
  store_manager: 'Store Manager',
  product_manager: 'Product Manager',
  inventory_manager: 'Inventory Manager',
  sales_manager: 'Sales Manager',
  support: 'Support',
  accountant: 'Accountant',
  customer: 'Customer',
};

export function roleLabel(role?: string): string {
  return ROLE_LABELS[role ?? ''] ?? (role ? role.replace(/_/g, ' ') : 'Customer');
}

export const STAFF_ROLES = ['owner', 'store_admin', 'store_manager', 'product_manager', 'inventory_manager', 'sales_manager', 'support', 'accountant'];
