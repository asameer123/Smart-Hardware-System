/**
 * Smart Hardware — API Client (real backend only)
 *
 * - Resolves the API origin for local dev (storefront on :8080, API on :8000)
 *   and production same-origin deployments. Override with
 *   `window.SMART_HARDWARE_API_BASE`.
 * - Attaches JWT access tokens, refreshes on 401 once and normalizes the
 *   backend `{ error: { code, message, fields } }` envelope into ApiError.
 */

export class ApiError extends Error {
    constructor(message, { code = 'REQUEST_FAILED', status = 0, fields = null, details = null } = {}) {
        super(message || 'Request failed.');
        this.name = 'ApiError';
        this.code = code;
        this.status = status;
        this.fields = fields || {};
        this.details = details;
    }
}

function resolveApiBase() {
    const override = typeof window !== 'undefined' ? window.SMART_HARDWARE_API_BASE : '';
    if (override) return String(override).replace(/\/+$/, '');
    if (typeof window !== 'undefined' && window.location) {
        const { protocol, hostname, port } = window.location;
        if (protocol === 'http:' || protocol === 'https:') {
            // Local static server for the storefront (python http.server 8080).
            if (port === '8080') return `${protocol}//${hostname}:8000/api/v1`;
        }
    }
    return '/api/v1';
}

export const API_BASE = resolveApiBase();

const ACCESS_KEY = 'access_token';
const REFRESH_KEY = 'refresh_token';
const USER_KEY = 'sh_user';
const USER_FIELDS = ['user_name', 'user_email', 'user_phone', 'user_role'];

// ---------------------------------------------------------------------------
// Session storage
// ---------------------------------------------------------------------------

export function getAccessToken() {
    return localStorage.getItem(ACCESS_KEY) || '';
}

export function getRefreshToken() {
    return localStorage.getItem(REFRESH_KEY) || '';
}

export function isLoggedIn() {
    return !!getAccessToken();
}

export function getStoredUser() {
    let user = {};
    try {
        const parsed = JSON.parse(localStorage.getItem(USER_KEY) || '{}');
        if (parsed && typeof parsed === 'object') user = parsed;
    } catch {
        user = {};
    }
    return {
        ...user,
        name: user.name || localStorage.getItem('user_name') || '',
        email: user.email || localStorage.getItem('user_email') || '',
        phone: user.phone || localStorage.getItem('user_phone') || '',
        role: user.role || localStorage.getItem('user_role') || 'customer',
    };
}

export function setStoredUser(user) {
    if (!user || typeof user !== 'object') return;
    const merged = { ...getStoredUser(), ...user };
    localStorage.setItem(USER_KEY, JSON.stringify(merged));
    localStorage.setItem('user_name', merged.name || '');
    localStorage.setItem('user_email', merged.email || '');
    localStorage.setItem('user_phone', merged.phone || '');
    localStorage.setItem('user_role', merged.role || 'customer');
}

export function setSessionTokens(access, refresh) {
    if (access) localStorage.setItem(ACCESS_KEY, access);
    if (refresh) localStorage.setItem(REFRESH_KEY, refresh);
}

export function setSession(authResponse) {
    if (!authResponse) return;
    if (authResponse.access) localStorage.setItem(ACCESS_KEY, authResponse.access);
    if (authResponse.refresh) localStorage.setItem(REFRESH_KEY, authResponse.refresh);
    if (authResponse.user) setStoredUser(authResponse.user);
}

export function clearSession() {
    localStorage.removeItem(ACCESS_KEY);
    localStorage.removeItem(REFRESH_KEY);
    localStorage.removeItem(USER_KEY);
    USER_FIELDS.forEach((key) => localStorage.removeItem(key));
}

export function getUserRole() {
    return getStoredUser().role || 'customer';
}

// ---------------------------------------------------------------------------
// Core request handling
// ---------------------------------------------------------------------------

const AUTH_SKIP_REFRESH = [
    '/auth/login/', '/auth/register/', '/auth/refresh/', '/auth/logout/',
    '/auth/password/change/', '/auth/password/reset/', '/auth/password/reset/confirm/',
];

function normalizePath(path) {
    let clean = String(path ?? '').trim();
    if (!clean.startsWith('/')) clean = `/${clean}`;
    const [pathname, query] = clean.split('?');
    const withSlash = pathname.endsWith('/') ? pathname : `${pathname}/`;
    return query ? `${withSlash}?${query}` : withSlash;
}

function buildQuery(params = {}) {
    const search = new URLSearchParams();
    Object.entries(params || {}).forEach(([key, value]) => {
        if (value === undefined || value === null || value === '') return;
        if (Array.isArray(value)) {
            if (!value.length) return;
            search.set(key, value.join(','));
        } else {
            search.set(key, String(value));
        }
    });
    const qs = search.toString();
    return qs ? `?${qs}` : '';
}

function redirectToLogin() {
    if (typeof window === 'undefined' || !window.location) return;
    const page = window.location.pathname.split('/').pop() || '';
    if (page === 'login.html' || page === 'reset-password.html') return;
    const next = encodeURIComponent(`${page}${window.location.search}${window.location.hash}`);
    window.location.replace(`login.html?next=${next}`);
}

async function parseErrorResponse(response) {
    let data = null;
    try {
        data = await response.json();
    } catch {
        data = null;
    }
    const envelope = data && data.error ? data.error : null;
    if (envelope) {
        return new ApiError(envelope.message || 'Request failed.', {
            code: envelope.code || 'REQUEST_FAILED',
            status: response.status,
            fields: envelope.fields || {},
            details: envelope,
        });
    }
    // Fallback for non-envelope errors.
    let message = 'Request failed.';
    if (data && typeof data.detail === 'string') message = data.detail;
    else if (data && typeof data.message === 'string') message = data.message;
    return new ApiError(message, {
        code: response.status === 429 ? 'THROTTLED' : 'REQUEST_FAILED',
        status: response.status,
        details: data,
    });
}

let refreshInFlight = null;

async function refreshAccessToken() {
    const refresh = getRefreshToken();
    if (!refresh) throw new ApiError('Your session has expired. Please sign in again.', { code: 'UNAUTHENTICATED', status: 401 });
    if (!refreshInFlight) {
        refreshInFlight = (async () => {
            let response;
            try {
                response = await fetch(`${API_BASE}/auth/refresh/`, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
                    body: JSON.stringify({ refresh }),
                });
            } catch {
                throw new ApiError('Cannot reach the server. Check your connection and try again.', { code: 'NETWORK_ERROR', status: 0 });
            }
            if (!response.ok) {
                throw await parseErrorResponse(response);
            }
            const data = await response.json();
            setSessionTokens(data.access, data.refresh || refresh);
            return data.access;
        })().finally(() => { refreshInFlight = null; });
    }
    return refreshInFlight;
}

/**
 * Perform an authenticated JSON request.
 * @param {string} path e.g. "/cart/" or "/orders/1/?x=y"
 * @param {object} options
 */
export async function apiFetch(path, options = {}) {
    const {
        method = 'GET',
        body,
        auth = true,
        retryOnAuth = true,
        raw = false,
        responseType = '',
        headers: extraHeaders = {},
        signal,
    } = options;

    const url = `${API_BASE}${normalizePath(path)}`;
    const isFormData = typeof FormData !== 'undefined' && body instanceof FormData;
    const headers = { Accept: raw ? '*/*' : 'application/json', ...extraHeaders };
    if (body !== undefined && body !== null && !isFormData) {
        headers['Content-Type'] = 'application/json';
    }
    if (auth) {
        const token = getAccessToken();
        if (token) headers.Authorization = `Bearer ${token}`;
    }

    const requestInit = { method, headers, signal };
    if (body !== undefined && body !== null) {
        requestInit.body = isFormData || typeof body === 'string' ? body : JSON.stringify(body);
    }

    let response;
    try {
        response = await fetch(url, requestInit);
    } catch (error) {
        if (error && error.name === 'AbortError') throw error;
        throw new ApiError('Cannot reach the server. Check your connection and try again.', {
            code: 'NETWORK_ERROR', status: 0,
        });
    }

    if (response.status === 401 && auth && retryOnAuth && !AUTH_SKIP_REFRESH.some((p) => path.startsWith(p))) {
        const hadSession = !!getAccessToken() || !!getRefreshToken();
        try {
            await refreshAccessToken();
            return apiFetch(path, { ...options, retryOnAuth: false });
        } catch (refreshError) {
            if (hadSession) {
                clearSession();
                redirectToLogin();
            }
            if (refreshError instanceof ApiError) throw refreshError;
            throw new ApiError('Your session has expired. Please sign in again.', {
                code: 'UNAUTHENTICATED', status: 401,
            });
        }
    }

    if (!response.ok) {
        const error = await parseErrorResponse(response);
        if (response.status === 401 && auth && !AUTH_SKIP_REFRESH.some((p) => path.startsWith(p))) {
            const hadSession = !!getAccessToken();
            if (hadSession) {
                clearSession();
                redirectToLogin();
            }
        }
        throw error;
    }

    if (response.status === 204) return null;
    if (raw) return response.text();
    if (responseType === 'text') return response.text();
    if (responseType === 'blob') return response.blob();
    const text = await response.text();
    if (!text) return null;
    try {
        return JSON.parse(text);
    } catch {
        return text;
    }
}

// ---------------------------------------------------------------------------
// Auth / account
// ---------------------------------------------------------------------------

const api = {
    // Auth
    async login(email, password) {
        const data = await apiFetch('/auth/login/', {
            method: 'POST', auth: false, body: { email, password },
        });
        setSession(data);
        return data;
    },
    async register(payload) {
        const data = await apiFetch('/auth/register/', {
            method: 'POST', auth: false, body: payload,
        });
        setSession(data);
        return data;
    },
    async logout() {
        const refresh = getRefreshToken();
        if (!refresh) return null;
        return apiFetch('/auth/logout/', {
            method: 'POST', body: { refresh }, retryOnAuth: false,
        });
    },
    async me() {
        const user = await apiFetch('/auth/me/');
        setStoredUser(user);
        return user;
    },
    async updateMe(payload) {
        const user = await apiFetch('/auth/me/', { method: 'PATCH', body: payload });
        setStoredUser(user);
        return user;
    },
    async changePassword(payload) {
        return apiFetch('/auth/password/change/', { method: 'POST', body: payload });
    },
    async requestPasswordReset(email) {
        return apiFetch('/auth/password/reset/', { method: 'POST', auth: false, body: { email } });
    },
    async confirmPasswordReset(payload) {
        return apiFetch('/auth/password/reset/confirm/', { method: 'POST', auth: false, body: payload });
    },

    // Storefront CMS + catalogue
    getStorefront() {
        return apiFetch('/storefront/', { auth: false });
    },
    getCategories() {
        return apiFetch('/categories/', { auth: false });
    },
    getBrands() {
        return apiFetch('/brands/', { auth: false, raw: false });
    },
    getProducts(params = {}) {
        const queryParams = { ...params };
        if (queryParams.sort && !queryParams.ordering) {
            const orderingMap = {
                popular: '-rating,-review_count',
                price_asc: 'price',
                price_desc: '-price',
                newest: '-created_at',
                rating: '-rating',
                name: 'name',
            };
            if (orderingMap[queryParams.sort]) queryParams.ordering = orderingMap[queryParams.sort];
        }
        delete queryParams.sort;
        const query = buildQuery(queryParams);
        return apiFetch(`/products/${query}`, { auth: false });
    },
    getProduct(id) {
        return apiFetch(`/products/${encodeURIComponent(id)}/`, { auth: false });
    },
    getProductReviews(productId) {
        return apiFetch(`/products/${encodeURIComponent(productId)}/reviews/`, { auth: false });
    },
    submitReview(productId, payload) {
        return apiFetch(`/products/${encodeURIComponent(productId)}/reviews/`, {
            method: 'POST', body: payload,
        });
    },

    // Shipping
    calculateShipping(payload) {
        return apiFetch('/shipping/calculate/', { method: 'POST', auth: false, body: payload });
    },

    // Cart
    getCart() {
        return apiFetch('/cart/');
    },
    addToCart(productId, quantity = 1) {
        return apiFetch('/cart/items/', {
            method: 'POST', body: { product_id: Number(productId), quantity: Number(quantity) },
        });
    },
    updateCartItem(productId, quantity) {
        return apiFetch(`/cart/items/${encodeURIComponent(productId)}/`, {
            method: 'PATCH', body: { quantity: Number(quantity) },
        });
    },
    removeCartItem(productId) {
        return apiFetch(`/cart/items/${encodeURIComponent(productId)}/`, { method: 'DELETE' });
    },
    clearCart() {
        return apiFetch('/cart/clear/', { method: 'POST' });
    },

    // Orders
    quoteOrder(payload) {
        return apiFetch('/orders/quote/', { method: 'POST', body: payload });
    },
    validateCoupon(code) {
        return apiFetch('/coupons/validate/', { method: 'POST', body: { code } });
    },
    createOrder(payload) {
        return apiFetch('/orders/', { method: 'POST', body: payload });
    },
    getOrders(params = {}) {
        return apiFetch(`/orders/${buildQuery(params)}`);
    },
    getOrder(id) {
        return apiFetch(`/orders/${encodeURIComponent(id)}/`);
    },
    cancelOrder(id) {
        return apiFetch(`/orders/${encodeURIComponent(id)}/cancel/`, { method: 'POST' });
    },
    getInvoice(orderId) {
        return apiFetch(`/orders/${encodeURIComponent(orderId)}/invoice/`, { raw: true });
    },

    // Addresses
    getAddresses() {
        return apiFetch('/addresses/');
    },
    createAddress(payload) {
        return apiFetch('/addresses/', { method: 'POST', body: payload });
    },
    updateAddress(id, payload) {
        return apiFetch(`/addresses/${encodeURIComponent(id)}/`, { method: 'PATCH', body: payload });
    },
    deleteAddress(id) {
        return apiFetch(`/addresses/${encodeURIComponent(id)}/`, { method: 'DELETE' });
    },

    // Wishlist
    getWishlist() {
        return apiFetch('/wishlist/?page_size=100');
    },
    addWishlist(productId) {
        return apiFetch('/wishlist/', { method: 'POST', body: { product_id: Number(productId) } });
    },
    removeWishlist(productId) {
        return apiFetch(`/wishlist/item/${encodeURIComponent(productId)}/`, { method: 'DELETE' });
    },

    // Notifications
    getNotifications(params = { page_size: 20 }) {
        return apiFetch(`/notifications/${buildQuery(params)}`);
    },
    markNotificationRead(id) {
        return apiFetch(`/notifications/${encodeURIComponent(id)}/read/`, { method: 'PATCH' });
    },
    markAllNotificationsRead() {
        return apiFetch('/notifications/mark-all-read/', { method: 'POST' });
    },

    // Payments
    getPaymentMethods() {
        return apiFetch('/payments/methods/', { auth: false });
    },
    initiatePayment(orderId) {
        return apiFetch('/payments/initiate/', { method: 'POST', body: { order_id: Number(orderId) } });
    },
    verifyPayment(orderId, payload = {}) {
        return apiFetch('/payments/verify/', { method: 'POST', body: { order_id: Number(orderId), payload } });
    },
    simulateTestPayment(orderId, state = 'success') {
        return apiFetch('/payments/test/simulate/', {
            method: 'POST', body: { order_id: Number(orderId), state },
        });
    },
};

export default api;
