/**
 * Unit tests for the storefront API client: path normalization, error envelope,
 * session storage and single-flight JWT refresh on 401.
 */
import test from 'node:test';
import assert from 'node:assert/strict';

class MemoryStorage {
    constructor() { this.map = new Map(); }
    getItem(key) { return this.map.has(key) ? this.map.get(key) : null; }
    setItem(key, value) { this.map.set(key, String(value)); }
    removeItem(key) { this.map.delete(key); }
    clear() { this.map.clear(); }
}

const storage = new MemoryStorage();
globalThis.localStorage = storage;
globalThis.window = {
    SMART_HARDWARE_API_BASE: 'http://api.test/api/v1/',
    location: {
        origin: 'http://localhost:8080',
        pathname: '/storefront/index.html',
        search: '',
        hash: '',
        replace() {},
    },
};

const api = await import('../assets/js/api.js');
const { ApiError, apiFetch, setSession, clearSession, getStoredUser, getUserRole } = api;

function jsonResponse(data, status = 200) {
    return {
        ok: status >= 200 && status < 300,
        status,
        json: async () => data,
        text: async () => JSON.stringify(data),
    };
}

test('API_BASE uses the runtime override and strips trailing slashes', () => {
    assert.equal(api.API_BASE, 'http://api.test/api/v1');
});

test('session helpers persist tokens and user, and clearSession wipes them', () => {
    clearSession();
    assert.equal(api.isLoggedIn(), false);
    setSession({
        access: 'access-1',
        refresh: 'refresh-1',
        user: { name: 'Asha', email: 'asha@gmail.com', phone: '9812345678', role: 'customer' },
    });
    assert.equal(api.isLoggedIn(), true);
    assert.equal(api.getAccessToken(), 'access-1');
    assert.equal(api.getRefreshToken(), 'refresh-1');
    assert.deepEqual(getStoredUser(), {
        name: 'Asha', email: 'asha@gmail.com', phone: '9812345678', role: 'customer',
    });
    assert.equal(getUserRole(), 'customer');
    clearSession();
    assert.equal(api.isLoggedIn(), false);
    assert.equal(getUserRole(), 'customer');
});

test('apiFetch normalizes trailing slash, attaches JWT and serializes JSON body', async () => {
    clearSession();
    setSession({ access: 'jwt-token', refresh: 'r' });
    let captured;
    globalThis.fetch = async (url, init) => {
        captured = { url, init };
        return jsonResponse({ results: [1, 2] });
    };
    const data = await apiFetch('orders?page=2', { method: 'POST', body: { coupon: 'SAVE10' } });
    assert.deepEqual(data, { results: [1, 2] });
    assert.equal(captured.url, 'http://api.test/api/v1/orders/?page=2');
    assert.equal(captured.init.method, 'POST');
    assert.equal(captured.init.headers.Authorization, 'Bearer jwt-token');
    assert.equal(captured.init.headers['Content-Type'], 'application/json');
    assert.equal(captured.init.body, JSON.stringify({ coupon: 'SAVE10' }));
    clearSession();
});

test('apiFetch maps backend error envelopes into ApiError with fields', async () => {
    clearSession();
    globalThis.fetch = async () => jsonResponse({
        error: {
            code: 'VALIDATION_ERROR',
            message: 'Please correct the highlighted fields.',
            fields: { email: ['Use a Google account (@gmail.com).'] },
        },
    }, 400);

    await assert.rejects(apiFetch('/auth/register/', { method: 'POST', auth: false, body: {} }), (err) => {
        assert.ok(err instanceof ApiError);
        assert.equal(err.code, 'VALIDATION_ERROR');
        assert.equal(err.status, 400);
        assert.equal(err.fields.email[0], 'Use a Google account (@gmail.com).');
        assert.equal(err.message, 'Please correct the highlighted fields.');
        return true;
    });
});

test('apiFetch turns network failures into a NETWORK_ERROR ApiError', async () => {
    clearSession();
    globalThis.fetch = async () => { throw new TypeError('fetch failed'); };
    await assert.rejects(apiFetch('/products/', { auth: false }), (err) => {
        assert.ok(err instanceof ApiError);
        assert.equal(err.code, 'NETWORK_ERROR');
        assert.equal(err.status, 0);
        return true;
    });
});

test('concurrent 401s share one refresh request and retry with the new token', async () => {
    clearSession();
    setSession({ access: 'expired-token', refresh: 'valid-refresh' });

    let refreshCalls = 0;
    let orderCalls = 0;
    let releaseRefresh;
    const refreshGate = new Promise((resolve) => { releaseRefresh = resolve; });

    globalThis.fetch = async (url, init) => {
        if (url.endsWith('/auth/refresh/')) {
            refreshCalls += 1;
            assert.equal(JSON.parse(init.body).refresh, 'valid-refresh');
            await refreshGate;
            return jsonResponse({ access: 'fresh-token' });
        }
        orderCalls += 1;
        if (init.headers.Authorization === 'Bearer fresh-token') {
            return jsonResponse({ results: [{ id: 1 }] });
        }
        return jsonResponse({ error: { code: 'UNAUTHENTICATED', message: 'Token expired' } }, 401);
    };

    const pending = Promise.all([apiFetch('/orders/'), apiFetch('/orders/')]);
    // Let both initial requests hit their 401 before the single refresh resolves.
    await new Promise((resolve) => setTimeout(resolve, 10));
    releaseRefresh();
    const results = await pending;

    assert.deepEqual(results, [{ results: [{ id: 1 }] }, { results: [{ id: 1 }] }]);
    assert.equal(refreshCalls, 1, 'refresh endpoint should be called once for both 401s');
    assert.equal(orderCalls, 4, 'two failed attempts + two retries');
    assert.equal(api.getAccessToken(), 'fresh-token');
    assert.equal(api.getRefreshToken(), 'valid-refresh');
    clearSession();
});

test('failed refresh clears the session and surfaces the auth error', async () => {
    clearSession();
    setSession({ access: 'expired-token', refresh: 'stale-refresh' });
    globalThis.fetch = async (url) => {
        if (url.endsWith('/auth/refresh/')) {
            return jsonResponse({ error: { code: 'INVALID_TOKEN', message: 'Refresh token is invalid or expired.' } }, 401);
        }
        return jsonResponse({ error: { code: 'UNAUTHENTICATED', message: 'Token expired' } }, 401);
    };
    await assert.rejects(apiFetch('/orders/'), (err) => {
        assert.ok(err instanceof ApiError);
        assert.equal(err.code, 'INVALID_TOKEN');
        assert.equal(err.status, 401);
        return true;
    });
    assert.equal(api.getAccessToken(), '');
    assert.equal(api.getRefreshToken(), '');
});
