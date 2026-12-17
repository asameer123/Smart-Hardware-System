/**
 * Smart Hardware — Utility Functions
 */

// Format currency (Nepalese Rupee)
export function formatCurrency(amount) {
    return `NPR ${parseFloat(amount).toLocaleString('en-NP', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

// Format date
export function formatDate(dateString) {
    const date = new Date(dateString);
    return date.toLocaleDateString('en-NP', { year: 'numeric', month: 'short', day: 'numeric' });
}

// Format datetime
export function formatDateTime(dateString) {
    const date = new Date(dateString);
    return date.toLocaleString('en-NP', { year: 'numeric', month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' });
}

// Get relative time (e.g., "2 hours ago")
export function timeAgo(dateString) {
    const date = new Date(dateString);
    const now = new Date();
    const seconds = Math.floor((now - date) / 1000);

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

// Debounce function
export function debounce(func, wait) {
    let timeout;
    return function executedFunction(...args) {
        const later = () => {
            clearTimeout(timeout);
            func(...args);
        };
        clearTimeout(timeout);
        timeout = setTimeout(later, wait);
    };
}

// Show toast notification
export function showToast(message, type = 'info') {
    let container = document.querySelector('.toast-container');
    if (!container) {
        container = document.createElement('div');
        container.className = 'toast-container';
        document.body.appendChild(container);
    }

    const toast = document.createElement('div');
    toast.className = `toast toast-${type}`;
    toast.innerHTML = `
        <span>${message}</span>
        <button class="toast-close" onclick="this.parentElement.remove()">&times;</button>
    `;
    container.appendChild(toast);

    setTimeout(() => toast.remove(), 5000);
}

// Get query parameter from URL
export function getQueryParam(param) {
    const urlParams = new URLSearchParams(window.location.search);
    return urlParams.get(param);
}

// Set query parameter in URL
export function setQueryParam(param, value) {
    const url = new URL(window.location);
    url.searchParams.set(param, value);
    window.history.pushState({}, '', url);
}

// --- Email validation -------------------------------------------------------
// Only Google accounts are accepted (@gmail.com or any Google Workspace
// custom domain), so the domain must resolve to Google. Format rules are
// enforced separately so the user gets a specific reason for a rejection.
const GOOGLE_DOMAINS = new Set([
    'gmail.com',
    'googlemail.com',
]);

// Local part: letters/digits plus . _ % + - ; dots allowed but not leading,
// trailing or doubled. Total length capped at 64 per RFC 5321.
const LOCAL_PART = /^[A-Za-z0-9](?:[A-Za-z0-9._%+-]{0,62}[A-Za-z0-9_%+-])?$/;
// Each DNS label: starts and ends alphanumeric, hyphens allowed inside.
// Applied per label so dots in multi-part domains are handled correctly.
const DOMAIN_LABEL = /^[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?$/;

export function isGoogleDomain(domain) {
    const d = String(domain || '').toLowerCase().trim();
    if (!d) return false;
    if (GOOGLE_DOMAINS.has(d)) return true;
    // Google Workspace: <company>.google.com or <company>.googlemail.com
    return /\.google(mail)?\.com$/.test(d);
}

// Every dot-separated label must be a well-formed DNS label.
function hasValidDomainLabels(domain) {
    const labels = domain.split('.');
    return labels.every(label =>
        label.length >= 1 && label.length <= 63 && DOMAIN_LABEL.test(label)
    );
}

/**
 * Accept only well-formed Google email addresses.
 * Total length capped at 254 characters (RFC 5321).
 */
export function isValidEmail(email) {
    const value = String(email ?? '').trim();

    if (!value || value.length > 254) return false;
    if ((value.match(/@/g) || []).length !== 1) return false;

    const at = value.indexOf('@');
    const local = value.slice(0, at);
    const domain = value.slice(at + 1);

    if (local.includes('..')) return false;
    if (!LOCAL_PART.test(local)) return false;
    if (domain.includes('..')) return false;
    if (!domain.includes('.') || !hasValidDomainLabels(domain)) return false;

    return isGoogleDomain(domain);
}

// Human-readable reason an address was rejected (empty string when valid).
export function emailErrorMessage(email) {
    const value = String(email ?? '').trim();

    if (!value) return 'Email is required';
    if (value.length > 254) return 'Email is too long';
    if ((value.match(/@/g) || []).length !== 1) return 'Enter a single valid email address';

    const at = value.indexOf('@');
    const local = value.slice(0, at);
    const domain = value.slice(at + 1);

    if (!local || local.includes('..')) return 'Enter a valid email address';
    if (!LOCAL_PART.test(local)) return 'Enter a valid email address';
    if (!domain || !domain.includes('.') || !hasValidDomainLabels(domain)) {
        return 'Enter a valid email address';
    }
    if (!isGoogleDomain(domain)) {
        return 'Use a Google account (@gmail.com)';
    }
    return '';
}

// --- Nepali phone validation ---------------------------------------------
// Only two shapes are accepted:
//
//   Mobile   : 97XXXXXXXX (NTC) or 98XXXXXXXX (Ncell)  -> 10 digits
//   Landline : 0 + area code (1-2 digits) + 5-7 digits
//              e.g. 01-4412345, 061-461234, 051-520123
//
// A leading +977 country code is accepted. For landlines the trunk 0 that is
// dropped when writing an international number is restored automatically
// (+977 1-4412345 -> 01-4412345).
const NEPALI_MOBILE = /^9[78]\d{8}$/;
const NEPALI_LANDLINE = /^0\d{1,2}\d{5,7}$/;

// Strip formatting and normalise +977 / trunk-0 differences.
export function normalizePhone(phone) {
    let s = String(phone ?? '').trim().replace(/[\s\-().]/g, '');
    if (s.startsWith('+')) s = s.slice(1);
    if (s.startsWith('977')) {
        s = s.slice(3);
        // International landlines lose the leading 0; put it back.
        if (/^[1-9]/.test(s) && !/^9[78]/.test(s)) s = '0' + s;
    }
    return s;
}

export function isValidPhone(phone) {
    const s = normalizePhone(phone);
    return NEPALI_MOBILE.test(s) || NEPALI_LANDLINE.test(s);
}

export function isNepaliMobile(phone) {
    return NEPALI_MOBILE.test(normalizePhone(phone));
}

// Human-readable reason a number was rejected (empty string when valid).
// The message names the format the number actually looks like, so someone who
// typed a mobile doesn't get told their landline is wrong.
export function phoneErrorMessage(phone) {
    const s = normalizePhone(phone);
    if (!s) return 'Phone number is required';
    if (NEPALI_MOBILE.test(s) || NEPALI_LANDLINE.test(s)) return '';

    // Looks like a mobile: starts 9. Distinguish bad prefix from bad length.
    if (/^9/.test(s)) {
        return /^9[78]/.test(s)
            ? 'Nepali mobile numbers are 10 digits, e.g. 9812345678'
            : 'Nepali mobile numbers start with 97 or 98';
    }

    // Looks like a landline: starts 0.
    if (/^0/.test(s)) {
        return 'Enter a Nepali landline, e.g. 01-4412345 or 061-461234';
    }

    return 'Enter a Nepali mobile (98XXXXXXXX) or landline (01-XXXXXXX) number';
}

// Validate password (min 8 chars, 1 uppercase, 1 lowercase, 1 number)
export function isValidPassword(password) {
    return /^(?=.*[a-z])(?=.*[A-Z])(?=.*\d).{8,}$/.test(password);
}

// Get password strength (0-4)
export function getPasswordStrength(password) {
    let strength = 0;
    if (password.length >= 8) strength++;
    if (/[A-Z]/.test(password)) strength++;
    if (/[a-z]/.test(password)) strength++;
    if (/\d/.test(password)) strength++;
    return strength;
}

// Truncate text
export function truncate(text, maxLength) {
    if (text.length <= maxLength) return text;
    return text.substring(0, maxLength) + '...';
}

// Generate skeleton loader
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

// Confirm dialog
export function confirmDialog(title, message) {
    return new Promise((resolve) => {
        const overlay = document.createElement('div');
        overlay.className = 'modal-overlay active';
        overlay.innerHTML = `
            <div class="modal">
                <div class="modal-header">
                    <h3 class="modal-title">${title}</h3>
                </div>
                <div class="modal-body">
                    <p>${message}</p>
                </div>
                <div class="modal-footer">
                    <button class="btn btn-secondary" data-action="cancel">Cancel</button>
                    <button class="btn btn-danger" data-action="confirm">Confirm</button>
                </div>
            </div>
        `;
        document.body.appendChild(overlay);

        overlay.querySelector('[data-action="cancel"]').addEventListener('click', () => {
            overlay.remove();
            resolve(false);
        });
        overlay.querySelector('[data-action="confirm"]').addEventListener('click', () => {
            overlay.remove();
            resolve(true);
        });
    });
}

// Check if user is logged in
export function isLoggedIn() {
    return !!localStorage.getItem('access_token');
}

// Get current user role
export function getUserRole() {
    return localStorage.getItem('user_role') || 'customer';
}

// Require auth (redirect to login if not logged in)
export function requireAuth() {
    if (!isLoggedIn()) {
        window.location.href = 'login.html';
        return false;
    }
    return true;
}

// Require admin role
export function requireAdmin() {
    if (!requireAuth()) return false;
    const role = getUserRole();
    if (role !== 'admin' && role !== 'staff') {
        window.location.href = 'index.html';
        return false;
    }
    return true;
}

// Logout
export function logout() {
    localStorage.removeItem('access_token');
    localStorage.removeItem('refresh_token');
    localStorage.removeItem('user_role');
    window.location.href = 'login.html';
}
