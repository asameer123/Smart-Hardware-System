/**
 * Unit tests for storefront pure helpers (validators, escaping, product display).
 * Run: cd frontend && npm test   (Node >= 20, no dependencies required)
 */
import test from 'node:test';
import assert from 'node:assert/strict';

class MemoryStorage {
    constructor() { this.map = new Map(); }
    getItem(key) { return this.map.has(key) ? this.map.get(key) : null; }
    setItem(key, value) { this.map.set(key, String(value)); }
    removeItem(key) { this.map.delete(key); }
    clear() { this.map.clear(); }
}

globalThis.localStorage = new MemoryStorage();
globalThis.window = {
    location: { origin: 'http://localhost:8080', pathname: '/storefront/index.html', search: '', hash: '', replace() {} },
};

const u = await import('../assets/js/utils.js');

test('escapeHtml escapes all HTML metacharacters', () => {
    assert.equal(
        u.escapeHtml(`<img src=x onerror="alert('x')"> & \`tick\``),
        '&lt;img src=x onerror=&quot;alert(&#39;x&#39;)&quot;&gt; &amp; &#96;tick&#96;',
    );
    assert.equal(u.escapeHtml(null), '');
    assert.equal(u.nl2br('a\nb'), 'a<br>b');
});

test('safeUrl only allows http(s) URLs', () => {
    assert.equal(u.safeUrl(''), '');
    assert.equal(u.safeUrl('javascript:alert(1)'), '');
    assert.equal(u.safeUrl('data:text/html,<script>alert(1)</script>'), '');
    assert.equal(u.safeUrl('https://cdn.example.com/a.png'), 'https://cdn.example.com/a.png');
    assert.equal(u.safeUrl('/uploads/a.png'), 'http://localhost:8080/uploads/a.png');
});

test('safeLink allows relative links and http(s), blocks script/data/custom schemes', () => {
    assert.equal(u.safeLink('products.html?category=2'), 'products.html?category=2');
    assert.equal(u.safeLink('/storefront/index.html'), '/storefront/index.html');
    assert.equal(u.safeLink('https://example.com/promo'), 'https://example.com/promo');
    assert.equal(u.safeLink('javascript:alert(1)'), '#');
    assert.equal(u.safeLink('DATA:text/html,x'), '#');
    assert.equal(u.safeLink('vbscript:msgbox(1)'), '#');
    assert.equal(u.safeLink('mailto:sales@example.com', '/fallback'), '/fallback');
    assert.equal(u.safeLink('', '/fallback'), '/fallback');
});

test('formatting helpers handle edge cases', () => {
    assert.equal(u.formatCurrency('not-a-number'), 'NPR 0.00');
    assert.match(u.formatCurrency(1234.5), /^NPR 1,234\.50$/);
    assert.equal(u.formatDate(''), '—');
    assert.equal(u.formatDate('not-a-date'), '—');
    assert.match(u.formatDate('2026-01-15'), /2026/);
    assert.equal(u.truncate('hello world', 8), 'hello wo...');
    assert.equal(u.truncate('short', 10), 'short');
    assert.equal(u.pluralize(1, 'item', 'items'), '1 item');
    assert.equal(u.pluralize(3, 'item', 'items'), '3 items');
    assert.equal(u.isHexColor('#F26A1B'), true);
    assert.equal(u.isHexColor('#ff'), false);
    assert.equal(u.isHexColor('red'), false);
});

test('product display helpers handle blank names, missing images and stock', () => {
    assert.equal(u.productDisplayName({ product_name: '   ' }), 'Untitled product');
    assert.equal(u.productDisplayName({ name: '  Drill  ' }), 'Drill');
    assert.equal(u.productDisplayName(null), 'Untitled product');
    assert.equal(u.productImageUrl({ image: 'javascript:alert(1)' }), '');
    assert.equal(u.productSku({ product_sku: ' SKU-1 ' }), 'SKU-1');
    assert.equal(u.sellingPrice({ selling_price: '99.50' }), 99.5);
    assert.equal(u.sellingPrice({ price: '12' }), 12);
    assert.equal(u.discountPercent({ selling_price: 80, old_price: 100 }), 20);
    assert.equal(u.discountPercent({ selling_price: 80, discount_percent: 15 }), 15);

    assert.equal(u.stockStatus({ available_stock: 0, stock_status: 'in_stock' }), 'out_of_stock');
    assert.equal(u.stockStatus({ available_stock: 2, stock_status: 'low_stock' }), 'low_stock');
    assert.equal(u.stockStatus({ available_stock: 9, stock_status: 'in_stock' }), 'in_stock');
    assert.equal(u.stockQuantity({ available_stock: -3 }), 0);
    assert.equal(u.stockQuantity({ stock_quantity: 4 }), 4);
    assert.equal(u.stockLabel('in_stock'), 'In stock');
    assert.equal(u.stockLabel('low_stock'), 'Low stock');
    assert.equal(u.stockLabel('out_of_stock'), 'Out of stock');
});

test('placeholder and star markup escape interpolated text', () => {
    const html = u.productPlaceholderHtml('<b>No image</b>', true);
    assert.ok(html.includes('product-image-placeholder compact'));
    assert.ok(html.includes('&lt;b&gt;No image&lt;/b&gt;'));
    assert.ok(!html.includes('<b>No image</b>'));
    assert.equal((u.starsHtml(3.6).match(/filled/g) || []).length, 4);
    assert.equal((u.starsHtml(0, false).match(/star_border/g) || []).length, 0);
});

test('isValidEmail accepts Google accounts only and rejects spoofed domains', () => {
    for (const email of ['user@gmail.com', 'first.last+tag@googlemail.com', 'staff@school.google.com']) {
        assert.equal(u.isValidEmail(email), true, email);
    }
    for (const email of [
        'user@yahoo.com', 'user@gmail.com.evil.com', 'user@evilgmail.com', 'a..b@gmail.com',
        'user@gmail', '@gmail.com', 'user@gmail.com ', 'two@@gmail.com',
    ]) {
        // Trailing/leading spaces are trimmed by isValidEmail.
        if (email === 'user@gmail.com ') { assert.equal(u.isValidEmail(email), true); continue; }
        assert.equal(u.isValidEmail(email), false, email);
    }
    assert.equal(u.emailErrorMessage(''), 'Email is required');
    assert.equal(u.emailErrorMessage('user@yahoo.com'), 'Use a Google account (@gmail.com)');
    assert.equal(u.emailErrorMessage('user@gmail.com'), '');
});

test('phone validation accepts 7-15 digits with optional + country code and separators', () => {
    for (const phone of ['9812345678', '+977 98-1234-5678', '(01) 4567890', '+1 (415) 555-2671', '1234567', '+123456789012345']) {
        assert.equal(u.isValidPhone(phone), true, phone);
    }
    for (const phone of ['', '12345', '1234567890123456', 'abc', '+', '98abcd1234', '++9779812345678']) {
        assert.equal(u.isValidPhone(phone), false, phone);
    }
    assert.equal(u.normalizePhone('+977 (98) 1234-5678'), '+9779812345678');
    assert.equal(u.phoneErrorMessage(''), 'Phone number is required');
    assert.equal(u.phoneErrorMessage('123'), 'Enter a valid phone number (7–15 digits, optional + country code)');
    assert.equal(u.phoneErrorMessage('9812345678'), '');
});

test('password policy and strength meter', () => {
    assert.equal(u.isValidPassword('StrongPass!234'), true);
    assert.equal(u.isValidPassword('weakpass'), false);
    assert.equal(u.isValidPassword('Short1A'), false);
    assert.equal(u.isValidPassword('alllowercase1'), false);
    assert.equal(u.isValidPassword('ALLUPPERCASE1'), false);
    assert.equal(u.isValidPassword('NoDigitsHere'), false);
    assert.equal(u.getPasswordStrength(''), 0);
    assert.equal(u.getPasswordStrength('abcdefgh'), 2);
    assert.equal(u.getPasswordStrength('StrongPass!234'), 4);
});
