# Smart Hardware System — Implementation Checklist

**Last updated:** 2026-12-27 (post-delivery hardening + eSewa QR payment fallback completed: OpenAPI schema, CRM code-splitting, Node unit tests, keyboard + expanded axe audits, PostgreSQL 16 concurrency + full suite, supplied eSewa QR integrated in checkout/confirmation with Finance manual verification; live Khalti/eSewa gateway sandbox E2E still BLOCKED on credentials)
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
- [x] **P0** `DATABASE_URL` supports SQLite (fallback) and PostgreSQL (env-driven); parser unit-tested, fresh SQLite migrate + seed verified; **live PostgreSQL 16.15 full suite (295/295) + 3 real concurrency tests executed 2026-12-27**
- [~] **P0** Logging: console LOGGING config for root / `django.request` / `store`; no bodies or tokens logged; JSON structured logging not implemented
- [x] **P0** Error envelope `{error:{code,message,fields?}}` for DRF + service errors; executed tests cover 400/401/404/405/429
- [x] **P0** Throttling via `ScopedRateThrottle` (`auth`, `public`, `payment` scopes); login 429 test executed
- [x] **P1** Media storage upload validation (type/size/dimensions) — **completed in Phase 2** via `services/uploads.py` + product/category/brand/banner endpoints; invalid-type/size tests executed
- [x] **P1** `AuditLog` model + logging config; **completed in Phase 2** — `AuditMixin` on CRM mutation viewsets/actions + explicit audit entries in stock/refund/staff/CMS/card flows; field names only, no values (not global middleware — applied per CRM mutation)
- [x] **P2** Backup/restore documented — README production checklist + `docs/operations-runbook.md` §3 (SQLite `.backup`, PostgreSQL `pg_dump`/`pg_restore`, media backup + restore verification guidance)

### Auth & RBAC
- [x] **P0** `/auth/me/` requires auth (401 envelope for anonymous, no 500); `PATCH /auth/me/` updates profile (phone validated)
- [x] **P0** Register contract: `name` accepted, Google-email + phone parity server-side (phone rule relaxed 2026-12-27 from Nepali-only to 7–15 digits with optional `+`, separators stripped; migration `0007_alter_user_phone`), `AUTH_PASSWORD_VALIDATORS` applied, `CustomerProfile` + activity created
- [x] **P0** Login response includes `user` (with `role`) + tokens
- [x] **P0** Logout blacklists refresh token (205); refresh rotation + blacklist-after-rotation enabled and tested
- [x] **P0** Staff roles on `User.role` (customer + 8 staff roles) and permission classes `IsCRMStaff`, `HasCRMRole`, `IsOwnerOrReadOnly`; permission-class tests executed. Django `Group` sync not implemented (role field is the source of truth)
- [x] **P0** Permission-protected CRM endpoints — **completed in Phase 2**; `HasCRMRole` enforced on every `/api/v1/crm/` route; 36-endpoint × 7-role matrix executed in `test_crm_access.py`
- [x] **P1** Staff management endpoints (create, deactivate, assign role) — **completed in Phase 2** (`/crm/staff/`, Owner/Store Admin only, owner-guard rules tested)
- [x] **P1** Password reset flow — completed Phase 4: `POST /auth/password/reset/`, `POST /auth/password/reset/confirm/` (single-use uid/token), `POST /auth/password/change/`; forgot/reset pages wired on storefront; backend tests + axe scans pass
- [x] **P1** Profile update endpoint `PATCH /auth/me/` tested; saved-address CRUD `/addresses/` + `/addresses/{id}/` completed in Phase 4 (owner-scoped, max 20, default promotion) with backend tests + browser verification
- [~] **P2** Email verification / notification templates sending — CRUD for templates done in Phase 2; password-reset email delivery is implemented via `EMAIL_BACKEND` (console by default, SMTP when configured), but there is no email-verification flow or automatic notification dispatch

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
- [x] **P1** Migrations `0004_...` (Phase 1), `0005_orderitem_unit_cost_expense` (Phase 2), `0006_payment_provider_choices` (Phase 3, applied to dev DB), `0007_alter_user_phone` (2026-12-27 phone-rule alignment); `makemigrations --check` clean; fresh empty-DB `migrate` + `seed` verified; full migrate + 295-test suite verified on PostgreSQL 16.15

### Service layer
- [x] **P0** `services/pricing.py` — subtotal/discount/coupon/tax/total (Decimal, server-authoritative)
- [x] **P0** Shipping zone/weight/free-above engine (`store/shipping.py`, used by orders service), tests executed
- [x] **P0** `services/inventory.py` — adjust, reserve, release, commit, expiry + ledger with `select_for_update` inside atomic blocks; **transfers (`complete_transfer`, `cancel_transfer`) completed in Phase 2**. Locking tested sequentially on SQLite **and** with 3 real multi-thread PostgreSQL 16 concurrency tests (2026-12-27)
- [x] **P0** `services/orders.py` — create from cart in transaction, item snapshots incl. `unit_cost`, state machine transitions, cancel with stock restore/release, reservations + expiry, coupons, `quote_order`
- [x] **P0** `services/cart.py` — merged/validated cart, strict quantity parsing, active/available-stock checks, price from DB
- [~] **P1** `services/catalog.py`, `services/customers.py` not created as separate modules (catalog/public logic lives in `views.py`/`serializers.py`; customer CRM logic lives in `crm_views.py`); `services/reports.py` (real aggregates), `services/audit.py`, `services/uploads.py` **completed in Phase 2**
- [x] **P1** `cost_price` and supplier contact removed from public product serializers; **completed in Phase 2** — CRM serializers hide `cost_price` from `support` and `sales_manager` roles (executed tests + live probe)

### Backend tests (Phase 1)
- [x] **P0** Old vacuous `test_stock_decrement` removed; replaced by real reservation/commit/ledger tests
- [x] **P0** Smoke tests create every new model and verify key relations/snapshots; property/validator/permission/card-config/settings tests
- [x] **P0** Auth tests: register (Google email + 7–15 digit phone parity; initially Nepali-only, relaxed 2026-12-27), login shape, `me`, refresh rotation, logout, throttle, password reset/change — all executed
- [x] **P0** Permission-class tests per role executed; **endpoint-level CRM matrix executed in Phase 2**
- [x] **P0** Pricing/coupon/shipping/tax calculation tests executed
- [x] **P0** Inventory reservation/expiry/commit/release/restore tests executed (sequential SQLite + true PostgreSQL concurrency: last-unit oversell, direct reservations, concurrent duplicate webhooks)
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
- [x] **P1** OpenAPI schema/docs: `docs/api-spec.md` rewritten to match implementation; machine-readable OpenAPI **generated 2026-12-27** (`docs/openapi.yaml` via `drf-spectacular`, 143 paths / 248 ops / 192 schemas, validated with `openapi-spec-validator`; live staff-only `GET /api/schema/`; 5 schema tests in `store/tests/test_openapi_schema.py`)
- [x] **P0** Backend tests for endpoints + role matrix: **81 new Phase 2 tests** (public Phase 2 13, CRM access matrix 11, products 16, inventory/purchasing 10, orders/customers 12, finance/marketing/CMS/dashboard 19); total **209/209 passing**

**Phase 2 bugs found by executed tests and fixed:** duplicate staff email validation, brand slug auto-generation, blank barcode/image duplicate product crash, N+1 in CRM product list and public category tree, full-return refund order status transitions, multipart uploads dropping default `is_active=true` for banners/categories/brands, full-refund double-counting in finance `net_cash`, card override storing full defaults instead of minimal keys.

---

## Phase 3 — Payments (COMPLETED — see `QA_REPORT.md` §2.7)

- [x] **P0** `PaymentProvider` interface (`initiate` / `verify` / `refund`) + `store/services/payments.py` orchestration layer + registry/resolution
- [x] **P0** Khalti provider (initiate against sandbox/production base URL + server-side lookup verification; env-configured) — **HTTP calls tested with mocked HTTP**
- [x] **P0** eSewa ePay v2 provider (signed form initiation + signature verification + server-side status API verification) — **HTTP calls tested with mocked HTTP**
- [x] **P0** eSewa QR fallback provider (2026-12-27): supplied QR asset `frontend/assets/img/payments/esewa-qr.jpeg` (Sameer Ahmad · 9805927375) used when ePay credentials are absent; gateway takes precedence; QR initiate returns non-secret `instructions` (amount, order number, account, image) and keeps payment `pending` with no redirect; customer `/payments/verify/` refuses (`PAYMENT_NOT_VERIFIABLE`); Finance manual verification (finance write roles only, idempotent, duplicate-reference guard, audited) confirms order/stock once; gateway eSewa and unissued QR attempts refused (`MANUAL_VERIFY_NOT_ALLOWED`); reconcile skips QR; expiry cancels + releases stock; storefront QR preview/confirmation + CRM modal/Settings flags; **7 backend tests + 1 Playwright E2E**
- [x] **P0** COD provider (initiation refused with `PAYMENT_NOT_REQUIRED`; collection continues via existing delivery capture) + exposed in `/payments/methods/`
- [x] **P0** Bank transfer provider (offline instructions from env; stays pending; finance-write-only manual verification endpoint; refused for online methods) + eSewa QR manual verification shares this guarded flow (only when QR mode is active and instructions were issued)
- [x] **P0** Order flow: pending payment → stock reservation (already at order create) → `/payments/initiate/` → provider redirect → callback/webhook or authenticated `/payments/verify/` → server-side verification of amount, currency, order ref, provider ref → idempotent finalize (`pending → confirmed`, payment `success`, `payment_status=paid`, stock committed once)
- [x] **P0** Idempotency: duplicate callbacks/webhooks return existing state without double stock commit/history; `Payment.provider_reference` unique (DB + service check → `DUPLICATE_PROVIDER_REFERENCE`); `PaymentAttempt` canonical-initiation vs verification-log invariant
- [x] **P0** Failed/cancelled/expired payment cancels pending order, releases/restores reservation and coupon usage, sets `payment_status=failed|cancelled`; management command `expire_payments [--dry-run]` (idempotent)
- [x] **P0** Refunds: existing `Refund` records + manual `/complete/` (refactored to shared service) + provider-supported `/execute/` (Khalti/test-mode; failure persists `failed` and frees balance) + CRM reconciliation endpoints `/crm/payments/reconcile/` (collection + detail, per-payment error capture)
- [x] **P0** Test-mode provider gated by `PAYMENTS_TEST_MODE` (default `false`; refused when `ENVIRONMENT=production`); simulated provider state only changes via HMAC-signed webhook so a browser redirect alone can never mark paid
- [x] **P0** Public webhook/callbacks CSRF-exempt (`csrf_exempt`, no session auth), `payment` throttle scope, HMAC signature verification (test webhook + eSewa callback signature) and/or server-side provider lookup
- [x] **P1** Payment tests executed: 51 new Phase 3 tests (+7 eSewa QR tests added 2026-12-27; `test_payments_phase3.py` now 60 tests) in `store/tests/test_payments_phase3.py` — success, failure, cancel, duplicate callback/webhook, wrong amount, wrong order reference, wrong currency/order checks, expiry command (+dry-run/idempotent), initiation rollback/HTTP error, no-mark-paid-on-redirect, no-mark-paid-from-forged-query, signature tampering, manual bank verification permissions, refund execute success/failure/unsupported, Khalti refund mocked success/failure, reconcile updates/errors/skips/permissions, CSRF exemption, payload sanitizer; full suite **260/260 passing**
- [x] **P0** Migration `0006_payment_provider_choices` (`Order.PaymentMethod` + `khalti`/`esewa`, `Payment.Method` + `test`, `Notification.Type` + `payment`); applied to dev DB
- [x] **P0** Settings/env docs: `KHALTI_*`, `ESEWA_*`, `ESEWA_QR_*` (added 2026-12-27), `PAYMENTS_TEST_MODE`, `PAYMENTS_WEBHOOK_SECRET`, `BANK_*`, `ENVIRONMENT`, `SITE_URL`, `FRONTEND_URL` added to `settings.py` and `.env.example`; CRM settings exposes only boolean configured flags (`esewa_configured` gateway + `esewa_qr_configured` fallback)
- [x] **P0** Live read/route probes against dev server: 10/10 (`/payments/methods/`, auth/unknown callbacks, CRM payments/refunds/settings/reconcile, no secret leakage) + `expire_payments --dry-run`
- [!] Live sandbox E2E with real merchant keys (Khalti/eSewa redirect + callback + refund against real sandbox) — **BLOCKED** until credentials provided; provider HTTP shapes are covered by mocked-HTTP tests only

---

## Phase 4 — Storefront migration to real API & UX

- [x] **P0** Remove `USE_MOCK` from production paths; delete mock usage from runtime modules — `mock-data.js` deleted; grep confirms no `mock-data`/`USE_MOCK`/`sh_orders`/`sh_cart`/`sh_wishlist` references in storefront pages or shared JS
- [x] **P0** `api.js`: trailing-slash-consistent endpoints, token refresh retry, error normalization, no hard redirect without `?next=` — real-only client, single-flight 401 refresh+retry, `ApiError` envelope parsing, `redirectToLogin()` keeps safe same-site `next`
- [x] **P0** Auth pages call backend for login/register; store user + role; logout calls backend — Chrome CDP: UI registration created a real session (JWT + user persisted, header shows account); Gmail-only registration + phone validation client- and server-side (relaxed 2026-12-27 to 7–15 digits with optional `+`); staff `admin@smarthardware.com.np` login verified live
- [x] **P0** Header: real categories in search, real notifications (API), real user menu; footer/CMS driven — notifications endpoint probed live (paginated `{count,next,previous,results}`); header/footer render CMS navigation/footer/settings in browser probes
- [x] **P0** Home: CMS hero, featured, best sellers, new arrivals, promos, categories; remove hardcoded stats/`href="#"` CTAs — browser-verified: 12 product cards (8 popular + 4 newest), featured correctly shows its empty state (0 featured in dev DB), CMS section ordering/default order applied; found+fixed a settled-result bug (`status !== 'fulfilled'`) that hid all product sections
- [x] **P0** Listing: real products, category/price/brand/stock/rating filters, search, sort, pagination, grid/list, responsive filters — browser-verified 8 cards + 19 filter controls; multi-brand `?brand=1,2` filter test-covered
- [x] **P0** Product detail: gallery + zoom, multi-image, variants, SKU/brand/category, specs, discount, real stock, related, reviews, wishlist, add-to-cart, buy-now — detail renders real product; add-to-cart badge 0→1; blank image uses placeholder (no `src=""` request)
- [x] **P0** Cart: server-backed for authenticated users, stock validation, unavailable/out-of-stock handling, recalculated totals — browser-verified server cart item + checkout link; subtotal server-computed, delivery/VAT shown as calculated at checkout
- [x] **P0** Checkout: address selection/save, delivery zone + backend delivery quote, tax breakdown, coupon/discount, payment method, review, place order — browser-verified saved-address selection, 4 payment methods with COD selected, COD order placed → confirmation `order_id=6`; quote/coupon via `/orders/quote/` (backend-tested); online payments via `startPayment` → `/payments/initiate/`
- [x] **P0** Order confirmation from backend incl. payment status; invoice view/print — confirmation rendered from real order (order chip, status/payment badges, status history); invoice fetched via authenticated `api.getInvoice()` and opened as a print/downloadable HTML blob
- [x] **P0** Customer account: profile, addresses, password reset, my orders + tracking, wishlist, notifications — `/auth/me/` GET/PATCH, saved-address CRUD (create browser-verified; update/delete/default backend-tested), password change + reset request/confirm (backend tests), paginated/status-filtered orders (browser + backend test), server wishlist (browser-verified)
- [x] **P0** Product cards consume published `ProductCardSettings` (global + override) — list serializer exposes resolved `card_config`; backend tests assert global+override merge, override-only keys, unpublished ignored (default radius 16)
- [~] **P1** Recently viewed, popular brands, customer reviews sections — brands + reviews implemented and rendered; recently-viewed section implemented (localStorage history written on detail view) but not browser-asserted with pre-seeded history
- [ ] **P1** Guest-cart merge on login (if desired) — not implemented; cart is server-backed for authenticated users only (login-gated buying per requirements)
- [x] **P0** Remove duplicate validators (`utils.js` vs `auth-guard.js` requireAuth), unify — `auth-guard.js` is the sole gate with safe same-site `next`
- [x] **P0** Fix `buyNow()` null-return path; no success toast when redirected to login — detail add/buy-now use the auth guard and only toast after a successful server cart mutation
- [x] **P0** Storefront tests (component/API client/form validation/cart/product card config) — backend: `store/tests/test_storefront_phase4.py` 16 tests PASS; committed Playwright E2E suite (33 tests, includes matrix 1–25 + eSewa QR fallback) PASS; Node unit tests `frontend/tests/*.test.mjs` 16/16 PASS (validators incl. 7–15 digit phone, escaping, API client single-flight refresh)

---

## Phase 5 — CRM frontend (React + TypeScript + Vite)

- [x] **P0** Scaffold `frontend/crm` (Vite + React + TS + Tailwind config with brand tokens), build output to `frontend/admin/` — `npm run build` succeeds (tsc + Vite); committed build served at `:8080/admin/` by the static frontend server; HashRouter used so deep links work without server rewrites
- [x] **P0** App shell: sidebar, topbar, global search, notifications, profile menu, responsive nav — role-filtered sidebar (superuser/owner bypass mirrors backend), global search → products, notifications bell with unread count + mark-read, mobile drawer sidebar; browser-verified all 12 nav links render for the seeded superuser after the `is_superuser` fix (see QA P5-5)
- [x] **P0** Auth flow for staff (login, role-aware routes, 401 handling) — staff-only gate (`is_crm_staff`), single-flight token refresh with retry, customer accounts rejected with a clear message; login/logout browser-verified
- [x] **P0** A. Dashboard with real charts + KPIs + recent orders + alerts — `/crm/dashboard/` KPIs, Recharts revenue/orders series (6-month + 7d/30d/12m ranges via `/crm/analytics/sales/`), alerts, low-stock, best sellers, recent orders with deep links
- [x] **P0** B. Product Management (CRUD, images, variants, CSV, filters) — create/edit (incl. `initial_stock` on create, JSON specifications), archive/restore, duplicate, gallery upload/set-primary/delete, variant CRUD, CSV export/import, category/brand/status filters + search
- [x] **P0** C. Product Card Designer (presets, overrides, schema validation, live preview, publish) — no arbitrary HTML/JS (config is schema-whitelisted data validated server-side); global/per-product presets, publish/unpublish, per-product `card_override` diffs, live preview card
- [x] **P0** D. Categories & Brands — CRUD tabs with parent selection, featured/active toggles, product counts
- [x] **P0** E. Inventory — stock levels (on-hand/reserved/available), valuation KPI, status filters, adjust with ledger reason/reference, per-product history, transfers (create/complete/cancel), warehouses, movement ledger with type filter
- [x] **P1** F. Suppliers & Purchasing — supplier CRUD, purchase orders with line builder, goods-receipt receiving (per-line remaining quantities, over-receive rejected server-side), cancel/delete rules surfaced, supplier payments
- [x] **P0** G. Order Management (timeline, status, invoice, notes, cancel/return/refund) — status pipeline transitions with notes, internal notes, invoice download, cancel; Returns tab (approve/reject/receive-restock/refund)
- [x] **P1** H. Customer CRM — segments, lifetime spend, detail with profile edit (segment/discount/contractor/notes), saved addresses, order history deep links, notes + activity logging, CSV export
- [x] **P1** I. Marketing (coupons, promotions, banners) — coupon/promotion CRUD with scheduling; banner text/link/placement/scheduling plus **artwork upload from CRM Marketing → Banners** (multipart `PATCH /crm/banners/{id}/`, JPG/PNG/WEBP ≤5 MB, validated client + server; E2E "marketing banner artwork upload" PASS)
- [x] **P0** J. Finance & Payments — summary KPIs, payments list with attempt-log detail, bank **and eSewa QR** manual verification (server-driven by `manual_verifiable`), per-payment + bulk reconciliation, refunds (create/execute/complete/fail), expenses CRUD
- [x] **P0** K. Website CMS — business/brand, structured hero, navigation editor, homepage section order/visibility, footer columns, category order, extra-pages JSON; saves apply on the storefront immediately
- [x] **P0** L. System Settings + audit history — payment-method toggles with credential status (booleans only), tax/currency/free-delivery threshold, shipping zones, notification templates, staff accounts (create/deactivate), audit log viewer
- [x] **P0** Reusable UI states: loading skeletons, empty states, toasts, error/success states — shared `ui.tsx` primitives (`ResourcePage`, `Modal`, `Badge`, `Pagination`, `ToastHost`, skeleton/empty/error states) used across modules
- [~] **P0** Component tests + responsive checks 320–1440 — responsive matrix automated in E2E #25 (320/375/768/1024/1440, no horizontal overflow) PASS; storefront/API logic covered by 16 Node unit tests + 33 Playwright tests; no React component test runner (Vitest/Jest) is configured
- [x] **P0** Playwright CRM tests (admin login, product CRUD, image upload, card designer publish → storefront reflects) — committed `frontend/crm/e2e/{storefront,crm,payments,responsive,accessibility,esewa-qr}.spec.ts`; **33/33 PASS** (2026-12-27) including banner artwork upload, eSewa QR manual verification and keyboard/accessibility tests

---

## Phase 6 — QA, security, performance

- [x] **P0** Playwright E2E suite — tests 1–25 from brief (see `QA_REPORT.md` matrix) — `frontend/crm/e2e/*.spec.ts`; `npm run test:e2e` → **33/33 passed** (2026-12-27; matrix 1–25 + security + responsive + keyboard + expanded axe + banner upload + eSewa QR fallback; originally 27 at Phase 6). Tests 9/10/24 use the signed test-mode provider; live Khalti/eSewa sandbox remains BLOCKED on credentials.
- [x] **P0** Dedicated test DB + payment test-mode provider; no live keys/accounts — Playwright `webServer` boots an isolated backend on :8001 with a fresh seeded SQLite DB and `PAYMENTS_TEST_MODE=True`; the dev server/data on :8000 is untouched.
- [x] **P0** Security review: IDOR, XSS, CSRF, SQLi, upload validation, rate limits, headers, CORS, secrets scan — executed targeted checks: public API no `cost_price`/supplier, customer CRM 403, duplicate signed webhook idempotent + stock once, stored-XSS name escaped (no execution), no real provider secrets tracked; `check --deploy` has only the 2 intentionally opt-in HSTS warnings. IDOR/CSRF/upload/throttle are covered by the 295-test backend suite. No external pentest.
- [~] **P0** Performance: `select_related`/`prefetch_related`, indexes, pagination everywhere, image lazy-load/optimization — audited/timed: key endpoints 4–17 ms locally, 51 select_related/prefetch usages, DRF pagination on list endpoints, list images lazy-loaded. CRM bundle code-split 2026-12-27: initial entry ~91 kB gzip (was ~915 kB / 250 kB gzip single chunk), Dashboard + Recharts lazy (~127 kB gzip); image optimisation/CDN remains an optional Phase 8 follow-up
- [x] **P0** Responsive matrix screenshots/checks at 320/375/768/1024/1280/1440+ — Playwright #25 at 320/375/768/1024/1440 (1440 covers 1280+), no horizontal overflow; fixed hero-grid min-content, header search, CRM icon font and a long-alert wrap bug. Automated screenshots on failure only.
- [~] **P0** Accessibility: keyboard nav, focus indicators, contrast, semantic HTML — automated pass 2026-12-27: skip links on storefront + CRM (`<main id="main-content" tabindex="-1">`), Escape closes storefront mobile menu / product filter drawer / CRM mobile drawer with focus restored to trigger, visible `:focus-visible` rings, axe WCAG 2 A/AA zero serious/critical across every storefront flow + all 12 CRM modules; contrast/ARIA bugs fixed (star rating role, order filter chips, orange-on-light text). Manual screen-reader (VoiceOver/NVDA) pass was not executed
- [x] **P0** Production build succeeds (CRM build + Django collectstatic/check --deploy) — CRM `npm run build` clean → `frontend/admin/`; Django check clean; 161 static files collected; `check --deploy` passes except the 2 documented HSTS opt-ins.
- [x] **P0** Full test run recorded in `QA_REPORT.md` with honest PASS/FAIL/BLOCKED — SQLite backend **292 pass + 3 skipped**; PostgreSQL 16.15 backend **295/295 pass**; E2E **33/33 pass**; Node unit tests **16/16 pass**; OpenAPI tests **5/5 pass** (2026-12-27). Phase 6 table + post-delivery section + matrix statuses updated.

---

## Phase 7 — Documentation & deliverables

- [x] **P1** Update README (structure, run, credentials, env, API docs link) — rewritten for the final system: highlights, stack, structure, quick start, seeded credentials, CRM dev/build, configuration table, testing, roles, production checklist, honest limitations.
- [x] **P0** Update `docs/api-spec.md` to implemented contract — contract includes Phase 1–7 endpoints; **machine-readable OpenAPI schema generated 2026-12-27** (`docs/openapi.yaml`, 143 paths / 248 ops / 192 schemas; `manage.py generate_api_schema`; staff-only `/api/schema/`; 5 schema tests)
- [x] **P0** Environment configuration guide; migration/backup/runbook — `backend/.env.example` + README table; `docs/operations-runbook.md` (deploy, SQLite/PostgreSQL backup/restore, expire payments, reconciliation, monitoring, incidents, rollback).
- [x] **P0** Production deployment checklist (DEBUG off, secrets, Postgres, static/media, HTTPS, allowed hosts, CORS, logging, backups) — README checklist + runbook; production settings enable SSL redirect/secure cookies/HSTS when `ENVIRONMENT=production`; `check --deploy` clean except the 2 opt-in HSTS warnings; `collectstatic` 161 files.
- [x] **P0** Final architecture overview, test results, security findings, blockers in `QA_REPORT.md` — Phase 4/5/6 verification tables, E2E matrix PASS, security findings, and a final status summary (section 9).

---

## Phase 8 — Post-delivery hardening (2026-12-27)

- [x] **P0** OpenAPI 3 schema via `drf-spectacular` 0.30.0: `docs/openapi.yaml` (143 paths, 248 operations, 192 schemas, JWT security scheme; validated with `openapi-spec-validator`), `GET /api/schema/` staff-only, `manage.py generate_api_schema`, 5 tests in `test_openapi_schema.py`. Non-fatal warnings / generic `object` responses documented.
- [x] **P0** CRM route-level code splitting (`React.lazy` + `Suspense` for Login, Layout, 12 modules): initial entry ~91 kB gzip (was ~915 kB / 250 kB gzip single bundle); Dashboard + Recharts lazy ~127 kB gzip; `frontend/admin/` rebuilt.
- [x] **P0** Frontend unit tests: `frontend/package.json` + `frontend/tests/{utils,api}.test.mjs`, Node built-in test runner, **16/16 PASS** (escaping, safe URLs, product helpers, email/phone/password validators, error envelope, session, single-flight 401 refresh).
- [x] **P0** Keyboard accessibility: storefront + CRM skip links (visually hidden until focused, focusable `<main id="main-content">`), `:focus-visible` ring, Escape closes storefront mobile menu, products filter drawer and CRM mobile drawer with focus return; E2E keyboard tests PASS.
- [x] **P0** Expanded axe WCAG A/AA audit: zero serious/critical across all storefront flows + all 12 CRM modules; fixed star-rating `role="img"`, my-orders `role="group"`/`aria-pressed`, orange-on-light contrast in product detail, order confirmation and cart/checkout.
- [x] **P0** PostgreSQL 16.15 validation: 3 real concurrency tests (last-unit order oversell, direct reservations, concurrent duplicate signed webhooks) PASS; full suite **295/295 PASS** (250.0s; 286/286 before the eSewa QR tests). Found + fixed production-only `FOR UPDATE` on nullable outer join in `expire_order_payment` (locks payment then order, deadlock-safe).
- [x] **P0** eSewa QR payment fallback integrated (2026-12-27): supplied QR asset committed; env-driven QR config; ePay gateway precedence; QR initiation instructions; storefront checkout preview + confirmation QR card with exact amount/order number/status refresh + paid-state payment reference; CRM Finance "Verify eSewa QR" modal + `manual_verifiable` flag; Settings credential status; **60 tests in `test_payments_phase3.py`**; **Playwright 33/33** including `e2e/esewa-qr.spec.ts`; `docs/openapi.yaml` regenerated + validated (143 paths / 248 ops / 192 schemas).
- [x] **P0** Phone validation aligned: backend + storefront accept **7–15 digits with optional `+`** (separators stripped), migration `0007_alter_user_phone`, tests updated (intentional relaxation from Nepali-only; customer email remains Google-only, staff unrestricted).
- [x] **P0** CRM Marketing banner artwork upload UI (multipart PATCH, JPG/PNG/WEBP ≤5 MB) with E2E test; responsive CSS polish (cart/checkout/confirmation/product detail/auth/products/profile); CRM KPI cards; products filter drawer Escape close; rebuilt `frontend/admin/`.
- [x] **P0** Docs updated: README, QA_REPORT (post-delivery section + §8/§9), IMPLEMENTATION_CHECKLIST, DEVELOPMENT_PLAN, docs/api-spec.md, docs/operations-runbook.md.
- [!] Live Khalti/eSewa sandbox E2E — **BLOCKED** (no merchant credentials; sandbox hosts unreachable from this network; test-mode provider E2E PASS).
- [ ] Manual screen-reader (VoiceOver/NVDA) audit and external penetration test — not executed (automated keyboard/axe + targeted security checks pass).

---

## Current snapshot (honest)

| Item | Status |
|---|---|
| Phases 0–7 | DONE |
| Storefront wired to real API | DONE — 33 Playwright tests pass |
| React CRM frontend (12 modules, code-split) | DONE — initial entry ~91 kB gzip |
| Backend APIs + payments + CRM | DONE — PostgreSQL 16.15 **295/295 PASS**; SQLite **292 pass + 3 skipped** (PG-only concurrency tests) |
| OpenAPI schema | DONE — `docs/openapi.yaml` 143 paths / 248 ops / 192 schemas + staff-only `/api/schema/` |
| Frontend unit tests | **16/16 PASS** (Node built-in runner) |
| Playwright E2E (matrix 1–25 + security + a11y + banner upload + eSewa QR) | **33/33 PASS** |
| eSewa QR payment fallback | **DONE** — checkout preview + confirmation QR card + Finance manual verification (audited, role-restricted, idempotent); gateway precedence preserved |
| Responsive matrix 320–1440 | PASS |
| Keyboard + axe WCAG A/AA | PASS automated (manual screen-reader not run) |
| PostgreSQL concurrency tests | **3/3 PASS** + full suite 295/295 |
| Phone validation | 7–15 digits, optional `+` (migration `0007`); email Google-only for customers |
| Payment sandbox E2E (real Khalti/eSewa keys) | **BLOCKED** (no credentials; test-mode E2E + eSewa QR fallback E2E PASS) |
| External pentest / manual screen reader | NOT RUN |
| React component test runner / image CDN | Optional — not set up |
