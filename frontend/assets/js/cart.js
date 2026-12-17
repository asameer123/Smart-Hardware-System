/**
 * Smart Hardware — Cart Module (server-backed)
 * Prices, stock and totals are always recalculated by the backend. The only
 * client-side merge is de-duplicating line items returned by the API.
 */

import api, { isLoggedIn } from './api.js';
import { requireAuth } from './auth-guard.js';

const EMPTY_CART = Object.freeze({ id: null, items: [], subtotal: '0.00', item_count: 0, updated_at: null });

let cartState = { ...EMPTY_CART, items: [] };
let loaded = false;
let loadPromise = null;

function normalizeCart(raw) {
    const data = raw && typeof raw === 'object' ? raw : {};
    const items = Array.isArray(data.items)
        ? data.items.filter((item) => item && item.product).map((item) => ({
            product_id: Number(item.product_id ?? item.product?.id),
            quantity: Math.max(1, Number(item.quantity) || 1),
            unit_price: String(item.unit_price ?? item.product?.selling_price ?? '0.00'),
            line_total: String(item.line_total ?? '0.00'),
            product: item.product,
        }))
        : [];
    const itemCount = Number.isFinite(Number(data.item_count))
        ? Number(data.item_count)
        : items.reduce((sum, item) => sum + item.quantity, 0);
    return {
        id: data.id ?? null,
        items,
        subtotal: String(data.subtotal ?? '0.00'),
        item_count: itemCount,
        updated_at: data.updated_at ?? null,
    };
}

function setCart(raw) {
    cartState = normalizeCart(raw);
    loaded = true;
    updateCartBadge();
    window.dispatchEvent(new CustomEvent('cart:updated', { detail: cartState }));
    return cartState;
}

export function getCart() {
    return cartState;
}

export function getCartCount() {
    return Number(cartState.item_count) || 0;
}

export function updateCartBadge() {
    const count = getCartCount();
    document.querySelectorAll('#cart-badge, .cart-badge[data-cart-badge]').forEach((badge) => {
        badge.textContent = count > 99 ? '99+' : String(count);
        badge.classList.toggle('hidden', count <= 0);
    });
    document.querySelectorAll('[data-cart-count]').forEach((node) => {
        node.textContent = String(count);
    });
    return count;
}

export async function loadCart({ force = false } = {}) {
    if (!isLoggedIn()) {
        loaded = true;
        cartState = { ...EMPTY_CART, items: [] };
        updateCartBadge();
        return cartState;
    }
    if (loaded && !force) return cartState;
    if (loadPromise && !force) return loadPromise;
    loadPromise = api.getCart()
        .then((data) => setCart(data))
        .catch((error) => {
            if (error?.status === 401) {
                cartState = { ...EMPTY_CART, items: [] };
                updateCartBadge();
                return cartState;
            }
            throw error;
        })
        .finally(() => { loadPromise = null; });
    return loadPromise;
}

export async function addToCart(productId, quantity = 1) {
    if (!requireAuth()) return null;
    const qty = Math.max(1, Number.parseInt(quantity, 10) || 1);
    const data = await api.addToCart(productId, qty);
    return setCart(data);
}

export async function updateCartItem(productId, quantity) {
    const qty = Number.parseInt(quantity, 10) || 0;
    if (qty <= 0) return removeCartItem(productId);
    const data = await api.updateCartItem(productId, qty);
    return setCart(data);
}

export async function removeCartItem(productId) {
    const data = await api.removeCartItem(productId);
    return setCart(data);
}

export async function clearCart() {
    if (!isLoggedIn()) {
        cartState = { ...EMPTY_CART, items: [] };
        updateCartBadge();
        return cartState;
    }
    const data = await api.clearCart();
    return setCart(data);
}

/**
 * Clear the in-memory cart after the backend creates an order (the server
 * already cleared the persisted cart inside create_order).
 */
export function resetCartLocal() {
    cartState = { ...EMPTY_CART, items: [] };
    loaded = true;
    updateCartBadge();
    window.dispatchEvent(new CustomEvent('cart:updated', { detail: cartState }));
    return cartState;
}

export function findCartItem(productId) {
    return cartState.items.find((item) => Number(item.product_id) === Number(productId));
}
