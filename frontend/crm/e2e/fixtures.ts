import { test as base, expect } from '@playwright/test';
import type { APIRequestContext, Page } from '@playwright/test';

export const API_BASE = 'http://127.0.0.1:8001/api/v1';
export const WEBHOOK_SECRET = 'e2e-webhook-secret';
export const ADMIN_EMAIL = 'admin@smarthardware.com.np';
export const ADMIN_PASSWORD = 'admin123';
export const STRONG_PASSWORD = 'StrongPass!234';

export const test = base.extend({
  // Every page gets the runtime API override before any script runs.
  page: async ({ page }, next) => {
    await page.addInitScript((apiBase) => {
      (window as any).SMART_HARDWARE_API_BASE = apiBase;
    }, API_BASE);
    await next(page);
  },
});

export { expect };

export function uniqueEmail(prefix = 'e2e'): string {
  return `${prefix}${Date.now()}${Math.floor(Math.random() * 10_000)}@gmail.com`;
}

export function formatNpr(value: unknown): string {
  const n = Number.parseFloat(String(value ?? ''));
  if (!Number.isFinite(n)) return 'NPR 0.00';
  return `NPR ${n.toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

/* ---------------- API helpers (isolated E2E backend) ---------------- */

export async function apiLogin(request: APIRequestContext, email = ADMIN_EMAIL, password = ADMIN_PASSWORD) {
  const res = await request.post(`${API_BASE}/auth/login/`, { data: { email, password } });
  expect(res.ok(), await res.text()).toBeTruthy();
  return res.json();
}

export async function apiRegister(request: APIRequestContext, overrides: Record<string, unknown> = {}) {
  const email = (overrides.email as string) ?? uniqueEmail();
  const res = await request.post(`${API_BASE}/auth/register/`, {
    data: { name: 'E2E Shopper', email, phone: '9812345678', password: STRONG_PASSWORD, confirm_password: STRONG_PASSWORD, ...overrides },
  });
  expect(res.ok(), await res.text()).toBeTruthy();
  const body = await res.json();
  return { ...body, email };
}

export function authHeader(token: string) {
  return { Authorization: `Bearer ${token}` };
}

export async function firstProduct(request: APIRequestContext): Promise<any> {
  // Pick the best-stocked product: earlier tests may have created/consumed
  // single-unit products, and the shared E2E database must stay order-safe.
  const res = await request.get(`${API_BASE}/products/?in_stock=true&page_size=50`);
  expect(res.ok()).toBeTruthy();
  const body = await res.json();
  const results = Array.isArray(body.results) ? body.results : [];
  expect(results.length).toBeGreaterThan(0);
  return [...results].sort((a, b) => Number(b.stock_quantity) - Number(a.stock_quantity))[0];
}

export async function createOrderViaApi(
  request: APIRequestContext,
  token: string,
  productId: number,
  paymentMethod = 'ewallet',
  quantity = 1,
): Promise<any> {
  const add = await request.post(`${API_BASE}/cart/items/`, {
    headers: authHeader(token), data: { product_id: productId, quantity },
  });
  expect(add.ok(), await add.text()).toBeTruthy();
  const order = await request.post(`${API_BASE}/orders/`, {
    headers: authHeader(token),
    data: {
      shipping_address: { full_name: 'E2E Shopper', phone: '9812345678', address: 'Thamel', city: 'Kathmandu', landmark: '', notes: '' },
      payment_method: paymentMethod,
    },
  });
  expect(order.ok(), await order.text()).toBeTruthy();
  return order.json();
}

export async function initiatePayment(request: APIRequestContext, token: string, orderId: number): Promise<any> {
  const res = await request.post(`${API_BASE}/payments/initiate/`, { headers: authHeader(token), data: { order_id: orderId } });
  expect(res.ok(), await res.text()).toBeTruthy();
  return res.json();
}

/* ---------------- UI helpers ---------------- */

export async function goto(page: Page, path: string): Promise<void> {
  await page.goto(path, { waitUntil: 'domcontentloaded' });
}

export async function registerViaUi(page: Page, email: string, name = 'E2E Shopper'): Promise<void> {
  await goto(page, '/storefront/login.html?tab=register');
  await page.locator('#reg-name').fill(name);
  await page.locator('#reg-email').fill(email);
  await page.locator('#reg-phone').fill('9812345678');
  await page.locator('#reg-password').fill(STRONG_PASSWORD);
  await page.locator('#reg-confirm').fill(STRONG_PASSWORD);
  await page.locator('#terms').check();
  await page.locator('#register-submit').click();
  await expect(page.locator('#header-user-name')).toContainText(name, { timeout: 20_000 });
}

export async function loginViaUi(page: Page, email: string, password = STRONG_PASSWORD): Promise<void> {
  await goto(page, '/storefront/login.html');
  await page.locator('#login-email').fill(email);
  await page.locator('#login-password').fill(password);
  await page.locator('#login-submit').click();
  await expect(page.locator('#header-user-name')).not.toHaveText('', { timeout: 20_000 });
}

export async function clearSession(page: Page): Promise<void> {
  await page.evaluate(() => localStorage.clear());
}

export async function loginCrm(page: Page, email = ADMIN_EMAIL, password = ADMIN_PASSWORD): Promise<void> {
  await goto(page, '/admin/');
  await page.locator('input[type="email"]').fill(email);
  await page.locator('input[type="password"]').fill(password);
  await page.getByRole('button', { name: /sign in/i }).click();
  await expect(page.locator('h1')).toHaveText('Dashboard', { timeout: 20_000 });
}

export async function adminToken(page: Page): Promise<string> {
  return page.evaluate(() => localStorage.getItem('access_token') ?? '');
}

export async function crmList(request: APIRequestContext, page: Page, resource: string, query = '') {
  const token = await adminToken(page);
  const res = await request.get(`${API_BASE}/crm/${resource}/${query}`, { headers: authHeader(token) });
  expect(res.ok(), await res.text()).toBeTruthy();
  return res.json();
}

export async function createProductViaApi(request: APIRequestContext, token: string, overrides: Record<string, unknown> = {}) {
  const cats = await request.get(`${API_BASE}/crm/categories/?page_size=1`, { headers: authHeader(token) });
  expect(cats.ok()).toBeTruthy();
  const categoryId = (await cats.json()).results[0].id;
  const sku = `E2E-${Date.now()}-${Math.floor(Math.random() * 1000)}`;
  const res = await request.post(`${API_BASE}/crm/products/`, {
    headers: authHeader(token),
    data: {
      sku, name: `E2E Product ${sku}`, price: '1500.00', cost_price: '900.00',
      category: categoryId, initial_stock: 5, low_stock_threshold: 2, ...overrides,
    },
  });
  expect(res.ok(), await res.text()).toBeTruthy();
  return res.json();
}

/** Fast customer session for setup: register via the API, then inject the JWT into the page. */
export async function loginCustomerViaApi(page: Page, request: APIRequestContext, overrides: Record<string, unknown> = {}) {
  const auth = await apiRegister(request, overrides);
  await goto(page, '/storefront/index.html');
  await page.evaluate((session) => {
    localStorage.setItem('access_token', session.access);
    localStorage.setItem('refresh_token', session.refresh);
    localStorage.setItem('sh_user', JSON.stringify(session.user));
  }, auth);
  return auth;
}

/** Inject an existing API auth response into browser storage. */
export async function useCustomerSession(page: Page, auth: { access: string; refresh: string; user: unknown }): Promise<void> {
  await goto(page, '/storefront/index.html');
  await page.evaluate((session) => {
    localStorage.setItem('access_token', session.access);
    localStorage.setItem('refresh_token', session.refresh);
    localStorage.setItem('sh_user', JSON.stringify(session.user));
  }, auth);
}

export async function fillCheckoutAddressIfNeeded(page: Page): Promise<void> {
  // Wait for the checkout module to finish booting before touching the form,
  // otherwise the fills land on the still-hidden markup and are lost.
  await expect(page.locator('#checkout-content')).toBeVisible();
  const form = page.locator('#address-form');
  if (await form.isVisible().catch(() => false)) {
    await page.locator('#full-name').fill('E2E Shopper');
    await page.locator('#phone').fill('9812345678');
    await page.locator('#address').fill('Thamel, Kathmandu');
    await page.locator('#city').fill('Kathmandu');
    await expect(page.locator('#address')).toHaveValue('Thamel, Kathmandu');
  }
}

export async function addFirstProductToCart(page: Page): Promise<string> {
  await goto(page, '/storefront/products.html');
  const firstCard = page.locator('.product-card').first();
  await expect(firstCard).toBeVisible();
  const sku = (await firstCard.locator('.product-card-sku').first().textContent())?.trim() ?? '';
  await firstCard.locator('button', { hasText: /add to cart/i }).first().click();
  await expect(page.locator('#cart-badge')).toHaveText('1');
  return sku;
}

/** Fill the checkout new-address form, get a server quote, and go to review. */
export async function prepareCheckout(page: Page, paymentValue?: string): Promise<void> {
  await fillCheckoutAddressIfNeeded(page);
  await page.locator('#to-payment-btn').click();
  await expect(page.locator('#step-payment')).toBeVisible();
  if (paymentValue) {
    // The radio input is visually hidden; the whole label is the click target.
    const method = page.locator(`.payment-method[data-payment-value="${paymentValue}"]`);
    await method.click();
    await expect(method).toHaveClass(/selected/);
  }
  await expect(page.locator('#to-review-btn')).toBeEnabled();
  await page.locator('#to-review-btn').click();
  await expect(page.locator('#step-review')).toBeVisible();
  await expect(page.locator('#place-order-btn')).toBeEnabled({ timeout: 20_000 });
}
