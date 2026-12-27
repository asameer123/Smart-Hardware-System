import {
  API_BASE, ADMIN_EMAIL, ADMIN_PASSWORD, addFirstProductToCart, apiRegister, authHeader,
  expect, fillCheckoutAddressIfNeeded, formatNpr, goto, loginCrm, test, useCustomerSession,
} from './fixtures';

test('eSewa QR fallback: checkout shows the QR and Finance verifies it manually', async ({ page, request }) => {
  // Public methods expose the supplied QR (no gateway credentials in E2E).
  const methodsRes = await request.get(`${API_BASE}/payments/methods/`);
  expect(methodsRes.ok(), await methodsRes.text()).toBeTruthy();
  const methods = await methodsRes.json();
  expect(methods.methods.esewa.available).toBe(true);
  expect(methods.methods.esewa.mode).toBe('qr');
  const qr = methods.methods.esewa.instructions;
  expect(qr.account_name).toBe('Sameer Ahmad');
  expect(qr.phone).toBe('9805927375');
  const image = await request.get(new URL(qr.image_url, 'http://127.0.0.1:8080').href);
  expect(image.ok(), await image.text()).toBeTruthy();
  expect(image.headers()['content-type']).toMatch(/^image\//);

  const auth = await apiRegister(request);
  await useCustomerSession(page, auth);
  await addFirstProductToCart(page);
  await goto(page, '/storefront/checkout.html');
  await fillCheckoutAddressIfNeeded(page);
  await page.locator('#to-payment-btn').click();
  await expect(page.locator('#step-payment')).toBeVisible();

  const esewa = page.locator('.payment-method[data-payment-value="esewa"]');
  await esewa.click();
  await expect(esewa).toHaveClass(/selected/);
  await expect(page.locator('#esewa-qr-preview:not(.hidden)')).toBeVisible();
  await expect(page.locator('#esewa-qr-preview')).toContainText('Sameer Ahmad');
  const previewImg = page.locator('#esewa-qr-preview img.esewa-qr-image');
  await expect(previewImg).toBeVisible();
  expect(await previewImg.evaluate((img: HTMLImageElement) => img.naturalWidth)).toBeGreaterThan(0);

  await page.locator('#to-review-btn').click();
  await expect(page.locator('#step-review')).toContainText(/scan the eSewa QR code/i);
  await page.locator('#place-order-btn').click();
  await expect(page).toHaveURL(/order-confirmation\.html\?order_id=\d+&payment=esewa_qr/, { timeout: 20_000 });

  const orderId = Number(new URL(page.url()).searchParams.get('order_id'));
  const orderRes = await request.get(`${API_BASE}/orders/${orderId}/`, { headers: authHeader(auth.access) });
  expect(orderRes.ok(), await orderRes.text()).toBeTruthy();
  const order = await orderRes.json();
  expect(order.payment_method).toBe('esewa');
  expect(order.payment_status).toBe('pending');

  await expect(page.locator('.payment-result-banner')).toContainText(/include your order number/i);
  await expect(page.locator('#payment-action-box')).toContainText('eSewa QR payment');
  await expect(page.locator('#payment-action-box')).toContainText(formatNpr(order.total));
  await expect(page.locator('#payment-action-box')).toContainText(order.order_number);
  await expect(page.locator('#payment-action-box')).toContainText('Payment status: Payment pending');
  const confirmImg = page.locator('#payment-action-box img.esewa-qr-image');
  await expect(confirmImg).toBeVisible();
  expect(await confirmImg.evaluate((img: HTMLImageElement) => img.naturalWidth)).toBeGreaterThan(0);
  await page.locator('#refresh-payment-status-btn').click();
  await expect(page.locator('#payment-action-box')).toContainText('eSewa QR payment');

  // Customer cannot self-verify a QR payment; only signed webhooks or Finance can.
  const selfVerify = await request.post(`${API_BASE}/payments/verify/`, {
    headers: authHeader(auth.access), data: { order_id: orderId },
  });
  expect(selfVerify.status()).toBe(400);
  expect((await selfVerify.json()).error.code).toBe('PAYMENT_NOT_VERIFIABLE');

  // Finance staff confirm receipt against the order number in the eSewa QR payment.
  await loginCrm(page, ADMIN_EMAIL, ADMIN_PASSWORD);
  await goto(page, '/admin/#/finance');
  await expect(page.getByRole('heading', { name: 'Finance & Payments' })).toBeVisible();
  await page.getByRole('button', { name: 'Payments', exact: true }).click();
  await page.getByLabel('Filter by method').selectOption('esewa');
  const row = page.locator('tr', { hasText: order.order_number });
  await expect(row).toBeVisible();
  await row.getByRole('button', { name: 'Verify eSewa QR' }).click();
  const reference = `ESEWA-QR-E2E-${orderId}`;
  await page.getByLabel('eSewa transaction ID / reference').fill(reference);
  await page.getByRole('button', { name: 'Verify payment' }).click();
  await expect(page.getByText('eSewa QR payment verified — order confirmed.')).toBeVisible();

  // Customer sees the confirmed state and no longer needs to pay.
  await useCustomerSession(page, auth);
  await goto(page, `/storefront/order-confirmation.html?order_id=${orderId}&payment=esewa_qr`);
  await expect(page.locator('.payment-result-banner')).toContainText('Payment confirmed');
  await expect(page.locator('#payment-action-box')).toContainText(/Paid with eSewa/);
  await expect(page.locator('#payment-action-box')).toContainText(reference);
  await expect(page.locator('#payment-action-box img.esewa-qr-image')).toHaveCount(0);
});
