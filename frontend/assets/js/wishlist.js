/**
 * Smart Hardware — Wishlist Module (server-backed)
 */

import api, { isLoggedIn } from './api.js';
import { requireAuth } from './auth-guard.js';

let items = [];
let productIds = new Set();
let loaded = false;
let loadPromise = null;

function extractItems(response) {
    if (Array.isArray(response)) return response;
    if (response && Array.isArray(response.results)) return response.results;
    return [];
}

function applyItems(list) {
    items = list.filter((item) => item && item.product);
    productIds = new Set(items.map((item) => Number(item.product.id)));
    loaded = true;
    syncWishlistButtons();
    updateWishlistBadge();
    window.dispatchEvent(new CustomEvent('wishlist:updated', { detail: getWishlist() }));
    return items;
}

export function getWishlist() {
    return items.map((item) => item.product);
}

export function getWishlistItems() {
    return [...items];
}

export function getWishlistCount() {
    return productIds.size;
}

export function isInWishlist(productId) {
    return productIds.has(Number(productId));
}

export function updateWishlistBadge() {
    const count = getWishlistCount();
    document.querySelectorAll('#wishlist-badge, [data-wishlist-badge]').forEach((badge) => {
        badge.textContent = count > 99 ? '99+' : String(count);
        badge.classList.toggle('hidden', count <= 0);
    });
    document.querySelectorAll('[data-wishlist-count]').forEach((node) => {
        node.textContent = String(count);
    });
    return count;
}

/** Update every rendered wishlist toggle button to match the server cache. */
export function syncWishlistButtons() {
    document.querySelectorAll('[data-wishlist-product]').forEach((button) => {
        const id = Number(button.getAttribute('data-wishlist-product'));
        const active = productIds.has(id);
        button.classList.toggle('active', active);
        button.setAttribute('aria-pressed', active ? 'true' : 'false');
        const icon = button.querySelector('.material-symbols-outlined');
        if (icon) icon.textContent = active ? 'favorite' : 'favorite_border';
        const label = button.getAttribute('data-wishlist-label');
        if (label) {
            const textNode = button.querySelector('[data-wishlist-text]');
            if (textNode) textNode.textContent = active ? 'Saved to wishlist' : label;
            else button.setAttribute('aria-label', active ? 'Remove from wishlist' : 'Add to wishlist');
        }
    });
}

export async function loadWishlist({ force = false } = {}) {
    if (!isLoggedIn()) {
        return applyItems([]);
    }
    if (loaded && !force) return items;
    if (loadPromise && !force) return loadPromise;
    loadPromise = api.getWishlist()
        .then((response) => applyItems(extractItems(response)))
        .catch((error) => {
            if (error?.status === 401) return applyItems([]);
            throw error;
        })
        .finally(() => { loadPromise = null; });
    return loadPromise;
}

/** Toggle (or explicitly add/remove) a product; returns the new membership state. */
export async function toggleWishlist(productId, desired) {
    if (!requireAuth()) return isInWishlist(productId);
    const id = Number(productId);
    const currentlyIn = productIds.has(id);
    const shouldAdd = desired === undefined ? !currentlyIn : !!desired;
    try {
        if (shouldAdd && !currentlyIn) {
            await api.addWishlist(id);
        } else if (!shouldAdd && currentlyIn) {
            await api.removeWishlist(id);
        }
    } catch (error) {
        if (!(error?.status === 404 && error?.code === 'ITEM_NOT_FOUND')) throw error;
    }
    await loadWishlist({ force: true });
    return productIds.has(id);
}

export async function removeFromWishlist(productId) {
    return toggleWishlist(productId, false);
}

export async function addToWishlist(productId) {
    return toggleWishlist(productId, true);
}

// Global handler used by card + detail buttons.
window.toggleWishlistCard = async function toggleWishlistCard(productId, event) {
    if (event) {
        event.preventDefault();
        event.stopPropagation();
    }
    const button = event?.currentTarget || null;
    if (button) button.disabled = true;
    try {
        const added = await toggleWishlist(productId);
        if (added !== null) {
            const { showToast } = await import('./utils.js');
            showToast(added ? 'Saved to your wishlist.' : 'Removed from your wishlist.', 'success');
        }
    } catch (error) {
        const { showToast } = await import('./utils.js');
        showToast(error?.message || 'Could not update your wishlist.', 'error');
    } finally {
        if (button) button.disabled = false;
    }
};
