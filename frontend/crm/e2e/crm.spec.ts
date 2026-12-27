import path from 'node:path';
import {
  API_BASE, STRONG_PASSWORD, adminToken, apiLogin, apiRegister, authHeader, createOrderViaApi,
  createProductViaApi, crmList, expect, firstProduct, formatNpr, goto, loginCrm, test, uniqueEmail,
} from './fixtures';

test('#14 login as CRM administrator', async ({ page }) => {
  await loginCrm(page);
  await expect(page.locator('h1')).toHaveText('Dashboard');
  const nav = page.locator('aside nav a');
  expect(await nav.count()).toBe(12);
  await expect(page.getByText(/^(Owner|Superuser)$/).first()).toBeVisible();
});

test('#15 create a new product', async ({ page }) => {
  await loginCrm(page);
  await goto(page, '/admin/#/products');
  await expect(page.locator('h1')).toHaveText('Products');
  await page.getByRole('button', { name: /new product/i }).click();
  const dialog = page.getByRole('dialog');
  await expect(dialog).toBeVisible();

  const sku = `PW-${Date.now()}`;
  await dialog.getByLabel('SKU *').fill(sku);
  await dialog.getByLabel('Name *').fill(`Playwright Product ${sku}`);
  await dialog.getByLabel('Price (NPR) *').fill('1250');
  await dialog.getByLabel('Cost price (NPR)').fill('700');
  await dialog.getByLabel('Initial stock').fill('6');
  await dialog.getByLabel('Category *').selectOption({ index: 1 });
  await dialog.getByRole('button', { name: /create product/i }).click();

  await expect(dialog).toBeHidden({ timeout: 20_000 });
  const search = page.getByPlaceholder(/search name, sku/i);
  await search.fill(sku);
  await expect(page.locator('tbody tr', { hasText: sku })).toBeVisible();
});

test('#16 upload product images', async ({ page, request }) => {
  await loginCrm(page);
  const token = await adminToken(page);
  const product = await createProductViaApi(request, token);
  await goto(page, `/admin/#/products`);
  await page.getByPlaceholder(/search name, sku/i).fill(product.sku);
  const row = page.locator('tbody tr', { hasText: product.sku });
  await expect(row).toBeVisible();
  await row.getByRole('button', { name: `Images for ${product.sku}` }).click();
  const dialog = page.getByRole('dialog');
  await expect(dialog).toBeVisible();
  await dialog.getByLabel('Upload product image').setInputFiles(path.resolve('e2e/fixtures/test-image.png'));
  await expect(dialog.locator('figure img')).toHaveCount(1, { timeout: 20_000 });
});

test('marketing banner artwork upload', async ({ page, request }) => {
  await loginCrm(page);
  const token = await adminToken(page);
  const title = `E2E Banner ${Date.now()}`;
  const create = await request.post(`${API_BASE}/crm/banners/`, {
    headers: authHeader(token),
    data: { title, subtitle: 'Banner upload E2E', placement: 'home', is_active: true, sort_order: 0 },
  });
  expect(create.ok(), await create.text()).toBeTruthy();

  await goto(page, '/admin/#/marketing');
  await page.getByRole('button', { name: 'Banners' }).click();
  const row = page.locator('tbody tr', { hasText: title });
  await expect(row).toBeVisible();
  const [chooser] = await Promise.all([
    page.waitForEvent('filechooser'),
    row.getByRole('button', { name: /artwork for/i }).click(),
  ]);
  await chooser.setFiles(path.resolve('e2e/fixtures/test-image.png'));
  await expect(page.getByText(/Artwork updated for/)).toBeVisible({ timeout: 20_000 });
  await expect(row.locator('img')).toHaveCount(1, { timeout: 20_000 });
});

test('#17–#19 customize, save/publish and verify the storefront reflects it', async ({ page, request }) => {
  await loginCrm(page);
  const token = await adminToken(page);
  const product = await createProductViaApi(request, token, { name: 'Card Designer E2E Product' });

  await goto(page, '/admin/#/card-designer');
  await expect(page.locator('h1')).toHaveText('Product Card Designer');
  // Selecting a product triggers an async card-config load that resets the draft;
  // wait for it before editing so the user's changes are not overwritten.
  const configLoaded = page.waitForResponse((r) => r.url().includes(`/crm/products/${product.id}/card-config/`) && r.request().method() === 'GET');
  await page.getByLabel(/Applies to product/).selectOption(String(product.id));
  await configLoaded;
  await page.getByLabel('Border radius (px)').fill('30');
  await expect(page.getByText('Live preview')).toBeVisible();
  const overrideSaved = page.waitForResponse((r) => r.url().includes(`/crm/products/${product.id}/card-config/`) && r.request().method() === 'PATCH');
  await page.getByRole('button', { name: /save product override/i }).click();
  await overrideSaved;

  // Backend persisted only the overridden keys.
  const configRes = await request.get(`${API_BASE}/crm/products/${product.id}/card-config/`, { headers: authHeader(token) });
  expect(configRes.ok()).toBeTruthy();
  const config = await configRes.json();
  expect(config.card_override.border_radius).toBe(30);
  expect(config.effective_config.border_radius).toBe(30);

  // Storefront list item resolves the published config and renders it.
  await goto(page, `/storefront/products.html?search=${encodeURIComponent(product.sku)}`);
  const card = page.locator(`.product-card[data-product-id="${product.id}"]`);
  await expect(card).toBeVisible();
  const radius = await card.evaluate((el) => getComputedStyle(el).borderRadius);
  expect(radius.startsWith('30px')).toBeTruthy();
});

test('#20 update inventory', async ({ page, request }) => {
  await loginCrm(page);
  const token = await adminToken(page);
  const product = await createProductViaApi(request, token, { initial_stock: 5 });
  await goto(page, '/admin/#/inventory');
  await page.getByPlaceholder(/search sku or name/i).fill(product.sku);
  const row = page.locator('tbody tr', { hasText: product.sku });
  await expect(row).toBeVisible();
  await expect(row.locator('td').nth(2)).toHaveText('5');
  await row.getByRole('button', { name: /adjust/i }).click();
  const dialog = page.getByRole('dialog');
  await dialog.getByLabel(/Change/).fill('2');
  await dialog.getByRole('button', { name: /apply adjustment/i }).click();
  await expect(dialog).toBeHidden({ timeout: 20_000 });
  await expect(page.locator('tbody tr', { hasText: product.sku }).locator('td').nth(2)).toHaveText('7');

  await page.locator('tbody tr', { hasText: product.sku }).getByRole('button', { name: `History for ${product.sku}` }).click();
  const history = page.getByRole('dialog');
  await expect(history.getByText('+2').first()).toBeVisible();
});

test('#21 change order status', async ({ page, request }) => {
  const customer = await apiRegister(request);
  const product = await firstProduct(request);
  const order = await createOrderViaApi(request, customer.access, product.id, 'cod');
  await loginCrm(page);
  await goto(page, `/admin/#/orders?order=${order.id}`);
  const dialog = page.getByRole('dialog');
  await expect(dialog).toBeVisible({ timeout: 20_000 });
  await expect(dialog).toContainText(order.order_number);
  await dialog.getByRole('button', { name: /apply status/i }).click();
  await expect(dialog.getByText('confirmed', { exact: true }).first()).toBeVisible({ timeout: 20_000 });

  const detail = await request.get(`${API_BASE}/orders/${order.id}/`, { headers: authHeader(customer.access) });
  expect(detail.ok()).toBeTruthy();
  expect((await detail.json()).status).toBe('confirmed');
});

test('#22 verify reports and dashboard values', async ({ page, request }) => {
  await loginCrm(page);
  const token = await adminToken(page);
  const res = await request.get(`${API_BASE}/crm/dashboard/`, { headers: authHeader(token) });
  expect(res.ok()).toBeTruthy();
  const dashboard = await res.json();
  await expect(page.getByTestId('kpi-total-sales')).toHaveText(formatNpr(dashboard.summary.total_sales));
  await expect(page.getByTestId('kpi-orders')).toHaveText(String(dashboard.summary.order_count));
  await expect(page.locator('svg.recharts-surface').first()).toBeVisible();
  await expect(page.getByText('Needs attention')).toBeVisible();
});

test('#23 verify unauthorized users cannot access CRM', async ({ page, request }) => {
  const customer = await apiRegister(request);
  const apiRes = await request.get(`${API_BASE}/crm/products/`, { headers: authHeader(customer.access) });
  expect(apiRes.status()).toBe(403);

  await goto(page, '/admin/');
  await page.evaluate((session) => {
    localStorage.setItem('access_token', session.access);
    localStorage.setItem('refresh_token', session.refresh);
    localStorage.setItem('sh_user', JSON.stringify(session.user));
  }, customer);
  await page.reload();
  await expect(page.getByRole('heading', { name: 'Smart Hardware CRM' })).toBeVisible({ timeout: 20_000 });
  await expect(page.locator('aside nav')).toHaveCount(0);
  await expect(page.getByRole('button', { name: /sign in/i })).toBeVisible();
  expect(STRONG_PASSWORD.length).toBeGreaterThan(8);
  expect(uniqueEmail('x')).toContain('@gmail.com');
  void apiLogin;
  void crmList;
});
