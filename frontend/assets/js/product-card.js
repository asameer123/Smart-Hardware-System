/**
 * Smart Hardware — Shared Product Card Renderer
 * Used by home, product listing, related products, and search.
 */

import { formatCurrency } from './utils.js';
import { toggleWishlist, isInWishlist, updateWishlistBadge } from './wishlist.js';

/**
 * Render a single product card.
 * @param {Object} product - Product object from mock data or API
 * @param {Object} options - Optional overrides
 * @param {string} options.view - 'grid' or 'list'
 * @returns {string} HTML string
 */
export function renderProductCard(product, options = {}) {
    const { view = 'grid' } = options;

    if (view === 'list') {
        return renderListItem(product);
    }

    return renderGridCard(product);
}

function renderGridCard(product) {
    const stock = product.stock || {};
    const stockStatus = stock.status || (stock.quantity > 0 ? 'in_stock' : 'out_of_stock');
    const stockBadge = getStockBadge(stockStatus, stock.quantity);
    const discount = product.old_price
        ? Math.round((1 - parseFloat(product.price) / parseFloat(product.old_price)) * 100)
        : null;
    const rating = product.rating || 0;
    const reviewCount = product.review_count || 0;

    return `
        <div class="product-card" data-product-id="${product.id}">
            <div class="product-card-image">
                <img src="${product.image}" alt="${escapeHtml(product.name)}" loading="lazy">
                ${discount ? `<span class="product-card-badge badge badge-out-of-stock" style="background-color:var(--color-primary);color:#fff">-${discount}% OFF</span>` : ''}
                ${stockBadge ? `<span class="product-card-badge" style="top:${discount ? '36px' : '8px'}">${stockBadge}</span>` : ''}
                <button class="product-card-wishlist ${isInWishlist(product.id) ? 'active' : ''}" aria-label="Add to wishlist" onclick="window.toggleWishlistCard(${product.id}, event)">
                    <svg width="18" height="18" viewBox="0 0 24 24" fill="${isInWishlist(product.id) ? 'currentColor' : 'none'}" stroke="currentColor" stroke-width="2"><path d="M20.84 4.61a5.5 5.5 0 0 0-7.78 0L12 5.67l-1.06-1.06a5.5 5.5 0 0 0-7.78 7.78l1.06 1.06L12 21.23l7.78-7.78 1.06-1.06a5.5 5.5 0 0 0 0-7.78z"/></svg>
                </button>
            </div>
            <div class="product-card-body">
                <span class="product-card-sku">${escapeHtml(product.sku || '')}</span>
                <h3 class="product-card-title">${escapeHtml(product.name)}</h3>
                ${rating ? `
                <div class="product-card-rating">
                    <svg width="16" height="16" viewBox="0 0 24 24" fill="currentColor"><path d="M12 2l3.09 6.26L22 9.27l-5 4.87 1.18 6.88L12 17.77l-6.18 3.25L7 14.14 2 9.27l6.91-1.01L12 2z"/></svg>
                    <span>${rating}</span>
                    <span class="reviews">(${reviewCount} verified)</span>
                </div>` : ''}
                <div class="product-card-price-row">
                    <span class="product-card-price">${formatCurrency(product.price)}</span>
                    ${product.old_price ? `<span class="product-card-old-price">${formatCurrency(product.old_price)}</span>` : ''}
                </div>
                <button class="btn btn-primary btn-sm" onclick="window.addToCartHandler(${product.id})" ${stock.quantity === 0 ? 'disabled' : ''}>
                    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="9" cy="21" r="1"/><circle cx="20" cy="21" r="1"/><path d="M1 1h4l2.68 13.39a2 2 0 0 0 2 1.61h9.72a2 2 0 0 0 2-1.61L23 6H6"/></svg>
                    Add to Cart
                </button>
            </div>
        </div>
    `;
}

function renderListItem(product) {
    const stock = product.stock || {};
    const stockStatus = stock.status || (stock.quantity > 0 ? 'in_stock' : 'out_of_stock');
    const stockBadge = getStockBadge(stockStatus, stock.quantity);
    const rating = product.rating || 0;
    const reviewCount = product.review_count || 0;

    return `
        <div class="product-list-item" data-product-id="${product.id}">
            <div class="product-list-item-image">
                <img src="${product.image}" alt="${escapeHtml(product.name)}" loading="lazy">
            </div>
            <div class="product-list-item-body">
                <span class="product-card-sku">${escapeHtml(product.sku || '')}</span>
                <h3 class="product-list-item-title">${escapeHtml(product.name)}</h3>
                <p class="product-list-item-desc">${escapeHtml(product.description || '')}</p>
                <div class="product-card-rating">
                    <svg width="16" height="16" viewBox="0 0 24 24" fill="currentColor"><path d="M12 2l3.09 6.26L22 9.27l-5 4.87 1.18 6.88L12 17.77l-6.18 3.25L7 14.14 2 9.27l6.91-1.01L12 2z"/></svg>
                    <span>${rating}</span>
                    <span class="reviews">(${reviewCount} verified)</span>
                </div>
                <div class="product-list-item-footer">
                    <div class="product-card-price-row">
                        <span class="product-card-price">${formatCurrency(product.price)}</span>
                        ${product.old_price ? `<span class="product-card-old-price">${formatCurrency(product.old_price)}</span>` : ''}
                    </div>
                    <div class="flex items-center gap-2">
                        ${stockBadge}
                        <button class="btn btn-primary btn-sm" onclick="window.addToCartHandler(${product.id})" ${stock.quantity === 0 ? 'disabled' : ''}>
                            Add to Cart
                        </button>
                    </div>
                </div>
            </div>
        </div>
    `;
}

function getStockBadge(status, quantity) {
    switch (status) {
        case 'in_stock':
            return `<span class="badge badge-in-stock">In Stock</span>`;
        case 'low_stock':
            return `<span class="badge badge-low-stock">Low Stock (${quantity} left)</span>`;
        case 'out_of_stock':
            return `<span class="badge badge-out-of-stock">Out of Stock</span>`;
        default:
            return '';
    }
}

function escapeHtml(str) {
    const div = document.createElement('div');
    div.textContent = str;
    return div.innerHTML;
}

/**
 * Global handler for wishlist toggle from product cards.
 */
window.toggleWishlistCard = function(productId, event) {
    if (event) {
        event.preventDefault();
        event.stopPropagation();
    }
    const added = toggleWishlist(productId);
    updateWishlistBadge();

    // Update all cards for this product
    document.querySelectorAll(`[data-product-id="${productId}"] .product-card-wishlist`).forEach(btn => {
        btn.classList.toggle('active', added);
        const svg = btn.querySelector('svg');
        if (svg) svg.setAttribute('fill', added ? 'currentColor' : 'none');
    });

    // Show toast
    const toast = document.createElement('div');
    toast.className = `toast toast-${added ? 'success' : 'info'}`;
    toast.innerHTML = `<span>${added ? 'Added to wishlist' : 'Removed from wishlist'}</span>`;
    let container = document.querySelector('.toast-container');
    if (!container) {
        container = document.createElement('div');
        container.className = 'toast-container';
        document.body.appendChild(container);
    }
    container.appendChild(toast);
    setTimeout(() => toast.remove(), 3000);
};
