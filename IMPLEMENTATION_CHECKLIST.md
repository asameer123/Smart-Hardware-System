# Smart Hardware System — Implementation Checklist

**Last updated:** 2026-12-17 (Phase 0)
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
- [ ] **P0** Split settings by environment (`base`/`dev`/`prod`), `DEBUG=False` default in prod
- [ ] **P0** Configure `DATABASE_URL` (PostgreSQL in prod, SQLite fallback for local dev)
- [ ] **P0** Structured logging + error logging (no tokens/passwords/secrets logged)
- [ ] **P0** Consistent error response envelope for all DRF exceptions (`{error:{code,message,fields}}`)
- [ ] **P0** Add throttling/rate limits (login, register, payment callbacks, public reads)
- [ ] **P1** Media storage for product images + strict upload validation (type, size, dimensions)
- [ ] **P1** Add audit log model + middleware/service
- [ ] **P2** Backup/restore command documented

### Auth & RBAC
- [ ] **P0** Fix `/auth/me/` permission (authenticated only; no 500 for anonymous)
- [ ] **P0** Register contract: accept `name` (map to username or make username optional), Google-email rule + Nepali phone rule mirrored server-side, run `AUTH_PASSWORD_VALIDATORS`
- [ ] **P0** Login response includes user + role (custom token serializer or wrapper view)
- [ ] **P0** Logout endpoint with refresh-token blacklist; refresh rotation
- [ ] **P0** Staff roles: Owner, Store Admin, Store Manager, Product Manager, Inventory Manager, Sales/Order Manager, Accountant, Customer Support (Groups + permission classes)
- [ ] **P0** Permission-protected CRM endpoints (backend-enforced, not UI hiding)
- [ ] **P1** Staff management endpoints (create, deactivate, assign role) — Owner only
- [ ] **P1** Password reset flow
- [ ] **P1** User profile update + multiple delivery addresses (`CustomerAddress`)
- [ ] **P2** Email verification / notification templates

### Data model & migrations (clean migrate from empty DB)
- [ ] **P0** `ProductImage` (multiple, ordering, primary)
- [ ] **P0** `ProductVariant` (options, sku, price, stock)
- [ ] **P0** `Brand`
- [ ] **P0** `Product` expansions: brand, barcode, short_description, discount_price, tax_class, featured, card_override, indexes
- [ ] **P0** `Category` expansions: image, sort_order, featured
- [ ] **P0** `OrderItem` snapshots: product_name, sku, unit_price, quantity, line_total
- [ ] **P0** `Order` expansions: payment_status, coupon, totals breakdown, shipping snapshot, indexes
- [ ] **P0** `OrderStatusHistory`, `ReturnRequest`, internal notes
- [ ] **P0** `Payment`, `PaymentAttempt`, `Refund`
- [ ] **P0** `Warehouse`, `StockMovement`, `StockReservation`, `StockTransfer`
- [ ] **P0** `Supplier` expansions + `PurchaseOrder`, `PurchaseOrderItem`, `GoodsReceipt`, `SupplierPayment`
- [ ] **P0** `CustomerProfile`, `CustomerAddress`, `CustomerNote`, `CustomerActivity`
- [ ] **P0** `Coupon`, `Promotion`, `Banner`
- [ ] **P0** `ProductCardSettings` (global preset + per-product override, structured JSON schema)
- [ ] **P0** `StorefrontSettings` (singleton: hero, nav, footer, social, pages, tax, delivery, payment toggles)
- [ ] **P1** `ProductReview`, `WishlistItem`
- [ ] **P1** `NotificationTemplate`, `AuditLog`
- [ ] **P1** Migrations generated + `makemigrations --check` clean + migrate on empty DB verified

### Service layer
- [ ] **P0** `services/pricing.py` — subtotal/discount/coupon/tax/delivery/total (Decimal, server-authoritative)
- [ ] **P0** `services/shipping.py` — zone determination + zone/weight/free-above
- [ ] **P0** `services/inventory.py` — adjust, reserve, release, confirm, transfer; transactional + `select_for_update`; ledger writes
- [ ] **P0** `services/orders.py` — create from cart inside transaction, snapshot items, status transitions, cancel with stock restore, reservations + expiry
- [ ] **P0** `services/cart.py` — merged/validated cart, stock/active checks, price from DB
- [ ] **P1** `services/catalog.py`, `services/reports.py` (real aggregates), `services/customers.py`
- [ ] **P1** Remove cost_price/supplier contact from public serializers; public vs admin serializer split

### Backend tests (Phase 1)
- [ ] **P0** Fix/replace vacuous `test_stock_decrement`
- [ ] **P0** Model + serializer tests for every new model
- [ ] **P0** Auth tests: register (Google email + Nepali phone parity), login response shape, me auth, refresh, logout, password reset
- [ ] **P0** Permission tests per role (unauthorized users denied CRM endpoints)
- [ ] **P0** Pricing/shipping/tax calculation tests
- [ ] **P0** Inventory concurrency/reservation/expiry + rollback tests
- [ ] **P0** Order creation/snapshot/status-transition/cancel tests
- [ ] **P1** Query-count (N+1) tests
- [ ] **P0** Target: ≥ 40 meaningful tests passing, recorded in QA_REPORT

---

## Phase 2 — Backend APIs

### Public storefront APIs
- [ ] **P0** Products: filters (search, category, brand, price min/max, in_stock, rating), ordering, pagination; detail with images, variants, specs, related, reviews
- [ ] **P0** Categories & brands
- [ ] **P0** Cart endpoints with correct conventions (`/cart/`, `/cart/items/`, `/cart/items/{id}/`) + stock validation
- [ ] **P0** Orders: quote/preview, create, list, detail, cancel; correct payment object
- [ ] **P0** Shipping zones + calculate
- [ ] **P0** Coupons validation endpoint
- [ ] **P0** Storefront settings/CMS content endpoint
- [ ] **P1** Notifications: read-only list, mark read, mark all read (`mark_all_read/`)
- [ ] **P1** Reviews create/list; wishlist sync

### CRM APIs (`/api/v1/crm/...`, role-protected)
- [ ] **P0** Dashboard analytics: sales, revenue, net profit, orders, pending/completed, AOV, new customers, low stock, revenue chart, sales trend, best sellers, recent orders, alerts — real DB aggregates
- [ ] **P0** Products CRUD, archive, duplicate, images upload/delete/reorder, variants, CSV import/export
- [ ] **P0** Categories & brands CRUD (parent/child, images, ordering, product counts from real relations)
- [ ] **P0** Inventory: stock list, adjust, history, low-stock/out-of-stock, reorder levels, valuation, transfers
- [ ] **P1** Suppliers & purchase orders, goods receipt, purchase history, supplier payments
- [ ] **P0** Orders: list/detail/search, status transitions (validated state machine), internal notes, invoice endpoint, cancel/return/refund
- [ ] **P1** Customers: profiles, purchase history, totals, segments, contractor flag, notes, activity, support history, per-customer discounts, export
- [ ] **P1** Marketing: coupons, promotions, banners, featured/best-seller selection, scheduling, limits
- [ ] **P0** Finance: transactions, statuses, gateway refs, refunds, failed payments, COD status, reports, expenses
- [ ] **P0** Website CMS: hero, banners, homepage sections, category order, featured products, footer, nav, contact/social, pages (about/privacy/terms/delivery)
- [ ] **P0** Settings: business identity, logo, colors, currency, contact, tax, delivery zones/charges/free threshold, payment method toggles, env-based credentials, notification templates, email settings
- [ ] **P0** Product Card Designer: global preset + per-product override schema (image ratio, title, SKU, description, price, original price, discount, badges, stock indicator, rating, reviews, wishlist, quick view, add-to-cart, button text/style, bg, border, radius, typography, spacing, grid/list, order) + publish
- [ ] **P0** Staff & roles management; audit log listing
- [ ] **P1** OpenAPI schema/docs; update `docs/api-spec.md` to match implementation
- [ ] **P0** Backend tests for every endpoint + role matrix

---

## Phase 3 — Payments

- [ ] **P0** `PaymentProvider` interface + service layer
- [ ] **P0** Khalti provider (initiate + server-side lookup verification) — sandbox env config
- [ ] **P0** eSewa ePay v2 provider (initiate + status verification) — sandbox env config
- [ ] **P0** COD provider + collection status
- [ ] **P0** Bank transfer provider
- [ ] **P0** Order flow: pending payment → stock reservation → initiate → redirect → callback/webhook → verify independently (amount, currency, order ref, txn ref) → idempotent update
- [ ] **P0** Idempotency: duplicate callback safe; unique constraint on provider reference
- [ ] **P0** Failed/cancelled/expired payment → release reservation; management command for expiry
- [ ] **P0** Refunds (provider-supported) + `Refund` records + reconciliation endpoint
- [ ] **P0** Test-mode provider (`PAYMENTS_TEST_MODE`) for automated tests; never enabled by default
- [ ] **P0** Webhook CSRF-exempt + rate-limited + signature/verification
- [ ] **P1** Payment tests: success, failure, cancel, duplicate callback, wrong amount, expiry, rollback, no-mark-paid-on-redirect
- [ ] **!** Live sandbox E2E with real merchant keys — **BLOCKED** until credentials provided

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
- [ ] **P0** Update `docs/api-spec.md` to implemented contract (+ OpenAPI)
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
| Phases 1–7 | NOT STARTED |
| Backend baseline tests | 11/11 PASS (coverage insufficient) |
| Frontend unit tests | 0 executed (none exist) |
| Playwright E2E | BLOCKED (not installed; CRM/storefront not wired) |
| Payment sandbox E2E | BLOCKED (no credentials, no integration) |
