/**
 * Smart Hardware — Storefront CMS/settings + shared display labels.
 * All business data comes from /api/v1/storefront/; the fallback only keeps
 * the layout usable if the API is unreachable (never fake stats or claims).
 */

import api from './api.js';
import { isHexColor, safeUrl } from './utils.js';

export const FALLBACK_SETTINGS = Object.freeze({
    business_name: 'Smart Hardware',
    brand_primary_color: '#F26A1B',
    currency: 'NPR',
    tax_rate: '0.1300',
    free_shipping_threshold: '5000.00',
    hero: {},
    navigation: [],
    footer: {},
    homepage_sections: [],
    banners: [],
    social_links: {},
    payment_methods: {},
});

let cache = null;
let loadPromise = null;

export async function loadStorefrontSettings({ force = false } = {}) {
    if (cache && !force) return cache;
    if (loadPromise && !force) return loadPromise;
    loadPromise = api.getStorefront()
        .then((data) => {
            cache = { ...FALLBACK_SETTINGS, ...(data || {}) };
            applyTheme(cache);
            return cache;
        })
        .catch(() => {
            cache = { ...FALLBACK_SETTINGS };
            applyTheme(cache);
            return cache;
        })
        .finally(() => { loadPromise = null; });
    return loadPromise;
}

export function getCachedSettings() {
    return cache || { ...FALLBACK_SETTINGS };
}

export function applyTheme(settings) {
    const primary = settings?.brand_primary_color;
    if (!isHexColor(primary)) return;
    const root = document.documentElement;
    root.style.setProperty('--color-primary', primary);
    // Keep an accessible hover shade derived from the configured primary.
    const r = Number.parseInt(primary.slice(1, 3), 16);
    const g = Number.parseInt(primary.slice(3, 5), 16);
    const b = Number.parseInt(primary.slice(5, 7), 16);
    const shade = (channel) => Math.max(0, Math.round(channel * 0.88));
    const hover = `#${[shade(r), shade(g), shade(b)].map((v) => v.toString(16).padStart(2, '0')).join('')}`;
    root.style.setProperty('--color-primary-hover', hover);
}

export function parseTaxRate(value) {
    const rate = Number.parseFloat(value);
    return Number.isFinite(rate) && rate >= 0 ? rate : 0;
}

export function formatTaxPercent(value) {
    const rate = parseTaxRate(value);
    const percent = rate * 100;
    return `${Number.isInteger(percent) ? percent : percent.toFixed(2)}%`;
}

export function freeShippingThreshold(settings) {
    const amount = Number.parseFloat(settings?.free_shipping_threshold);
    return Number.isFinite(amount) && amount > 0 ? amount : 0;
}

export function businessName(settings) {
    return String(settings?.business_name || 'Smart Hardware').trim() || 'Smart Hardware';
}

// ---------------------------------------------------------------------------
// Display labels / status classes
// ---------------------------------------------------------------------------

const ORDER_STATUS_LABELS = {
    draft: 'Draft',
    pending: 'Pending',
    confirmed: 'Confirmed',
    packed: 'Packed',
    shipped: 'Shipped',
    delivered: 'Delivered',
    cancelled: 'Cancelled',
    returned: 'Returned',
    refunded: 'Refunded',
};

const PAYMENT_STATUS_LABELS = {
    pending: 'Payment pending',
    initiated: 'Payment initiated',
    paid: 'Paid',
    failed: 'Payment failed',
    cancelled: 'Payment cancelled',
    partially_refunded: 'Partially refunded',
    refunded: 'Refunded',
};

const METHOD_LABELS = {
    cod: 'Cash on Delivery',
    khalti: 'Khalti',
    esewa: 'eSewa',
    bank: 'Bank Transfer',
    test: 'Test Wallet (sandbox)',
    ewallet: 'Online Wallet',
};

export function orderStatusLabel(status) {
    return ORDER_STATUS_LABELS[status] || (status ? String(status).replace(/_/g, ' ') : 'Unknown');
}

export function paymentStatusLabel(status) {
    return PAYMENT_STATUS_LABELS[status] || (status ? String(status).replace(/_/g, ' ') : 'Unknown');
}

export function paymentMethodLabel(method) {
    return METHOD_LABELS[method] || (method ? String(method).replace(/_/g, ' ') : '—');
}

export function orderStatusBadgeClass(status) {
    if (status === 'cancelled') return 'badge-cancelled';
    if (status === 'pending') return 'badge-pending';
    if (status === 'confirmed') return 'badge-confirmed';
    if (status === 'packed') return 'badge-packed';
    if (status === 'shipped') return 'badge-shipped';
    if (status === 'delivered' || status === 'returned' || status === 'refunded') return 'badge-delivered';
    return 'badge-pending';
}

export function paymentStatusBadgeClass(status) {
    if (status === 'paid') return 'badge-in-stock';
    if (status === 'failed' || status === 'cancelled') return 'badge-cancelled';
    return 'badge-pending';
}

export function safeImage(value) {
    return safeUrl(value);
}
