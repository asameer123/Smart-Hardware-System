import AxeBuilder from '@axe-core/playwright';
import type { Page } from '@playwright/test';
import {
  API_BASE, apiRegister, authHeader, createOrderViaApi, expect, firstProduct,
  goto, loginCrm, test, useCustomerSession,
} from './fixtures';

async function assertNoSeriousAxe(page: Page, name: string): Promise<void> {
  await page.evaluate(() => document.fonts.ready);
  await page.waitForTimeout(350);
  const results = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa']).analyze();
  const serious = results.violations.filter((v) => v.impact === 'critical' || v.impact === 'serious');
  if (serious.length) {
    console.log(`AXE ${name}:`, serious.map((v) =>
      `${v.id} (${v.impact}) x${v.nodes.length}: ${v.nodes.slice(0, 3).map((n) => n.target.join(' ')).join(' | ')}`).join('; '));
  }
  expect(serious, `axe serious/critical violations on ${name}`).toHaveLength(0);
}

async function focusStyle(locator: any) {
  return locator.evaluate((el: HTMLElement) => {
    const cs = getComputedStyle(el);
    const rect = el.getBoundingClientRect();
    return {
      focusVisible: el.matches(':focus-visible'),
      boxShadow: cs.boxShadow,
      outlineStyle: cs.outlineStyle,
      top: rect.top,
      bottom: rect.bottom,
    };
  });
}

test('keyboard accessibility: storefront skip link, mobile menu and filter drawer', async ({ page }) => {
  await goto(page, '/storefront/index.html');
  await expect(page.locator('.product-card').first()).toBeVisible();

  await page.keyboard.press('Tab');
  const skip = page.locator('a.skip-link');
  await expect(skip).toBeFocused();
  await page.waitForTimeout(220); // skip-link slide-in transition
  const skipFocus = await focusStyle(skip);
  expect(skipFocus.focusVisible).toBe(true);
  expect(skipFocus.top).toBeGreaterThanOrEqual(0);
  expect(skipFocus.top).toBeLessThan(60);
  expect(skipFocus.boxShadow !== 'none' || skipFocus.outlineStyle !== 'none').toBe(true);

  await page.keyboard.press('Enter');
  await expect.poll(() => page.evaluate(() => document.activeElement?.id)).toBe('main-content');
  await page.keyboard.press('Tab');
  const afterSkip = await page.evaluate(() => {
    const el = document.activeElement as HTMLElement | null;
    return { tag: el?.tagName ?? '', inMain: !!el?.closest('main') };
  });
  expect(['A', 'BUTTON', 'INPUT', 'SELECT', 'TEXTAREA']).toContain(afterSkip.tag);
  expect(afterSkip.inMain).toBe(true);

  // Mobile navigation: opens from the keyboard-accessible toggle, Escape closes and restores focus.
  await page.setViewportSize({ width: 390, height: 844 });
  await goto(page, '/storefront/index.html');
  await expect(page.locator('.product-card').first()).toBeVisible();
  const navToggle = page.locator('#nav-toggle');
  await navToggle.focus();
  await page.keyboard.press('Enter');
  await expect(navToggle).toHaveAttribute('aria-expanded', 'true');
  await expect(page.locator('#mobile-menu')).toHaveClass(/open/);
  await page.keyboard.press('Escape');
  await expect(navToggle).toHaveAttribute('aria-expanded', 'false');
  await expect(navToggle).not.toHaveClass(/open/);
  await expect(navToggle).toBeFocused();

  // Products filters drawer: Escape closes and returns focus to the toggle.
  await goto(page, '/storefront/products.html');
  await expect(page.locator('.product-card').first()).toBeVisible();
  const filtersToggle = page.locator('#filters-toggle');
  await filtersToggle.click();
  await expect(page.locator('#filters-sidebar')).toHaveClass(/open/);
  await expect(filtersToggle).toHaveAttribute('aria-expanded', 'true');
  await page.keyboard.press('Escape');
  await expect(page.locator('#filters-sidebar')).not.toHaveClass(/open/);
  await expect(filtersToggle).toHaveAttribute('aria-expanded', 'false');
  await expect(filtersToggle).toBeFocused();

  const toggleFocus = await focusStyle(filtersToggle);
  expect(toggleFocus.focusVisible).toBe(true);
  expect(toggleFocus.boxShadow !== 'none' || toggleFocus.outlineStyle !== 'none').toBe(true);
});

test('keyboard accessibility: CRM skip link and mobile drawer Escape handling', async ({ page }) => {
  await loginCrm(page);
  await page.evaluate(() => (document.activeElement as HTMLElement | null)?.blur());
  await page.keyboard.press('Tab');
  const skip = page.locator('a.skip-link');
  await expect(skip).toBeFocused();
  await page.waitForTimeout(220);
  const skipFocus = await focusStyle(skip);
  expect(skipFocus.focusVisible).toBe(true);
  expect(skipFocus.top).toBeGreaterThanOrEqual(0);
  expect(skipFocus.boxShadow !== 'none' || skipFocus.outlineStyle !== 'none').toBe(true);

  await page.keyboard.press('Enter');
  await expect.poll(() => page.evaluate(() => document.activeElement?.id)).toBe('main-content');

  await page.setViewportSize({ width: 390, height: 844 });
  await page.reload();
  await expect(page.locator('h1')).toHaveText('Dashboard');
  const openMenu = page.getByRole('button', { name: 'Open menu' });
  await openMenu.click();
  await expect(page.getByRole('button', { name: 'Close menu' })).toBeVisible();
  await expect(page.locator('nav[aria-label="CRM"]:visible a')).toHaveCount(12);
  await page.keyboard.press('Escape');
  await expect(page.getByRole('button', { name: 'Close menu' })).toHaveCount(0);
  await expect(openMenu).toBeFocused();

  // Keyboard activation reopens the drawer and the first nav link is reachable.
  await page.keyboard.press('Enter');
  await expect(page.getByRole('button', { name: 'Close menu' })).toBeVisible();
  const productsLink = page.locator('nav[aria-label="CRM"]:visible').getByRole('link', { name: 'Products' });
  await productsLink.focus();
  const linkFocus = await focusStyle(productsLink);
  expect(linkFocus.boxShadow !== 'none' || linkFocus.outlineStyle !== 'none').toBe(true);
});

test('accessibility audit across the remaining storefront flows (axe WCAG A/AA)', async ({ page, request }) => {
  const product = await firstProduct(request);

  const publicPages: [string, () => Promise<void>][] = [
    ['product detail', async () => {
      await goto(page, `/storefront/product-detail.html?id=${product.id}`);
      await expect(page.locator('#detail-add-cart')).toBeVisible();
    }],
    ['login', async () => {
      await goto(page, '/storefront/login.html');
      await expect(page.locator('#login-form')).toBeVisible();
    }],
    ['register', async () => {
      await goto(page, '/storefront/login.html?tab=register');
      await expect(page.locator('#register-form')).toBeVisible();
    }],
    ['reset password', async () => {
      await goto(page, '/storefront/reset-password.html');
      await expect(page.locator('h1')).toHaveText('Choose a New Password');
    }],
  ];
  for (const [name, prepare] of publicPages) {
    await prepare();
    await assertNoSeriousAxe(page, `storefront ${name}`);
  }

  const auth = await apiRegister(request);
  const order = await createOrderViaApi(request, auth.access, product.id, 'cod');
  const addToCart = await request.post(`${API_BASE}/cart/items/`, {
    headers: authHeader(auth.access), data: { product_id: product.id, quantity: 1 },
  });
  expect(addToCart.ok(), await addToCart.text()).toBeTruthy();
  const wishlist = await request.post(`${API_BASE}/wishlist/`, {
    headers: authHeader(auth.access), data: { product_id: product.id },
  });
  expect(wishlist.ok(), await wishlist.text()).toBeTruthy();
  await useCustomerSession(page, auth);

  const customerPages: [string, () => Promise<void>][] = [
    ['order confirmation', async () => {
      await goto(page, `/storefront/order-confirmation.html?order_id=${order.id}`);
      await expect(page.locator('.confirmation-hero h1')).toContainText(/order placed/i);
    }],
    ['my orders', async () => {
      await goto(page, '/storefront/my-orders.html');
      await expect(page.locator(`.order-card[data-order-id="${order.id}"]`)).toBeVisible();
    }],
    ['wishlist', async () => {
      await goto(page, '/storefront/wishlist.html');
      await expect(page.locator('#wishlist-grid .product-card').first()).toBeVisible();
    }],
    ['cart', async () => {
      await goto(page, '/storefront/cart.html');
      await expect(page.locator('.cart-item').first()).toBeVisible();
    }],
    ['checkout', async () => {
      await goto(page, '/storefront/checkout.html');
      await expect(page.locator('#checkout-content')).toBeVisible();
      await expect(page.locator('#address-form')).toBeVisible();
    }],
    ['profile', async () => {
      await goto(page, '/storefront/profile.html');
      await expect(page.locator('#profile-content')).toBeVisible();
    }],
  ];
  for (const [name, prepare] of customerPages) {
    await prepare();
    await assertNoSeriousAxe(page, `storefront ${name}`);
  }
});

test('accessibility audit across all 12 CRM modules (axe WCAG A/AA)', async ({ page }) => {
  await loginCrm(page);
  const modules = [
    'dashboard', 'products', 'card-designer', 'catalog', 'inventory', 'purchasing',
    'orders', 'customers', 'marketing', 'finance', 'website', 'settings',
  ];
  for (const module of modules) {
    await goto(page, `/admin/#/${module}`);
    await expect(page.locator('h1').first()).toBeVisible({ timeout: 20_000 });
    await expect(page.locator('main .animate-pulse')).toHaveCount(0, { timeout: 20_000 });
    await assertNoSeriousAxe(page, `CRM #/${module}`);
  }
});
