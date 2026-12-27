# Smart Hardware System — Development Plan

**Document owner:** Engineering
**Date:** 2026-12-27
**Status:** Phases 0–7 complete plus post-delivery hardening (Phase 8, 2026-12-27) and eSewa QR payment fallback integration: 295 backend tests pass on PostgreSQL 16.15 (292 pass + 3 skipped on SQLite), 33 Playwright E2E pass, 16 Node unit tests pass, OpenAPI schema generated and validated. Live Khalti/eSewa gateway sandbox E2E remains BLOCKED on merchant credentials/network.
**Companion docs:** [IMPLEMENTATION_CHECKLIST.md](IMPLEMENTATION_CHECKLIST.md) · [QA_REPORT.md](QA_REPORT.md) · [README.md](README.md) · [docs/api-spec.md](docs/api-spec.md)

---

## 0. Purpose & how to read this plan

This document turns the master development brief into an execution plan grounded in the
**actual repository state**. It contains:

1. The repository audit and architecture report (with file:line evidence).
2. Preserve-vs-improve decisions.
3. The target architecture.
4. A phased, test-gated implementation plan.
5. Risks, assumptions and acceptance traceability.

Only items actually executed and verified are marked PASS. Everything else is planned and
tracked in `IMPLEMENTATION_CHECKLIST.md`.

---

## 1. Repository Audit & Architecture Report

### 1.1 Executive summary

The repository is **two disconnected halves**:

- **Storefront (`frontend/`)**: a static HTML/CSS/ES-module customer UI. It is visually
  complete for the Phase 1 pages but **runs entirely on mock data**. Login/registration are
  mock (`login.html:247`), cart/orders/wishlist live in `localStorage`, notifications in the
  header are hardcoded (`header.js:190`), and the API wrapper defaults to mock
  (`api.js:9,323`). Several pages would crash or misrender if `USE_MOCK` were flipped to
  `false` because the data shapes and routes do not match the backend.
- **Backend (`backend/`)**: a real Django 4.2 + DRF + SimpleJWT scaffold with 9 models,
  basic catalog/cart/order endpoints, shipping calculation, 3 migrations and a seed command.
  There is **no CRM API** (all `/api/v1/admin/*` endpoints in `docs/api-spec.md` return 404),
  no payment model/integration, no RBAC beyond `IsAuthenticated`, and no product image /
  variant / inventory-ledger models.

**Critical runtime defect found and fixed during the audit:** `checkout.html` had ES `import`
statements inside an `if` block (lines 228–231), which is a JavaScript syntax error. The
entire checkout script never executed — `window.nextStep`, `window.placeOrder` were undefined.
Fixed in Phase 0 by hoisting imports to module top-level. The cart page was also not gated
(it rendered without login); fixed in Phase 0.

**Overall readiness:** Phase 1 storefront demo only. Not production-ready. Not wired to the
backend. CRM does not exist yet.

### 1.2 Baseline verification (executed)

| Check | Command | Result |
|---|---|---|
| Django system check | `backend/venv/bin/python manage.py check` | PASS — 0 issues |
| Migration drift | `manage.py makemigrations --check --dry-run` | PASS — no changes detected |
| Backend tests | `manage.py test` | PASS — 11 tests, OK (see quality gaps below) |
| JS module syntax (9 files) | `node --input-type=module --check` | PASS — 9/9 |
| Inline page scripts (10 pages) | same, extracted from HTML | FAIL 1/10 before fix (`checkout.html`); PASS 10/10 after Phase 0 fix |
| Headless Chrome – login tab switch | probe | PASS |
| Headless Chrome – checkout/cart gate | probe | PASS after Phase 0 fix (both redirect to `login.html`) |
| Live API probes (`127.0.0.1:8000`) | curl | Mixed — see §1.4 |

Full evidence and outputs: `QA_REPORT.md`.

### 1.3 As-built architecture

```
frontend/                         Static, no build step, ES modules
├── storefront/*.html             10 pages (each inlines its own <script type="module">)
└── assets/
    ├── css/  tokens, base, components, per-page
    ├── js/   api.js (USE_MOCK), mock-data.js, cart.js (localStorage),
    │         auth-guard.js, header/footer, product-card, wishlist, utils, login mock
    └── img/  (empty: products/, branding/)

backend/                          Django 4.2 + DRF 3.16 + SimpleJWT
├── smart_hardware/settings.py    SQLite hardcoded; env SECRET_KEY; CORS env
└── store/
    ├── models.py                 User, Category, Supplier, Product, ShippingZone,
    │                             Order, OrderItem, Cart, Notification
    ├── serializers.py            nested category/supplier; Register/User/Order/Cart...
    ├── views.py                  AuthViewSet, ReadOnly Product/Category,
    │                             CartViewSet, OrderViewSet, NotificationViewSet, Shipping
    ├── shipping.py               zone-by-city + weight + free-above
    ├── urls.py                   /api/v1/ router
    └── management/commands/seed.py
```

Data flow today: **browser → mock/localStorage only**. The Django API is called by nothing in
the storefront when `USE_MOCK = true`.

### 1.4 Findings register

Severity: **S1** blocker (feature broken/unsafe), **S2** major (requirement gap or broken
integration), **S3** minor (quality/consistency).

#### S1 — Blockers

| ID | Finding | Evidence |
|---|---|---|
| S1-01 | Checkout page script has a syntax error: `import` inside `if` block → entire checkout dead. **FIXED in Phase 0.** | `storefront/checkout.html:228-231` (pre-fix) |
| S1-02 | Storefront never calls the backend: auth is mock (`mockAuth`), cart/orders are localStorage, notifications hardcoded. `USE_MOCK = true` is permanent in practice. | `api.js:9,323`; `login.html:247-278`; `header.js:190` |
| S1-03 | Login/register never persist to the backend; frontend payload (`name`) does not match backend (`username` required → live 400). | `login.html:247-321`; `serializers.py:56-84`; live probe |
| S1-04 | API client routes do not match Django routes: missing trailing slashes (POST → **live 500** via `APPEND_SLASH`), `PATCH/DELETE /cart/items/{id}` → **live 404** (backend route is `/cart/{pk}/item/`), `mark-all-read` vs `mark_all_read`, `/notifications/{id}/read` does not exist. | `api.js:116-150`; `store/urls.py:10-19`; live probes |
| S1-05 | `GET /api/v1/auth/me/` is unauthenticated (`AllowAny` on the whole ViewSet) and crashes **500** on `AnonymousUser`. | `views.py:21-22,42-45`; live probe |
| S1-06 | Public product list leaks `cost_price` and supplier contact details (email/phone) to customers. | `serializers.py:21-38`; live probe keys |
| S1-07 | CRM does not exist: no admin endpoints, no admin UI, no role/permission model, `frontend/admin/` missing despite README references. | `store/urls.py` has no admin routes; `README.md:58,128`; live 404 |
| S1-08 | No payment architecture: no `Payment`/`PaymentAttempt`/`Refund` models, no provider integration, order has only a free-text `payment_method`. | `models.py:103-158`; `views.py:216-305` |
| S1-09 | `OrderItem` stores no historical snapshot (name/SKU/unit price); it FK-references the live product with `on_delete=CASCADE`. Price edits or product deletion rewrite/destroy order history. | `models.py:151-158` |
| S1-10 | Inventory consistency gaps: no reservation/expiry/ledger, no stock movements, no status-transition validation; cart/order paths can 500 on bad `int()` input; `Order.cancel` restores stock from any non-delivered state. | `views.py:119-213,307-329` |
| S1-11 | Pricing is inconsistent across layers: cart/checkout use flat NPR 200 delivery (cart:126-127, checkout:238), mock shipping ignores zones, backend uses zone/weight/free-above (shipping.py:10-72), mock orders have `tax: 0.00` while UI adds 13% VAT. | `cart.html:126-127,200-201`; `checkout.html:238`; `api.js:46-61`; `shipping.py:28-72`; `mock-data.js:163-196` |
| S1-12 | Product data shape mismatch: frontend expects `product.stock.quantity` and `product.images[]`; backend returns flat `stock_quantity`/`stock_status` and a single `image` URL. Product detail does `product.images[0]` → TypeError on real API. | `product-card.js:27-29`; `product-detail.html:50-52,110,117`; `serializers.py:33-37,48-52` |
| S1-13 | Order confirmation expects `order.payment.method`; backend `OrderSerializer` has no `payment` object → TypeError on real API. | `order-confirmation.html` script; `serializers.py:102-116` |

#### S2 — Major

| ID | Finding | Evidence |
|---|---|---|
| S2-01 | Cart page not auth-gated (rendered logged out). **FIXED in Phase 0.** | `cart.html` script |
| S2-02 | Registration validation diverges: backend phone is permissive 7–15 digits, any email domain; frontend is Nepali-only + Google-only. Backend never runs `AUTH_PASSWORD_VALIDATORS`. | `serializers.py:65-79` vs `utils.js:122-218` |
| S2-03 | `/auth/login/` returns only `access`/`refresh` (no user/role), while spec expects `user`; frontend has no token refresh flow (401 → hard redirect, loses `?next=`). | `store/urls.py:15`; `api.js:98-101` |
| S2-04 | Order creation validates stock but not product `is_active`, does not snapshots items, computes shipping from a city string (not selected zone), decrements stock directly without reservation, allows any payment method value silently defaulting. | `views.py:223-305` |
| S2-05 | N+1 queries: product list serializes nested category+supplier per row without `select_related`; category serializer recurses per node. | `views.py:48-61`; `serializers.py:10-18,27-38` |
| S2-06 | `DATABASES` hardcoded to SQLite; `DATABASE_URL` in `.env.example` is ignored; no production DB configuration. | `settings.py:60-65`; `backend/.env.example` |
| S2-07 | No throttling/rate limiting, no structured logging, no audit log, no security headers beyond Django defaults. | `settings.py:87-105` |
| S2-08 | `CartViewSet.item` uses `detail=True` pk as product id with unguarded `int()`; unknown product → 500; adding an existing item does not re-check combined stock. `NotificationViewSet` is a writable `ModelViewSet` for customers. | `views.py:119-213,332-342` |
| S2-09 | Product listing filters are partly fake: brands/counts hardcoded, `same_day` / `rating` / `specs` / brand never sent to API, default `specs: ['3-phase']` chip always shown, `sort: 'popular'` unsupported by backend, `perPage=12` vs backend page size 20. | `products.html:203-211,253-257`; `views.py:50-53`; `settings.py:91-92` |
| S2-10 | Index page has hardcoded business stats, promo CTAs with `href="#"`, and JS content strings that do not come from the backend. | `index.html:42-78,139-196,266-288` |
| S2-11 | Profile page reads only `user_name` from localStorage; no API `/auth/me`, no addresses editing. Header notifications are hardcoded. Footer links/categories hardcoded. | `profile.html` script; `header.js:190-250`; `footer.js:26-41` |
| S2-12 | `buyNow()` redirects to checkout even when `addToCart()` returned `null` (not logged in); card `addToCartHandler` shows a success toast before redirect. | `product-detail.html` script; `product-card.js`/index handlers |
| S2-13 | Test suite quality: `test_stock_decrement` is vacuous; no cart/order-flow, permission, stock, payment or negative tests. | `store/tests.py:120-127` |
| S2-14 | Docs vs reality: README references missing `frontend/admin/`, claims PostgreSQL readiness, and `docs/api-spec.md` documents admin/cart/notification routes/shapes that do not exist. | `README.md:58,128`; `docs/api-spec.md:233-475` |

#### S3 — Minor

| ID | Finding | Evidence |
|---|---|---|
| S3-01 | Duplicate `requireAuth` implementations (utils.js without `next=`, auth-guard.js with). | `utils.js:303-309`; `auth-guard.js:51-56` |
| S3-02 | Mock order numbers `SH-${10482 + orders.length}` can collide; no uniqueness. | `api.js:251` |
| S3-03 | `auth-guard.js` role checks rely on `localStorage.user_role`, which mock auth sets to `customer` only; no staff path exists. | `auth-guard.js:74-80`; `login.html:249-250` |
| S3-04 | `seed.py` seeds placeholder image URLs and development credentials; `start.sh` prints default admin credentials to console. | `seed.py`; `start.sh` |
| S3-05 | `.logs/`, `db.sqlite3`, `.env` are ignored (good) — verified no secrets tracked. | `git ls-files` check |
| S3-06 | `voice`/`design` docs under `docs/stitch_*` are reference exports; large but harmless. | `docs/stitch_*` |

### 1.5 API conformance: spec vs actual

| Area | Spec (`docs/api-spec.md`) | Backend actual | Verdict |
|---|---|---|---|
| Auth register | POST `/auth/register` — `name,email,phone,password,confirm_password` | Requires `username` + `email` + `phone` + password; returns user with `name=username`; no Google-email rule; permissive phone | PARTIAL / shape mismatch |
| Auth login | Returns `user` + tokens | SimpleJWT returns `access` + `refresh` only | PARTIAL |
| Auth me | Authenticated | AllowAny → 500 anon | FAIL |
| Refresh | POST `/auth/refresh` | Present | PASS |
| Products | Filters: search/category/price/brand/stock, ordering | Search, category, is_active, ordering(price,rating,created_at); no price/brand/stock filters; leaks cost_price | PARTIAL / leak |
| Categories | List | List (nested children) | PASS |
| Cart | `GET /cart`, `POST /cart/items`, `PATCH|DELETE /cart/items/{id}` | `GET /cart/`, `POST /cart/items/`, `PATCH|DELETE /cart/{pk}/item/`, `DELETE /cart/clear/` | FAIL — route mismatch |
| Orders | Create/list/detail with payment/Razor fields | Create/list/detail/cancel; no payment object; no snapshots | PARTIAL |
| Notifications | `PATCH /notifications/{id}/read`, `POST /notifications/mark-all-read` | Only `POST /notifications/mark_all_read/`; no read action; writable ModelViewSet | FAIL |
| Admin (products, inventory, orders, customers, suppliers, analytics) | Full spec | **Not implemented** | FAIL |
| Shipping | zones + calculate | Implemented (`/shipping/`, `/shipping/calculate/`) | PASS |
| Error format | `{ "error": { code, message, fields } }` | Custom errors use that envelope; DRF validation errors use default `{field: [...]}` | PARTIAL |

### 1.6 Preserve vs improve

**Preserve (do not rewrite):**
- Django/DRF/SimpleJWT stack, existing app layout, custom `User` model, seed command.
- Storefront visual system (safety-orange/charcoal tokens in `tokens.css` — matches brief), shared header/footer/product-card modules.
- Validators in `utils.js` (originally Nepali phone + Google email) — the Google-email rule was reused server-side; phone rules were aligned client/server in Phase 1 and intentionally relaxed to 7–15 digits with optional `+` on 2026-12-27 (see Phase 8).
- Existing working pages and UX flows (browsing open, buying gated, safe `?next=`).
- 11 existing backend tests (extend, don't delete).
- `start.sh` / `stop.sh` workflow.

**Improve / build:**
- Make the CMS-served storefront consume the real API; delete mock mode from production paths.
- Fix route/shape mismatches; unify pricing/tax/shipping computation on the backend.
- Expand the data model (see §2.4), service layer, permissions, payments, audit.
- Build the CRM admin (React + TS + Vite) and its backend API.
- Product Card Designer (structured config, no arbitrary HTML/JS).
- Storefront features from brief §3 (search, filters, gallery, reviews, addresses, coupons, CMS content).
- Testing pyramid + Playwright E2E.

---

## 2. Target Architecture

### 2.1 High-level

```
                    ┌──────────────────────────────┐
  Customer ────────▶│ Storefront (static HTML/JS)  │  frontend/storefront  (served from frontend/)
                    └──────────────┬───────────────┘
                                   │ fetch /api/v1/*  (JWT, trailing slashes)
                    ┌──────────────▼───────────────┐
  Staff/Admin ─────▶│ CRM (React + TS + Vite)      │  frontend/crm (build → frontend/admin-crm or /crm/)
                    └──────────────┬───────────────┘
                                   │
                    ┌──────────────▼──────────────────────────────┐
                    │ Django REST API  /api/v1/                   │
                    │  api/auth · catalog · cart · orders ·       │
                    │  payments · crm/* · storefront · webhooks   │
                    │  views thin → services → models             │
                    └──────────────┬──────────────────────────────┘
                                   │
                    ┌──────────────▼──────────────┐    ┌────────────────────┐
                    │ PostgreSQL (prod) / SQLite  │    │ Khalti / eSewa      │
                    │ (dev) via DATABASE_URL      │    │ sandbox + webhooks  │
                    └─────────────────────────────┘    └────────────────────┘
```

### 2.2 Backend structure (target)

Keep the single `store` app initially to avoid a risky split; add `services/` and `api/`
modules inside it, then split into apps only if size demands.

```
backend/
├── smart_hardware/           settings split (base/dev/prod via env), urls, wsgi/asgi
├── store/
│   ├── models.py             (or models/ package) expanded domain model
│   ├── migrations/           clean, reversible
│   ├── serializers/          public vs admin vs internal serializers
│   ├── views/                thin HTTP layer
│   ├── services/             catalog, cart, pricing, inventory, orders, payments, crm, reports
│   ├── permissions.py        IsStaff, HasRole(...), IsOwner
│   ├── exceptions.py         consistent error envelope
│   ├── payments/             base provider interface + khalti.py, esewa.py, cod.py, bank.py
│   ├── admin.py, tests/, management/commands/
```

Rules:
- All money math in backend `services/pricing.py` (Decimal, 2 dp). Frontend displays only.
- All stock changes via `services/inventory.py` inside `transaction.atomic` with `select_for_update`.
- Views never contain business logic.
- Public serializers never include `cost_price`, supplier contacts, internal notes, payment secrets.
- Trailing slash enforced on every route; frontend API client uses slashes consistently; add a
  test asserting every client path resolves (reverse() checks).

### 2.3 CRM frontend decision (React + TS + Vite)

**Justification:** the CRM is ~12 data-dense modules (tables, filters, forms, multi-image
uploader, analytics charts, live product-card preview, drag ordering). Maintaining that in
vanilla HTML with duplicated inline scripts is not viable. A Vite + React + TypeScript SPA
gives reusable components, typed API client, routing and testability.

**Placement:** `frontend/crm/` (source + `package.json`), built to `frontend/admin/` with
`base: './'` so it is served by the same static server at `/admin/` alongside `/storefront/`.
The storefront stays static and is migrated incrementally — no wholesale rewrite.

Design system: extend `tokens.css` (safety-orange accents, charcoal surfaces, white/neutral
cards) into shared CSS custom properties; CRM uses Tailwind configured with the same tokens.

### 2.4 Data model expansion (target)

| Domain | Models |
|---|---|
| Catalog | `Category` (add image, sort_order), `Brand`, `Product` (brand, barcode, tax_class, featured, short_description, discount_price, card_override), `ProductImage`, `ProductVariant`, `ProductReview`, `WishlistItem` |
| Supplier & purchasing | `Supplier` (extend payments/balance), `PurchaseOrder`, `PurchaseOrderItem`, `GoodsReceipt`, `SupplierPayment` |
| Inventory | `Warehouse`, `StockMovement`, `StockReservation` (expires_at), `StockTransfer` |
| Customers | `CustomerProfile` (segment, notes, discount), `CustomerAddress`, `CustomerNote`, `CustomerActivity` |
| Orders | `Order` (payment_status, coupon, totals breakdown, snapshot of shipping), `OrderItem` (snapshot: product_name, sku, unit_price, quantity, line_total), `OrderStatusHistory`, `InternalNote`, `ReturnRequest` |
| Payments | `Payment`, `PaymentAttempt`, `Refund` |
| Marketing | `Coupon`, `Promotion`, `Banner` |
| CMS / config | `ProductCardSettings` (global preset + product overrides, structured JSON schema), `StorefrontSettings` (singleton: hero, footer, nav, social, pages, tax, delivery, payment toggles), `NotificationTemplate` |
| System | Django `Group`/`Permission` + role presets (Owner, Store Admin, Manager, Product Mgr, Inventory Mgr, Sales/Order Mgr, Accountant, Support), `AuditLog` |

Every model with money uses `DecimalField(max_digits=12, decimal_places=2)`. Add DB indexes
on product `(is_active, category, price)`, `sku`, order `(user, created_at)`, `status`,
payment `provider_reference`.

### 2.5 Auth & RBAC

- JWT access (short) + refresh (rotation/blacklist) for API; optional secure httpOnly cookie
  mode considered later; no secrets in JS.
- Roles mapped to Django Groups + custom permission classes (`IsCRMStaff`, `HasCRMPerm('catalog.manage')`).
- Staff management endpoints (create/deactivate/assign role) restricted to Owner.
- Enforce on backend; frontend hiding is cosmetic only.
- Password reset flow (token email; console/console-less email backend configurable).

### 2.6 Payment architecture

- `payments/base.py`: `PaymentProvider` interface — `initiate(order, amount) -> redirect_url`,
  `verify(payload|reference) -> VerifiedResult`.
- Providers: Khalti (`docs.khalti.com`), eSewa (ePay v2), COD, Bank Transfer.
- Flow: create order `pending` → reserve stock → create `Payment` + `PaymentAttempt` →
  redirect to provider → callback/webhook endpoint (CSRF-exempt) → **server-to-server
  verification** (Khalti lookup API / eSewa transaction status) → validate amount, currency,
  order ref, txn ref → idempotent update (`payment.status=success`, order paid/confirmed) →
  release failed/expired reservations via management command/scheduled job.
- Never trust the browser redirect. No live keys in repo; env-configured sandbox.
- Provider test mode: `PAYMENTS_TEST_MODE=true` uses a fake provider with explicit test
  endpoints, never enabled by default.
- Refunds: provider-supported refund + `Refund` record; COD collection tracking.

### 2.7 Storefront integration rules

- `api.js` becomes the real client only (no `USE_MOCK` in production); dev fixture data moves
  to tests only. All routes include trailing slash; automatic single refresh on 401;
  centralized error normalization.
- Cart: server-backed for authenticated users; merge guest cart on login if desired; stock
  and price always recomputed server-side.
- Checkout: shipping quote from `/api/v1/shipping/calculate/` (zone, weight, subtotal), tax
  from backend settings, coupon validation server-side; order `POST /orders/`; payment
  initiation returns redirect URL.
- All product cards consume `StorefrontSettings.card_config`, resolved per product override.

---

## 3. Phased Implementation Plan

Each phase: implement → migrate → test → verify previous passed → update docs/checklist.
A phase is complete only when its exit criteria have **executed and passed** (recorded in
`QA_REPORT.md`).

### Phase 0 — Audit & Architecture (DONE this iteration)
- Full repository audit; baseline verification; blocker fixes (checkout syntax error, cart gate).
- Deliverables: `DEVELOPMENT_PLAN.md`, `IMPLEMENTATION_CHECKLIST.md`, `QA_REPORT.md`.
- Exit: docs committed; baseline tests re-run green.

### Phase 1 — Backend foundation & model expansion (DONE — see `QA_REPORT.md` §2.5)
> Executed: env-driven settings (`DATABASE_URL`, logging, throttling, error envelope), auth fixes,
> role permission classes, expanded models (migration `0004`), pricing/inventory/cart/orders/card-config
> services, public API fixes, 128 passing tests, 14/14 live probes. Partial/deferred items are marked
> honestly in `IMPLEMENTATION_CHECKLIST.md` (settings not split into modules, audit middleware,
> transfer service, upload validation, password reset, N+1 tests, live Postgres/concurrency test).
- Settings split/env (PostgreSQL via `DATABASE_URL`, SQLite fallback), logging, error envelope.
- Fix S1-05 (`auth/me` permission), register contract (accept `name`, Google-email + phone
  parity — phone later relaxed to 7–15 digits, see Phase 8 — password validators), login
  response includes user/role, logout/blacklist, refresh rotation, throttling, CORS.
- Remove `cost_price`/supplier contact from public serializers.
- Add models + migrations for: brand, product images/variants/reviews, warehouse/stock
  movements/reservations, purchase orders, customer profiles/addresses, order item snapshots,
  status history, payments/attempts/refunds, coupons/promotions/banners, product card settings,
  storefront settings, audit log, return requests.
- Service layer skeleton + stock/order/pricing services with transactions.
- Exit: clean migrate from empty DB; ≥40 backend tests (models, auth, permissions, pricing,
  inventory concurrency) pass.

### Phase 2 — Backend APIs (catalog, cart, orders, shipping, CMS, CRM) — DONE (see `QA_REPORT.md` §2.6)
> Executed: public Phase 2 endpoints (reviews, wishlist, coupon validate, storefront, order
> quote/invoice, rating & descendant-category filters, real category counts) and complete
> role-protected CRM API at `/api/v1/crm/` covering all 12 modules; migration
> `0005_orderitem_unit_cost_expense` (`OrderItem.unit_cost` snapshot, `Expense`); services
> `reports`, `audit`, `uploads`; transfers service; invoice HTML renderer; `docs/api-spec.md`
> rewritten; **209/209 backend tests passing** (81 new incl. 36-endpoint × 7-role matrix and
> query-count checks); live read probes effective 40/40.
> Honest deferrals: no machine-readable OpenAPI schema; no live PostgreSQL/concurrency run;
> payment providers and all browser/UI E2E remain for Phases 3–6.
- Public: products (filters search/category/brand/price/stock/rating, ordering, pagination),
  product detail (images, variants, related, reviews), categories/brands, cart, orders,
  shipping, coupons, storefront settings, notifications (read-only + mark read).
- CRM: products CRUD + duplicate + bulk CSV import/export + image upload validation,
  categories/brands, inventory adjust/history/low-stock, suppliers/purchases, orders
  list/detail/status transitions/notes/invoice, customers, promotions/banners, finance
  transactions/refunds/expenses, website CMS, settings, staff & roles, analytics dashboard
  (real aggregates), audit log.
- Permissions per role; OpenAPI docs; consistent error envelope.
- Exit: every endpoint in updated `docs/api-spec.md` covered by tests; permission matrix tests
  pass for each role; N+1 assertions pass.

### Phase 3 — Payment integration (DONE — live sandbox E2E BLOCKED; see `QA_REPORT.md` §2.7)
> Executed: `store/services/payments.py` provider abstraction + Khalti, eSewa ePay v2
> (signed form + status API), COD, bank transfer, and test-mode providers; public
> `/api/v1/payments/methods/`, authenticated `/payments/initiate/` + `/payments/verify/`,
> CSRF-exempt rate-limited callbacks (`/payments/callback/{khalti,esewa,test}/`) and
> HMAC-signed test webhook (`/payments/webhook/test/`); server-side verification compares
> amount, currency and order reference; idempotent transactional finalization with unique
> provider reference; failed/cancelled payment cancels pending order, releases reservation
> and restores coupon usage; `expire_payments [--dry-run]` management command; provider
> refund execution `/crm/refunds/{id}/execute/` and reconciliation endpoints
> `/crm/payments/reconcile/` + `/crm/payments/{id}/reconcile/`; bank-only manual verification
> `/crm/payments/{id}/verify/`; migration `0006_payment_provider_choices`; payment env vars
> documented in `.env.example`; **51 new payment tests (mocked provider HTTP + test mode),
> full suite 260/260 passing**, 10/10 live route probes + expiry dry-run.
> Honest blockers/deferrals: live Khalti/eSewa sandbox E2E and Khalti refund call shape are
> **BLOCKED** without merchant credentials (all provider HTTP is mocked in tests); no
> PostgreSQL concurrency test; no dedicated payment-throttle 429 test; storefront and CRM
> UI do not consume these endpoints yet (Phases 4–5).
- Provider interface + Khalti, eSewa, COD, Bank; sandbox env config; test-mode provider.
- Order → reserve stock → payment initiation → callback/webhook → independent verification →
  idempotent finalize; expiry command; refunds.
- Exit: tests for success, failure, cancel, duplicate callback, wrong amount, expired
  reservation, rollback; no order marked paid without verified server response.

### Phase 4 — Storefront migration to real API + premium UX
**Status: COMPLETE (2026-12-17).** All 11 storefront pages run on the real API; mock data
removed (`mock-data.js` deleted). Evidence: 16 new backend tests + 276/276 full suite PASS,
JS syntax clean, Chrome CDP browser probes 16/16 PASS (register → wishlist → cart → profile
address → COD checkout → confirmation → my-orders). One real bug found by probing (homepage
settled-result check) was fixed and re-verified. Remaining Phase-4-adjacent gaps are tracked in
`QA_REPORT.md` (ad-hoc CDP script not yet a committed Playwright suite; coupon/invoice/recently
-viewed not browser-asserted). Details: `IMPLEMENTATION_CHECKLIST.md` Phase 4.
- Replace mock auth with API; profile, addresses, orders, wishlist, notifications server-backed.
- Products listing/detail/home consume API (shapes aligned), filters/pagination/ordering real,
  gallery/zoom, variants, reviews, related, search.
- Checkout uses backend quote; order confirmation from API; invoice view/print.
- Homepage CMS-driven sections; header/footer CMS-driven; premium design polish.
- Remove mock mode from production paths.
- Exit: E2E customer journey passes against real backend; no mock data on customer paths.

### Phase 5 — CRM frontend (React + TS + Vite)
**Status: COMPLETE (2026-12-17).** `frontend/crm/` (Vite + React + TS + Tailwind) builds to the
committed `frontend/admin/`; all 12 modules implemented against the CRM API. Evidence:
production build clean, backend 277/277 PASS, Chrome CDP probes 16/16 PASS (login + all module
routes, zero page errors). One real bug found by probing — seeded superuser (`role=customer`,
`is_crm_staff=true`) produced an empty role-filtered sidebar — fixed by exposing `is_superuser`
on `/auth/me/` and mirroring the backend bypass in the CRM. Details:
`IMPLEMENTATION_CHECKLIST.md` Phase 5, `QA_REPORT.md` Phase 5 table.
- App shell (sidebar, topbar, global search, notifications, profile menu, responsive).
- Modules A–L from brief; Product Card Designer with schema-validated config + live preview.
- Charts from real analytics API; loading skeletons, empty states, toasts, error states.
- Exit: component tests + Playwright CRM tests pass; published card config reflected on
  storefront.

### Phase 6 — QA, security & performance hardening
**Status: COMPLETE (2026-12-17).** Playwright + Chromium installed; 27 E2E tests PASS covering
matrix 1–25 plus security and accessibility, against an isolated seeded test-mode backend.
Responsive matrix 320–1440 clean; axe WCAG A/AA clean on verified storefront + CRM pages;
targeted security review (no public cost/supplier leak, CRM 403, duplicate webhook idempotency,
stored-XSS escaping, deploy check with 2 accepted HSTS opt-ins); endpoint timings 4–17 ms and a
query/pagination audit; backend 277/277. Honest gaps: live Khalti/eSewa sandbox E2E BLOCKED
(no credentials), no PostgreSQL concurrency test, no manual keyboard/screen-reader pass, CRM
bundle not code-split. Details: `QA_REPORT.md` Phase 6 table + section 3.
- Full test pyramid; Playwright tests 1–25; responsive matrix 320–1440; accessibility pass.
- Security review (IDOR, XSS, CSRF, uploads, rate limits, headers, secret scan); query audit.
- Exit: all acceptance criteria PASS; `QA_REPORT.md` complete; remaining blockers listed.

### Phase 7 — Documentation & production readiness
**Status: COMPLETE (documentation deliverable).** README rewritten, `docs/operations-runbook.md`
added (deploy, backup/restore, payment ops, monitoring, incidents), production checklist and
security hardening documented, QA final summary added. The OpenAPI schema was delivered in
Phase 8 (2026-12-27); live Khalti/eSewa sandbox E2E remains blocked on credentials.
- Final README, API docs, env guide, migration/backup/runbook, Docker/prod checklist.
- Exit: documented deploy steps; production build succeeds; no critical security findings.

### Phase 8 — Post-delivery hardening (COMPLETE — 2026-12-27)
**Status: COMPLETE** for all items achievable in this environment.
- **OpenAPI 3.0.3** via `drf-spectacular` 0.30.0: `docs/openapi.yaml` (143 paths, 248 operations,
  192 schemas, JWT scheme; valid per `openapi-spec-validator`), staff-only `GET /api/schema/`,
  `manage.py generate_api_schema`, 5 tests PASS; non-fatal warnings/generic `object` responses
  documented honestly.
- **CRM code splitting:** route-level `React.lazy` + `Suspense`; entry chunk ~91 kB gzip (was
  ~915 kB / 250 kB gzip single bundle); Dashboard + Recharts loads lazily (~127 kB gzip).
- **Frontend unit tests:** Node built-in runner, `cd frontend && npm test` → 16/16 PASS
  (`tests/utils.test.mjs`, `tests/api.test.mjs`).
- **Keyboard + accessibility:** skip links (storefront + CRM), focusable `<main>`, Escape closes
  mobile menu / product filter drawer / CRM mobile drawer with focus restore; axe WCAG A/AA
  expanded to every storefront flow and all 12 CRM modules with zero serious/critical violations
  (fixed star-rating ARIA, order filter chips, orange-on-light contrast on product detail, order
  confirmation and cart/checkout).
- **PostgreSQL 16.15:** 3 real concurrency tests PASS (concurrent last-unit orders, concurrent
  direct reservations, concurrent duplicate signed webhooks) and full suite **295/295 PASS**
  (286/286 before the eSewa QR tests). Found + fixed a production-only bug: `FOR UPDATE` on
  nullable outer join in `expire_order_payment` (now locks payment then order, deadlock-safe).
- **Phone validation alignment:** backend + storefront accept 7–15 digits with optional `+`
  (separators stripped), migration `0007_alter_user_phone`, tests/docs updated (intentional
  relaxation from Nepali-only; customer registration remains Google-email-only, staff emails
  unrestricted).
- **CRM/storefront polish + E2E:** banner artwork upload UI (`Marketing → Banners`) with E2E
  test; responsive CSS polish; CRM KPI cards; product filter drawer Escape close; rebuilt
  `frontend/admin/`. Full Playwright suite **33/33 PASS**.
- **eSewa QR fallback (supplied QR):** `frontend/assets/img/payments/esewa-qr.jpeg` (Sameer
  Ahmad · 9805927375) used when `ESEWA_PRODUCT_CODE`/`ESEWA_SECRET_KEY` are absent, via
  `ESEWA_QR_*` env config; signed ePay gateway takes precedence. Checkout previews the QR;
  order confirmation shows the QR, exact amount, order number, refund/paid-state reference and
  status refresh; initiation returns `instructions` and keeps payment `pending` (no redirect,
  no browser-trusted paid state); customer verification refused; CRM Finance manual verification
  (`manual_verifiable` + "Verify eSewa QR" modal) restricted to finance write roles, audited,
  idempotent, gateway eSewa / unissued QR refused; reconcile skips QR; expiry releases stock.
  Added 7 backend QR tests (module now 60) + `e2e/esewa-qr.spec.ts` (Playwright 33/33).
- **Remaining / blocked:** live Khalti/eSewa gateway sandbox E2E **BLOCKED** (no credentials;
  sandbox hosts unreachable from build network); eSewa QR payments require finance staff manual
  confirmation (no automatic eSewa reconciliation without gateway keys); manual screen-reader
  audit and external penetration test not executed; optional React component test runner and
  image optimisation/CDN not set up.

---

## 4. Risks, assumptions and blockers

| Risk / assumption | Impact | Mitigation |
|---|---|---|
| Payment merchant credentials unavailable (Khalti/eSewa) | Cannot run live sandbox E2E | Implement provider interface + test-mode provider with simulated tests; env-based onboarding; mark live sandbox tests BLOCKED until keys provided |
| Google-only email policy blocks non-Gmail customers | Business limitation | Keep configurable `AUTH_EMAIL_DOMAINS`; confirm with owner; mirror server-side |
| Existing local `.env`, `db.sqlite3`, running servers | Dev state differs from clean checkout | Never commit secrets; migrations/seed verified from empty DB |
| No Node/npm project yet; Playwright not installed | E2E blocked initially | Add `frontend/crm` package + root E2E package in Phase 5/6 |
| Scope size vs single iteration | Risk of shallow implementation | Strict phase gates; no feature marked PASS without executed tests |
| Storefront static JS duplication | Maintenance cost | Keep shared modules; move complex logic to CRM/API; add tests |
| PostgreSQL not installed/used locally (resolved 2026-12-27) | Prod parity risk | PostgreSQL 16.15 installed; full 295-test suite + 3 row-lock concurrency tests pass; keep a CI Postgres job |
| eSewa merchant ePay credentials unavailable | Online eSewa could not be enabled | Manual QR fallback using the supplied store QR + finance verification; gateway automatically takes precedence once credentials are provided |

---

## 5. Acceptance traceability

The brief's 19 acceptance criteria map to phases as follows:

| Acceptance criterion | Phase(s) |
|---|---|
| Browse genuine backend products; search/filters | 2, 4 |
| Register/login | 1, 4 |
| Cart persists correctly | 2, 4 |
| Checkout completes; backend-verified payment; correct order records | 2, 3, 4 |
| Inventory consistent (reserve/final stock) | 2, 3 |
| Admin CRUD products, images, card config; storefront reflects changes | 2, 5 |
| Admin manages orders/customers; staff permissions enforced | 2, 5 |
| Reports use real data; shipping/tax consistent | 2, 4, 5 |
| Responsive pages; automated tests pass; prod build succeeds | 5, 6, 7 |
| No critical security issues | 1, 2, 6 |

Honest current status: Phases 0–8 and the eSewa QR fallback are complete and executed — **295
backend tests pass on PostgreSQL 16.15** (292 pass + 3 PostgreSQL-only skipped on SQLite),
**33 Playwright E2E tests pass**, **16 Node unit tests pass**, the **OpenAPI 3 schema is
generated and validated**, and storefront/CRM acceptance flows are verified end to end. Live
Khalti/eSewa gateway sandbox E2E remains **BLOCKED** on merchant credentials/network access
(mocked-HTTP tests + signed test-mode provider cover the integration; eSewa QR fallback is
verified end-to-end with finance manual verification), and manual screen-reader/external-
pentest audits were not executed. See `IMPLEMENTATION_CHECKLIST.md` Phase 8 and `QA_REPORT.md`
§9 for executed evidence and remaining limits.
