import crypto from 'node:crypto';
import {
  API_BASE, ADMIN_EMAIL, ADMIN_PASSWORD, STRONG_PASSWORD, WEBHOOK_SECRET,
  addFirstProductToCart, apiLogin, useCustomerSession, apiRegister, authHeader, clearSession, createOrderViaApi,
  expect, firstProduct, formatNpr, goto, initiatePayment, loginCustomerViaApi, loginViaUi,
  prepareCheckout, registerViaUi, test, uniqueEmail,
} from './fixtures';

function signWebhook(body: string): string {
  return crypto.createHmac('sha256', WEBHOOK_SECRET).update(body).digest('hex');
}

async function postTestWebhook(request: any, payload: Record<string, unknown>, signature?: string) {
  const raw = JSON.stringify(payload);
  return request.post(`${API_BASE}/payments/webhook/test/`, {
    headers: { 'Content-Type': 'application/json', 'X-Payment-Signature': signature ?? signWebhook(raw) },
    data: raw,
  });
}

/* ------------------------------------------------------------------ */
/* #1–#7  Customer account, browsing, cart                             */
/* ------------------------------------------------------------------ */

test('#1 customer registration and login', async ({ page }) => {
  const email = uniqueEmail('reg');
  await registerViaUi(page, email, 'E2E Reg User');
  await expect(page.locator('#header-user-name')).toContainText('E2E Reg User');

  await clearSession(page);
  await loginViaUi(page, email);
  await expect(page.locator('#header-user-name')).toContainText('E2E Reg User');
});

test('#2 browse products', async ({ page }) => {
  await goto(page, '/storefront/products.html');
  const cards = page.locator('.product-card');
  await expect(cards.first()).toBeVisible();
  expect(await cards.count()).toBeGreaterThan(0);
  await expect(page.locator('#result-count')).not.toHaveText('');
  await expect(page.locator('.product-card-title').first()).not.toHaveText('');
});

test('#3 search and filter products', async ({ page }) => {
  await goto(page, '/storefront/products.html');
  await expect(page.locator('.product-card').first()).toBeVisible();

  await page.locator('.search-input').fill('Drill');
  await page.locator('.search-btn').click();
  await expect(page).toHaveURL(/search=Drill/);
  await expect(page.locator('.active-filters')).toContainText('Search');

  // Category filter (first real category checkbox in the sidebar).
  const category = page.locator('[data-category-id]').first();
  if (await category.count()) {
    await category.check();
    await expect(page).toHaveURL(/category=/);
    await expect(page.locator('.active-filters')).toContainText('Category');
  }

  // Sort by price ascending is reflected in the URL (server-side ordering).
  await page.locator('#sort-select').selectOption('price_asc');
  await expect(page).toHaveURL(/sort=price_asc/);
});

test('#4 open product details', async ({ page }) => {
  await goto(page, '/storefront/products.html');
  await page.locator('.product-card-title a').first().click();
  await expect(page).toHaveURL(/product-detail\.html\?id=/);
  await expect(page.locator('h1')).toBeVisible();
  await expect(page.locator('#detail-add-cart')).toBeVisible();
  await expect(page.locator('.product-price').first()).toContainText('NPR');
});

test('#5 add a product to cart', async ({ page, request }) => {
  await loginCustomerViaApi(page, request);
  await addFirstProductToCart(page);
  await goto(page, '/storefront/cart.html');
  await expect(page.locator('.cart-item')).toHaveCount(1);
  await expect(page.locator('.cart-item-name')).not.toHaveText('');
});

test('#6 change quantity', async ({ page, request }) => {
  await loginCustomerViaApi(page, request);
  await addFirstProductToCart(page);
  await goto(page, '/storefront/cart.html');
  const subtotalBefore = await page.locator('.summary-row').filter({ hasText: 'Subtotal' }).innerText();
  await page.locator('[data-cart-action="inc"]').first().click();
  await expect(page.locator('.stepper-input').first()).toHaveValue('2');
  await expect(page.locator('#cart-badge')).toHaveText('2');
  await expect
    .poll(async () => page.locator('.summary-row').filter({ hasText: 'Subtotal' }).innerText())
    .not.toBe(subtotalBefore);
});

test('#7 remove an item', async ({ page, request }) => {
  await loginCustomerViaApi(page, request);
  await addFirstProductToCart(page);
  await goto(page, '/storefront/cart.html');
  await page.locator('[data-cart-action="remove"]').first().click();
  await expect(page.locator('.cart-item')).toHaveCount(0);
  await expect(page.getByText(/your cart is empty/i).first()).toBeVisible();
});

/* ------------------------------------------------------------------ */
/* #8–#12 Checkout, sandbox payment, confirmation, history             */
/* ------------------------------------------------------------------ */

test('#8 complete checkout (COD)', async ({ page, request }) => {
  await loginCustomerViaApi(page, request);
  await addFirstProductToCart(page);
  await goto(page, '/storefront/checkout.html');
  await expect(page.locator('#checkout-content')).toBeVisible();
  await prepareCheckout(page, 'cod');
  await page.locator('#place-order-btn').click();
  await expect(page).toHaveURL(/order-confirmation\.html\?order_id=\d+/);
  await expect(page.locator('.confirmation-order-chip')).toContainText('ORDER #');
  await expect(page.locator('.confirmation-hero h1')).toBeVisible();
});

test('#9 execute a sandbox payment (test-mode wallet)', async ({ page, request }) => {
  await loginCustomerViaApi(page, request);
  await addFirstProductToCart(page);
  await goto(page, '/storefront/checkout.html');
  await prepareCheckout(page, 'ewallet');
  await page.locator('#place-order-btn').click();
  await expect(page).toHaveURL(/order-confirmation\.html\?order_id=\d+/, { timeout: 30_000 });
  const testSuccess = page.locator('[data-test-state="success"]');
  await expect(testSuccess).toBeVisible({ timeout: 25_000 });
  await testSuccess.click();
  await expect(page.getByText('Payment received').first()).toBeVisible({ timeout: 20_000 });
  await expect(page.getByText('Paid', { exact: true }).first()).toBeVisible();
});

test('#10 verify payment on the backend (signed webhook)', async ({ request }) => {
  const auth = await apiRegister(request);
  const product = await firstProduct(request);
  const order = await createOrderViaApi(request, auth.access, product.id, 'ewallet');
  const initiated = await initiatePayment(request, auth.access, order.id);
  expect(initiated.reference).toBeTruthy();

  const payload = {
    reference: initiated.reference, state: 'success', amount: String(order.total),
    order_number: order.order_number, transaction_id: `E2E-TXN-${Date.now()}`,
  };
  const res = await postTestWebhook(request, payload);
  expect(res.ok(), await res.text()).toBeTruthy();
  expect((await res.json()).outcome).toBe('success');

  const detail = await request.get(`${API_BASE}/orders/${order.id}/`, { headers: authHeader(auth.access) });
  expect(detail.ok()).toBeTruthy();
  const body = await detail.json();
  expect(body.payment_status).toBe('paid');
  expect(body.payment.status).toBe('success');
  expect(body.status).toBe('confirmed');
});

test('#11 verify order confirmation from the backend', async ({ page, request }) => {
  const auth = await apiRegister(request);
  const product = await firstProduct(request);
  const order = await createOrderViaApi(request, auth.access, product.id, 'cod');
  await useCustomerSession(page, auth);
  await goto(page, `/storefront/order-confirmation.html?order_id=${order.id}`);
  await expect(page.locator('.confirmation-order-chip')).toContainText(order.order_number);
  await expect(page.locator('.confirmation-hero h1')).toContainText(/order placed/i);
  await expect(page.locator('.confirm-item')).toHaveCount(order.items.length);
  await expect(page.locator('.summary-total')).toContainText(formatNpr(order.total));
  await expect(page.locator('.status-history-item')).not.toHaveCount(0);
});

test('#12 verify customer order history', async ({ page, request }) => {
  const auth = await apiRegister(request);
  const product = await firstProduct(request);
  const order = await createOrderViaApi(request, auth.access, product.id, 'cod');
  await useCustomerSession(page, auth);
  await goto(page, '/storefront/my-orders.html');
  const card = page.locator(`.order-card[data-order-id="${order.id}"]`);
  await expect(card).toBeVisible();
  await expect(card).toContainText(order.order_number);
  await expect(card.locator('.badge').first()).toBeVisible();
});

test('#13 verify inventory reservation and final stock', async ({ request }) => {
  const admin = await apiLogin(request);
  const customer = await apiRegister(request);
  const product = await firstProduct(request);
  const beforeRes = await request.get(`${API_BASE}/crm/inventory/${product.id}/`, { headers: authHeader(admin.access) });
  expect(beforeRes.ok()).toBeTruthy();
  const before = await beforeRes.json();

  const order = await createOrderViaApi(request, customer.access, product.id, 'ewallet', 2);
  const reservedRes = await request.get(`${API_BASE}/crm/inventory/${product.id}/`, { headers: authHeader(admin.access) });
  const reserved = await reservedRes.json();
  expect(reserved.quantity).toBe(before.quantity); // physical stock unchanged while pending
  expect(reserved.reserved).toBe(before.reserved + 2);
  expect(reserved.available).toBe(before.available - 2);

  // Cancel releases the reservation.
  const cancel = await request.post(`${API_BASE}/orders/${order.id}/cancel/`, { headers: authHeader(customer.access) });
  expect(cancel.ok(), await cancel.text()).toBeTruthy();
  const releasedRes = await request.get(`${API_BASE}/crm/inventory/${product.id}/`, { headers: authHeader(admin.access) });
  const released = await releasedRes.json();
  expect(released.reserved).toBe(before.reserved);
});

/* Keep references used by helpers so linting/build stays honest. */
void ADMIN_EMAIL; void ADMIN_PASSWORD; void STRONG_PASSWORD; void uniqueEmail;
