/**
 * Smart Hardware — Cart Module
 * Handles cart state, localStorage persistence, and UI updates.
 */

import api from './api.js';
import { formatCurrency } from './utils.js';
import { requireAuth } from './auth-guard.js';

const CART_KEY = 'sh_cart';

// Get cart from localStorage or create empty
function getLocalCart() {
    const stored = localStorage.getItem(CART_KEY);
    if (stored) {
        try { return JSON.parse(stored); } catch { /* corrupted */ }
    }
    return { items: [], subtotal: '0.00', item_count: 0 };
}

// Save cart to localStorage
function saveLocalCart(cart) {
    localStorage.setItem(CART_KEY, JSON.stringify(cart));
}

// Clear cart from localStorage
function clearLocalCart() {
    localStorage.removeItem(CART_KEY);
}

// Calculate totals
function calculateTotals(items) {
    const subtotal = items.reduce((sum, item) => sum + parseFloat(item.line_total), 0);
    const itemCount = items.reduce((sum, item) => sum + item.quantity, 0);
    return { subtotal: subtotal.toFixed(2), item_count: itemCount };
}

// Add item to cart
// Browsing is open, buying is not: signed-out visitors are sent to login with
// `?next=` set so they return here afterwards. Gating in this function rather
// than in each button covers every current and future caller at once.
// Returns the updated cart, or null if the visitor was redirected to login.
export async function addToCart(productId, quantity = 1) {
    if (!requireAuth()) return null;

    const cart = getLocalCart();
    const existing = cart.items.find(i => i.product.id === productId);

    if (existing) {
        existing.quantity += quantity;
        existing.line_total = (parseFloat(existing.product.price) * existing.quantity).toFixed(2);
    } else {
        // Fetch product details from API
        const product = await api.getProduct(productId);
        if (!product) throw new Error('Product not found');
        cart.items.push({
            id: Date.now(),
            product: { id: product.id, name: product.name, sku: product.sku, price: product.price, image: product.image },
            quantity: quantity,
            line_total: (parseFloat(product.price) * quantity).toFixed(2),
        });
    }

    const totals = calculateTotals(cart.items);
    cart.subtotal = totals.subtotal;
    cart.item_count = totals.item_count;
    saveLocalCart(cart);
    return cart;
}

// Update item quantity
export async function updateCartItem(itemId, quantity) {
    const cart = getLocalCart();
    const item = cart.items.find(i => i.id === itemId);
    if (!item) throw new Error('Item not found');

    if (quantity <= 0) {
        return removeCartItem(itemId);
    }

    item.quantity = quantity;
    item.line_total = (parseFloat(item.product.price) * quantity).toFixed(2);
    const totals = calculateTotals(cart.items);
    cart.subtotal = totals.subtotal;
    cart.item_count = totals.item_count;
    saveLocalCart(cart);
    return cart;
}

// Remove item from cart
export async function removeCartItem(itemId) {
    const cart = getLocalCart();
    cart.items = cart.items.filter(i => i.id !== itemId);
    const totals = calculateTotals(cart.items);
    cart.subtotal = totals.subtotal;
    cart.item_count = totals.item_count;
    saveLocalCart(cart);
    return cart;
}

// Get current cart
export function getCart() {
    return getLocalCart();
}

// Clear entire cart
export function clearCart() {
    clearLocalCart();
}

// Get cart item count (for badge)
export function getCartCount() {
    return getLocalCart().item_count;
}

// Update cart badge in header
export function updateCartBadge() {
    const badge = document.querySelector('.cart-badge');
    if (badge) {
        const count = getCartCount();
        badge.textContent = count;
        badge.style.display = count > 0 ? 'flex' : 'none';
    }
}

// Render cart page
export async function renderCartPage() {
    const container = document.getElementById('cart-container');
    if (!container) return;

    // The cart itself is personal data — gate the whole page.
    if (!requireAuth('cart.html')) return;

    const cart = getLocalCart();

    if (cart.items.length === 0) {
        container.innerHTML = `
            <div class="empty-state">
                <svg class="empty-state-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5">
                    <circle cx="9" cy="21" r="1"/><circle cx="20" cy="21" r="1"/>
                    <path d="M1 1h4l2.68 13.39a2 2 0 0 0 2 1.61h9.72a2 2 0 0 0 2-1.61L23 6H6"/>
                </svg>
                <h3 class="empty-state-title">Your cart is empty</h3>
                <p class="empty-state-text">Looks like you haven't added anything yet.</p>
                <a href="products.html" class="btn btn-primary">Start Shopping</a>
            </div>
        `;
        return;
    }

    const deliveryFee = 200;
    const total = (parseFloat(cart.subtotal) + deliveryFee).toFixed(2);

    container.innerHTML = `
        <div class="cart-layout">
            <div class="cart-items">
                <h2>Your Cart (${cart.item_count} items)</h2>
                ${cart.items.map(item => `
                    <div class="cart-item card" data-item-id="${item.id}">
                        <div class="cart-item-details">
                            <p class="cart-item-price">${formatCurrency(item.product.price)}</p>
                        </div>
                        <div class="cart-item-actions">
                            <div class="quantity-stepper">
                                <button class="stepper-btn" data-action="decrease">-</button>
                                <input type="number" value="${item.quantity}" min="1" class="stepper-input" readonly>
                                <button class="stepper-btn" data-action="increase">+</button>
                            </div>
                            <p class="cart-item-total">${formatCurrency(item.line_total)}</p>
                            <button class="btn btn-ghost btn-icon btn-remove" data-action="remove">
                                <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                                    <path d="M3 6h18M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2m3 0v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6"/>
                                </svg>
                            </button>
                        </div>
                    </div>
                `).join('')}
            </div>
            <div class="cart-summary card">
                <h3>Order Summary</h3>
                <div class="summary-row">
                    <span>Subtotal</span>
                    <span>${formatCurrency(cart.subtotal)}</span>
                </div>
                <div class="summary-row">
                    <span>Delivery Fee</span>
                    <span>${formatCurrency(deliveryFee)}</span>
                </div>
                <div class="summary-row summary-total">
                    <span>Total</span>
                    <span>${formatCurrency(total)}</span>
                </div>
                <a href="checkout.html" class="btn btn-primary btn-lg" style="width: 100%; margin-top: var(--space-4);">Proceed to Checkout</a>
                <a href="products.html" class="btn btn-ghost" style="width: 100%; margin-top: var(--space-2);">Continue Shopping</a>
            </div>
        </div>
    `;

    // Attach event listeners
    container.querySelectorAll('.cart-item').forEach(itemEl => {
        const itemId = parseInt(itemEl.dataset.itemId);
        const input = itemEl.querySelector('.stepper-input');

        itemEl.querySelector('[data-action="decrease"]').addEventListener('click', async () => {
            const newQty = parseInt(input.value) - 1;
            if (newQty > 0) {
                await updateCartItem(itemId, newQty);
                renderCartPage();
            }
        });

        itemEl.querySelector('[data-action="increase"]').addEventListener('click', async () => {
            const newQty = parseInt(input.value) + 1;
            await updateCartItem(itemId, newQty);
            renderCartPage();
        });

        itemEl.querySelector('[data-action="remove"]').addEventListener('click', async () => {
            await removeCartItem(itemId);
            renderCartPage();
            updateCartBadge();
        });
    });
}
