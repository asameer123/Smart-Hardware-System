/**
 * Smart Hardware — Wishlist Module
 * Handles wishlist state, localStorage persistence, and badge updates.
 */

import { requireAuth } from './auth-guard.js';

const WISHLIST_KEY = 'sh_wishlist';

function getLocalWishlist() {
    const stored = localStorage.getItem(WISHLIST_KEY);
    if (stored) {
        try { return JSON.parse(stored); } catch { /* corrupted */ }
    }
    return [];
}

function saveLocalWishlist(wishlist) {
    localStorage.setItem(WISHLIST_KEY, JSON.stringify(wishlist));
}

export function getWishlist() {
    return getLocalWishlist();
}

export function getWishlistCount() {
    return getLocalWishlist().length;
}

export function isInWishlist(productId) {
    return getLocalWishlist().includes(productId);
}

export function toggleWishlist(productId) {
    // Wishlist is per-customer, so saving requires an account.
    if (!requireAuth()) return isInWishlist(productId);
    const wishlist = getLocalWishlist();
    const idx = wishlist.indexOf(productId);
    if (idx > -1) {
        wishlist.splice(idx, 1);
        saveLocalWishlist(wishlist);
        return false;
    } else {
        wishlist.push(productId);
        saveLocalWishlist(wishlist);
        return true;
    }
}

export function removeFromWishlist(productId) {
    const wishlist = getLocalWishlist().filter(id => id !== productId);
    saveLocalWishlist(wishlist);
}

export function clearWishlist() {
    localStorage.removeItem(WISHLIST_KEY);
}

export function updateWishlistBadge() {
    const badge = document.querySelector('.wishlist-badge');
    if (badge) {
        const count = getWishlistCount();
        badge.textContent = count;
        badge.style.display = count > 0 ? 'flex' : 'none';
    }
}
