/**
 * Smart Hardware — Shared Header, Navigation, Notifications & Layout init
 * CMS/navigation/categories and notifications are server-backed (no mock data).
 */

import api, { isLoggedIn, getStoredUser, setStoredUser } from './api.js';
import { getCartCount, updateCartBadge, loadCart, addToCart } from './cart.js';
import { escapeHtml, logout, safeLink, safeUrl, showToast, timeAgo } from './utils.js';
import { renderFooter } from './footer.js';
import {
    loadWishlist, getWishlistCount, updateWishlistBadge, syncWishlistButtons,
} from './wishlist.js';
import {
    loadStorefrontSettings, getCachedSettings, applyTheme, businessName, FALLBACK_SETTINGS,
} from './storefront.js';

let notificationItems = [];
let notificationsLoaded = false;
let notificationsPromise = null;

// ---------------------------------------------------------------------------
// Header rendering
// ---------------------------------------------------------------------------

function navItemsFromSettings(settings) {
    const configured = Array.isArray(settings.navigation) ? settings.navigation : [];
    const mapped = configured.map((item) => {
        if (typeof item === 'string') return { label: item, url: safeLink(item), key: '' };
        if (!item || typeof item !== 'object') return null;
        const label = String(item.label || item.title || '').trim();
        const url = safeLink(item.url || item.href || '');
        if (!label) return null;
        return { label, url, key: String(item.key || '') };
    }).filter(Boolean);
    if (mapped.length) return mapped;
    return [
        { label: 'Shop', url: 'products.html', key: 'shop' },
        { label: 'Wishlist', url: 'wishlist.html', key: 'wishlist' },
        { label: 'My Orders', url: 'my-orders.html', key: 'orders' },
    ];
}

function activeNav(item, activePage) {
    if (item.key && item.key === activePage) return true;
    if (activePage === 'shop' && item.url.startsWith('products.html')) return true;
    if (activePage === 'wishlist' && item.url.startsWith('wishlist.html')) return true;
    if (activePage === 'orders' && item.url.startsWith('my-orders.html')) return true;
    if (activePage === 'profile' && item.url.startsWith('profile.html')) return true;
    return false;
}

function flattenCategories(categories, depth = 0, maxDepth = 2) {
    if (!Array.isArray(categories) || depth > maxDepth) return [];
    const flat = [];
    categories.forEach((category) => {
        if (!category || category.id === undefined) return;
        flat.push({
            id: category.id,
            name: category.name || 'Unnamed category',
            depth,
            product_count: Number(category.product_count) || 0,
        });
        if (Array.isArray(category.children) && category.children.length) {
            flat.push(...flattenCategories(category.children, depth + 1, maxDepth));
        }
    });
    return flat;
}

export function renderHeader(activePage = '', settings = FALLBACK_SETTINGS, categories = []) {
    const header = document.getElementById('site-header');
    if (!header) return;

    // Skip link target: make <main> programmatically focusable (keep an existing id if present).
    const mainEl = document.querySelector('main');
    if (mainEl && !mainEl.id) mainEl.id = 'main-content';
    if (mainEl) mainEl.setAttribute('tabindex', '-1');
    const skipTarget = mainEl?.id || 'main-content';

    const loggedIn = isLoggedIn();
    const user = getStoredUser();
    const name = businessName(settings);
    const logoUrl = safeUrl(settings.logo_url);
    const navItems = navItemsFromSettings(settings);
    const searchCategories = flattenCategories(categories, 0, 1);
    const searchParams = new URLSearchParams(window.location.search);
    const currentSearch = activePage === 'shop' ? (searchParams.get('search') || '') : '';
    const currentCategory = activePage === 'shop' ? (searchParams.get('category') || '') : '';
    const wishlistCount = getWishlistCount();
    const cartCount = getCartCount();

    const desktopNav = navItems.map((item) => `
        <a href="${escapeHtml(item.url)}" class="nav-link${activeNav(item, activePage) ? ' active' : ''}">${escapeHtml(item.label)}</a>
    `).join('');

    const mobileNav = navItems.map((item) => `
        <a href="${escapeHtml(item.url)}" class="${activeNav(item, activePage) ? 'active' : ''}">
            <span class="material-symbols-outlined">chevron_right</span>${escapeHtml(item.label)}
        </a>
    `).join('');

    header.innerHTML = `
        <a href="#${escapeHtml(skipTarget)}" class="skip-link">Skip to main content</a>
        <header class="store-header">
            <div class="header-main">
                <div class="header-container">
                    <button class="nav-toggle" id="nav-toggle" aria-label="Open menu" aria-expanded="false" aria-controls="mobile-menu">
                        <span class="material-symbols-outlined">menu</span>
                    </button>
                    <a href="index.html" class="logo">
                        ${logoUrl
                            ? `<img src="${escapeHtml(logoUrl)}" alt="" width="32" height="32" class="logo-image">`
                            : `<svg width="32" height="32" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true">
                                <path d="M14.7 6.3a1 1 0 0 0 0 1.4l1.6 1.6a1 1 0 0 0 1.4 0l3.77-3.77a6 6 0 0 1-7.94 7.94l-6.91 6.91a2.12 2.12 0 0 1-3-3l6.91-6.91a6 6 0 0 1 7.94-7.94l-3.76 3.76z"/>
                            </svg>`}
                        <span>${escapeHtml(name)}</span>
                    </a>
                    <div class="search-bar" role="search">
                        <select class="search-category" aria-label="Filter search by category">
                            <option value="">All Categories</option>
                            ${searchCategories.map((category) => `
                                <option value="${escapeHtml(category.id)}" ${String(category.id) === String(currentCategory) ? 'selected' : ''}>${escapeHtml(category.name)}</option>
                            `).join('')}
                        </select>
                        <input type="search" class="search-input" placeholder="Search for products..." aria-label="Search products" value="${escapeHtml(currentSearch)}">
                        <button type="button" class="search-btn" aria-label="Search">
                            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true">
                                <circle cx="11" cy="11" r="8"/><path d="m21 21-4.35-4.35"/>
                            </svg>
                        </button>
                    </div>
                    <nav class="header-nav" aria-label="Primary navigation">
                        ${desktopNav}
                    </nav>
                    <div class="header-actions">
                        <a href="wishlist.html" class="icon-btn wishlist-btn" aria-label="Wishlist">
                            <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true">
                                <path d="M20.84 4.61a5.5 5.5 0 0 0-7.78 0L12 5.67l-1.06-1.06a5.5 5.5 0 0 0-7.78 7.78l1.06 1.06L12 21.23l7.78-7.78 1.06-1.06a5.5 5.5 0 0 0 0-7.78z"/>
                            </svg>
                            <span class="cart-badge${wishlistCount > 0 ? '' : ' hidden'}" id="wishlist-badge">${wishlistCount > 99 ? '99+' : wishlistCount}</span>
                        </a>
                        ${loggedIn ? `
                            <button type="button" class="icon-btn notification-btn optional-action" id="notification-bell" aria-label="Notifications" aria-expanded="false" aria-controls="notification-popover">
                                <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true">
                                    <path d="M18 8A6 6 0 0 0 6 8c0 7-3 9-3 9h18s-3-2-3-9"/><path d="M13.73 21a2 2 0 0 1-3.46 0"/>
                                </svg>
                                <span class="notification-dot hidden" id="notification-dot"></span>
                            </button>
                        ` : ''}
                        <a href="cart.html" class="icon-btn cart-btn" aria-label="Cart">
                            <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true">
                                <circle cx="9" cy="21" r="1"/><circle cx="20" cy="21" r="1"/>
                                <path d="M1 1h4l2.68 13.39a2 2 0 0 0 2 1.61h9.72a2 2 0 0 0 2-1.61L23 6H6"/>
                            </svg>
                            <span class="cart-badge${cartCount > 0 ? '' : ' hidden'}" id="cart-badge">${cartCount > 99 ? '99+' : cartCount}</span>
                        </a>
                        ${loggedIn ? `
                            <div class="user-menu">
                                <button type="button" class="user-avatar" aria-label="Account menu" aria-haspopup="true">
                                    <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true">
                                        <path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/>
                                    </svg>
                                </button>
                                <div class="user-dropdown">
                                    <div class="user-dropdown-header">
                                        <strong id="header-user-name">${escapeHtml(user.name || 'My account')}</strong>
                                        <span>${escapeHtml(user.email || '')}</span>
                                    </div>
                                    <a href="profile.html">My Profile</a>
                                    <a href="my-orders.html">My Orders</a>
                                    <a href="wishlist.html">Wishlist</a>
                                    <a href="#" class="logout-link">Logout</a>
                                </div>
                            </div>
                        ` : `
                            <a href="login.html" class="btn btn-primary btn-sm">Login</a>
                        `}
                    </div>
                </div>
            </div>
            <nav class="mobile-menu" id="mobile-menu" aria-label="Mobile navigation">
                ${mobileNav}
                <a href="cart.html" class="${activePage === 'cart' ? 'active' : ''}"><span class="material-symbols-outlined">shopping_cart</span> Cart</a>
                ${loggedIn
                    ? `<a href="profile.html" class="${activePage === 'profile' ? 'active' : ''}"><span class="material-symbols-outlined">person</span> My Profile</a>
                       <a href="#" class="logout-link"><span class="material-symbols-outlined">logout</span> Logout</a>`
                    : `<a href="login.html"><span class="material-symbols-outlined">login</span> Login / Register</a>`}
            </nav>
        </header>
        <div class="mobile-menu-scrim" id="mobile-menu-scrim"></div>
        <div class="scrim" id="notification-scrim"></div>
        <div class="notification-popover" id="notification-popover" aria-label="Notifications"></div>
    `;

    bindHeaderEvents(header);
}

function bindHeaderEvents(header) {
    const searchInput = header.querySelector('.search-input');
    const searchBtn = header.querySelector('.search-btn');
    const searchCategory = header.querySelector('.search-category');

    function doSearch() {
        const params = new URLSearchParams();
        const query = searchInput?.value.trim();
        const category = searchCategory?.value;
        if (query) params.set('search', query);
        if (category) params.set('category', category);
        window.location.href = `products.html${params.toString() ? `?${params}` : ''}`;
    }

    searchBtn?.addEventListener('click', doSearch);
    searchInput?.addEventListener('keydown', (event) => {
        if (event.key === 'Enter') {
            event.preventDefault();
            doSearch();
        }
    });

    header.querySelectorAll('.logout-link').forEach((link) => {
        link.addEventListener('click', (event) => {
            event.preventDefault();
            logout();
        });
    });

    const navToggle = header.querySelector('#nav-toggle');
    const mobileMenu = header.querySelector('#mobile-menu');
    const menuScrim = header.querySelector('#mobile-menu-scrim');
    const closeMenu = () => {
        if (!mobileMenu) return;
        mobileMenu.classList.remove('open');
        menuScrim?.classList.remove('open');
        navToggle?.setAttribute('aria-expanded', 'false');
        const icon = navToggle?.querySelector('.material-symbols-outlined');
        if (icon) icon.textContent = 'menu';
    };
    if (navToggle && mobileMenu) {
        navToggle.addEventListener('click', (event) => {
            event.stopPropagation();
            const open = mobileMenu.classList.toggle('open');
            menuScrim?.classList.toggle('open', open);
            navToggle.setAttribute('aria-expanded', String(open));
            const icon = navToggle.querySelector('.material-symbols-outlined');
            if (icon) icon.textContent = open ? 'close' : 'menu';
        });
        mobileMenu.querySelectorAll('a').forEach((link) => {
            link.addEventListener('click', () => {
                if (!link.classList.contains('logout-link')) closeMenu();
            });
        });
        menuScrim?.addEventListener('click', closeMenu);
        window.addEventListener('resize', () => {
            if (window.innerWidth >= 1024) closeMenu();
        });
        document.addEventListener('keydown', (event) => {
            if (event.key === 'Escape' && mobileMenu.classList.contains('open')) {
                closeMenu();
                navToggle?.focus();
            }
        });
    }
}

// ---------------------------------------------------------------------------
// Notifications (server-backed)
// ---------------------------------------------------------------------------

const NOTIFICATION_META = {
    payment: { title: 'Payment', icon: 'payments', color: 'var(--color-success)' },
    new_order: { title: 'Order', icon: 'shopping_bag', color: 'var(--color-primary)' },
    status_change: { title: 'Order update', icon: 'local_shipping', color: 'var(--color-info)' },
    low_stock: { title: 'Stock alert', icon: 'inventory_2', color: 'var(--color-warning)' },
    price_alert: { title: 'Price alert', icon: 'trending_down', color: 'var(--color-warning)' },
};

function notificationMeta(type) {
    return NOTIFICATION_META[type] || { title: 'Notification', icon: 'notifications', color: 'var(--color-slate)' };
}

function renderNotifications() {
    const popover = document.getElementById('notification-popover');
    const dot = document.getElementById('notification-dot');
    if (!popover) return;

    const unreadCount = notificationItems.filter((item) => !item.is_read).length;
    if (dot) dot.classList.toggle('hidden', unreadCount === 0);

    const listHtml = notificationItems.length
        ? notificationItems.map((item) => {
            const meta = notificationMeta(item.type);
            return `
                <div class="notification-item${item.is_read ? '' : ' unread'}" data-id="${escapeHtml(item.id)}" role="button" tabindex="0">
                    <div class="notification-item-icon" style="background-color:${meta.color}1A;color:${meta.color}">
                        <span class="material-symbols-outlined">${meta.icon}</span>
                    </div>
                    <div class="notification-item-body">
                        <div class="notification-item-title-row">
                            <span class="notification-item-title">${escapeHtml(meta.title)}</span>
                            ${item.is_read ? '' : '<span class="notification-unread-dot"></span>'}
                        </div>
                        <p class="notification-item-text">${escapeHtml(item.message || '')}</p>
                        <div class="notification-item-meta">
                            <span>${escapeHtml(timeAgo(item.created_at))}</span>
                        </div>
                    </div>
                </div>
            `;
        }).join('')
        : `<div class="notification-empty">
                <span class="material-symbols-outlined">notifications_none</span>
                <p>${notificationsLoaded ? 'No notifications yet.' : 'Loading notifications…'}</p>
           </div>`;

    popover.innerHTML = `
        <div class="notification-popover-header">
            <div class="notification-popover-title">
                Notifications
                ${unreadCount > 0 ? `<span class="notification-popover-count">${unreadCount} new</span>` : ''}
            </div>
            <button type="button" class="btn btn-ghost btn-sm" id="mark-all-read-btn" ${unreadCount ? '' : 'disabled'}>
                <span class="material-symbols-outlined">done_all</span>
                Mark all read
            </button>
        </div>
        <div class="notification-list">${listHtml}</div>
    `;

    popover.querySelector('#mark-all-read-btn')?.addEventListener('click', async (event) => {
        event.stopPropagation();
        if (!unreadCount) return;
        try {
            await api.markAllNotificationsRead();
            notificationItems = notificationItems.map((item) => ({ ...item, is_read: true }));
            renderNotifications();
        } catch (error) {
            showToast(error?.message || 'Could not mark notifications as read.', 'error');
        }
    });

    popover.querySelectorAll('.notification-item').forEach((node) => {
        const markRead = async () => {
            const id = node.getAttribute('data-id');
            const item = notificationItems.find((entry) => String(entry.id) === String(id));
            if (!item || item.is_read) return;
            try {
                await api.markNotificationRead(id);
                item.is_read = true;
                renderNotifications();
            } catch (error) {
                showToast(error?.message || 'Could not update notification.', 'error');
            }
        };
        node.addEventListener('click', markRead);
        node.addEventListener('keydown', (event) => {
            if (event.key === 'Enter' || event.key === ' ') {
                event.preventDefault();
                markRead();
            }
        });
    });
}

async function hydrateNotifications({ force = false } = {}) {
    if (!isLoggedIn()) {
        notificationItems = [];
        notificationsLoaded = true;
        renderNotifications();
        return [];
    }
    if (notificationsLoaded && !force) return notificationItems;
    if (notificationsPromise && !force) return notificationsPromise;
    notificationsPromise = api.getNotifications({ page_size: 20 })
        .then((data) => {
            notificationItems = Array.isArray(data?.results) ? data.results : (Array.isArray(data) ? data : []);
            notificationsLoaded = true;
            renderNotifications();
            return notificationItems;
        })
        .catch((error) => {
            if (error?.status === 401) {
                notificationItems = [];
                notificationsLoaded = true;
                renderNotifications();
                return [];
            }
            throw error;
        })
        .finally(() => { notificationsPromise = null; });
    return notificationsPromise;
}

function initNotifications() {
    const bell = document.getElementById('notification-bell');
    const popover = document.getElementById('notification-popover');
    const scrim = document.getElementById('notification-scrim');
    if (!bell || !popover || !scrim) return;

    renderNotifications();

    const closePopover = () => {
        popover.classList.remove('active');
        scrim.classList.remove('active');
        bell.setAttribute('aria-expanded', 'false');
    };

    bell.addEventListener('click', async (event) => {
        event.stopPropagation();
        const open = !popover.classList.contains('active');
        popover.classList.toggle('active', open);
        scrim.classList.toggle('active', open);
        bell.setAttribute('aria-expanded', String(open));
        if (open) {
            try {
                await hydrateNotifications({ force: true });
            } catch (error) {
                showToast(error?.message || 'Could not load notifications.', 'error');
            }
        }
    });
    scrim.addEventListener('click', closePopover);
    document.addEventListener('keydown', (event) => {
        if (event.key === 'Escape') closePopover();
    });
    hydrateNotifications().catch(() => {});
}

// ---------------------------------------------------------------------------
// Layout initialization + shared cart handler
// ---------------------------------------------------------------------------

function installGlobalHandlers() {
    window.addToCartHandler = async function addToCartHandler(productId, event) {
        if (event) {
            event.preventDefault();
            event.stopPropagation();
        }
        const button = event?.currentTarget || null;
        let originalHtml = '';
        if (button) {
            originalHtml = button.innerHTML;
            button.disabled = true;
            button.innerHTML = '<span class="material-symbols-outlined spin">progress_activity</span><span>Adding…</span>';
        }
        try {
            const cart = await addToCart(productId, 1);
            if (cart) showToast('Added to cart.', 'success');
        } catch (error) {
            showToast(error?.message || 'Could not add this product to your cart.', 'error');
        } finally {
            if (button) {
                button.disabled = false;
                button.innerHTML = originalHtml;
            }
        }
    };
}

export async function initLayout(activePage = '') {
    const settingsPromise = loadStorefrontSettings();
    const categoriesPromise = api.getCategories().catch(() => []);
    const [settings, categories] = await Promise.all([settingsPromise, categoriesPromise]);
    applyTheme(settings);
    renderHeader(activePage, settings, Array.isArray(categories) ? categories : []);
    renderFooter(settings, Array.isArray(categories) ? categories : []);
    installGlobalHandlers();
    updateCartBadge();
    updateWishlistBadge();
    initNotifications();

    if (isLoggedIn()) {
        // Validate/refresh session + hydrate server-backed counters after paint.
        api.me()
            .then((user) => {
                setStoredUser(user);
                const nameNode = document.getElementById('header-user-name');
                if (nameNode && user?.name) nameNode.textContent = user.name;
            })
            .catch(() => {});
        Promise.allSettled([
            loadCart({ force: true }),
            loadWishlist({ force: true }).then(() => syncWishlistButtons()),
        ]);
    }
    return { settings, categories: Array.isArray(categories) ? categories : [] };
}

export { getCachedSettings };
