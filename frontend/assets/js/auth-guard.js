/**
 * Smart Hardware — Auth Guard
 *
 * Central place for "you must be logged in to do this" checks.
 *
 * Browsing (home, product list, product detail) stays open to everyone.
 * Anything that touches a purchase or account is gated:
 *   - Add to cart / Buy now
 *   - Cart page, checkout
 *   - Wishlist, orders, profile
 *
 * After a successful login the user is sent back to wherever they were
 * trying to go, so a gated click never dead-ends on the login page.
 */

import { isLoggedIn, getUserRole } from './utils.js';

const LOGIN_PAGE = 'login.html';

// Where to return to, e.g. "product-detail.html?id=3" — path + query + hash.
function currentDestination() {
    const { pathname, search, hash } = window.location;
    return pathname.split('/').pop() + search + hash;
}

/**
 * Only same-site relative destinations are allowed, so a crafted
 * ?next=https://evil.example link can't be used to bounce users off-site.
 */
function safeDestination(next) {
    if (!next) return null;
    // Reject absolute URLs, protocol-relative URLs and backslash tricks.
    if (/^[a-z][a-z0-9+.-]*:/i.test(next)) return null;   // http:, https:, javascript:
    if (next.startsWith('//') || next.startsWith('\\')) return null;
    if (next.includes('\\')) return null;
    // Must look like a page in this folder.
    return /^[A-Za-z0-9._-]+\.html([?#].*)?$/.test(next) ? next : null;
}

export function getRedirectAfterLogin() {
    const params = new URLSearchParams(window.location.search);
    return safeDestination(params.get('next')) || 'index.html';
}

/**
 * Gate an action (button click). Returns false when the user must log in
 * first — callers should stop, the redirect is already in flight.
 *
 * @param {string} [destination] where to return to; defaults to current page
 */
export function requireAuth(destination) {
    if (isLoggedIn()) return true;
    const next = encodeURIComponent(destination || currentDestination());
    window.location.href = `${LOGIN_PAGE}?next=${next}`;
    return false;
}

/**
 * Gate a whole page. Call once at the top of a page script, before any
 * rendering, so protected content never flashes on screen.
 *
 * @param {string} [destination]
 */
export function requireAuthPage(destination) {
    if (isLoggedIn()) return true;
    const next = encodeURIComponent(destination || currentDestination());
    window.location.replace(`${LOGIN_PAGE}?next=${next}`);
    return false;
}

/**
 * Gate admin-only pages.
 */
export function requireAdminPage() {
    if (!requireAuthPage()) return false;
    const role = getUserRole();
    if (role === 'admin' || role === 'staff') return true;
    window.location.replace('index.html');
    return false;
}

/**
 * Used on login/register: if someone is already signed in there is nothing
 * useful to do on that page, so send them onward.
 */
export function redirectIfLoggedIn() {
    if (isLoggedIn()) {
        window.location.replace(getRedirectAfterLogin());
        return true;
    }
    return false;
}