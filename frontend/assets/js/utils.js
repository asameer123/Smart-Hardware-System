/**
 * Smart Hardware — Utility Functions
 * Formatting, validation, safe rendering helpers and shared UI primitives.
 */

import api, { clearSession } from './api.js';

// ---------------------------------------------------------------------------
// Formatting
// ---------------------------------------------------------------------------

export function formatCurrency(amount) {
    const value = Number.parseFloat(amount);
    if (!Number.isFinite(value)) return 'NPR 0.00';
    return `NPR ${value.toLocaleString('en-NP', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

export function formatDate(dateString) {
    if (!dateString) return '—';
    const date = new Date(dateString);
    if (Number.isNaN(date.getTime())) return '—';
    return date.toLocaleDateString('en-NP', { year: 'numeric', month: 'short', day: 'numeric' });
}

export function formatDateTime(dateString) {
    if (!dateString) return '—';
    const date = new Date(dateString);
    if (Number.isNaN(date.getTime())) return '—';
    return date.toLocaleString('en-NP', {
        year: 'numeric', month: 'short', day: 'numeric',
        hour: '2-digit', minute: '2-digit',
    });
}

export function timeAgo(dateString) {
    const date = new Date(dateString);
    if (Number.isNaN(date.getTime())) return '';
    const seconds = Math.max(0, Math.floor((Date.now() - date.getTime()) / 1000));
    if (seconds < 60) return 'just now';
    const minutes = Math.floor(seconds / 60);
    if (minutes < 60) return `${minutes}m ago`;
    const hours = Math.floor(minutes / 60);
    if (hours < 24) return `${hours}h ago`;
    const days = Math.floor(hours / 24);
    if (days < 30) return `${days}d ago`;
    const months = Math.floor(days / 30);
    if (months < 12) return `${months}mo ago`;
    return `${Math.floor(months / 12)}y ago`;
}

export function debounce(func, wait) {
    let timeout;
    return function executedFunction(...args) {
        clearTimeout(timeout);
        timeout = setTimeout(() => func.apply(this, args), wait);
    };
}

export function truncate(text, maxLength) {
    const value = String(text ?? '');
    if (value.length <= maxLength) return value;
    return `${value.substring(0, maxLength)}...`;
}

export function getQueryParam(param) {
    return new URLSearchParams(window.location.search).get(param);
}

export function setQueryParam(param, value) {
    const url = new URL(window.location);
    if (value === null || value === undefined || value === '') {
        url.searchParams.delete(param);
    } else {
        url.searchParams.set(param, value);
    }
    window.history.replaceState({}, '', url);
}

export function pluralize(count, singular, plural) {
    return `${count} ${count === 1 ? singular : (plural || `${singular}s`)}`;
}

// ---------------------------------------------------------------------------
// Safe HTML escaping / URL handling
// ---------------------------------------------------------------------------

const HTML_ESCAPES = {
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;', '`': '&#96;',
};

/** Escape any value before inserting it into HTML or an attribute. */
export function escapeHtml(value) {
    return String(value ?? '').replace(/[&<>"'`]/g, (char) => HTML_ESCAPES[char]);
}

/** Return an http(s) URL string, or '' when the value is unsafe/empty. */
export function safeUrl(value) {
    const raw = String(value ?? '').trim();
    if (!raw) return '';
    try {
        const parsed = new URL(raw, window.location.origin);
        if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') return '';
        return parsed.href;
    } catch {
        return '';
    }
}

/** Allow only relative storefront links or http(s) URLs for CMS link fields. */
export function safeLink(value, fallback = '#') {
    const raw = String(value ?? '').trim();
    if (!raw) return fallback;
    if (/^(javascript|data|vbscript):/i.test(raw)) return fallback;
    if (/^https?:\/\//i.test(raw)) return safeUrl(raw) || fallback;
    if (/^[a-z][a-z0-9+.-]*:/i.test(raw)) return fallback;
    return raw;
}

export function nl2br(value) {
    return escapeHtml(value).replace(/\r?\n/g, '<br>');
}

export function isHexColor(value) {
    return /^#[0-9A-Fa-f]{6}$/.test(String(value ?? ''));
}

// ---------------------------------------------------------------------------
// Product display helpers (blank name / missing image treatment)
// ---------------------------------------------------------------------------

export function productDisplayName(product) {
    const raw = product?.product_name ?? product?.name ?? '';
    const name = String(raw).trim();
    return name || 'Untitled product';
}

export function productImageUrl(product) {
    return safeUrl(product?.image || '');
}

export function productSku(product) {
    return String(product?.product_sku ?? product?.sku ?? '').trim();
}

export function sellingPrice(product) {
    const value = product?.selling_price ?? product?.price ?? 0;
    return Number.parseFloat(value) || 0;
}

export function originalPrice(product) {
    if (!product) return null;
    const selling = sellingPrice(product);
    const oldPrice = Number.parseFloat(product.old_price);
    if (Number.isFinite(oldPrice) && oldPrice > selling) return oldPrice;
    const basePrice = Number.parseFloat(product.price);
    const discountPrice = Number.parseFloat(product.discount_price);
    if (Number.isFinite(discountPrice) && Number.isFinite(basePrice) && discountPrice < basePrice && basePrice > selling) {
        return basePrice;
    }
    return null;
}

export function discountPercent(product) {
    if (!product) return 0;
    if (product.discount_percent !== null && product.discount_percent !== undefined) {
        const pct = Number.parseInt(product.discount_percent, 10);
        if (Number.isFinite(pct) && pct > 0) return pct;
    }
    const selling = sellingPrice(product);
    const original = originalPrice(product);
    if (original && original > selling) return Math.round((1 - selling / original) * 100);
    return 0;
}

export function stockStatus(product) {
    if (!product) return 'out_of_stock';
    if (product.available_stock !== undefined && product.available_stock !== null) {
        const avail = Number(product.available_stock);
        if (avail <= 0) return 'out_of_stock';
        if (product.stock_status === 'low_stock') return 'low_stock';
        return 'in_stock';
    }
    return product.stock_status || (Number(product.stock_quantity) > 0 ? 'in_stock' : 'out_of_stock');
}

export function stockQuantity(product) {
    if (!product) return 0;
    if (product.available_stock !== undefined && product.available_stock !== null) {
        return Math.max(0, Number(product.available_stock) || 0);
    }
    return Math.max(0, Number(product.stock_quantity) || 0);
}

export function stockLabel(status) {
    if (status === 'in_stock') return 'In stock';
    if (status === 'low_stock') return 'Low stock';
    return 'Out of stock';
}

export function productPlaceholderHtml(label = 'No image yet', compact = false) {
    return `
        <div class="product-image-placeholder${compact ? ' compact' : ''}" role="img" aria-label="${escapeHtml(label)}">
            <span class="material-symbols-outlined">inventory_2</span>
            <span>${escapeHtml(label)}</span>
        </div>
    `;
}

export function starsHtml(rating, showEmpty = true) {
    const value = Math.max(0, Math.min(5, Number(rating) || 0));
    const rounded = Math.round(value);
    let html = '';
    for (let i = 1; i <= 5; i += 1) {
        const filled = i <= rounded;
        if (!showEmpty && !filled) continue;
        html += `<span class="material-symbols-outlined star ${filled ? 'filled' : 'empty'}" aria-hidden="true">${filled ? 'star' : 'star_border'}</span>`;
    }
    return html;
}

// ---------------------------------------------------------------------------
// Password helpers
// ---------------------------------------------------------------------------

export function isValidPassword(password) {
    return /^(?=.*[a-z])(?=.*[A-Z])(?=.*\d).{8,}$/.test(String(password ?? ''));
}

export function getPasswordStrength(password) {
    const value = String(password ?? '');
    let strength = 0;
    if (value.length >= 8) strength += 1;
    if (/[A-Z]/.test(value)) strength += 1;
    if (/[a-z]/.test(value)) strength += 1;
    if (/\d/.test(value)) strength += 1;
    if (/[^A-Za-z0-9]/.test(value)) strength += 1;
    return Math.min(4, strength);
}

// ---------------------------------------------------------------------------
// Email validation — Google accounts only (customer registration)
// ---------------------------------------------------------------------------

const GOOGLE_DOMAINS = new Set(['gmail.com', 'googlemail.com']);
const LOCAL_PART = /^[A-Za-z0-9](?:[A-Za-z0-9._%+-]{0,62}[A-Za-z0-9_%+-])?$/;
const DOMAIN_LABEL = /^[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?$/;

export function isGoogleDomain(domain) {
    const d = String(domain || '').toLowerCase().trim();
    if (!d) return false;
    if (GOOGLE_DOMAINS.has(d)) return true;
    return /\.google(mail)?\.com$/.test(d);
}

function hasValidDomainLabels(domain) {
    return domain.split('.').every((label) =>
        label.length >= 1 && label.length <= 63 && DOMAIN_LABEL.test(label));
}

export function isValidEmail(email) {
    const value = String(email ?? '').trim();
    if (!value || value.length > 254) return false;
    if ((value.match(/@/g) || []).length !== 1) return false;
    const at = value.indexOf('@');
    const local = value.slice(0, at);
    const domain = value.slice(at + 1);
    if (local.includes('..') || !LOCAL_PART.test(local)) return false;
    if (domain.includes('..') || !domain.includes('.') || !hasValidDomainLabels(domain)) return false;
    return isGoogleDomain(domain);
}

export function emailErrorMessage(email) {
    const value = String(email ?? '').trim();
    if (!value) return 'Email is required';
    if (value.length > 254) return 'Email is too long';
    if ((value.match(/@/g) || []).length !== 1) return 'Enter a single valid email address';
    const at = value.indexOf('@');
    const local = value.slice(0, at);
    const domain = value.slice(at + 1);
    if (!local || local.includes('..') || !LOCAL_PART.test(local)) return 'Enter a valid email address';
    if (!domain || !domain.includes('.') || !hasValidDomainLabels(domain)) return 'Enter a valid email address';
    if (!isGoogleDomain(domain)) return 'Use a Google account (@gmail.com)';
    return '';
}

// ---------------------------------------------------------------------------
// Nepali phone validation
// ---------------------------------------------------------------------------

const NEPALI_MOBILE = /^9[78]\d{8}$/;
const NEPALI_LANDLINE = /^0\d{1,2}\d{5,7}$/;

export function normalizePhone(phone) {
    let s = String(phone ?? '').trim().replace(/[\s\-().]/g, '');
    if (s.startsWith('+')) s = s.slice(1);
    if (s.startsWith('977')) {
        s = s.slice(3);
        if (/^[1-9]/.test(s) && !/^9[78]/.test(s)) s = `0${s}`;
    }
    return s;
}

export function isValidPhone(phone) {
    const s = normalizePhone(phone);
    return NEPALI_MOBILE.test(s) || NEPALI_LANDLINE.test(s);
}

export function phoneErrorMessage(phone) {
    const s = normalizePhone(phone);
    if (!s) return 'Phone number is required';
    if (NEPALI_MOBILE.test(s) || NEPALI_LANDLINE.test(s)) return '';
    if (/^9/.test(s)) {
        return /^9[78]/.test(s)
            ? 'Nepali mobile numbers are 10 digits, e.g. 9812345678'
            : 'Nepali mobile numbers start with 97 or 98';
    }
    if (/^0/.test(s)) return 'Enter a Nepali landline, e.g. 01-4412345 or 061-461234';
    return 'Enter a Nepali mobile (98XXXXXXXX) or landline (01-XXXXXXX) number';
}

// ---------------------------------------------------------------------------
// UI primitives: toast, skeletons, confirm dialog
// ---------------------------------------------------------------------------

export function showToast(message, type = 'info') {
    let container = document.querySelector('.toast-container');
    if (!container) {
        container = document.createElement('div');
        container.className = 'toast-container';
        document.body.appendChild(container);
    }
    const toast = document.createElement('div');
    toast.className = `toast toast-${type}`;
    toast.setAttribute('role', type === 'error' ? 'alert' : 'status');
    const text = document.createElement('span');
    text.textContent = String(message ?? '');
    const close = document.createElement('button');
    close.className = 'toast-close';
    close.type = 'button';
    close.setAttribute('aria-label', 'Dismiss notification');
    close.textContent = '×';
    close.addEventListener('click', () => toast.remove());
    toast.append(text, close);
    container.appendChild(toast);
    setTimeout(() => toast.remove(), 5000);
}

export function skeleton(type = 'card') {
    if (type === 'card') {
        return `
            <div class="skeleton" style="width: 100%; aspect-ratio: 1;"></div>
            <div class="skeleton" style="width: 80%; height: 16px; margin-top: 8px;"></div>
            <div class="skeleton" style="width: 60%; height: 14px; margin-top: 4px;"></div>
        `;
    }
    if (type === 'table') {
        return `
            <div class="skeleton" style="width: 100%; height: 40px; margin-bottom: 8px;"></div>
            <div class="skeleton" style="width: 100%; height: 40px; margin-bottom: 8px;"></div>
            <div class="skeleton" style="width: 100%; height: 40px;"></div>
        `;
    }
    return '<div class="skeleton" style="width: 100%; height: 200px;"></div>';
}

export function confirmDialog(title, message, { confirmText = 'Confirm', danger = true } = {}) {
    return new Promise((resolve) => {
        const overlay = document.createElement('div');
        overlay.className = 'modal-overlay active';
        overlay.setAttribute('role', 'dialog');
        overlay.setAttribute('aria-modal', 'true');
        overlay.innerHTML = `
            <div class="modal">
                <div class="modal-header">
                    <h3 class="modal-title">${escapeHtml(title)}</h3>
                </div>
                <div class="modal-body">
                    <p>${escapeHtml(message)}</p>
                </div>
                <div class="modal-footer">
                    <button type="button" class="btn btn-secondary" data-action="cancel">Cancel</button>
                    <button type="button" class="btn ${danger ? 'btn-danger' : 'btn-primary'}" data-action="confirm">${escapeHtml(confirmText)}</button>
                </div>
            </div>
        `;
        document.body.appendChild(overlay);
        const cleanup = (result) => {
            overlay.remove();
            resolve(result);
        };
        overlay.querySelector('[data-action="cancel"]').addEventListener('click', () => cleanup(false));
        overlay.querySelector('[data-action="confirm"]').addEventListener('click', () => cleanup(true));
        overlay.addEventListener('click', (event) => {
            if (event.target === overlay) cleanup(false);
        });
    });
}

// ---------------------------------------------------------------------------
// Session helpers (token storage lives in api.js)
// ---------------------------------------------------------------------------

export function isLoggedIn() {
    return !!localStorage.getItem('access_token');
}

export function getUserRole() {
    return localStorage.getItem('user_role') || 'customer';
}

export async function logout() {
    try {
        await api.logout();
    } catch {
        // Even if the server blacklist call fails, clear the local session.
    }
    clearSession();
    window.location.href = 'login.html';
}
