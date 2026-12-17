# Smart Hardware System — Implementation Checklist

**Last updated:** 2026-12-17 (Phase 3 completed with live sandbox E2E blocked; Phase 4 next)
**Legend:** `[x]` DONE · `[~]` PARTIAL · `[ ]` TODO · `[!]` BLOCKED
A `[x]` is only set when implementation **and** its test/verification actually executed and passed.
Priorities: **P0** blocker · **P1** core scope · **P2** should-have · **P3** later.

---

## Phase 0 — Audit, planning, blocker fixes

- [x] **P0** Full repository audit (frontend, backend, docs, config, live API probes) — see `DEVELOPMENT_PLAN.md` §1
- [x] **P0** Baseline checks executed: Django check, migration drift, 11 backend tests, JS syntax, inline HTML scripts, headless Chrome smoke — see `QA_REPORT.md`
- [x] **P0** Fix `checkout.html` ES-import syntax error that disabled the entire checkout script (`checkout.html:224-232` verified in Chrome: page script now runs and gates to login)
- [x] **P0** Gate `cart.html` behind login (`requireAuthPage('cart.html')`; verified redirect logged-out)
- [x] **P0** Create `DEVELOPMENT_PLAN.md`, `IMPLEMENTATION_CHECKLIST.md`, `QA_REPORT.md`
- [x] **P0** Commit + push Phase 0 docs (`e6f5ddb`)

---

## Phase 1 — Backend foundation & model expansion

### Configuration / infrastructure
- [~] **P0** Settings split by environment: env-driven single `settings.py` with `DEBUG` defaulting to `False` when unset; separate base/dev/prod modules **not** created
- [x] **P0** `DATABASE_URL` supports SQLite (fallback) and PostgreSQL (env-driven); parser unit-tested, fresh SQLite migrate + seed verified; live PostgreSQL connection **not executed** (no server available)
- [~] **P0** Logging: console LOGGING config for root / `django.request` / `store`; no bodies or tokens logged; JSON structured logging not implemented
- [x] **P0** Error envelope `{error:{code,message,fields?}}` for DRF + service errors; executed tests cover 400/401/404/405/429
- [x] **P0** Throttling via `ScopedRateThrottle` (`auth`, `public`, `payment` scopes); login 429 test executed
- [x] **P1** Media storage upload validation (type/size/dimensions) — **completed in Phase 2** via `services/uploads.py` + product/category/brand/banner endpoints; invalid-type/size tests executed
- [x] **P1** `AuditLog` model + logging config; **completed in Phase 2** — `AuditMixin` on CRM mutation viewsets/actions + explicit audit entries in stock/refund/staff/CMS/card flows; field names only, no values (not global middleware — applied per CRM mutation)
- [ ] **P2** Backup/restore command documented

### Auth & RBAC
- [x] **P0** `/auth/me/` requires auth (401 envelope for anonymous, no 500); `PATCH /auth/me/` updates profile (phone validated)
- [x] **P0** Register contract: `name` accepted, Google-email + Nepali-phone parity server-side, `AUTH_PASSWORD_VALIDATORS` applied, `CustomerProfile` + activity created
- [x] **P0** Login response includes `user` (with `role`) + tokens
- [x] **P0** Logout blacklists refresh token (205); refresh rotation + blacklist-after-rotation enabled and tested
- [x] **P0** Staff roles on `User.role` (customer + 8 staff roles) and permission classes `IsCRMStaff`, `HasCRMRole`, `IsOwnerOrReadOnly`; permission-class tests executed. Django `Group` sync not implemented (role field is the source of truth)
- [x] **P0** Permission-protected CRM endpoints — **completed in Phase 2**; `HasCRMRole` enforced on every `/api/v1/crm/` route; 36-endpoint × 7-role matrix executed in `test_crm_access.py`
- [x] **P1** Staff management endpoints (create, deactivate, assign role) — **completed in Phase 2** (`/crm/staff/`, Owner/Store Admin only, owner-guard rules tested)
- [ ] **P1** Password reset flow
- [~] **P1** Profile update endpoint `PATCH /auth/me/` tested; `CustomerAddress` model exists, address CRUD endpoints not yet
- [ ] **P2** Email verification / notification templates sending (CRUD for templates **done in Phase 2**; actual email delivery not implemented)

### Data model & migrations (clean migrate from empty DB)
- [x] **P0** `ProductImage` (multiple, ordering, primary)
- [x] **P0** `ProductVariant` (options, sku, price, stock)
- [x] **P0** `Brand`
- [x] **P0** `Product` expansions: brand, barcode, short_description, discount_price, tax_class, featured, card_override, indexes
- [x] **P0** `Category` expansions: image, sort_order, featured
- [x] **P0** `OrderItem` snapshots: product_name, sku, unit_price, quantity, line_total (`product` SET_NULL)
- [x] **P0** `Order` expansions: payment_status, coupon, totals breakdown, shipping snapshot, indexes
- [x] **P0** `OrderStatusHistory`, `ReturnRequest`, internal notes (`OrderNote`)
- [x] **P0** `Payment`, `PaymentAttempt`, `Refund`
- [x] **P0** `Warehouse`, `StockMovement`, `StockReservation`, `StockTransfer`, `StockTransferItem`
- [x] **P0** `Supplier` expansions + `PurchaseOrder`, `PurchaseOrderItem`, `GoodsReceipt`, `SupplierPayment`
- [x] **P0** `CustomerProfile`, `CustomerAddress`, `CustomerNote`, `CustomerActivity`
- [x] **P0** `Coupon`, `Promotion`, `Banner`
- [x] **P0** `ProductCardSettings` (global preset + per-product override, whitelisted JSON schema validator)
- [x] **P0** `StorefrontSettings` (singleton: identity, colours, tax, free-shipping threshold, payment/notification/CMS JSON blocks)
- [x] **P1** `ProductReview`, `WishlistItem`
- [x] **P1** `NotificationTemplate`, `AuditLog`
- [x] **P1** Migrations `0004_...` (Phase 1) and `0005_orderitem_unit_cost_expense` (Phase 2: `OrderItem.unit_cost` snapshot + `Expense`); `makemigrations --check` clean; fresh empty-DB `migrate` + `seed` verified

### Service layer
- [x] **P0** `services/pricing.py` — subtotal/discount/coupon/tax/total (Decimal, server-authoritative)
- [x] **P0** Shipping zone/weight/free-above engine (`store/shipping.py`, used by orders service), tests executed
- [x] **P0** `services/inventory.py` — adjust, reserve, release, commit, expiry + ledger with `select_for_update` inside atomic blocks; **transfers (`complete_transfer`, `cancel_transfer`) completed in Phase 2**. Locking tested sequentially on SQLite; multi-thread/PostgreSQL lock test not run
- [x] **P0** `services/orders.py` — create from cart in transaction, item snapshots incl. `unit_cost`, state machine transitions, cancel with stock restore/release, reservations + expiry, coupons, `quote_order`
- [x] **P0** `services/cart.py` — merged/validated cart, strict quantity parsing, active/available-stock checks, price from DB
- [~] **P1** `services/catalog.py`, `services/customers.py` not created as separate modules (catalog/public logic lives in `views.py`/`serializers.py`; customer CRM logic lives in `crm_views.py`); `services/reports.py` (real aggregates), `services/audit.py`, `services/uploads.py` **completed in Phase 2**
- [x] **P1** `cost_price` and supplier contact removed from public product serializers; **completed in Phase 2** — CRM serializers hide `cost_price` from `support` and `sales_manager` roles (executed tests + live probe)

### Backend tests (Phase 1)
- [x] **P0** Old vacuous `test_stock_decrement` removed; replaced by real reservation/commit/ledger tests
- [x] **P0** Smoke tests create every new model and verify key relations/snapshots; property/validator/permission/card-config/settings tests
- [~] **P0** Auth tests: register (Google email + Nepali phone parity), login shape, `me`, refresh rotation, logout, throttle — all executed; password-reset tests impossible (feature not built)
- [x] **P0** Permission-class tests per role executed; **endpoint-level CRM matrix executed in Phase 2**
- [x] **P0** Pricing/coupon/shipping/tax calculation tests executed
- [x] **P0** Inventory reservation/expiry/commit/release/restore tests executed (sequential SQLite; no true concurrency test)
- [x] **P0** Order creation/snapshot/transitions/cancel/coupon/rollback/notifications tests executed
- [x] **P1** Query-count (N+1) tests — **executed in Phase 2** using `CaptureQueriesContext` for CRM product list, CRM inventory list, CRM orders/customers lists, public product detail and category tree (query count constant when rows are added)
- [x] **P0** Target ≥ 40 meaningful tests: **128/128 executed and passing** in Phase 1 (see `QA_REPORT.md` §2.5)

**Phase 1 additions beyond the checklist:** public `/api/v1/brands/`, extra product filters
(`min_price`, `max_price`, `in_stock`, `is_featured`, `is_bestseller`, ordering), canonical cart routes
(`/cart/items/`, `/cart/items/{product_id}/`, `/cart/clear/`), read-only notifications with
`read/`, `mark_all_read/` and alias `mark-all-read/`, idempotent seed with brands, default warehouse and default card preset.

---

## Phase 2 — Backend APIs (COMPLETED — see `QA_REPORT.md` §2.6)

### Public storefront APIs
- [x] **P0** Products: filters (search, category incl. descendants, brand, price min/max, `min_rating`, `in_stock`, `is_featured`, `is_bestseller`), ordering, pagination; detail with images, variants, specs, related, approved reviews, resolved `card_config`
- [x] **P0** Categories (nested tree, real `product_count` annotations, no N+1) & brands
- [x] **P0** Cart endpoints with correct conventions (`/cart/`, `/cart/items/`, `/cart/items/{product_id}/`, `/cart/clear/`) + stock validation
- [x] **P0** Orders: quote/preview (`POST /orders/quote/`), create, list, detail, cancel; correct `payment` object; HTML invoice endpoint (customer + CRM)
- [x] **P0** Shipping zones + calculate
- [x] **P0** Coupons validation endpoint (`POST /coupons/validate/`, does not consume usage)
- [x] **P0** Storefront settings/CMS content endpoint (`GET /storefront/`, active in-window banners, no internals)
- [x] **P1** Notifications: read-only list, mark read, mark all read (`mark_all_read/` + alias)
- [x] **P1** Reviews create/list (auto-approved, one per user/product, aggregates recomputed); wishlist sync (`GET/POST /wishlist/`, `DELETE /wishlist/item/{product_id}/`)

### CRM APIs (`/api/v1/crm/...`, role-protected)
- [x] **P0** Dashboard analytics: gross sales, revenue, net profit (using `OrderItem.unit_cost` snapshots), orders, pending/completed/cancelled, AOV, new customers, low/out-of-stock counts, 6-month sales trend, best sellers, recent orders, alerts — real DB aggregates (`services/reports.py`)
- [x] **P0** Products CRUD, archive (DELETE) + restore, duplicate, images upload/patch/delete/reorder (validated via `services/uploads.py`), variants, CSV import (upsert + per-row errors) / export
- [x] **P0** Categories & brands CRUD (parent/child, cycle prevention, images, ordering, real product counts, delete-in-use guards)
- [x] **P0** Inventory: stock list (annotated `reserved`/`available`), adjust (ledger + audit), history, low-stock, reorder levels, valuation, warehouses, transfers (complete writes paired transfer movements; pending-only edit/delete)
- [x] **P1** Suppliers & purchase orders, goods receipt (`receive` action, partial/received status, over-receive guard), cancel, supplier payments (CRUD; PO must belong to supplier)
- [x] **P0** Orders: list/detail/search/filters, status transitions (validated state machine + side effects), internal notes, invoice endpoint, cancel, returns (approve/reject/receive/refund) and refunds
- [x] **P1** Customers: profiles, purchase history, annotated `orders_count`/`total_spent` over billable orders, segments, contractor flag, notes, activity timeline, per-customer discount field, CSV export
- [x] **P1** Marketing: coupons, promotions (product/category targets), banners (image upload, scheduling windows), featured/best-seller flags on products, public storefront visibility
- [x] **P0** Finance: read-only transactions (filters/search/detail with attempts & refunds), refund lifecycle (create pending → complete/fail, refundable-balance guard, order/payment status sync — full refund moves order through `returned → refunded`), failed/cancelled visibility, COD pending, expenses CRUD, finance summary (`net_cash`), all from live aggregates
- [x] **P0** Website CMS: hero, banners, homepage sections, category order, footer, nav, contact/social, pages (about/privacy/terms/delivery) — validated JSON blocks + banners + product flags
- [x] **P0** Settings: business identity, logo, colors, currency, contact, tax, delivery zones/charges/free threshold, payment method toggles, env-based credential **presence** booleans (values never exposed), notification templates CRUD, email settings block
- [x] **P0** Product Card Designer: whitelisted schema (image ratio/fit, visibility flags for title, SKU, description, price, original price, discount/new/bestseller/featured badges, stock indicator, rating, reviews, wishlist, quick view, add-to-cart, button text/style, colors, border, radius, typography, spacing, grid/list) + global presets with atomic default switching + per-product preset/override + publish/unpublish + effective-config resolution on public product detail; no arbitrary HTML/JS
- [x] **P0** Staff & roles management; audit log listing (field names only); owner-protection and self-modification guards
- [~] **P1** OpenAPI schema/docs: `docs/api-spec.md` rewritten to match implementation; machine-readable OpenAPI schema **not** generated
- [x] **P0** Backend tests for endpoints + role matrix: **81 new Phase 2 tests** (public Phase 2 13, CRM access matrix 11, products 16, inventory/purchasing 10, orders/customers 12, finance/marketing/CMS/dashboard 19); total **209/209 passing**

**Phase 2 bugs found by executed tests and fixed:** duplicate staff email validation, brand slug auto-generation, blank barcode/image duplicate product crash, N+1 in CRM product list and public category tree, full-return refund order status transitions, multipart uploads dropping default `is_active=true` for banners/categories/brands, full-refund double-counting in finance `net_cash`, card override storing full defaults instead of minimal keys.

---

## Phase 3 — Payments (COMPLETED — see `QA_REPORT.md` §2.7)

- [x] **P0** `PaymentProvider` interface (`initiate` / `verify` / `refund`) + `store/services/payments.py` orchestration layer + registry/resolution
- [x] **P0** Khalti provider (initiate against sandbox/production base URL + server-side lookup verification; env-configured) — **HTTP calls tested with mocked HTTP**
- [x] **P0** eSewa ePay v2 provider (signed form initiation + signature verification + server-side status API verification) — **HTTP calls tested with mocked HTTP**
- [x] **P0** COD provider (initiation refused with `PAYMENT_NOT_REQUIRED`; collection continues via existing delivery capture) + exposed in `/payments/methods/`
- [x] **P0** Bank transfer provider (offline instructions from env; stays pending; finance-write-only manual verification endpoint; refused for online methods)
- [x] **P0** Order flow: pending payment → stock reservation (already at order create) → `/payments/initiate/` → provider redirect → callback/webhook or authenticated `/payments/verify/` → server-side verification of amount, currency, order ref, provider ref → idempotent finalize (`pending → confirmed`, payment `success`, `payment_status=paid`, stock committed once)
- [x] **P0** Idempotency: duplicate callbacks/webhooks return existing state without double stock commit/history; `Payment.provider_reference` unique (DB + service check → `DUPLICATE_PROVIDER_REFERENCE`); `PaymentAttempt` canonical-initiation vs verification-log invariant
- [x] **P0** Failed/cancelled/expired payment cancels pending order, releases/restores reservation and coupon usage, sets `payment_status=failed|cancelled`; management command `expire_payments [--dry-run]` (idempotent)
- [x] **P0** Refunds: existing `Refund` records + manual `/complete/` (refactored to shared service) + provider-supported `/execute/` (Khalti/test-mode; failure persists `failed` and frees balance) + CRM reconciliation endpoints `/crm/payments/reconcile/` (collection + detail, per-payment error capture)
- [x] **P0** Test-mode provider gated by `PAYMENTS_TEST_MODE` (default `false`; refused when `ENVIRONMENT=production`); simulated provider state only changes via HMAC-signed webhook so a browser redirect alone can never mark paid
- [x] **P0** Public webhook/callbacks CSRF-exempt (`csrf_exempt`, no session auth), `payment` throttle scope, HMAC signature verification (test webhook + eSewa callback signature) and/or server-side provider lookup
- [x] **P1** Payment tests executed: 51 new tests in `store/tests/test_payments_phase3.py` — success, failure, cancel, duplicate callback/webhook, wrong amount, wrong order reference, wrong currency/order checks, expiry command (+dry-run/idempotent), initiation rollback/HTTP error, no-mark-paid-on-redirect, no-mark-paid-from-forged-query, signature tampering, manual bank verification permissions, refund execute success/failure/unsupported, Khalti refund mocked success/failure, reconcile updates/errors/skips/permissions, CSRF exemption, payload sanitizer; full suite **260/260 passing**
- [x] **P0** Migration `0006_payment_provider_choices` (`Order.PaymentMethod` + `khalti`/`esewa`, `Payment.Method` + `test`, `Notification.Type` + `payment`); applied to dev DB
- [x] **P0** Settings/env docs: `KHALTI_*`, `ESEWA_*`, `PAYMENTS_TEST_MODE`, `PAYMENTS_WEBHOOK_SECRET`, `BANK_*`, `ENVIRONMENT`, `SITE_URL`, `FRONTEND_URL` added to `settings.py` and `.env.example`; CRM settings exposes only boolean configured flags
- [x] **P0** Live read/route probes against dev server: 10/10 (`/payments/methods/`, auth/unknown callbacks, CRM payments/refunds/settings/reconcile, no secret leakage) + `expire_payments --dry-run`
- [!] Live sandbox E2E with real merchant keys (Khalti/eSewa redirect + callback + refund against real sandbox) — **BLOCKED** until credentials provided; provider HTTP shapes are covered by mocked-HTTP tests only

---

## Phase 4 — Storefront migration to real API & UX

- [ ] **P0** Remove `USE_MOCK` from production paths; delete mock usage from runtime modules (keep fixtures for tests only)
- [ ] **P0** `api.js`: trailing-slash-consistent endpoints, token refresh retry, error normalization, no hard redirect without `?next=`
- [ ] **P0** Auth pages call backend for login/register; store user + role; logout calls backend
- [ ] **P0** Header: real categories in search, real notifications (API), real user menu; footer/CMS driven
- [ ] **P0** Home: CMS hero, featured, best sellers, new arrivals, promos, categories; remove hardcoded stats/`href="#"` CTAs
- [ ] **P0** Listing: real products, category/price/brand/stock/rating filters, search, sort, pagination, grid/list, responsive filters
- [ ] **P0** Product detail: gallery + zoom, multi-image, variants, SKU/brand/category, specs, discount, real stock, related, reviews, wishlist, add-to-cart, buy-now
- [ ] **P0** Cart: server-backed for authenticated users, stock validation, unavailable/out-of-stock handling, recalculated totals
- [ ] **P0** Checkout: address selection/save, delivery zone + backend delivery quote, tax breakdown, coupon/discount, payment method, review, place order
- [ ] **P0** Order confirmation from backend incl. payment status; invoice view/print
- [ ] **P0** Customer account: profile, addresses, password reset, my orders + tracking, wishlist, notifications
- [ ] **P0** Product cards consume published `ProductCardSettings` (global + override)
- [ ] **P1** Recently viewed, popular brands, customer reviews sections
- [ ] **P1** Guest-cart merge on login (if desired)
- [ ] **P0** Remove duplicate validators (`utils.js` vs `auth-guard.js` requireAuth), unify
- [ ] **P0** Fix `buyNow()` null-return path; no success toast when redirected to login
- [ ] **P0** Storefront tests (component/API client/form validation/cart/product card config)

---

## Phase 5 — CRM frontend (React + TypeScript + Vite)

- [ ] **P0** Scaffold `frontend/crm` (Vite + React + TS + Tailwind config with brand tokens), build output to `frontend/admin/`
- [ ] **P0** App shell: sidebar, topbar, global search, notifications, profile menu, responsive nav
- [ ] **P0** Auth flow for staff (login, role-aware routes, 401 handling)
- [ ] **P0** A. Dashboard with real charts + KPIs + recent orders + alerts
- [ ] **P0** B. Product Management (CRUD, images, variants, CSV, filters)
- [ ] **P0** C. Product Card Designer (presets, overrides, schema validation, live preview, publish) — no arbitrary HTML/JS
- [ ] **P0** D. Categories & Brands
- [ ] **P0** E. Inventory
- [ ] **P1** F. Suppliers & Purchasing
- [ ] **P0** G. Order Management (timeline, status, invoice, notes, cancel/return/refund)
- [ ] **P1** H. Customer CRM
- [ ] **P1** I. Marketing (coupons, promotions, banners)
- [ ] **P0** J. Finance & Payments
- [ ] **P0** K. Website CMS
- [ ] **P0** L. System Settings + audit history
- [ ] **P0** Reusable UI states: loading skeletons, empty states, toasts, error/success states
- [ ] **P0** Component tests + responsive checks 320–1440
- [ ] **P0** Playwright CRM tests (admin login, product CRUD, image upload, card designer publish → storefront reflects)

---

## Phase 6 — QA, security, performance

- [ ] **P0** Playwright E2E suite — tests 1–25 from brief (see `QA_REPORT.md` matrix)
- [ ] **P0** Dedicated test DB + payment test-mode provider; no live keys/accounts
- [ ] **P0** Security review: IDOR, XSS, CSRF, SQLi, upload validation, rate limits, headers, CORS, secrets scan
- [ ] **P0** Performance: `select_related`/`prefetch_related`, indexes, pagination everywhere, image lazy-load/optimization
- [ ] **P0** Responsive matrix screenshots/checks at 320/375/768/1024/1280/1440+
- [ ] **P0** Accessibility: keyboard nav, focus indicators, contrast, semantic HTML
- [ ] **P0** Production build succeeds (CRM build + Django collectstatic/check --deploy)
- [ ] **P0** Full test run recorded in `QA_REPORT.md` with honest PASS/FAIL/BLOCKED

---

## Phase 7 — Documentation & deliverables

- [ ] **P1** Update README (structure, run, credentials, env, API docs link)
- [~] **P0** Update `docs/api-spec.md` to implemented contract (**Phase 1–2 contract done in Phase 2**); OpenAPI schema still TODO
- [ ] **P0** Environment configuration guide; migration/backup/runbook
- [ ] **P0** Production deployment checklist (DEBUG off, secrets, Postgres, static/media, HTTPS, allowed hosts, CORS, logging, backups)
- [ ] **P0** Final architecture overview, test results, security findings, blockers in `QA_REPORT.md`

---

## Current snapshot (honest)

| Item | Status |
|---|---|
| Phase 0 audit + docs | DONE |
| Checkout syntax blocker | DONE (fixed & verified) |
| Cart page auth gate | DONE (fixed & verified) |
| Phase 1 backend foundation + models + services | DONE (partial items listed above) |
| Phase 1 backend tests | 128/128 PASS |
| Live API probes (Phase 1) | 14/14 PASS |
| Phase 2 backend APIs (public + CRM) | DONE — all modules implemented & tested; OpenAPI schema not generated |
| Phase 2 backend tests | 209/209 PASS (81 new) |
| Live CRM/public read probes (Phase 2) | 40/40 PASS (39 checks + `/categories/` verified plain-list shape) |
| Phase 3 payment providers & verification (Khalti, eSewa, COD, bank, test mode) | DONE — provider HTTP calls tested with mocked HTTP |
| Phase 3 backend tests | **260/260 PASS** (51 reported Phase 3 tests; 39 test methods incl. subtest iterations) |
| Live payment-route probes (Phase 3) | 10/10 PASS + `expire_payments --dry-run` (0 overdue) |
| Phases 4–7 | NOT STARTED |
| Storefront wired to real API | NOT STARTED (still `USE_MOCK`/localStorage) |
| React CRM frontend | NOT STARTED |
| Frontend unit tests | 0 executed (no runner installed) |
| Playwright E2E (1–25) | BLOCKED (not installed; storefront/CRM UI not built) |
| Payment sandbox E2E (real Khalti/eSewa keys) | BLOCKED (no credentials; mocked-HTTP tests only) |
| Live PostgreSQL / true concurrency test | BLOCKED (no server available; SQLite only) |
