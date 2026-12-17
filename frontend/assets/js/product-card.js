/**
 * Smart Hardware — Shared Product Card Renderer
 * Consumes the server-resolved `card_config` (published ProductCardSettings)
 * and renders real API product shapes. All dynamic strings are escaped.
 */

import {
    discountPercent, escapeHtml, isHexColor, originalPrice, productDisplayName,
    productImageUrl, productPlaceholderHtml, productSku, sellingPrice, starsHtml,
    stockLabel, stockQuantity, stockStatus, formatCurrency,
} from './utils.js';

const DEFAULT_CARD_CONFIG = {
    image_ratio: '1:1',
    image_fit: 'cover',
    show_image: true,
    show_title: true,
    show_sku: true,
    show_short_description: false,
    show_price: true,
    show_original_price: true,
    show_discount_badge: true,
    show_new_badge: true,
    show_bestseller_badge: true,
    show_featured_badge: true,
    show_stock_indicator: true,
    show_rating: true,
    show_review_count: true,
    show_wishlist: true,
    show_quick_view: false,
    show_add_to_cart: true,
    add_to_cart_text: 'Add to Cart',
    button_style: 'primary',
    background_color: '#FFFFFF',
    text_color: '#1B1C1A',
    border_color: '#E4E7EB',
    border_radius: 16,
    font_family: 'body',
    spacing: 'comfortable',
    badge_text: '',
    view: 'grid',
};

const RATIO_CLASS = {
    '1:1': 'ratio-1-1',
    '4:3': 'ratio-4-3',
    '3:4': 'ratio-3-4',
    '16:9': 'ratio-16-9',
};

const SPACING_CLASS = {
    compact: 'spacing-compact',
    comfortable: 'spacing-comfortable',
    spacious: 'spacing-spacious',
};

const BUTTON_CLASS = {
    primary: 'btn-primary',
    secondary: 'btn-secondary',
    outline: 'btn-outline',
    ghost: 'btn-ghost',
};

function resolveConfig(product, options) {
    const raw = product?.card_config && typeof product.card_config === 'object' ? product.card_config : {};
    const merged = { ...DEFAULT_CARD_CONFIG, ...raw };
    if (options.view) merged.view = options.view;
    return merged;
}

function cardStyle(config) {
    const styles = [];
    if (isHexColor(config.background_color)) styles.push(`background-color:${config.background_color}`);
    if (isHexColor(config.text_color)) styles.push(`--card-text:${config.text_color}`);
    if (isHexColor(config.border_color)) styles.push(`border-color:${config.border_color}`);
    const radius = Number.parseInt(config.border_radius, 10);
    if (Number.isFinite(radius) && radius >= 0 && radius <= 48) styles.push(`border-radius:${radius}px`);
    return styles.length ? ` style="${styles.join(';')}"` : '';
}

function cardClasses(config, extra = '') {
    const classes = ['product-card', 'configurable'];
    classes.push(RATIO_CLASS[config.image_ratio] || 'ratio-1-1');
    classes.push(SPACING_CLASS[config.spacing] || 'spacing-comfortable');
    classes.push(`font-${['body', 'heading', 'mono'].includes(config.font_family) ? config.font_family : 'body'}`);
    classes.push(config.image_fit === 'contain' ? 'image-fit-contain' : 'image-fit-cover');
    if (config.view === 'list') classes.push('is-list');
    if (extra) classes.push(extra);
    return classes.join(' ');
}

function mediaMarkup(product, config) {
    const name = productDisplayName(product);
    const imageUrl = productImageUrl(product);
    if (!config.show_image) {
        return '';
    }
    const media = imageUrl
        ? `<img class="product-card-img" src="${escapeHtml(imageUrl)}" alt="${escapeHtml(name)}" loading="lazy">`
        : productPlaceholderHtml();
    return `
        <div class="product-card-image product-media${imageUrl ? ' has-image' : ''}">
            ${media}
            ${productPlaceholderHtml()}
        </div>
    `;
}

function badgesMarkup(product, config) {
    const badges = [];
    const discount = discountPercent(product);
    if (config.show_discount_badge && discount > 0) {
        badges.push(`<span class="badge badge-sale">-${discount}%</span>`);
    }
    if (config.badge_text) {
        badges.push(`<span class="badge badge-custom">${escapeHtml(config.badge_text)}</span>`);
    }
    if (config.show_new_badge) {
        const created = new Date(product.created_at);
        if (!Number.isNaN(created.getTime()) && (Date.now() - created.getTime()) < 30 * 24 * 60 * 60 * 1000) {
            badges.push('<span class="badge badge-new">New</span>');
        }
    }
    if (config.show_bestseller_badge && product.is_bestseller) {
        badges.push('<span class="badge badge-bestseller">Bestseller</span>');
    }
    if (config.show_featured_badge && product.is_featured) {
        badges.push('<span class="badge badge-featured">Featured</span>');
    }
    return badges.length ? `<div class="product-card-badge">${badges.join('')}</div>` : '';
}

function wishlistMarkup(product, config) {
    if (!config.show_wishlist) return '';
    const name = productDisplayName(product);
    const id = Number(product.id);
    return `
        <button type="button" class="product-card-wishlist" data-wishlist-product="${id}"
                aria-label="Add ${escapeHtml(name)} to wishlist" aria-pressed="false"
                onclick="toggleWishlistCard(${id}, event)">
            <span class="material-symbols-outlined">favorite_border</span>
        </button>
    `;
}

function stockMarkup(product, config) {
    if (!config.show_stock_indicator) return '';
    const status = stockStatus(product);
    const qty = stockQuantity(product);
    let label = stockLabel(status);
    if (status === 'low_stock' && qty > 0) label = `Only ${qty} left`;
    return `<div class="product-card-stock"><span class="badge badge-${status.replace(/_/g, '-')}">${escapeHtml(label)}</span></div>`;
}

function ratingMarkup(product, config) {
    if (!config.show_rating && !config.show_review_count) return '';
    const rating = Number(product.rating) || 0;
    const count = Number(product.review_count) || 0;
    if (rating <= 0 && count === 0) {
        return config.show_rating ? '<div class="product-card-rating"><span class="reviews">No ratings yet</span></div>' : '';
    }
    const stars = config.show_rating && rating > 0 ? `<span class="stars">${starsHtml(rating)}</span><span>${rating.toFixed(1)}</span>` : '';
    const reviews = config.show_review_count ? `<span class="reviews">${count > 0 ? `(${count})` : ''}</span>` : '';
    return `<div class="product-card-rating">${stars}${reviews}</div>`;
}

function priceMarkup(product, config) {
    if (!config.show_price) return '';
    const price = formatCurrency(sellingPrice(product));
    const original = config.show_original_price ? originalPrice(product) : null;
    const old = original ? `<span class="product-card-old-price">${escapeHtml(formatCurrency(original))}</span>` : '';
    return `
        <div class="product-card-price-row">
            <span class="product-card-price price">${escapeHtml(price)}</span>
            ${old}
        </div>
    `;
}

function actionMarkup(product, config, { compact = false } = {}) {
    const id = Number(product.id);
    const status = stockStatus(product);
    const available = status !== 'out_of_stock';
    const buttonText = config.add_to_cart_text || 'Add to Cart';
    const buttonClass = BUTTON_CLASS[config.button_style] || 'btn-primary';
    const actions = [];
    if (config.show_add_to_cart) {
        actions.push(`
            <button type="button" class="btn ${buttonClass} btn-sm product-card-add"
                    ${available ? '' : 'disabled'}
                    onclick="addToCartHandler(${id}, event)">
                <span class="material-symbols-outlined">${available ? 'add_shopping_cart' : 'remove_shopping_cart'}</span>
                <span>${escapeHtml(available ? buttonText : 'Out of stock')}</span>
            </button>
        `);
    }
    if (config.show_quick_view) {
        actions.push(`
            <a href="product-detail.html?id=${id}" class="btn btn-outline btn-sm">
                <span class="material-symbols-outlined">visibility</span>
                <span>Quick view</span>
            </a>
        `);
    }
    if (!actions.length) return '';
    return `<div class="product-card-actions${compact ? ' compact' : ''}">${actions.join('')}</div>`;
}

function renderGridCard(product, config) {
    const name = productDisplayName(product);
    const sku = productSku(product);
    const id = Number(product.id);
    const categoryName = product.category?.name || '';
    return `
        <article class="${cardClasses(config)}" data-product-id="${id}"${cardStyle(config)}>
            ${mediaMarkup(product, config)}
            ${badgesMarkup(product, config)}
            ${wishlistMarkup(product, config)}
            <div class="product-card-body">
                ${config.show_sku && sku ? `<div class="product-card-sku">${escapeHtml(sku)}</div>` : ''}
                ${config.show_title ? `
                    <h3 class="product-card-title">
                        <a href="product-detail.html?id=${id}">${escapeHtml(name)}</a>
                    </h3>
                ` : ''}
                ${config.show_short_description && product.short_description
                    ? `<p class="product-card-desc">${escapeHtml(product.short_description)}</p>` : ''}
                ${categoryName ? `<div class="product-card-category">${escapeHtml(categoryName)}</div>` : ''}
                ${ratingMarkup(product, config)}
                ${priceMarkup(product, config)}
                ${stockMarkup(product, config)}
                ${actionMarkup(product, config)}
            </div>
        </article>
    `;
}

function renderListItem(product, config) {
    const name = productDisplayName(product);
    const sku = productSku(product);
    const id = Number(product.id);
    const imageUrl = productImageUrl(product);
    const media = config.show_image
        ? `<div class="product-list-item-image product-media${imageUrl ? ' has-image' : ''}">
                ${imageUrl ? `<img class="product-card-img" src="${escapeHtml(imageUrl)}" alt="${escapeHtml(name)}" loading="lazy">` : ''}
                ${productPlaceholderHtml()}
           </div>`
        : '';
    const listConfig = { ...config, show_short_description: true };
    return `
        <article class="${cardClasses(config, 'product-list-item')}" data-product-id="${id}"${cardStyle(config)}>
            ${media}
            <div class="product-list-item-body">
                <div class="product-card-topline">
                    <div>
                        ${config.show_sku && sku ? `<div class="product-card-sku">${escapeHtml(sku)}</div>` : ''}
                        ${config.show_title ? `<h3 class="product-list-item-title"><a href="product-detail.html?id=${id}">${escapeHtml(name)}</a></h3>` : ''}
                    </div>
                    ${wishlistMarkup(product, config)}
                </div>
                ${product.short_description ? `<p class="product-list-item-desc">${escapeHtml(product.short_description)}</p>` : ''}
                <div class="product-list-item-meta">
                    ${ratingMarkup(product, config)}
                    ${stockMarkup(product, config)}
                    ${badgesMarkup(product, { ...listConfig, show_new_badge: listConfig.show_new_badge, show_bestseller_badge: listConfig.show_bestseller_badge })}
                </div>
                <div class="product-list-item-footer">
                    ${priceMarkup(product, config)}
                    ${actionMarkup(product, config, { compact: true })}
                </div>
            </div>
        </article>
    `;
}

/**
 * Render a single product card.
 * @param {Object} product Product from the API (includes resolved card_config)
 * @param {Object} options { view?: 'grid' | 'list' }
 */
export function renderProductCard(product, options = {}) {
    const config = resolveConfig(product, options);
    return config.view === 'list' ? renderListItem(product, config) : renderGridCard(product, config);
}

/** Replace broken product images with the placeholder treatment. */
if (typeof document !== 'undefined') {
    document.addEventListener('error', (event) => {
        const target = event.target;
        if (target && target.matches && target.matches('img.product-card-img, img.product-media-img')) {
            const wrapper = target.closest('.product-media');
            if (wrapper) {
                wrapper.classList.remove('has-image');
                target.remove();
            }
        }
    }, true);
}
