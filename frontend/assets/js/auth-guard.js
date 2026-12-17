/**
 * Smart Hardware — Auth Guard
 * Single source of truth for login-gated actions and pages. Redirects always
 * include `?next=` (validated as a same-site storefront page).
 */

import { isLoggedIn, getUserRole } from './utils.js';

const LOGIN_PAGE = 'login.html';

export function currentDestination() {
    const { pathname, search, hash } = window.location;
    return pathname.split('/').pop() + search + hash;
}

/**
 * Only same-site relative storefront destinations are allowed, so a crafted
 * ?next=https://evil.example link can't bounce users off-site.
 */
export function safeDestination(next) {
    if (!next) return null;
    if (/^[a-z][a-z0-9+.-]*:/i.test(next)) return null;
    if (next.startsWith('//') || next.startsWith('\\')) return null;
    if (next.includes('\\')) return null;
    return /^[A-Za-z0-9._-]+\.html([?#].*)?$/.test(next) ? next : null;
}

export function getRedirectAfterLogin() {
    const params = new URLSearchParams(window.location.search);
    return safeDestination(params.get('next')) || 'index.html';
}

export function requireAuth(destination) {
    if (isLoggedIn()) return true;
    const next = encodeURIComponent(safeDestination(destination) || destination || currentDestination());
    window.location.href = `${LOGIN_PAGE}?next=${next}`;
    return false;
}

export function requireAuthPage(destination) {
    if (isLoggedIn()) return true;
    const next = encodeURIComponent(safeDestination(destination) || destination || currentDestination());
    window.location.replace(`${LOGIN_PAGE}?next=${next}`);
    return false;
}

export function redirectIfLoggedIn() {
    if (isLoggedIn()) {
        window.location.replace(getRedirectAfterLogin());
        return true;
    }
    return false;
}

export function isStaffRole() {
    const role = getUserRole();
    return role && role !== 'customer';
}
