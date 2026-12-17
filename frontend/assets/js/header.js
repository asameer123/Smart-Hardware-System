/**
 * Smart Hardware — Shared Header & Notifications
 * Renders consistent header and notification popover across all storefront pages.
 */

import { getCartCount, updateCartBadge } from './cart.js';
import { isLoggedIn, logout } from './utils.js';
import { renderFooter } from './footer.js';
import { getWishlistCount, updateWishlistBadge } from './wishlist.js';

// Render header
export function renderHeader(activePage = '') {
    const header = document.getElementById('site-header');
    if (!header) return;

    const loggedIn = isLoggedIn();
    const cartCount = getCartCount();

    header.innerHTML = `
        <header class="store-header">
            <div class="header-main">
                <div class="header-container">
                    <button class="nav-toggle" id="nav-toggle" aria-label="Open menu" aria-expanded="false" aria-controls="mobile-menu">
                        <span class="material-symbols-outlined">menu</span>
                    </button>
                    <a href="index.html" class="logo">
                        <svg width="32" height="32" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                            <path d="M14.7 6.3a1 1 0 0 0 0 1.4l1.6 1.6a1 1 0 0 0 1.4 0l3.77-3.77a6 6 0 0 1-7.94 7.94l-6.91 6.91a2.12 2.12 0 0 1-3-3l6.91-6.91a6 6 0 0 1 7.94-7.94l-3.76 3.76z"/>
                        </svg>
                        <span>Smart Hardware</span>
                    </a>
                    <div class="search-bar">
                        <select class="search-category">
                            <option value="">All Categories</option>
                            <option value="1">Electrical</option>
                            <option value="5">Plumbing</option>
                            <option value="8">Tools</option>
                            <option value="11">Pumps</option>
                            <option value="12">Hardware</option>
                        </select>
                        <input type="text" class="search-input" placeholder="Search for products...">
                        <button class="search-btn">
                            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                                <circle cx="11" cy="11" r="8"/><path d="m21 21-4.35-4.35"/>
                            </svg>
                        </button>
                    </div>
                    <nav class="header-nav">
                        <a href="products.html" class="nav-link ${activePage === 'shop' ? 'active' : ''}">Shop</a>
                        <a href="products.html" class="nav-link">Categories</a>
                    </nav>
                    <div class="header-actions">
                        <a href="wishlist.html" class="icon-btn wishlist-btn" aria-label="Wishlist">
                            <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                                <path d="M20.84 4.61a5.5 5.5 0 0 0-7.78 0L12 5.67l-1.06-1.06a5.5 5.5 0 0 0-7.78 7.78l1.06 1.06L12 21.23l7.78-7.78 1.06-1.06a5.5 5.5 0 0 0 0-7.78z"/>
                            </svg>
                            <span class="wishlist-badge" style="display:none;position:absolute;top:2px;right:2px;min-width:18px;height:18px;border-radius:50%;background-color:var(--color-primary);color:#fff;font-size:10px;font-weight:700;align-items:center;justify-content:center;padding:0 4px">0</span>
                        </a>
                        <button class="icon-btn notification-btn optional-action" id="notification-bell" aria-label="Notifications">
                            <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                                <path d="M18 8A6 6 0 0 0 6 8c0 7-3 9-3 9h18s-3-2-3-9"/><path d="M13.73 21a2 2 0 0 1-3.46 0"/>
                            </svg>
                            <span class="notification-dot" id="notification-dot" style="display:none;position:absolute;top:6px;right:6px;width:8px;height:8px;border-radius:50%;background-color:var(--color-primary)"></span>
                        </button>
                        <a href="cart.html" class="icon-btn cart-btn" aria-label="Cart">
                            <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                                <circle cx="9" cy="21" r="1"/><circle cx="20" cy="21" r="1"/>
                                <path d="M1 1h4l2.68 13.39a2 2 0 0 0 2 1.61h9.72a2 2 0 0 0 2-1.61L23 6H6"/>
                            </svg>
                            <span class="cart-badge" style="display: ${cartCount > 0 ? 'flex' : 'none'}">${cartCount}</span>
                        </a>
                        ${loggedIn ? `
                            <div class="user-menu">
                                <button class="user-avatar" aria-label="Account menu">
                                    <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                                        <path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/>
                                    </svg>
                                </button>
                                <div class="user-dropdown">
                                    <a href="profile.html">My Profile</a>
                                    <a href="my-orders.html">My Orders</a>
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
            <a href="index.html" class="${activePage === 'home' ? 'active' : ''}"><span class="material-symbols-outlined">home</span> Home</a>
            <a href="products.html" class="${activePage === 'shop' ? 'active' : ''}"><span class="material-symbols-outlined">storefront</span> Shop</a>
            <a href="products.html"><span class="material-symbols-outlined">category</span> Categories</a>
            <a href="wishlist.html"><span class="material-symbols-outlined">favorite</span> Wishlist</a>
            <a href="cart.html"><span class="material-symbols-outlined">shopping_cart</span> Cart</a>
            <a href="my-orders.html"><span class="material-symbols-outlined">receipt_long</span> My Orders</a>
            <a href="profile.html"><span class="material-symbols-outlined">person</span> My Profile</a>
            ${loggedIn
                ? `<a href="#" class="logout-link"><span class="material-symbols-outlined">logout</span> Logout</a>`
                : `<a href="login.html"><span class="material-symbols-outlined">login</span> Login / Register</a>`}
        </nav>
        </header>
        <div class="mobile-menu-scrim" id="mobile-menu-scrim"></div>
        <div class="scrim" id="notification-scrim"></div>
        <div class="notification-popover" id="notification-popover"></div>
    `;

    // Search functionality
    const searchInput = header.querySelector('.search-input');
    const searchBtn = header.querySelector('.search-btn');
    const searchCategory = header.querySelector('.search-category');

    function doSearch() {
        const query = searchInput.value.trim();
        const category = searchCategory.value;
        const params = new URLSearchParams();
        if (query) params.set('search', query);
        if (category) params.set('category', category);
        window.location.href = `products.html?${params.toString()}`;
    }

    searchBtn.addEventListener('click', doSearch);
    searchInput.addEventListener('keypress', (e) => {
        if (e.key === 'Enter') doSearch();
    });

    const logoutLinks = header.querySelectorAll('.logout-link');
    logoutLinks.forEach((link) => {
        link.addEventListener('click', (e) => {
            e.preventDefault();
            logout();
        });
    });

    // Mobile menu
    const navToggle = header.querySelector('#nav-toggle');
    const mobileMenu = header.querySelector('#mobile-menu');
    const menuScrim = header.querySelector('#mobile-menu-scrim');

    function closeMenu() {
        if (!mobileMenu) return;
        mobileMenu.classList.remove('open');
        if (menuScrim) menuScrim.classList.remove('open');
        if (navToggle) {
            navToggle.setAttribute('aria-expanded', 'false');
            const icon = navToggle.querySelector('.material-symbols-outlined');
            if (icon) icon.textContent = 'menu';
        }
    }

    if (navToggle && mobileMenu) {
        navToggle.addEventListener('click', (e) => {
            e.stopPropagation();
            const open = mobileMenu.classList.toggle('open');
            if (menuScrim) menuScrim.classList.toggle('open', open);
            navToggle.setAttribute('aria-expanded', String(open));
            const icon = navToggle.querySelector('.material-symbols-outlined');
            if (icon) icon.textContent = open ? 'close' : 'menu';
        });

        mobileMenu.querySelectorAll('a').forEach((link) => {
            link.addEventListener('click', () => {
                if (!link.classList.contains('logout-link')) closeMenu();
            });
        });

        if (menuScrim) menuScrim.addEventListener('click', closeMenu);
        window.addEventListener('resize', () => {
            if (window.innerWidth >= 1024) closeMenu();
        });
        document.addEventListener('keydown', (e) => {
            if (e.key === 'Escape') closeMenu();
        });
    }

    // Notifications
    initNotifications();
}

function initNotifications() {
    const bell = document.getElementById('notification-bell');
    const popover = document.getElementById('notification-popover');
    const scrim = document.getElementById('notification-scrim');
    const dot = document.getElementById('notification-dot');

    if (!bell || !popover || !scrim) return;

    // Mock notifications
    const notifications = [
        { id: 1, type: 'order', title: 'Order #SH-10482 Confirmed', text: 'Commercial dispatch initiated for 3 items (Bosch 500W Drill, Finolex Cable, MCB). ETA: 6:00 PM today.', time: '12 mins ago', node: 'YARD-04', unread: true },
        { id: 2, type: 'shipping', title: 'Flatbed Fleet Dispatched', text: 'Tata Ultra Flatbed #KA-04-E-8821 en route to Metro Industrial Hub Yard 4B.', time: '2 hours ago', node: null, unread: true },
        { id: 3, type: 'delivered', title: 'Order #SH-10390 Delivered', text: 'Signed by Site Supervisor Anand M. at New Road Project Yard. E-Way challan generated.', time: 'Yesterday, 4:15 PM', node: 'EWAY #8841-2911', unread: false },
        { id: 4, type: 'price', title: 'Price Alert: Copper Wire', text: 'Finolex 2.5mm Copper Wire dropped by 16% — now NPR 2,850/roll.', time: '2 days ago', node: null, unread: false },
    ];

    const unreadCount = notifications.filter(n => n.unread).length;
    if (dot && unreadCount > 0) dot.style.display = 'block';

    const typeIcons = {
        order: 'shopping_bag',
        shipping: 'local_shipping',
        delivered: 'inventory_2',
        price: 'trending_down'
    };

    const typeColors = {
        order: 'var(--color-primary)',
        shipping: 'var(--color-info)',
        delivered: 'var(--color-success)',
        price: 'var(--color-warning)'
    };

    popover.innerHTML = `
        <div class="notification-popover-header">
            <div class="notification-popover-title">
                Notifications
                <span class="notification-popover-count">${unreadCount} New</span>
            </div>
            <button class="btn btn-ghost btn-sm" onclick="markAllRead()">
                <span class="material-symbols-outlined">done_all</span>
                Mark all read
            </button>
        </div>
        <div class="notification-popover-filters">
            <button class="chip active">All (${notifications.length})</button>
            <button class="chip">Orders (3)</button>
            <button class="chip">Price Alerts (1)</button>
        </div>
        <div class="notification-list">
            ${notifications.map(n => `
                <div class="notification-item ${n.unread ? 'unread' : ''}" data-id="${n.id}">
                    <div class="notification-item-icon" style="background-color:${typeColors[n.type]}15;color:${typeColors[n.type]}">
                        <span class="material-symbols-outlined">${typeIcons[n.type]}</span>
                    </div>
                    <div class="notification-item-body">
                        <div class="notification-item-title-row">
                            <span class="notification-item-title">${n.title}</span>
                            ${n.unread ? '<span class="notification-unread-dot"></span>' : ''}
                        </div>
                        <p class="notification-item-text">${n.text}</p>
                        <div class="notification-item-meta">
                            <span>${n.time}</span>
                            ${n.node ? `<span class="notification-node">${n.node}</span>` : ''}
                        </div>
                    </div>
                </div>
            `).join('')}
        </div>
    `;

    function togglePopover(e) {
        e.stopPropagation();
        popover.classList.toggle('active');
        scrim.classList.toggle('active');
        if (popover.classList.contains('active') && dot) {
            dot.style.display = 'none';
        }
    }

    bell.addEventListener('click', togglePopover);
    scrim.addEventListener('click', () => {
        popover.classList.remove('active');
        scrim.classList.remove('active');
    });

    // Mark all read
    window.markAllRead = function() {
        popover.querySelectorAll('.notification-unread-dot').forEach(d => d.remove());
        popover.querySelectorAll('.notification-item').forEach(item => item.classList.remove('unread'));
        popover.querySelectorAll('.notification-popover-count').forEach(c => c.textContent = '0 New');
        if (dot) dot.style.display = 'none';
    };
}

// Initialize header and footer
export function initLayout(activePage = '') {
    renderHeader(activePage);
    renderFooter();
    updateCartBadge();
    updateWishlistBadge();
}
