import AxeBuilder from '@axe-core/playwright';
import { expect, goto, loginCrm, test } from './fixtures';

const WIDTHS = [320, 375, 768, 1024, 1440];

async function noHorizontalOverflow(page: any): Promise<{ width: number; scrollWidth: number; innerWidth: number }> {
  // Wait for web fonts (icon ligatures) so measurements reflect the real layout,
  // not the transient fallback text widths while Material Symbols is loading.
  await page.evaluate(() => document.fonts.ready);
  const metrics = await page.evaluate(() => ({
    width: window.innerWidth,
    scrollWidth: document.documentElement.scrollWidth,
    innerWidth: window.innerWidth,
  }));
  return metrics;
}

test('#25 verify responsive layouts', async ({ page }) => {
  for (const width of WIDTHS) {
    await page.setViewportSize({ width, height: 900 });

    await goto(page, '/storefront/index.html');
    await expect(page.locator('.product-card').first()).toBeVisible();
    const home = await noHorizontalOverflow(page);
    expect(home.scrollWidth, `storefront home overflows at ${width}px`).toBeLessThanOrEqual(width + 1);
    if (width < 768) await expect(page.locator('#nav-toggle')).toBeVisible();

    await goto(page, '/storefront/products.html');
    await expect(page.locator('.product-card').first()).toBeVisible();
    const products = await noHorizontalOverflow(page);
    expect(products.scrollWidth, `storefront products overflow at ${width}px`).toBeLessThanOrEqual(width + 1);

    await goto(page, '/storefront/login.html');
    await expect(page.locator('#login-form')).toBeVisible();
    const login = await noHorizontalOverflow(page);
    expect(login.scrollWidth, `storefront login overflows at ${width}px`).toBeLessThanOrEqual(width + 1);

    await goto(page, '/admin/');
    await expect(page.getByRole('heading', { name: 'Smart Hardware CRM' })).toBeVisible();
    const crmLogin = await noHorizontalOverflow(page);
    expect(crmLogin.scrollWidth, `CRM login overflows at ${width}px`).toBeLessThanOrEqual(width + 1);
  }

  // CRM dashboard: log in once, then verify every breakpoint.
  await page.setViewportSize({ width: 1440, height: 900 });
  await loginCrm(page);
  for (const width of WIDTHS) {
    await page.setViewportSize({ width, height: 900 });
    await page.waitForTimeout(300);
    await expect(page.locator('h1')).toHaveText('Dashboard');
    // Charts are ResponsiveContainer-driven and resize asynchronously.
    await expect.poll(
      async () => (await noHorizontalOverflow(page)).scrollWidth,
      { message: `CRM dashboard overflows at ${width}px`, timeout: 5_000 },
    ).toBeLessThanOrEqual(width + 1);
    if (width < 1024) await expect(page.getByRole('button', { name: 'Open menu' })).toBeVisible();
    else await expect(page.locator('aside').first()).toBeVisible();
  }
});

test('phase 6 accessibility (axe WCAG A/AA)', async ({ page }) => {
  const targets: [string, () => Promise<void>][] = [
    ['/storefront/index.html', async () => { await goto(page, '/storefront/index.html'); await expect(page.locator('.product-card').first()).toBeVisible(); }],
    ['/storefront/products.html', async () => { await goto(page, '/storefront/products.html'); await expect(page.locator('.product-card').first()).toBeVisible(); }],
    ['/storefront/login.html', async () => { await goto(page, '/storefront/login.html'); await expect(page.locator('#login-form')).toBeVisible(); }],
    ['/admin/ (login)', async () => { await goto(page, '/admin/'); await expect(page.getByRole('heading', { name: 'Smart Hardware CRM' })).toBeVisible(); }],
    ['/admin/ (dashboard)', async () => { await loginCrm(page); await expect(page.getByTestId('kpi-total-sales')).toBeVisible(); }],
    ['/admin/ (products)', async () => { await goto(page, '/admin/#/products'); await expect(page.locator('h1')).toHaveText('Products'); await expect(page.locator('tbody tr').first()).toBeVisible(); }],
  ];
  for (const [name, prepare] of targets) {
    await prepare();
    await page.evaluate(() => document.fonts.ready);
    await page.waitForTimeout(350); // let CSS transitions settle before measuring contrast
    const results = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa']).analyze();
    const serious = results.violations.filter((v) => v.impact === 'critical' || v.impact === 'serious');
    if (serious.length) {
      console.log(`AXE ${name}:`, serious.map((v) => `${v.id} (${v.impact}) x${v.nodes.length}`).join(', '));
    }
    expect(serious, `axe serious/critical violations on ${name}`).toHaveLength(0);
  }
});
