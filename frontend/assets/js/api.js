/**
 * Smart Hardware — API Wrapper
 * Single integration point for all backend communication.
 * Flip USE_MOCK to false when backend is ready.
 */

import { mockData } from './mock-data.js';

const USE_MOCK = true;
const API_BASE = '/api/v1';

// Orders created in mock mode must survive page navigation,
// otherwise the confirmation page can't find the order it just made.
const ORDERS_KEY = 'sh_orders';

function getStoredOrders() {
    const stored = localStorage.getItem(ORDERS_KEY);
    if (stored) {
        try {
            const parsed = JSON.parse(stored);
            if (Array.isArray(parsed)) return parsed;
        } catch { /* corrupted — fall through to seed data */ }
    }
    return JSON.parse(JSON.stringify(mockData.orders));
}

function saveStoredOrders(orders) {
    localStorage.setItem(ORDERS_KEY, JSON.stringify(orders));
}

// cart.js owns the cart in localStorage under this key — read the same one.
const CART_KEY = 'sh_cart';

function getStoredCart() {
    const stored = localStorage.getItem(CART_KEY);
    if (stored) {
        try {
            const parsed = JSON.parse(stored);
            if (parsed && Array.isArray(parsed.items)) return parsed;
        } catch { /* corrupted */ }
    }
    return { items: [], subtotal: '0.00', item_count: 0 };
}

// Mirror the backend shipping zones so mock totals match production.
const FREE_SHIPPING_THRESHOLD = 5000;
const DELIVERY_FEE = 200;

function calculateDelivery(subtotal, city) {
    if (subtotal >= FREE_SHIPPING_THRESHOLD) {
        return { fee: 0, zone: 'Kathmandu Valley' };
    }
    const cityLower = String(city || '').toLowerCase();
    let zone = 'Remote Areas';
    if (['kathmandu', 'lalitpur', 'bhaktapur', 'kirtipur'].some(k => cityLower.includes(k))) {
        zone = 'Kathmandu Valley';
    } else if (['pokhara', 'chitwan', 'birgunj', 'butwal', 'nepalgunj'].some(k => cityLower.includes(k))) {
        zone = 'Outside Valley';
    }
    return { fee: DELIVERY_FEE, zone };
}

// Token management
function getToken() {
    return localStorage.getItem('access_token');
}

export function setToken(access, refresh) {
    localStorage.setItem('access_token', access);
    localStorage.setItem('refresh_token', refresh);
}

function clearToken() {
    localStorage.removeItem('access_token');
    localStorage.removeItem('refresh_token');
}

// Generic fetch wrapper
async function apiFetch(endpoint, options = {}) {
    const url = `${API_BASE}${endpoint}`;
    const token = getToken();

    const config = {
        headers: {
            'Content-Type': 'application/json',
            ...(token && { 'Authorization': `Bearer ${token}` }),
            ...options.headers,
        },
        ...options,
    };

    if (config.body && typeof config.body === 'object') {
        config.body = JSON.stringify(config.body);
    }

    const response = await fetch(url, config);

    if (response.status === 401) {
        clearToken();
        window.location.href = 'login.html';
        throw new Error('Unauthorized');
    }

    if (!response.ok) {
        const error = await response.json().catch(() => ({}));
        throw new Error(error.error?.message || 'Request failed');
    }

    if (response.status === 204) return null;
    return response.json();
}

// Public API methods
export const api = {
    // Auth
    register: (data) => apiFetch('/auth/register', { method: 'POST', body: data }),
    login: (data) => apiFetch('/auth/login', { method: 'POST', body: data }),
    refresh: (data) => apiFetch('/auth/refresh', { method: 'POST', body: data }),
    me: () => apiFetch('/auth/me'),

    // Catalog
    getProducts: (params) => {
        const query = new URLSearchParams(params).toString();
        return apiFetch(`/products?${query}`);
    },
    getProduct: (id) => apiFetch(`/products/${id}`),
    getCategories: () => apiFetch('/categories'),

    // Cart
    getCart: () => apiFetch('/cart'),
    addToCart: (data) => apiFetch('/cart/items', { method: 'POST', body: data }),
    updateCartItem: (id, data) => apiFetch(`/cart/items/${id}`, { method: 'PATCH', body: data }),
    removeCartItem: (id) => apiFetch(`/cart/items/${id}`, { method: 'DELETE' }),

    // Orders
    checkout: (data) => apiFetch('/orders', { method: 'POST', body: data }),
    getOrders: (params) => {
        const query = new URLSearchParams(params).toString();
        return apiFetch(`/orders?${query}`);
    },
    getOrder: (id) => apiFetch(`/orders/${id}`),

    // Shipping
    getShippingZones: () => apiFetch('/shipping'),
    calculateShipping: (data) => apiFetch('/shipping/calculate', { method: 'POST', body: data }),

    // Notifications
    getNotifications: () => apiFetch('/notifications'),
    markNotificationRead: (id) => apiFetch(`/notifications/${id}/read`, { method: 'PATCH' }),
    markAllNotificationsRead: () => apiFetch('/notifications/mark-all-read', { method: 'POST' }),
};

// Mock API (used when USE_MOCK = true)
const mockApi = {
    async getProducts(params = {}) {
        let products = [...mockData.products];
        if (params.search) {
            const q = params.search.toLowerCase();
            products = products.filter(p => {
                const nameMatch = p.name.toLowerCase().includes(q);
                const skuMatch = p.sku.toLowerCase().includes(q);
                const catMatch = p.category.name.toLowerCase().includes(q);
                const descMatch = (p.description || '').toLowerCase().includes(q);
                return nameMatch || skuMatch || catMatch || descMatch;
            });
        }
        if (params.category) {
            products = products.filter(p => p.category.id === parseInt(params.category));
        }
        if (params.min_price) {
            products = products.filter(p => parseFloat(p.price) >= parseFloat(params.min_price));
        }
        if (params.max_price) {
            products = products.filter(p => parseFloat(p.price) <= parseFloat(params.max_price));
        }
        if (params.in_stock === 'true') {
            products = products.filter(p => p.stock.quantity > 0);
        }
        if (params.sort === 'price_asc') products.sort((a, b) => parseFloat(a.price) - parseFloat(b.price));
        if (params.sort === 'price_desc') products.sort((a, b) => parseFloat(b.price) - parseFloat(a.price));
        if (params.sort === 'newest') products.sort((a, b) => new Date(b.created_at) - new Date(a.created_at));

        const page = parseInt(params.page) || 1;
        const pageSize = 12;
        const start = (page - 1) * pageSize;
        const paginated = products.slice(start, start + pageSize);

        return { count: products.length, next: start + pageSize < products.length ? page + 1 : null, previous: page > 1 ? page - 1 : null, results: paginated };
    },

    async getProduct(id) {
        return mockData.products.find(p => p.id === parseInt(id)) || null;
    },

    async getCategories() {
        return mockData.categories;
    },

    async getCart() {
        return mockData.cart;
    },

    async addToCart(data) {
        const product = mockData.products.find(p => p.id === data.product_id);
        if (!product) throw new Error('Product not found');
        const existing = mockData.cart.items.find(i => i.product.id === data.product_id);
        if (existing) {
            existing.quantity += data.quantity;
            existing.line_total = (parseFloat(product.price) * existing.quantity).toFixed(2);
        } else {
            mockData.cart.items.push({
                id: mockData.cart.items.length + 1,
                product: { id: product.id, name: product.name, sku: product.sku, price: product.price, image: product.image },
                quantity: data.quantity,
                line_total: (parseFloat(product.price) * data.quantity).toFixed(2),
            });
        }
        mockData.cart.subtotal = mockData.cart.items.reduce((sum, i) => sum + parseFloat(i.line_total), 0).toFixed(2);
        mockData.cart.item_count = mockData.cart.items.reduce((sum, i) => sum + i.quantity, 0);
        return mockData.cart;
    },

    async updateCartItem(id, data) {
        const item = mockData.cart.items.find(i => i.id === parseInt(id));
        if (!item) throw new Error('Item not found');
        item.quantity = data.quantity;
        item.line_total = (parseFloat(item.product.price) * item.quantity).toFixed(2);
        mockData.cart.subtotal = mockData.cart.items.reduce((sum, i) => sum + parseFloat(i.line_total), 0).toFixed(2);
        mockData.cart.item_count = mockData.cart.items.reduce((sum, i) => sum + i.quantity, 0);
        return mockData.cart;
    },

    async removeCartItem(id) {
        mockData.cart.items = mockData.cart.items.filter(i => i.id !== parseInt(id));
        mockData.cart.subtotal = mockData.cart.items.reduce((sum, i) => sum + parseFloat(i.line_total), 0).toFixed(2);
        mockData.cart.item_count = mockData.cart.items.reduce((sum, i) => sum + i.quantity, 0);
        return mockData.cart;
    },

    async checkout(data) {
        // Read the real cart that cart.js persists — mockData.cart is separate memory.
        const cart = getStoredCart();
        const orders = getStoredOrders();

        const subtotal = parseFloat(cart.subtotal) || 0;
        const delivery = calculateDelivery(subtotal, data.shipping_address?.city);
        const vat = subtotal * 0.13;

        const order = {
            id: orders.length + 1,
            order_number: `SH-${10482 + orders.length}`,
            status: 'pending',
            items: cart.items,
            item_count: cart.item_count,
            subtotal: subtotal.toFixed(2),
            delivery_fee: delivery.fee.toFixed(2),
            tax: vat.toFixed(2),
            total: (subtotal + delivery.fee + vat).toFixed(2),
            shipping_zone_name: delivery.zone,
            payment: { method: data.payment_method, status: 'pending' },
            shipping_address: data.shipping_address,
            status_history: [{ status: 'pending', timestamp: new Date().toISOString() }],
            created_at: new Date().toISOString(),
        };

        orders.push(order);
        saveStoredOrders(orders);
        return order;
    },

    async getOrders() {
        const orders = getStoredOrders();
        return { count: orders.length, next: null, previous: null, results: orders };
    },

    async getOrder(id) {
        return getStoredOrders().find(o => o.id === parseInt(id)) || null;
    },

    async getShippingZones() {
        return [
            { id: 1, name: 'Kathmandu Valley', description: 'Kathmandu, Lalitpur, Bhaktapur', base_fee: '100.00', per_kg_fee: '20.00', free_above: '5000.00' },
            { id: 2, name: 'Outside Valley', description: 'Pokhara, Chitwan, Birgunj, etc.', base_fee: '250.00', per_kg_fee: '50.00', free_above: '10000.00' },
            { id: 3, name: 'Remote Areas', description: 'Mountain and remote districts', base_fee: '500.00', per_kg_fee: '100.00', free_above: '20000.00' },
        ];
    },

    async calculateShipping(data) {
        const { city, subtotal, total_weight_kg } = data;
        const s = parseFloat(subtotal);
        const w = parseFloat(total_weight_kg) || 1.0;
        const cityLower = city.toLowerCase();
        let zone, baseFee, perKg, freeAbove, days;
        if (['kathmandu', 'lalitpur', 'bhaktapur', 'kirtipur'].some(k => cityLower.includes(k))) {
            zone = 'Kathmandu Valley'; baseFee = 100; perKg = 20; freeAbove = 5000; days = 1;
        } else if (['pokhara', 'chitwan', 'birgunj', 'butwal', 'nepalgunj'].some(k => cityLower.includes(k))) {
            zone = 'Outside Valley'; baseFee = 250; perKg = 50; freeAbove = 10000; days = 3;
        } else {
            zone = 'Remote Areas'; baseFee = 500; perKg = 100; freeAbove = 20000; days = 7;
        }
        const isFree = s >= freeAbove;
        const fee = isFree ? 0 : baseFee + Math.max(0, w - 1) * perKg;
        return { zone, fee: fee.toFixed(2), is_free: isFree, estimated_days: days, free_above: freeAbove.toFixed(2) };
    },

    async getNotifications() {
        return { count: mockData.notifications.length, unread_count: mockData.notifications.filter(n => !n.is_read).length, results: mockData.notifications };
    },

    async markNotificationRead(id) {
        const n = mockData.notifications.find(n => n.id === parseInt(id));
        if (n) n.is_read = true;
        return n;
    },

    async markAllNotificationsRead() {
        mockData.notifications.forEach(n => n.is_read = true);
        return { marked: mockData.notifications.length };
    },
};

// Export the active API
export default USE_MOCK ? mockApi : api;
