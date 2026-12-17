import { defineConfig, devices } from '@playwright/test';

/**
 * E2E runs against an ISOLATED backend (:8001, fresh SQLite DB, seeded, test-mode
 * payments on) and the repo's static frontend server (:8080). The running dev
 * backend on :8000 is never touched. Both storefront and CRM receive the API base
 * through the runtime `window.SMART_HARDWARE_API_BASE` override.
 */
const E2E_DB = 'sqlite:///../frontend/crm/.e2e/e2e.sqlite3';
const E2E_ENV = `DATABASE_URL=${E2E_DB} PAYMENTS_TEST_MODE=True PAYMENTS_WEBHOOK_SECRET=e2e-webhook-secret FRONTEND_URL=http://127.0.0.1:8080 SITE_URL=http://127.0.0.1:8080`;

export default defineConfig({
  testDir: './e2e',
  timeout: 90_000,
  expect: { timeout: 15_000 },
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: [['list'], ['html', { open: 'never', outputFolder: 'playwright-report' }]],
  use: {
    baseURL: 'http://127.0.0.1:8080',
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
    video: 'off',
    ...devices['Desktop Chrome'],
    viewport: { width: 1440, height: 900 },
  },
  webServer: [
    {
      command: `mkdir -p ../frontend/crm/.e2e && rm -f ../frontend/crm/.e2e/e2e.sqlite3 && ${E2E_ENV} ./venv/bin/python manage.py migrate --noinput && ${E2E_ENV} ./venv/bin/python manage.py seed && ${E2E_ENV} ./venv/bin/python manage.py runserver 127.0.0.1:8001 --noreload`,
      cwd: '../../backend',
      url: 'http://127.0.0.1:8001/api/v1/storefront/',
      reuseExistingServer: false,
      timeout: 180_000,
      stdout: 'ignore',
      stderr: 'pipe',
    },
    {
      command: 'python3 -m http.server 8080',
      cwd: '../../frontend',
      url: 'http://127.0.0.1:8080/storefront/index.html',
      reuseExistingServer: true,
      timeout: 60_000,
    },
  ],
});
