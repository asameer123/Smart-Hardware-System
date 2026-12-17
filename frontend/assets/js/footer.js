/**
 * Smart Hardware — Footer (CMS-driven)
 * Uses settings.footer when configured, otherwise renders factual store links,
 * real categories and CMS contact details.
 */

import { businessName, FALLBACK_SETTINGS } from './storefront.js';
import { escapeHtml, safeLink, safeUrl } from './utils.js';

function renderCmsColumns(columns) {
    return columns.map((column) => {
        const title = String(column?.title || '').trim();
        const links = Array.isArray(column?.links) ? column.links : [];
        if (!title && !links.length) return '';
        return `
            <div class="footer-col">
                ${title ? `<h4>${escapeHtml(title)}</h4>` : ''}
                <ul>
                    ${links.map((link) => {
                        if (!link) return '';
                        if (typeof link === 'string') {
                            return `<li><a href="${escapeHtml(safeLink(link))}">${escapeHtml(link)}</a></li>`;
                        }
                        const label = String(link.label || link.text || link.url || '').trim();
                        if (!label) return '';
                        return `<li><a href="${escapeHtml(safeLink(link.url))}">${escapeHtml(label)}</a></li>`;
                    }).join('')}
                </ul>
            </div>
        `;
    }).join('');
}

function renderSocialLinks(social) {
    if (!social) return '';
    const entries = Array.isArray(social)
        ? social.map((item) => [item?.label || item?.name || item?.url, item?.url])
        : Object.entries(social);
    const links = entries
        .map(([label, url]) => {
            const href = safeUrl(url);
            if (!href) return '';
            return `<li><a href="${escapeHtml(href)}" target="_blank" rel="noopener noreferrer">${escapeHtml(label || url)}</a></li>`;
        })
        .filter(Boolean);
    if (!links.length) return '';
    return `
        <div class="footer-col">
            <h4>Follow us</h4>
            <ul>${links.join('')}</ul>
        </div>
    `;
}

export function renderFooter(settings = FALLBACK_SETTINGS, categories = []) {
    const footer = document.getElementById('site-footer');
    if (!footer) return;

    const name = businessName(settings);
    const cmsFooter = settings.footer && typeof settings.footer === 'object' ? settings.footer : {};
    const cmsColumns = Array.isArray(cmsFooter.columns) ? cmsFooter.columns : [];
    const description = String(cmsFooter.description || cmsFooter.tagline || '').trim();
    const copyright = String(cmsFooter.copyright || '').trim();

    const contactItems = [];
    if (settings.address) contactItems.push(`<li>${escapeHtml(settings.address)}</li>`);
    if (settings.contact_phone) contactItems.push(`<li>${escapeHtml(settings.contact_phone)}</li>`);
    if (settings.contact_email) contactItems.push(`<li>${escapeHtml(settings.contact_email)}</li>`);

    const categoryLinks = (Array.isArray(categories) ? categories : []).slice(0, 6).map((category) => `
        <li><a href="products.html?category=${encodeURIComponent(category.id)}">${escapeHtml(category.name || 'Unnamed category')}</a></li>
    `).join('');

    let columnsHtml;
    if (cmsColumns.length) {
        columnsHtml = renderCmsColumns(cmsColumns);
        if (contactItems.length) {
            columnsHtml += `
                <div class="footer-col">
                    <h4>Contact</h4>
                    <ul>${contactItems.join('')}</ul>
                </div>
            `;
        }
        columnsHtml += renderSocialLinks(settings.social_links);
    } else {
        columnsHtml = `
            <div class="footer-col">
                <h4>${escapeHtml(name)}</h4>
                ${description ? `<p>${escapeHtml(description)}</p>` : ''}
                <ul class="footer-inline-links">
                    <li><a href="products.html">Shop all products</a></li>
                    <li><a href="wishlist.html">Wishlist</a></li>
                    <li><a href="my-orders.html">Track orders</a></li>
                </ul>
            </div>
            <div class="footer-col">
                <h4>Categories</h4>
                <ul>
                    ${categoryLinks || '<li><a href="products.html">Browse the catalog</a></li>'}
                </ul>
            </div>
            <div class="footer-col">
                <h4>Account</h4>
                <ul>
                    <li><a href="profile.html">My profile</a></li>
                    <li><a href="my-orders.html">My orders</a></li>
                    <li><a href="login.html">Sign in / Register</a></li>
                </ul>
            </div>
            <div class="footer-col">
                <h4>Contact</h4>
                ${contactItems.length
                    ? `<ul>${contactItems.join('')}</ul>`
                    : '<ul><li>Contact details will appear here once added in the website settings.</li></ul>'}
                ${socialLinksFallback(settings.social_links)}
            </div>
        `;
    }

    const year = new Date().getFullYear();
    footer.innerHTML = `
        <footer class="store-footer">
            <div class="footer-container">
                <div class="footer-grid">${columnsHtml}</div>
                <div class="footer-bottom">
                    <p>${escapeHtml(copyright || `© ${year} ${name}. All rights reserved.`)}</p>
                </div>
            </div>
        </footer>
    `;
}

function socialLinksFallback(social) {
    if (!social) return '';
    const entries = Array.isArray(social)
        ? social.map((item) => [item?.label || item?.name || item?.url, item?.url])
        : Object.entries(social);
    const links = entries
        .map(([label, url]) => {
            const href = safeUrl(url);
            if (!href) return '';
            return `<li><a href="${escapeHtml(href)}" target="_blank" rel="noopener noreferrer">${escapeHtml(label || url)}</a></li>`;
        })
        .filter(Boolean);
    return links.length ? `<ul class="footer-social">${links.join('')}</ul>` : '';
}
