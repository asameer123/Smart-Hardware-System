import crypto from 'node:crypto';
import {
  API_BASE, WEBHOOK_SECRET, apiLogin, apiRegister, authHeader, createOrderViaApi,
  expect, firstProduct, goto, initiatePayment, test, useCustomerSession,
} from './fixtures';

function sign(body: string): string {
  return crypto.createHmac('sha256', WEBHOOK_SECRET).update(body).digest('hex');
}

test('#24 payment failure and cancellation (server-verified)', async ({ page, request }) => {
  const auth = await apiRegister(request);
  const product = await firstProduct(request);

  // Failure: order is cancelled and payment marked failed.
  const failedOrder = await createOrderViaApi(request, auth.access, product.id, 'ewallet');
  await initiatePayment(request, auth.access, failedOrder.id);
  await useCustomerSession(page, auth);
  await goto(page, `/storefront/order-confirmation.html?order_id=${failedOrder.id}`);
  await page.locator('[data-test-state="failed"]').click();
  await expect(page.getByText(/this order was cancelled/i)).toBeVisible({ timeout: 20_000 });

  const failedDetail = await request.get(`${API_BASE}/orders/${failedOrder.id}/`, { headers: authHeader(auth.access) });
  const failedBody = await failedDetail.json();
  expect(failedBody.status).toBe('cancelled');
  expect(failedBody.payment_status).toBe('failed');

  // Cancellation: a second order, cancelled at the provider step.
  const cancelledOrder = await createOrderViaApi(request, auth.access, product.id, 'ewallet');
  await initiatePayment(request, auth.access, cancelledOrder.id);
  await goto(page, `/storefront/order-confirmation.html?order_id=${cancelledOrder.id}`);
  await page.locator('[data-test-state="cancelled"]').click();
  await expect(page.getByText(/this order was cancelled/i)).toBeVisible({ timeout: 20_000 });
  const cancelledDetail = await request.get(`${API_BASE}/orders/${cancelledOrder.id}/`, { headers: authHeader(auth.access) });
  expect((await cancelledDetail.json()).status).toBe('cancelled');
});

test('#24 duplicate callbacks are idempotent', async ({ request }) => {
  const admin = await apiLogin(request);
  const auth = await apiRegister(request);
  const product = await firstProduct(request);
  const order = await createOrderViaApi(request, auth.access, product.id, 'ewallet');
  const initiated = await initiatePayment(request, auth.access, order.id);

  const before = await request.get(`${API_BASE}/crm/inventory/${product.id}/`, { headers: authHeader(admin.access) });
  const stockBefore = (await before.json()).quantity;

  const payload = {
    reference: initiated.reference, state: 'success', amount: String(order.total),
    order_number: order.order_number, transaction_id: `E2E-DUP-${Date.now()}`,
  };
  const raw = JSON.stringify(payload);
  const first = await request.post(`${API_BASE}/payments/webhook/test/`, {
    headers: { 'Content-Type': 'application/json', 'X-Payment-Signature': sign(raw) }, data: raw,
  });
  expect(first.ok(), await first.text()).toBeTruthy();
  expect((await first.json()).outcome).toBe('success');

  const second = await request.post(`${API_BASE}/payments/webhook/test/`, {
    headers: { 'Content-Type': 'application/json', 'X-Payment-Signature': sign(raw) }, data: raw,
  });
  expect(second.ok(), await second.text()).toBeTruthy();
  expect((await second.json()).idempotent).toBe(true);

  const after = await request.get(`${API_BASE}/crm/inventory/${product.id}/`, { headers: authHeader(admin.access) });
  expect((await after.json()).quantity).toBe(stockBefore - 1); // committed exactly once
});

test('phase 6 security: public catalogue never leaks internal pricing', async ({ request }) => {
  const res = await request.get(`${API_BASE}/products/?page_size=50`);
  expect(res.ok()).toBeTruthy();
  const text = await res.text();
  expect(text).not.toContain('cost_price');
  expect(text).not.toContain('supplier');
});

test('phase 6 security: product names are escaped on the storefront (no stored XSS)', async ({ page, request }) => {
  const admin = await apiLogin(request);
  const cats = await request.get(`${API_BASE}/crm/categories/?page_size=1`, { headers: authHeader(admin.access) });
  const categoryId = (await cats.json()).results[0].id;
  const sku = `XSS-${Date.now()}`;
  const payload = '<img src=x onerror="window.__xss=1">Probe';
  const created = await request.post(`${API_BASE}/crm/products/`, {
    headers: authHeader(admin.access),
    data: { sku, name: payload, price: '100.00', cost_price: '50.00', category: categoryId, initial_stock: 1 },
  });
  expect(created.ok(), await created.text()).toBeTruthy();

  await goto(page, `/storefront/products.html?search=${encodeURIComponent(sku)}`);
  const title = page.locator('.product-card-title').first();
  await expect(title).toContainText('<img');
  expect(await title.locator('img').count()).toBe(0);
  expect(await page.evaluate(() => (window as any).__xss)).toBeUndefined();
});
