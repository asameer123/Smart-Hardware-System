# Smart Hardware System

A production-shaped e-commerce + CRM platform for a hardware store: a customer storefront, a
staff back-office (12 modules), and a Django REST API with server-authoritative pricing,
stock, orders and provider-independent payments (Khalti, eSewa, COD, bank transfer).

Phases 0–7 of the build are complete, plus post-delivery hardening (OpenAPI schema,
CRM code-splitting, frontend unit tests, keyboard/axe accessibility, a full PostgreSQL 16
verification run) and eSewa QR fallback payment support (store QR asset, checkout/confirmation
display, Finance manual verification). Everything below is implemented and tested; the honest
remaining limits are listed at the end.

---

## Highlights

- **Storefront** (static HTML/CSS/JS, no bundler) on the real API: CMS-driven home, catalogue
  with server filters/search/sort/pagination, product detail (gallery/zoom, variants, specs,
  reviews, related products), server cart, backend-quoted checkout, payment via
  `/payments/initiate/` + `/payments/verify/` + `/payments/methods/`, order confirmation,
  profile/addresses, order history, wishlist, notifications, password change/reset.
- **CRM** (React 19 + TypeScript + Vite, built to `frontend/admin/`): Dashboard, Products,
  Product Card Designer with live preview, Categories & Brands, Inventory, Suppliers &
  Purchasing, Orders & Returns, Customers, Marketing, Finance & Payments, Website CMS,
  Settings (payments/tax, shipping zones, templates, staff, audit log).
- **Backend** (Django + DRF + SimpleJWT): 8 staff roles + customer, permission classes,
  service layer for pricing/stock/cart/orders/payments/refunds, stock reservations and a
  movement ledger, CSV product import/export, invoices, audit logging, paginated JSON API.
- **Payments** are provider-independent and server-verified: never marked paid from a browser
  redirect; amount, currency and order reference are checked; callbacks are idempotent;
  test-mode provider is gated by `PAYMENTS_TEST_MODE` and refused in production. When ePay v2
  credentials are absent, eSewa falls back to the supplied **QR payment** (`ESEWA_QR_*`):
  checkout previews the QR, order confirmation shows the exact amount + order number, and
  finance staff verify receipt in CRM → Finance (audited, role-restricted, idempotent).
  Gateway credentials always take precedence; QR is never marked paid from the browser.
- **Tests**: 295 backend tests (292 pass + 3 PostgreSQL-only concurrency tests skipped on
  SQLite; **all 295 pass on PostgreSQL 16**), 16 Node frontend unit tests and 33 Playwright E2E
  tests (brief matrix 1–25 + security + keyboard/accessibility + banner upload + eSewa QR
  fallback). See [QA_REPORT.md](QA_REPORT.md).

---

## Tech Stack

| Layer | Technology |
|---|---|
| Storefront | HTML5, CSS3 design tokens, vanilla ES modules |
| CRM | React 19, TypeScript, Vite, Tailwind CSS v4, React Router (hash), Recharts |
| Backend | Python 3, Django 4.2+, Django REST Framework, SimpleJWT |
| Data | SQLite for local dev; PostgreSQL 16 verified via `DATABASE_URL` (full suite + concurrency tests) |
| Payments | Khalti, eSewa ePay v2 (or eSewa QR manual fallback), Cash on Delivery, Bank Transfer, sandbox test provider |
| Tests | Django test runner (SQLite + PostgreSQL 16), Node built-in test runner, Playwright + axe-core |

---

## Project Structure

```text
SMART-HARDWARE-PRODUCT/
├── start.sh / stop.sh              # run both servers locally
├── backend/
│   ├── smart_hardware/            # settings, urls, wsgi
│   ├── store/                     # models, views, serializers, services, tests
│   │   ├── services/              # pricing, inventory, cart, orders, payments, …
│   │   ├── management/commands/   # seed, expire_payments, generate_api_schema
│   │   └── tests/                 # 295 backend tests (3 PG-only concurrency tests)
│   ├── .env.example
│   └── manage.py
├── frontend/
│   ├── storefront/                # 11 customer pages
│   ├── assets/{css,js,img}/        # design system + API client/modules + payment QR image
│   ├── tests/                     # Node built-in unit tests (16)
│   ├── crm/                       # React + TS source, Playwright E2E (33 tests)
│   └── admin/                     # committed CRM production build (code-split)
├── docs/
│   ├── api-spec.md                # narrative API contract
│   ├── openapi.yaml               # machine-readable OpenAPI 3 schema (generated)
│   └── operations-runbook.md      # deploy, backup/restore, incidents
├── DEVELOPMENT_PLAN.md
├── IMPLEMENTATION_CHECKLIST.md
└── QA_REPORT.md
```

---

## Quick Start (local)

Prerequisites: Python 3.9+, Node 20+ (for CRM development/tests), npm.

```bash
# Backend
cd backend
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt          # or: pip install Django djangorestframework …
cp .env.example .env                     # set SECRET_KEY and DEBUG=True for local dev
python manage.py migrate
python manage.py seed
python manage.py runserver 8000

# Frontend (in a second terminal, from the repo root)
cd frontend
python3 -m http.server 8080
```

Or run both together from the repo root:

```bash
./start.sh      # backend :8000 + frontend :8080; Ctrl+C stops both
```

Open:

- Storefront: <http://localhost:8080/storefront/index.html>
- CRM: <http://localhost:8080/admin/>
- API root/example: <http://127.0.0.1:8000/api/v1/products/>
- Health: <http://127.0.0.1:8000/health>
- Django admin: <http://127.0.0.1:8000/admin/>

### Seeded development credentials

| Account | Email | Password | Role |
|---|---|---|---|
| Owner / superuser | `admin@smarthardware.com.np` | `admin123` | Owner (CRM access) |
| Demo customer | `demo@example.com` | `demo1234` | Customer |

> New **customer** registration accepts Gmail/Google domains only. Phone numbers accept
> **7–15 digits with an optional leading `+` country code** (spaces, brackets, slashes, dashes,
> parentheses and dots are stripped); this applies to customer registration, profile/address
> updates and staff
> records. Staff email addresses are unrestricted. The pre-seeded demo customer is an
> intentional exception. Change these passwords anywhere real.

### CRM development

```bash
cd frontend/crm
npm install
npm run dev        # http://localhost:5173, /api proxied to :8000
npm run build      # type-check + emit to frontend/admin/ (commit the build)
```

---

## Configuration

All backend configuration is environment-driven; see `backend/.env.example` for the full
commented list. Key variables:

| Variable | Purpose |
|---|---|
| `SECRET_KEY` | **Required.** Django signing/JWT base. |
| `DEBUG` | Default `false`; set `true` only locally. |
| `ALLOWED_HOSTS` | Comma-separated hostnames. |
| `DATABASE_URL` | `sqlite:///db.sqlite3` (dev) or `postgres://user:pass@host:5432/db`. |
| `CORS_ALLOWED_ORIGINS` | Allowed storefront/CRM origins. |
| `SITE_URL` / `FRONTEND_URL` | Absolute URLs used for payment callbacks and password-reset links. |
| `ENVIRONMENT` | `development` (default) or `production`. Enables HTTPS/cookie hardening when production. |
| `KHALTI_SECRET_KEY`, `KHALTI_ENV` | Khalti credentials + sandbox/production base URL. |
| `ESEWA_PRODUCT_CODE`, `ESEWA_SECRET_KEY`, `ESEWA_ENV` | eSewa ePay v2 credentials (take precedence when set). |
| `ESEWA_QR_ENABLED`, `ESEWA_QR_IMAGE_URL`, `ESEWA_QR_ACCOUNT_NAME`, `ESEWA_QR_PHONE` | Public eSewa QR manual fallback used when ePay credentials are absent. Defaults point to the supplied QR (`frontend/assets/img/payments/esewa-qr.jpeg`, Sameer Ahmad · 9805927375). Set `ESEWA_QR_ENABLED=false` to disable. |
| `PAYMENTS_TEST_MODE` | Sandbox wallet for tests/demos; **refused in production**. |
| `PAYMENTS_WEBHOOK_SECRET` | HMAC secret for test-mode webhooks (falls back to `SECRET_KEY`). |
| `BANK_NAME`, `BANK_ACCOUNT_NAME`, `BANK_ACCOUNT_NUMBER`, `BANK_BRANCH` | Bank-transfer instructions. |
| `EMAIL_*`, `DEFAULT_FROM_EMAIL` | SMTP for password-reset email (console backend default). |
| `SECURE_SSL_REDIRECT`, `SESSION_COOKIE_SECURE`, `CSRF_COOKIE_SECURE`, `SECURE_HSTS_SECONDS` | Production HTTPS hardening (secure defaults when `ENVIRONMENT=production`; HSTS subdomains/preload are opt-in). |

---

## Testing

```bash
# Backend (295 tests: 292 pass + 3 PG-only concurrency tests skipped on SQLite, ~4 minutes)
cd backend
./venv/bin/python manage.py test store

# Backend against PostgreSQL (all 295 tests, including real row-lock concurrency tests)
DATABASE_URL=postgres://user@127.0.0.1:5432/smart_hardware \
  ./venv/bin/python manage.py test store
# Targeted concurrency suite only (skipped on SQLite):
DATABASE_URL=postgres://user@127.0.0.1:5432/smart_hardware \
  ./venv/bin/python manage.py test store.tests.test_concurrency

# Frontend unit tests (Node >= 20 built-in runner, 16 tests, no dependencies needed)
cd frontend
npm test

# CRM/storefront E2E (33 Playwright tests, including the eSewa QR flow)
cd frontend/crm
npx playwright install chromium   # first run only
npm run test:e2e
```

The E2E config (`frontend/crm/playwright.config.ts`) starts its **own isolated backend** on
`:8001` with a fresh seeded SQLite DB and test-mode payments, and reuses the static frontend on
`:8080`. It never touches the dev database on `:8000`. Tests 9/10/24 use the signed test-mode
provider; the storefront eSewa flow runs against the QR manual fallback in E2E; live
Khalti/eSewa sandbox runs need real merchant credentials.

Useful checks:

```bash
cd backend
./venv/bin/python manage.py check
./venv/bin/python manage.py makemigrations --check --dry-run
./venv/bin/python manage.py expire_payments --dry-run
./venv/bin/python manage.py generate_api_schema   # rewrites docs/openapi.yaml
```

---

## Roles

8 staff roles + customer: Owner, Store Admin, Store Manager, Product Manager, Inventory
Manager, Sales Manager, Support, Accountant. Permissions are enforced server-side; the CRM
sidebar mirrors them. Owners and Django superusers bypass CRM role restrictions.

---

## Production Deployment Checklist

1. Set `ENVIRONMENT=production`, `DEBUG=False`, a strong unique `SECRET_KEY`, real
   `ALLOWED_HOSTS`, `CORS_ALLOWED_ORIGINS`, `SITE_URL`/`FRONTEND_URL` (HTTPS), and PostgreSQL
   `DATABASE_URL`.
2. Configure SMTP (password reset) and provider credentials (Khalti/eSewa/bank). Keep
   `PAYMENTS_TEST_MODE=false`.
3. `python manage.py migrate` and `python manage.py collectstatic --noinput`.
4. Serve the API behind HTTPS (reverse proxy) with `runserver` replaced by a WSGI server
   (gunicorn/uWSGI) and serve `frontend/` (storefront + `admin/` CRM build) as static files.
5. Run `python manage.py check --deploy` with the production environment; expect no warnings
   except the intentionally opt-in HSTS subdomain/preload ones (enable only when appropriate).
6. Create the real owner account, change/remove seeded credentials, and configure backups.

See [docs/operations-runbook.md](docs/operations-runbook.md) for migration, backup/restore,
payment reconciliation and incident procedures.

---

## API

Versioned under `/api/v1/` with trailing-slash routes. Customer, CRM (`/api/v1/crm/`),
payment and webhook endpoints are documented in [docs/api-spec.md](docs/api-spec.md), with a
machine-readable **OpenAPI 3.0.3** schema in [docs/openapi.yaml](docs/openapi.yaml)
(143 paths, 248 operations, 192 schemas; generated by `drf-spectacular` and validated with
`openapi-spec-validator`). Staff can fetch the live YAML at `GET /api/schema/` (staff-only,
`IsCRMStaff`); regenerate the checked-in file with `manage.py generate_api_schema`. Errors use
the `{ "error": { "code", "message", "fields"? } }` envelope.

---

## Known Limitations (honest)

- **Live Khalti/eSewa sandbox E2E is BLOCKED** without merchant credentials (and eSewa sandbox
  hosts were unreachable from the build network); provider HTTP is covered by mocked tests and
  the signed test-mode provider is E2E-tested. The eSewa QR fallback is verified end-to-end
  with staff manual confirmation, not by a live eSewa merchant API.
- No external penetration test, and no manual screen-reader (VoiceOver/NVDA) audit has been
  recorded. Automated keyboard, focus, ARIA and axe WCAG A/AA checks pass across the storefront
  flows and all 12 CRM modules; targeted security checks + the automated suite are recorded in
  `QA_REPORT.md`.
- OpenAPI generation emits non-fatal `drf-spectacular` warnings (e.g. `SerializerMethodField`
  type hints), and a few responses intentionally fall back to generic `object` schemas. All
  documented endpoints are present with typed request/response bodies where practical.
- No automated React component test runner is configured; storefront/API logic is covered by
  16 Node unit tests and all UI flows by 33 Playwright tests. Image optimisation/CDN delivery
  remains an optional follow-up.

---

## License

Add your license here (this repository does not currently ship a license file).
