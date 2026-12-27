# Smart Hardware System — QA Report

**Report date:** 2026-12-27 (post-delivery hardening + eSewa QR integration appended; baseline through Phase 6 dated 2026-12-17)
**Scope:** Baseline (Phase 0) through Phase 7 verification, post-delivery hardening (OpenAPI, code-splitting, frontend unit tests, keyboard/expanded axe, PostgreSQL 16 full suite + concurrency), and eSewa QR payment fallback integration
**Status legend:** PASS = executed and succeeded · FAIL = executed and failed · BLOCKED = could not execute (dependency/feature missing) · NOT RUN = not yet attempted

> Only executed checks are marked PASS/FAIL. Planned E2E and payment tests are listed as
> NOT RUN/BLOCKED until they actually execute. No unexecuted test is claimed as passed.

---

## 1. Environment

| Item | Value |
|---|---|
| OS | macOS (darwin) |
| Python | 3.9.6 (system), venv `backend/venv` with Django 4.2.30, DRF 3.16.1, SimpleJWT 5.5.1, django-filter 25.1, psycopg2-binary 2.9.12 |
| Node | v26.7.0 |
| Browser | Google Chrome (headless, `--dump-dom` probes) |
| Backend server | running on `127.0.0.1:8000` during probes |
| Frontend server | running on `localhost:8080` rooted at `frontend/` |
| Test frameworks | Django test runner only; **no pytest, no frontend unit runner, no Playwright installed** |
| Git state at start | `main` at `544ec6b`, clean working tree |

---

## 2. Baseline verification results

### 2.1 Static / backend checks

| # | Check | Command | Result | Status |
|---|---|---|---|---|
| B1 | Django system check | `backend/venv/bin/python manage.py check` | `System check identified no issues (0 silenced).` | **PASS** |
| B2 | Migration drift | `manage.py makemigrations --check --dry-run` | `No changes detected` | **PASS** |
| B3 | Backend test suite | `manage.py test` | `Ran 11 tests in 1.024s — OK` | **PASS** (see quality note) |
| B4 | JS module syntax | `node --input-type=module --check` on 9 files in `frontend/assets/js/` | 9/9 OK | **PASS** |
| B5 | Inline page script syntax | extract `<script type="module">` from 10 pages, `node --check` | Before fix: 9/10 (FAIL `checkout.html`: `SyntaxError: Unexpected token '{'`). After fix: 10/10 OK | **PASS after fix** |
| B6 | Secrets not tracked | `git ls-files \| grep -E '\.env$\|db\.sqlite3\|\.logs/\|venv/\|__pycache__'` | none tracked; `.env`, `db.sqlite3`, `.logs/`, `venv/` ignored | **PASS** |

**B3 quality note:** the 11 tests cover register (3), login, me, shipping (4), create order, and
one vacuous `test_stock_decrement` (`store/tests.py:120-127`) that asserts a value it just set.
There are no tests for cart, notifications, permissions, order status, snapshots, payments, or
inventory concurrency. Passing count is not a coverage signal.

### 2.2 Frontend runtime checks (headless Chrome)

| # | Check | Result | Status |
|---|---|---|---|
| F1 | Login ↔ Register tab switching, stale-error clearing, strength bar reset, `?next=` preservation, `#register` deep link | All behaved as expected | **PASS** |
| F2 | Logged-out `/storefront/cart.html` gate | Before fix: rendered page without login (**FAIL**). After fix: redirected to `login.html` (title `Login — Smart Hardware`) | **PASS after fix** |
| F3 | Logged-out `/storefront/checkout.html` script execution + gate | Before fix: `window.nextStep` undefined, script never ran (syntax error). After fix: script parses and page redirects logged-out users to `login.html` | **PASS after fix** |
| F4 | Authenticated checkout happy path (browser) | Not executed (requires real backend auth wiring; storefront is mock-only) | **NOT RUN** |

### 2.3 Live API probes (running backend, seeded DB)

| # | Probe | Result | Status |
|---|---|---|---|
| A1 | `GET /health` | 200 `{"status":"healthy","service":"smart-hardware-api"}` | **PASS** |
| A2 | `GET /api/v1/products/` | 200, 8 results; response includes `cost_price` and full supplier contact → **data leak** | **FAIL** (security) |
| A3 | `GET /api/v1/products/2/` | 200, detail fields; no `images[]`, flat stock fields | **PASS** (with shape mismatch vs frontend) |
| A4 | `GET /api/v1/categories/` | 200, 12 categories with nested children | **PASS** |
| A5 | `POST /api/v1/auth/login/` (demo user) | 200, keys `access`, `refresh` only (no `user`/role) | **PASS** (partial vs spec) |
| A6 | `GET /api/v1/auth/me/` with token | 200 | **PASS** |
| A7 | `GET /api/v1/auth/me/` without token | **500** `AttributeError` (AllowAny on ViewSet + AnonymousUser) | **FAIL** |
| A8 | `POST /api/v1/auth/register/` with frontend-shaped payload (`name`, no `username`) | 400 `{"username":["This field is required."]}` | **FAIL** (contract mismatch) |
| A9 | `POST /api/v1/cart/items/` with token (correct path) | 201, cart updated (cleaned up via `DELETE /cart/clear/` → 200) | **PASS** |
| A10 | `POST /api/v1/cart/items` (frontend path, no slash) | **500** `RuntimeError` (APPEND_SLASH on POST) | **FAIL** |
| A11 | `PATCH /api/v1/cart/items/1` (frontend path) | 404 (backend route is `/cart/{pk}/item/`) | **FAIL** |
| A12 | `GET /api/v1/products` (no slash) | 301 redirect to `/api/v1/products/` | **PASS** (redirect) but client uses wrong convention |
| A13 | `GET /api/v1/admin/products/` (documented in API spec) | 404 — CRM API not implemented | **FAIL** |

### 2.4 Phase 0 fixes verified

| Fix | File | Verification |
|---|---|---|
| Move ES imports out of `if` block in checkout module script | `frontend/storefront/checkout.html` (imports at lines 224-230; gate at 232) | `node --check` OK; headless Chrome logged-out → login page; script executes |
| Gate cart page behind auth | `frontend/storefront/cart.html` (import + `requireAuthPage` in `DOMContentLoaded`) | `node --check` OK; headless Chrome logged-out → login page |
| Re-run full backend suite after changes | — | 11/11 OK |

### 2.5 Phase 1 verification results (executed 2026-12-17)

**Scope delivered:** env-driven settings (`DATABASE_URL`, logging, throttling, error envelope),
auth fixes (register/login/me/logout/refresh rotation/blacklist), role-based permission classes,
29-model expanded schema (migration `store/0004`), service layer (`pricing`, `inventory`, `cart`,
`orders`, `product_cards`), public catalog/cart/order/notification API updates, seed update.

| # | Check | Command | Result | Status |
|---|---|---|---|---|
| P1-1 | Django system check | `backend/venv/bin/python manage.py check` | `System check identified no issues (0 silenced).` | **PASS** |
| P1-2 | Migration drift | `manage.py makemigrations --check --dry-run` | `No changes detected` | **PASS** |
| P1-3 | Migrate dev DB | `manage.py migrate` | `store.0004_... OK` + 13 `token_blacklist` migrations OK | **PASS** |
| P1-4 | Fresh empty DB migrate + seed | `DATABASE_URL=sqlite:///<temp> manage.py migrate && manage.py seed` | All migrations applied; seed created admin/demo, 3 zones, 12 categories, 6 suppliers, 8 products; `check` clean; temp DB removed | **PASS** |
| P1-5 | Backend test suite | `manage.py test store` | `Ran 128 tests in 14.509s — OK` | **PASS** |
| P1-6 | Seed idempotency on dev DB | `manage.py seed` | Completed with existing data (no duplicates, no errors) | **PASS** |
| P1-7 | Live API probes | Python `urllib` probes against running `127.0.0.1:8000` (14 checks, below) | 14/14 PASS | **PASS** |

**Live API probes executed after Phase 1 (dev server, seeded DB):**

| # | Probe | Result | Status |
|---|---|---|---|
| L1 | `GET /health` | 200 `status=healthy` | **PASS** |
| L2 | `GET /api/v1/products/` | 200; `selling_price` present | **PASS** |
| L3 | Product list contains no `cost_price` | `cost_price` / `supplier` absent from JSON and raw body | **PASS** |
| L4 | Product list contains no supplier contact | no `supplier`, no `sales@bosch` in raw body | **PASS** |
| L5 | `GET /api/v1/products/1/` | 200; includes `card_config`; no `cost_price` | **PASS** |
| L6 | `GET /api/v1/auth/me/` anonymous | 401 envelope `UNAUTHENTICATED` (was 500) | **PASS** |
| L7 | `POST /api/v1/auth/login/` demo | 200; includes `access`, `refresh`, `user.role=customer` | **PASS** |
| L8 | `POST /api/v1/auth/register/` non-Google email | 400; `error.fields.email` present (no account created) | **PASS** |
| L9 | `GET /api/v1/cart/` with token | 200; `items` list | **PASS** |
| L10 | `GET /api/v1/categories/` | 200; unpaginated list with `children` | **PASS** |
| L11 | `GET /api/v1/orders/` anonymous | 401 envelope `UNAUTHENTICATED` | **PASS** |
| L12 | `POST /api/v1/auth/logout/` | 205 | **PASS** |
| L13 | `POST /api/v1/auth/logout/` returns 205 | 205 | **PASS** |
| L14 | Refresh with logged-out token | 401 (blacklist effective) | **PASS** |

**Test coverage by area (128 executed tests):**
- Validators (Google email, phone normalization — initially Nepali mobile only, relaxed on 2026-12-27 to 7–15 digits with optional `+` country code, password strength)
- Auth (register contract/validation/duplicates, login shape, me auth + patch, refresh rotation, logout/blacklist, throttle 429)
- Catalog public API (no-leak assertions, detail images/variants/card_config, filters/ordering, category tree, brands, shipping calculator, error envelope 404/405)
- Cart API (auth, server pricing, discount price, merge, stock limits, strict quantity parsing, patch/delete/clear, per-user isolation)
- Pricing (tax on delivery-inclusive subtotal, discount before tax, rounding, settings tax rate, coupon percent/fixed/caps/windows/limits/per-user)
- Inventory (reserve without stock decrement, availability, commit ledger, idempotent commit, release active/committed, expiry, order helpers, adjust/negative/zero guards)
- Orders (COD auto-confirm + stock commit, ewallet pending + reservation, authoritative totals, snapshots survive product edits/deletion, free shipping, outside-valley shipping, rollback on stock/coupon failure, coupon usage, owner scoping, cancel/restock/release, fulfilment transitions + COD capture, invalid transitions, notes, notifications API)
- Permissions/models (product pricing/stock properties, role list, `IsCRMStaff`, `HasCRMRole`, `IsOwnerOrReadOnly`, card-config validation/resolution, settings singleton, `DATABASE_URL` parsing, smoke creation of every new model)

**Known gaps after Phase 1 (honest):**
- No CRM endpoints yet (Phase 2) and no frontend wiring yet (storefront still uses mock/localStorage; Phase 4).
- Settings are not split into `base/dev/prod` modules; logging is not JSON-structured.
- Media upload validation, audit middleware, stock-transfer service, password reset, staff management, N+1 query-count tests not implemented.
- PostgreSQL connection was not exercised live (no server); only URL parsing is unit-tested.
- Locking is tested sequentially on SQLite; a true multi-thread/PostgreSQL concurrency test is still required.

### 2.6 Phase 2 verification results (executed 2026-12-17)

**Scope delivered:** Public Phase 2 endpoints (reviews, wishlist, coupon validation, storefront
content, order quote, HTML invoices, product filters incl. `min_rating` + category descendants,
real category product counts), full role-protected CRM API at `/api/v1/crm/` (all 12 modules:
dashboard/analytics, products + variants + images + CSV, categories/brands, inventory +
warehouses + transfers, suppliers/purchasing + goods receipts + supplier payments, orders +
returns + refunds, customers, marketing coupons/promotions/banners, finance payments/refunds/
expenses/summary, website CMS, settings/shipping zones/notification templates/staff/audit logs,
product card designer), migration `store.0005_orderitem_unit_cost_expense` (`OrderItem.unit_cost`
snapshot + `Expense`), report aggregate service, audit service, upload validation service,
`docs/api-spec.md` rewritten to the implemented Phase 1–2 contract.

| # | Check | Command | Result | Status |
|---|---|---|---|---|
| P2-1 | Django system check | `./venv/bin/python manage.py check` | `System check identified no issues (0 silenced).` | **PASS** |
| P2-2 | Migration drift | `./venv/bin/python manage.py makemigrations --check --dry-run` | `No changes detected` | **PASS** |
| P2-3 | Dev DB migration state | `manage.py showmigrations store` | `0001`–`0005` all `[X]` (0005 = `0005_orderitem_unit_cost_expense`) | **PASS** |
| P2-4 | Full backend test suite | `./venv/bin/python manage.py test store` | `Ran 209 tests in 126.327s — OK` | **PASS** |
| P2-5 | Live read probes (dev server, seeded DB, admin token) | Python `urllib` probe script (40 checks: login, public storefront/products/categories, 33 CRM GET endpoints, 2 CSV exports) | 39/40 asserted PASS; remaining check was a probe assertion-shape mistake — `/api/v1/categories/` returns 200 as a plain list by design (confirmed with `curl`) | **PASS** (effective 40/40) |

**Phase 2 test files executed (81 new tests, all passing):**

| File | Tests | Coverage highlights |
|---|---|---|
| `store/tests/test_public_phase2.py` | 13 | Reviews create/list/update/aggregate recompute; wishlist add/idempotent/remove/isolation; coupon validate without consuming usage; storefront content/no-secret-leak; order quote math; invoice HTML escaping + ownership; `min_rating` and category-descendant filters; query-count checks |
| `store/tests/test_crm_access.py` | 11 | 36-endpoint × 7-staff-role read matrix + write denials; anonymous 401, customer 403, deactivated staff token 401; cost-price hiding for support/sales-manager; owner-protection/self-modification guards; audit-log read restrictions |
| `store/tests/test_crm_products.py` | 16 | CRM product CRUD, validation, archive/restore, duplicate, `initial_stock` ledger, images upload/validation/primary/reorder/delete, variants, CSV import/export + row errors, product N+1 query count, category tree/cycles/delete guards, brand CRUD/delete guard |
| `store/tests/test_crm_inventory_purchasing.py` | 10 | Inventory list/detail with reserved/available annotations + filters, adjust/ledger/insufficient-stock, low-stock, valuation, warehouses, transfers complete/cancel/delete rules, suppliers, purchase orders CRUD/receive partial+full/over-receive guard/cancel/delete rules, supplier payments, inventory/PO query-count checks |
| `store/tests/test_crm_orders_customers.py` | 12 | CRM order list filters/search/detail/notes/status state machine + COD capture/invalid transitions/cancel, returns approve/reject/receive/refund full+partial flows, customer list stats/segment/contractor, customer detail patch, orders/notes/activity, CSV export, CRM order/customer query counts |
| `store/tests/test_crm_finance_marketing_cms.py` | 19 | Finance summary math, payments filters/detail, expense CRUD+summary effect, refund validation/partial/full/fail lifecycle + order/payment sync, coupon/promotion CRUD+validation, banner CRUD/upload/live storefront, featured/best-seller public filters, CMS get/patch/category order, settings get/patch/effects on new orders, settings role restrictions, shipping zone CRUD, notification template CRUD, card-settings presets/validation/default switching/publish, product card-config + resolution order, review moderation rating recompute, dashboard aggregates (profit from `unit_cost` snapshot, trend, best sellers, alerts, low stock), analytics summary/sales intervals+validation/top-products, inventory health report + slow movers |

**Bugs found by executed Phase 2 tests and fixed:**
1. `StaffSerializer` duplicate email produced a 500/misvalidation — manual case-insensitive uniqueness check added.
2. `CRMBrandSerializer` rejected omitted slug — slug now optional/auto-generated.
3. Product duplicate crashed on duplicate blank `barcode` / duplicated image — cleared barcode and copied image URL safely.
4. N+1 queries in CRM product list (reserved stock) and public category tree (grandchildren) — annotated/prefetched, covered by query-count tests.
5. Full return refund left order status unchanged — now transitions `delivered/shipped → returned → refunded` with history entries; CRM refund completion applies the same rule.
6. Multipart upload POSTs dropped model default `is_active=true` for banners/categories/brands (DRF HTML boolean semantics) — explicit serializer default `True`, regression-tested.
7. Finance summary double-counted refunds (refunded payments dropped out of `collected` while still in `refunds_total`) — `collected` now includes `refunded` payments so `net_cash = collected − refunds − expenses`.
8. Product `card_override` stored the full default-merged config — now stores only whitelisted overridden keys (empty object clears).

**Honest gaps/blockers after Phase 2:**
- **Not executed — OpenAPI schema** _(resolved in post-delivery hardening)_: `docs/api-spec.md` is accurate, but no machine-readable OpenAPI/`drf-spectacular` schema exists.
- **Not executed — live PostgreSQL / true concurrency** _(resolved in post-delivery hardening)_: all 209 tests ran on SQLite; row locks are tested sequentially only.
- **Blocked — payment providers:** no Khalti/eSewa credentials or provider integration yet (Phase 3 test-mode provider planned).
- **Blocked — Playwright/E2E 1–25:** no `package.json`/Playwright; storefront remains mock/localStorage (Phase 4) and CRM UI does not exist (Phase 5).
- **Not executed — frontend unit tests** _(storefront utils/API client resolved in post-delivery hardening; React component tests still not set up)_: no JS test runner installed.
- Live probes were read-only against the dev DB (no destructive write probes on dev data); write paths are covered by the automated suite on isolated test databases.
- Staff-role `Group` sync is not implemented (role field is the source of truth); password reset, customer address CRUD, email delivery and CSV edge fuzzing remain future work.

### 2.7 Phase 3 verification results — Payments (executed 2026-12-17)

**Scope delivered:** Provider-independent payment layer `store/services/payments.py` with
`PaymentProvider` interface and providers `khalti`, `esewa`, `cod`, `bank`, `test`; public
`/api/v1/payments/methods/`, authenticated `/payments/initiate/` + `/payments/verify/`,
CSRF-exempt rate-limited callbacks (`/payments/callback/khalti/`, `/esewa/`, `/test/`) and
HMAC-signed test webhook (`/payments/webhook/test/`); server-side verification + amount /
currency / order-reference checks; transactional idempotent finalization; failed/cancelled
payment cancellation with reservation release + coupon restore; expiry management command
`expire_payments`; CRM finance actions `/crm/payments/{id}/verify/` (bank only),
`/crm/payments/reconcile/` (collection + detail), `/crm/refunds/{id}/execute/`
(provider-supported refunds) with shared `complete_refund` service; test-mode provider gated by
`PAYMENTS_TEST_MODE` (refused in production); migration `0006_payment_provider_choices`;
payment env vars documented in `.env.example`; `docs/api-spec.md` §4.8 + finance updates.

| # | Check | Command | Result | Status |
|---|---|---|---|---|
| P3-1 | Django system check | `./venv/bin/python manage.py check` | `System check identified no issues (0 silenced).` | **PASS** |
| P3-2 | Migration drift | `./venv/bin/python manage.py makemigrations --check --dry-run` | `No changes detected` | **PASS** |
| P3-3 | Dev DB migration state | `manage.py showmigrations store` / `migrate store` | `0006_payment_provider_choices` applied (`0001`–`0006` all `[X]`) | **PASS** |
| P3-4 | Phase 3 payment tests | `./venv/bin/python manage.py test store.tests.test_payments_phase3` | `Ran 51 tests in 77.940s — OK` (39 test methods incl. subtest iterations) | **PASS** |
| P3-5 | Full backend suite (Phase 3 regression) | `./venv/bin/python manage.py test store` | `Ran 260 tests in 203.565s — OK` | **PASS** |
| P3-6 | Live route/permission probes (dev server, seeded DB, admin token) | Python `urllib` probe script | 10/10 PASS — `/payments/methods/` 200 (`test_mode: false`, no secrets), initiate anonymous 401, test callback/webhook 404 while test mode off, Khalti unknown ref 404, eSewa missing `data` 400, CRM payments/refunds/settings 200 (`payment_credentials` all booleans, no secret values), CRM reconcile 200 | **PASS** |
| P3-7 | Expiry command on dev DB | `./venv/bin/python manage.py expire_payments --dry-run` | `[dry-run] Checked 0 overdue pending order(s); expired 0.` | **PASS** (no overdue orders in dev DB; behavior covered by tests) |

**Phase 3 tests executed (`store/tests/test_payments_phase3.py`, 51 reported tests):**

| Test group | Coverage highlights |
|---|---|
| Method & config tests | Public methods endpoint hides secrets and reflects env + CRM toggles; order creation/initiation respect payment toggles; new order methods `khalti`/`esewa` accepted; init auth/ownership/state errors; provider base URL sandbox/production/custom; legacy `ewallet` provider resolution precedence; CRM settings credential booleans never expose secrets |
| Khalti tests | Initiate payload (paisa amount, order ref, return URL, auth header) + attempt/log without secrets; initiate HTTP error → 502 + rollback; callback server-side lookup success → paid/confirmed/stock committed once; duplicate callback idempotent; wrong amount → 400 not paid; wrong order reference → 400 not paid; pending lookup not paid even if query says Completed; unknown reference 404; failed payment cancels order, releases reservation + coupon; duplicate failure idempotent; lookup HTTP error 502 not paid + `provider_error` log |
| eSewa tests | Initiate form fields + HMAC signature verified independently (no HTTP call); unconfigured 400; callback valid signature + status API COMPLETE → paid/confirmed/idempotent; invalid/tampered signature → 400 and status API never called, not paid; malformed/missing/unknown data errors; status CANCELED → failed + reservation released, PENDING → pending not paid; status API wrong amount → 400 not paid; signature helper unit tests |
| Test-mode provider tests | Disabled by default rejects callback/webhook/initiation/methods availability; full flow: initiate → redirect alone pending → forged query ignored → bad signature 401 → signed success webhook finalizes (confirmed/paid/stock committed once/notification) → duplicate webhook & callback idempotent → authenticated verify returns success idempotent; wrong amount and wrong order reference → 400 not paid; failed & cancelled webhook states cancel order + release reservation; payload validation/unknown ref; CSRF-exempt webhook via `Client(enforce_csrf_checks=True)`; `/payments/verify/` auth/ownership/pending/paid/COD/bank checks |
| Bank & expiry tests | Bank instructions from env, pending payment + `instructions_issued` attempt; CRM manual verify permission matrix (customer/support/store_manager/product/inventory/sales 403, accountant 200, anonymous 401) + success confirms order/commits stock/audit; idempotent repeat keeps reference; duplicate bank reference 400; manual verify refused for non-bank; cancelled order refused; `expire_payments` `--dry-run` mutates nothing; real run cancels only overdue unpaid orders (payment cancelled, reservation expired, attempt cancelled, notification, physical stock unchanged, committed order untouched); idempotent second run |
| Refund & reconcile tests | Test-mode refund `execute` permission matrix + success (refund/order/payment refunded, `refund_success` attempt) + repeat rejected; provider failure marks refund failed, frees balance, payment untouched; unsupported manual method 400 and manual `complete/` still works; Khalti refund mocked success (payload `transaction_id` + paisa amount) partial refund + mocked failure marks failed; collection reconcile permission matrix, updates one/keeps pending one, stock committed once, audit; per-payment provider error captured; `payment_ids` filter; detail reconcile finalizes; already-settled skipped; payload sanitizer + webhook signature helper |

**Honest gaps/blockers after Phase 3:**
- **BLOCKED — live Khalti/eSewa sandbox E2E:** no merchant credentials are configured; all
  provider HTTP calls are exercised with mocked `_http_json`. Real sandbox redirect/callback
  behaviour (and the Khalti refund call shape) must be validated once keys are provided.
- **Not executed — live webhook delivery from providers:** Khalti/eSewa flows rely on their
  documented lookup/status APIs; there is no provider-side webhook test against live systems.
- **Not executed — PostgreSQL/concurrency:** idempotency is tested sequentially on SQLite with
  row locks and unique constraints; a true concurrent-callback test on PostgreSQL is still required.
- **Known limitation:** if a provider reports success for an order that was already cancelled,
  the payment is not marked paid (`ORDER_NOT_PAYABLE` logged on the attempt); staff must refund
  via provider tools/manual process.
- **Not executed — rate-limit test on payment scope:** scoped throttling config is shared with
  the previously tested auth throttle; a dedicated payment-throttle 429 test was not added.
- Storefront now consumes these endpoints (Phase 4 complete); CRM UI (Phase 5) still does not
  exist yet; Playwright E2E tests 1–25 remain NOT RUN/BLOCKED.

---

### Phase 4 verification — storefront migration to the real API (executed 2026-12-17)

Backend additions: owner-scoped saved-address CRUD (`/addresses/`), password change
(`/auth/password/change/`), password reset request/confirm (`/auth/password/reset/`,
`/auth/password/reset/confirm/`, email link to `storefront/reset-password.html`), products
list `card_config` (published `ProductCardSettings` resolution), comma-separated `brand`
filter, order `status` filter, browser (`Accept: text/html`) payment-callback redirects to
`order-confirmation.html?order_id=&payment=<outcome>`, email env settings. Frontend: all 11
storefront pages rewritten on the real API (`api.js` real-only client, `auth-guard.js`,
server cart/wishlist, CMS-driven home/header/footer, backend-quote checkout, server-backed
account/orders/wishlist); `mock-data.js` deleted, no `USE_MOCK` references remain.

| # | Check | Command | Result | Status |
|---|---|---|---|---|
| P4-1 | Django system check + migration drift | `manage.py check` / `makemigrations --check --dry-run` | clean; `No changes detected` | **PASS** |
| P4-2 | Phase 4 backend tests | `manage.py test store.tests.test_storefront_phase4` | `Ran 16 tests — OK` (addresses CRUD/scoping/limit/default promotion, password change/reset incl. token invalidation, Khalti/eSewa browser-callback redirects, test simulate gating/states, card_config merge/unpublished, multi-brand filter, order status filter) | **PASS** |
| P4-3 | Full backend suite (Phase 4 regression) | `manage.py test store` | `Ran 276 tests in 230.026s — OK` (260 previous + 16 Phase 4) | **PASS** |
| P4-4 | JS syntax (modules + inline module scripts) | `node --check` over `assets/js/*.js` and all inline storefront scripts | 0 failures | **PASS** |
| P4-5 | Browser flows vs live dev servers (Chrome headless via CDP, fresh profile) | ad-hoc CDP script driving the real UI | 16/16 PASS — home renders 12 real cards (featured correctly empty), products list 8 cards + filters, detail renders + add-to-cart badge 0→1, UI registration creates session, wishlist toggle/page server-backed, cart server-backed, profile `/auth/me/` + address create, checkout saved address + 4 payment methods + COD order → confirmation, my-orders lists the new order; only console output was a favicon 404 (fixed with an inline SVG favicon, re-probed clean) | **PASS** |
| P4-6 | Homepage section bug found by P4-5 and fixed | inspection + re-probe | `renderProductSection` compared the settled-result object to the string `'fulfilled'` (`status !== 'fulfilled'`), permanently hiding featured/popular/newest despite 200 responses with results; fixed to `status.status !== 'fulfilled'` and re-verified in browser (12 cards render, featured empty-state correct) | **PASS** (bug found + fixed + re-verified) |
| P4-7 | Notifications endpoint (header data source) live probe | `GET /api/v1/notifications/` with staff token | 200 paginated `{count,next,previous,results}` | **PASS** |

**Honest gaps after Phase 4:**
- **Not committed as a suite:** the CDP browser script was executed ad-hoc this session (results
  above) but is not yet a repository Playwright suite; E2E tests 1–25 remain NOT RUN until
  Phase 6 scaffolds Playwright.
- **Not browser-asserted:** coupon apply in the checkout UI (backend quote+coupon is
  test-covered), invoice popup rendering (authenticated blob fetch implemented; backend
  invoice tests pass), recently-viewed section with pre-seeded history, password-reset email
  round-trip in a browser (backend locmem-email tests pass; production SMTP env still required).
- **Login-gated buying:** guest cart merge on login is intentionally not implemented (cart is
  server-backed for authenticated users per requirements).
- **Config-dependent honesty:** with no Khalti/eSewa credentials and test mode off, checkout
  correctly offers COD + bank (bank disabled until account details are published) and disables
  unconfigured wallets with an explanatory note; the test-sandbox and live-wallet UI paths are
  code-complete but only backend/mock-HTTP tested (see Phase 3 blockers).

---

### Phase 5 verification — React CRM frontend (executed 2026-12-17)

Scaffold: `frontend/crm/` (Vite + React 19 + TypeScript + Tailwind v4 + react-router-dom +
Recharts), HashRouter, build output committed to `frontend/admin/` and served by the static
frontend server at `:8080/admin/`. All 12 modules implemented against the Phase 2/3 CRM API
(dashboard/analytics, products, card designer, categories/brands, inventory, purchasing,
orders/returns, customers, marketing, finance/payments, CMS, settings/staff/audit).

| # | Check | Command | Result | Status |
|---|---|---|---|---|
| P5-1 | CRM production build | `cd frontend/crm && npm run build` | `tsc -b && vite build` clean; outputs `frontend/admin/index.html` + assets (CSS 33.8 kB, JS 914.6 kB / gzip 250.3 kB; chunk-size advisory only) | **PASS** |
| P5-2 | Backend regression after `is_superuser` profile field | `manage.py test store` | `Ran 277 tests in 231.751s — OK` (276 previous + 1 new profile-flag test) | **PASS** |
| P5-3 | Profile superuser flag | `manage.py test store.tests.test_storefront_phase4.ProfileSuperuserFlagTests` | 1 test OK — `/auth/me/` exposes `is_superuser` true for the seeded superuser, false for customers | **PASS** |
| P5-4 | Browser flows vs live dev servers (Chrome headless via CDP, fresh profile, seeded superuser) | ad-hoc CDP script driving the built admin UI at `:8080/admin/` | 16/16 PASS — staff login → dashboard, all 12 module routes render (dashboard KPIs + Recharts SVGs, products table, card-designer preview, inventory tabs, orders/returns, customers, marketing tabs, finance KPIs, CMS sections, settings credentials), product-create modal opens, logout returns to login; zero page/console errors | **PASS** |
| P5-5 | Sidebar role-filter bug found by probing and fixed | CDP nav probe + fix + re-probe | Seeded superuser has `role=customer` + `is_crm_staff=true`, so the role-filtered sidebar rendered zero links while hash routes worked. Backend now exposes `is_superuser` on `/auth/me/` and the CRM mirrors the backend owner/superuser bypass; re-probe shows all 12 nav links and a "Superuser" label | **PASS** (bug found + fixed + re-verified) |

**Honest gaps after Phase 5:**
- **Not committed as a suite:** CDP probes were executed ad-hoc; CRM Playwright/component tests
  (incl. product create→storefront, image upload, publish→storefront reflection) remain for
  Phase 6. Responsive matrix (320–1440) is likewise Phase 6 — only a 1440px desktop pass ran.
- **Banner artwork:** banner images upload via the multipart media endpoint only; the CRM
  manages banner text/links/placement/scheduling (noted in the UI).
- **Write-path browser depth:** module screens were render-verified and the login/product-modal
  interactions driven; deep write flows (receive stock, verify bank payment, publish preset)
  are covered by the backend test suite but were not each driven end-to-end in the browser.
- Bundle is a single ~915 kB chunk (Recharts included); acceptable for an internal CRM,
  code-splitting is a Phase 6/7 optimisation candidate.
- Live Khalti/eSewa sandbox E2E remains **BLOCKED** on merchant credentials (unchanged).

---

### Phase 6 verification — QA, security, accessibility, performance (executed 2026-12-17)

Playwright + Chromium installed in `frontend/crm`; the suite launches its own isolated backend
(`:8001`, fresh seeded SQLite, `PAYMENTS_TEST_MODE=True`, known webhook secret) so the running
dev server and its data are untouched. Frontend served by the repo static server on `:8080`.

| # | Check | Command | Result | Status |
|---|---|---|---|---|
| P6-1 | Playwright E2E suite (matrix 1–25 + security + a11y) | `cd frontend/crm && npm run test:e2e` | **27 passed** in 41.7s, run repeatedly after fixes | **PASS** |
| P6-2 | Responsive matrix (320/375/768/1024/1440) | E2E #25 | Storefront home/products/login and CRM login/dashboard: no horizontal overflow at any width. Found+fixed: hero grid `1fr` min-content overflow, header search width, CRM Material Symbols font missing, long dashboard-alert text not wrapping | **PASS** |
| P6-3 | Accessibility (axe-core WCAG 2 A/AA) | E2E axe test + ad-hoc scans of all CRM modules | Zero serious/critical violations on storefront home/products/login, CRM login/dashboard/products (full-module ad-hoc scan also clean). Fixed contrast issues: orange text/buttons, muted text, stock badges, footer-on-dark text, CRM neutral text | **PASS** |
| P6-4 | Security review (targeted, executed) | E2E security tests, `check --deploy`, secret grep | Public catalogue exposes no `cost_price`/`supplier`; customer gets 403 on `/crm/products/`; duplicate signed webhook is idempotent and commits stock once; stored-XSS product name renders as escaped text (no `<img>`, no execution); no real provider secrets in tracked files (test fixtures only). `check --deploy` (with production env + strong key): 2 warnings, both accepted by design — HSTS include-subdomains/preload are opt-in (`SECURE_HSTS_INCLUDE_SUBDOMAINS=false`, `SECURE_HSTS_PRELOAD=false`) because preload is irreversible. CSRF/upload/throttle/IDOR checks remain covered by the backend suite (SEC-04/15/17/19/20/22) | **PASS** (2 documented HSTS warnings) |
| P6-5 | Performance / query audit | curl timing on dev server; code audit | Key endpoints 4–17 ms on local dev data (`/storefront/` 4 ms, products 17 ms, CRM dashboard 12 ms, inventory 5 ms, orders 10 ms); 51 `select_related`/`prefetch_related` usages; DRF pagination on list endpoints; storefront/CRM images lazy-loaded where lists render them. CRM JS bundle is a single ~915 kB chunk (250 kB gzip) — code-splitting is a documented optimisation, not a blocker for an internal tool | **PASS** (bundle advisory noted) |
| P6-6 | Production build / static assets | `npm run build`; `manage.py check`; `collectstatic --noinput` | CRM build clean (`frontend/admin/`); Django check clean, no migration drift; 161 static files collected | **PASS** |

**Honest gaps after Phase 6:**
- Live Khalti/eSewa sandbox E2E still **BLOCKED** on merchant credentials; provider HTTP shapes are
  mocked in tests. No live-PostgreSQL concurrency test (SQLite only).
- No external penetration test; the security review is targeted and automated, backed by the
  backend suite. HSTS subdomain/preload remain deliberately off by default.
- No component/unit test runner for the frontend (Playwright E2E covers the flows); CRM bundle
  code-splitting and image optimisation remain Phase 7 opportunities.

*Resolved in the post-delivery hardening pass below (2026-12-27): OpenAPI schema, frontend
unit tests, keyboard/axe expansion, CRM code-splitting, PostgreSQL 16 concurrency + full suite.
Live payment sandbox E2E, external pentest and manual screen-reader audit remain open.*

---

### Post-delivery hardening verification — executed 2026-12-27

Follow-up pass on the remaining/blocked items and the working-tree changes (phone validator
relaxation, responsive CSS polish, banner artwork upload UI, CRM KPI cards, filter drawer).
All commands below were executed against the repository as committed in this pass.

| # | Check | Command / evidence | Result | Status |
|---|---|---|---|---|
| P8-1 | Phone validator alignment + migration | `manage.py makemigrations --check --dry-run`; full suites | Backend `validate_phone_number` and storefront `utils.js` accept **7–15 digits with optional `+` country code** (separators stripped); migration `0007_alter_user_phone`; no drift; validator/auth tests pass. Customer email remains Google-only; staff emails unrestricted | **PASS** |
| P8-2 | OpenAPI schema generation | `manage.py generate_api_schema`; `openapi-spec-validator`; `manage.py test store.tests.test_openapi_schema` | `docs/openapi.yaml` is OpenAPI 3.0.3: **143 paths, 248 operations, 192 schemas**, JWT `jwtAuth` scheme; validated valid OpenAPI 3. Live `GET /api/schema/` is staff-only (anonymous 401, customer 403, staff YAML). **5/5 tests pass**. Non-fatal `drf-spectacular` warnings / generic `object` responses documented | **PASS** (caveat noted) |
| P8-3 | CRM bundle code-splitting | `cd frontend/crm && npm run build`; E2E | Route-level `React.lazy` + `Suspense` for Login, Layout and all 12 modules. Entry chunk **~91 kB gzip** (was 250 kB gzip single 915 kB bundle); Dashboard + Recharts loads lazily after login (~127 kB gzip). Rebuilt `frontend/admin/` committed | **PASS** |
| P8-4 | Frontend unit tests | `cd frontend && npm test` (Node built-in runner) | **16/16 pass** in `frontend/tests/{utils,api}.test.mjs`: HTML/URL escaping, safe links, formatting, product display helpers, Google-only email, 7–15 digit phone, password policy, API error envelope, session storage, single-flight JWT refresh across concurrent 401s, failed-refresh session clearing | **PASS** |
| P8-5 | Keyboard accessibility | `npx playwright test e2e/accessibility.spec.ts` | Skip link on every storefront page and CRM (hidden until focused, first tab stop, Enter moves focus to `<main id="main-content">`); visible `:focus-visible` ring; Escape closes storefront mobile menu, products filter drawer and CRM mobile drawer, restoring focus to the trigger | **PASS** |
| P8-6 | Expanded axe WCAG 2 A/AA audit | same spec | Zero serious/critical violations on all storefront flows (home, products, product detail, login, register, reset password, order confirmation, my orders, wishlist, cart, checkout, profile) and **all 12 CRM modules**. Found + fixed: star rating `aria-label` on plain span → `role="img"`; my-orders filter tablist misuse → `role="group"` + `aria-pressed`; orange-on-light contrast in product detail (active tab, context badge, sale badge), order confirmation (step label, dispatch badge), cart/checkout (step indicator, SKU pill, free-delivery text) | **PASS** |
| P8-7 | PostgreSQL 16.15 concurrency tests | `DATABASE_URL=postgres://... manage.py test store.tests.test_concurrency` | **3/3 pass** (real threads + separate DB connections): (1) 5 concurrent last-unit order creations → exactly 1 succeeds, 4 `INSUFFICIENT_STOCK`, stock stays 1, 1 active reservation; (2) 8 concurrent direct `reserve_stock` → 1 wins, active qty 1; (3) 5 concurrent duplicate signed test webhooks → 1 non-idempotent finalize, order confirmed/paid once, stock 0, 1 outgoing movement, 1 verified attempt, 2 status-history rows | **PASS** |
| P8-8 | Full backend suite on PostgreSQL 16.15 | `DATABASE_URL=postgres://... manage.py test store` | **286/286 pass** in 247.2s. Caught a production-only bug: `expire_order_payment` used `Order.objects.select_for_update().select_related('payment', 'user')` → PostgreSQL error `FOR UPDATE cannot be applied to the nullable side of an outer join`. Fixed by locking the payment row then the order (same lock order as `apply_verification`, avoiding deadlocks) | **PASS** (bug found + fixed) |
| P8-9 | Full Playwright E2E regression | `cd frontend/crm && npm run test:e2e` | **32/32 pass** (~60s): matrix 1–25, security/responsive, new keyboard + expanded axe tests, CRM Marketing banner artwork upload test | **PASS** |
| P8-10 | SQLite backend suite regression | `manage.py test store` | **283 passed, 3 skipped** (PostgreSQL-only concurrency tests skipped by design on SQLite); no failures | **PASS** |

**Honest gaps after post-delivery hardening:**
- Live Khalti/eSewa sandbox E2E still **BLOCKED** (no merchant credentials; sandbox hosts
  unreachable from this network).
- No external penetration test and no manual screen-reader (VoiceOver/NVDA) audit recorded;
  automated keyboard/focus/ARIA and axe checks pass.
- `drf-spectacular` emits non-fatal warnings and a few generic `object` response schemas.
- No React component test runner; storefront/API logic has Node unit tests and all UI flows have
  Playwright coverage. Image optimisation/CDN remains an optional deployment follow-up.

---

### eSewa QR payment integration — executed 2026-12-27

Supplied eSewa personal QR (`Sameer Ahmad` · `9805927375`) integrated as a manual-verification
fallback when ePay v2 gateway credentials (`ESEWA_PRODUCT_CODE` + `ESEWA_SECRET_KEY`) are absent.
Asset copied to `frontend/assets/img/payments/esewa-qr.jpeg` (SHA-256 matches source). When
gateway credentials exist, the signed ePay flow takes precedence automatically.

| # | Check | Command / evidence | Result | Status |
|---|---|---|---|---|
| P9-1 | QR asset + env config | `frontend/assets/img/payments/esewa-qr.jpeg`; `settings.py`; `.env.example` | Supplied 911×1416 JPEG committed (same SHA-256); `ESEWA_QR_ENABLED` (default true), `ESEWA_QR_IMAGE_URL`, `ESEWA_QR_ACCOUNT_NAME`, `ESEWA_QR_PHONE`. `esewa_config()` keeps gateway `configured` separate from QR availability; gateway takes precedence | **PASS** |
| P9-2 | Backend QR provider + manual verification | `manage.py test store.tests.test_payments_phase3` (60 tests) | 7 new QR tests: methods expose mode `qr` + public QR details without secrets; gateway precedence; QR initiate returns `instructions` with amount/order number/account/image, `redirect_url`/`fields` null, payment stays `pending`, attempt `instructions_issued`, no HTTP call; customer `/payments/verify/` → `400 PAYMENT_NOT_VERIFIABLE`; Finance manual verify role-restricted (accountant/owner only), idempotent, duplicate reference rejected, default ref `ESEWA-QR-<order>`, order confirmed/stock committed once/attempt success/audit logged; gateway eSewa and QR orders without issued instructions → `400 MANUAL_VERIFY_NOT_ALLOWED`; reconcile skips QR; expiry cancels + releases reservation; QR disabled without gateway → `400 PAYMENT_PROVIDER_UNAVAILABLE`; QR payment initiated before a gateway config switch remains manually verifiable while genuine gateway eSewa remains forbidden | **PASS** |
| P9-3 | Storefront QR display | Playwright `e2e/esewa-qr.spec.ts` | Checkout eSewa selection shows QR preview (image loaded, `naturalWidth > 0`, `Sameer Ahmad`); review explains QR step; placing order lands on `order-confirmation.html?...&payment=esewa_qr`; confirmation shows QR image, exact `NPR` total, order number, "Payment pending" status, instruction banner, Refresh status button; paid state shows "Paid with eSewa", payment reference, and no QR | **PASS** |
| P9-4 | CRM Finance + Settings | Playwright `e2e/esewa-qr.spec.ts`; rebuilt `frontend/admin/` | `CRMPaymentSerializer.manual_verifiable` drives "Verify eSewa QR" action/modal (reference field, audited confirmation) in Finance; Reconcile only shown for gateway/online methods. Settings exposes gateway + QR availability chips/credential hints without leaking secrets | **PASS** |
| P9-5 | Full regression after QR integration | SQLite + PostgreSQL 16.15 backend suites; Node unit tests; OpenAPI validator; full Playwright | SQLite backend **292 pass + 3 PG-only skipped** (295 tests, 247.6s); PostgreSQL 16.15 **295/295 pass** (250.0s); Node **16/16**; `docs/openapi.yaml` valid (143 paths / 248 operations / 192 schemas; 5/5 schema tests); Playwright **33/33 pass** (1.3m); `manage.py check` clean; `makemigrations --check` no changes; CRM build clean; lint warnings only | **PASS** |

**Honest limits for this feature:** QR payments are confirmed by a finance staff member in the
CRM after checking the eSewa account — they are not automatically reconciled by eSewa (that
requires ePay v2 gateway credentials). Replacing the QR image or recipient details is done via
env + the static asset. Live Khalti/eSewa gateway sandbox E2E remains **BLOCKED** (see above).

---

## 3. End-to-end test matrix (brief §11, tests 1–25)

**Overall status: PASS for tests 1–25 (Playwright, 2026-12-17; re-run 2026-12-27).** The
committed suite is `frontend/crm/e2e/*.spec.ts` (run with `cd frontend/crm && npm run test:e2e`):
**33 tests, all passing** against an isolated freshly-seeded SQLite backend on `:8001` with the
**test-mode** payment provider enabled (no live keys) and the static frontend on `:8080`.
Tests 9, 10 and the payment parts of 24 use the signed test-mode provider/webhook, not live
Khalti/eSewa sandbox credentials, so the live-provider variants remain **BLOCKED** (see Phase
3/6 notes). The registration/login, catalogue, cart, checkout, CRM, inventory and responsive
flows are the real UI against the real API. The 33 tests are the 27 tests covering matrix 1–25
plus security/accessibility, the 4 keyboard/expanded-axe tests in
`e2e/accessibility.spec.ts`, 1 marketing banner-artwork upload test, and 1 eSewa QR fallback
test in `e2e/esewa-qr.spec.ts` (storefront QR display + Finance manual confirmation).

| # | E2E Test | Phase required | Status |
|---|---|---|---|
| 1 | Customer registration and login | 1, 4 | **PASS** (E2E #1) |
| 2 | Browse products | 2, 4 | **PASS** (E2E #2) |
| 3 | Search and filter products | 2, 4 | **PASS** (E2E #3) |
| 4 | Open product details | 2, 4 | **PASS** (E2E #4) |
| 5 | Add a product to cart | 2, 4 | **PASS** (E2E #5) |
| 6 | Change quantity | 2, 4 | **PASS** (E2E #6) |
| 7 | Remove an item | 2, 4 | **PASS** (E2E #7) |
| 8 | Complete checkout | 2, 3, 4 | **PASS** (E2E #8, COD) |
| 9 | Execute a sandbox payment | 3 | **PASS** (E2E #9, test-mode wallet); live Khalti/eSewa sandbox **BLOCKED** (no credentials) |
| 10 | Verify payment on the backend | 3 | **PASS** (E2E #10, signed test-mode webhook); live provider verification **BLOCKED** |
| 11 | Verify order confirmation | 2, 4 | **PASS** (E2E #11) |
| 12 | Verify customer order history | 2, 4 | **PASS** (E2E #12) |
| 13 | Verify inventory reservation and final stock | 2, 3 | **PASS** (E2E #13: reservation held while pending, released on cancel) |
| 14 | Login as CRM administrator | 1, 5 | **PASS** (E2E #14) |
| 15 | Create a new product | 2, 5 | **PASS** (E2E #15) |
| 16 | Upload product images | 2, 5 | **PASS** (E2E #16) |
| 17 | Customize a product card | 2, 5 | **PASS** (E2E #17–19) |
| 18 | Publish its configuration | 2, 5 | **PASS** (E2E #17–19: saved override is the published config) |
| 19 | Confirm storefront reflects the change | 4, 5 | **PASS** (E2E #17–19: storefront card renders the saved border radius) |
| 20 | Update inventory | 2, 5 | **PASS** (E2E #20: on-hand 5 → 7 + ledger entry) |
| 21 | Change order status | 2, 5 | **PASS** (E2E #21: pending → confirmed, customer API agrees) |
| 22 | Verify reports and dashboard values | 2, 5 | **PASS** (E2E #22: KPI matches `/crm/dashboard/`, charts + alerts render) |
| 23 | Verify unauthorized users cannot access CRM | 1, 2, 5 | **PASS** (E2E #23: customer API 403, browser lands on CRM login with no sidebar) |
| 24 | Verify payment failure, cancellation, duplicate callbacks | 3 | **PASS** (E2E #24: failed/cancelled server states, duplicate signed webhook idempotent, stock committed once); live provider sandbox **BLOCKED** |
| 25 | Verify responsive layouts | 4, 5, 6 | **PASS** (E2E #25: 320/375/768/1024/1440, no horizontal overflow) |

---

## 4. Responsive testing report

**Status: PASS (executed).** Playwright E2E #25 checks widths **320, 375, 768, 1024 and 1440**
(1280+ is covered by the 1440 desktop layout; the CRM sidebar breakpoint is 1024) on the
storefront home, products and login pages and on the CRM login and dashboard. It asserts no
horizontal page overflow (`scrollWidth <= innerWidth + 1`) after web fonts load, and that the
storefront mobile menu toggle / CRM drawer button appear below their breakpoints.

Fixes made from these checks: hero grid tracks now use `minmax(0, 1fr)` (min-content was forcing
316px+ inside a 288px container), header search bar/input can shrink, Material Symbols is loaded
in the CRM, and long dashboard alert text wraps instead of pushing a "Stock" link off-screen.

---

## 5. Automated frontend tests

| Area | Status | Notes |
|---|---|---|
| Storefront unit tests (Node built-in runner) | **PASS** | **16/16** via `cd frontend && npm test`: `frontend/tests/{utils,api}.test.mjs` cover HTML/URL escaping, product display helpers, Google-only email, 7–15 digit phone validation, password policy, API error envelope, session storage and single-flight JWT refresh on concurrent 401s |
| React component tests | NOT RUN | No React component test runner (Vitest/Jest) is set up; Playwright E2E covers every CRM module and flow, and API client logic has Node unit tests |
| API client / E2E flows | **PASS** | **33** Playwright tests: `frontend/crm/e2e/{storefront,crm,payments,responsive,accessibility,esewa-qr}.spec.ts` (re-run 2026-12-27) |
| Form validation tests | **PASS** (unit) | Gmail-only customer registration and 7–15 digit phone validation (optional `+` country code) are enforced client- and server-side; Node unit tests cover the valid/invalid branches; backend `test_validators`/`test_auth` cover the server |
| Cart interaction tests | **PASS** | E2E #5–#7 (add, quantity change, remove) against the server cart |
| Product card config tests | **PASS** | E2E #17–#19 (CRM customize/save → storefront renders) + backend `card_config` tests |
| Keyboard & accessibility tests | **PASS** | E2E keyboard tests for skip links, focus indicators, mobile menu/drawer/filter-drawer Escape + focus return; axe WCAG A/AA scans on all storefront flows and all 12 CRM modules (zero serious/critical) |
| Loading/error state tests | **PARTIAL** | Error/empty states render in normal flows and were scanned by axe; injected failure scenarios are not systematically E2E-tested |

---

## 6. Security findings (baseline)

| ID | Severity | Finding | Evidence | Status |
|---|---|---|---|---|
| SEC-01 | High | Public product list exposes `cost_price` and supplier contact (email/phone) | Phase 1: public serializers no longer include them; test `test_product_list_never_leaks_cost_or_supplier`; live probes L3/L4 | **FIXED** (admin serializers Phase 2) |
| SEC-02 | High | `/auth/me/` allows anonymous access and crashes 500 | Phase 1: `MeView` requires auth; tests `test_me_requires_authentication_not_500`; live probe L6 | **FIXED** |
| SEC-03 | High | Storefront auth is mock: any valid-format Google email + any password logs in | Phase 4: login/register call the backend (`/auth/login/`, `/auth/register/`), Gmail-only registration enforced server-side, password change/reset endpoints added and tested; mock auth removed. Browser-verified UI registration + staff login | **FIXED** |
| SEC-04 | Medium | No rate limiting / throttling on auth or public endpoints | Phase 1: `ScopedRateThrottle` scopes + 429 test; live throttle test executed | **FIXED** (payment-callback scope used in Phase 3) |
| SEC-05 | Medium | JWT stored in `localStorage` (XSS exfiltration risk); no refresh rotation/blacklist | Phase 1: refresh rotation + blacklist + logout endpoint added and tested; `api.js` still uses `localStorage` until Phase 4 | **PARTIAL** |
| SEC-06 | Medium | Order totals/stock/cart are trusted from client-side localStorage in the active flow | Phase 4: cart/checkout/orders/wishlist are server-backed (`/cart/`, `/orders/quote/`, `/orders/`, `/wishlist/`); browser display values come from API responses only (delivery/VAT shown as "calculated at checkout" until the server quote returns). Remaining client storage: JWT session + recently-viewed history | **FIXED** |
| SEC-07 | Medium | `DEBUG` defaults to `True`; SQLite hardcoded in settings | Phase 1: `DEBUG` defaults to `False` when unset; `DATABASE_URL` env-driven (SQLite fallback) | **FIXED** |
| SEC-08 | Medium | Client `NotificationViewSet` is a writable ModelViewSet (customers can create/delete) | Phase 1: read-only with `read/` + `mark_all_read/`; test `test_notifications_read_only` asserts DELETE → 405 | **FIXED** |
| SEC-09 | Low | `cart.html` was viewable logged out (fixed Phase 0) | `cart.html` | FIXED |
| SEC-10 | Low | No audit log, no structured logging | Phase 1: LOGGING configured; `AuditLog` model added. Phase 2: `AuditMixin` + explicit audit entries write field names only (no values) for CRM mutations (staff, products, categories, inventory adjust, transfers, POs, orders/status, returns, refunds, CMS, settings, card publish, review moderation) — tests assert entries; no global middleware and logging still not JSON-structured | **PARTIAL** |
| SEC-15 | Medium | Multipart uploads could unintentionally create inactive banners/categories/brands (DRF omits-checkbox→False) | Fixed in Phase 2: explicit `default=True` serializers; regression-tested in banner create/public visibility test | **FIXED** |
| SEC-16 | Info | CRM `cost_price` exposure to support/sales-manager roles | Phase 2: hidden in `CRMProductSerializer.to_representation` for `support` and `sales_manager`; tests + live CRM probe executed | **FIXED** |
| SEC-17 | Info | Invoice HTML XSS via customer/product fields | Phase 2: `invoices.py` escapes all dynamic values with `django.utils.html.escape`; tested with `<script>` payloads; owner/staff scoping returns 404 cross-user | **FIXED** |
| SEC-18 | Info | Payment credentials leakage via settings endpoint | Phase 2: `/crm/settings/` returns only boolean `*_configured` flags derived from env, never values; live probe + test assert keys/types. Phase 3: booleans now reflect `payments` config helpers; payload sanitizer strips secret-like keys from attempt logs | **FIXED** |
| SEC-19 | High | Client-side redirect/query could forge a paid status | Phase 3: callbacks only use references to locate attempts; success requires server-side lookup/status verification plus amount/currency/order-reference checks; test-mode redirect before signed webhook stays pending; forged query params ignored — tested | **FIXED** |
| SEC-20 | High | Payment webhook forgery / CSRF | Phase 3: test webhook verifies HMAC-SHA256 signature before parsing (`INVALID_SIGNATURE` 401); eSewa callback verifies HMAC signature before calling status API; callbacks/webhook have no session auth, are `csrf_exempt`, and are rate-limited via `payment` throttle scope — tested incl. `Client(enforce_csrf_checks=True)` | **FIXED** |
| SEC-21 | Medium | Test-mode provider accidentally enabled in production | Phase 3: `PAYMENTS_TEST_MODE` defaults to false; settings raises `ValueError` when true with `ENVIRONMENT=production`; when off, test endpoints return 404 and provider shows unavailable — tested at runtime for off-state (module-import guard not unit-tested) | **MITIGATED** |
| SEC-22 | Medium | Duplicate provider transaction reference / replayed callback | Phase 3: `Payment.provider_reference` unique + service duplicate check (`DUPLICATE_PROVIDER_REFERENCE`); duplicate callbacks/webhooks return existing state idempotently without double stock commit — tested | **FIXED** |
| SEC-11 | Info | `.env`, `db.sqlite3`, `.logs/`, `venv/` correctly ignored and untracked | B6 | OK |
| SEC-12 | Info | `SECRET_KEY` required from environment (no hardcoded default) | `settings.py:9-11` | OK |
| SEC-13 | Info | `?next=` redirect restricted to same-site `*.html` destinations | `auth-guard.js:30-43`; earlier Chrome probes | OK |
| SEC-14 | Info | ORM used throughout (no raw SQL string interpolation observed) | Re-checked new services/views: ORM only | OK |

---

## 7. Existing functionality verified still working after Phase 0 edits

- All 10 storefront pages return HTTP 200 when served from `frontend/`.
- All 10 inline module scripts parse cleanly.
- All 9 shared JS modules parse cleanly.
- 11 existing backend tests still pass; no migration drift introduced.
- Login page tab switching, validation messages, and `?next=` notice still work (re-probed).

---

## 8. Next QA actions (post-hardening status)

Completed and executed (details in the post-delivery section above):
1. Phase 7 documentation/runbook delivered and kept current.
2. Machine-readable OpenAPI schema generated (`docs/openapi.yaml`), staff-only `/api/schema/`,
   5 schema tests passing.
3. Frontend unit tests added (Node built-in runner, 16 passing).
4. CRM bundle code-split then rebuilt (`frontend/admin/`); entry chunk ~91 kB gzip.
5. Live PostgreSQL 16.15 full suite run (now **295/295 passing** after QR tests) and concurrency
   tests added (last-unit oversell, direct reservations, concurrent duplicate webhooks).
6. Keyboard accessibility + Escape/focus-return implemented and E2E-tested; axe WCAG A/AA scans
   expanded to every storefront flow and all 12 CRM modules; banner artwork upload E2E added.
7. `QA_REPORT.md` QA snapshot updated; E2E suite **33/33** passing.
8. eSewa QR fallback integrated end-to-end (storefront preview/confirmation + Finance manual
   verification + Settings credential status + 7 backend tests + 1 E2E flow).

Remaining open items:
1. **BLOCKED:** obtain Khalti/eSewa merchant sandbox credentials (and network access to the
   sandbox hosts) and execute live sandbox E2E (initiate, callback, reconcile, refund).
2. Manual screen-reader audit (VoiceOver/NVDA) and an external penetration test have not been
   executed.
3. Optional: configure a React component test runner, reduce `drf-spectacular` warnings /
   generic schemas, and add CDN/image-optimisation work for production.

---

## 9. Final status summary

| Area | Result |
|---|---|
| Backend test suite (SQLite) | **292 pass + 3 skipped** (295 tests; skips are PostgreSQL-only concurrency tests) |
| Backend test suite (PostgreSQL 16.15) | **295/295 PASS** in 250.0s (includes 3 real concurrency tests) |
| Playwright E2E (matrix 1–25 + security + a11y + eSewa QR) | **33/33 PASS** (`frontend/crm`, isolated test-mode backend) |
| Frontend unit tests (Node) | **16/16 PASS** (`cd frontend && npm test`) |
| OpenAPI schema | **PASS** — `docs/openapi.yaml` 143 paths / 248 ops / 192 schemas, validated; 5/5 schema tests |
| eSewa QR fallback payment | **PASS** — QR preview at checkout, order-confirmation instructions, Finance manual verification (role-restricted/audited/idempotent); gateway takes precedence when configured |
| Responsive matrix 320–1440 | **PASS** (storefront + CRM) |
| Accessibility (axe WCAG A/AA + keyboard E2E) | **PASS** on all storefront flows + all 12 CRM modules (zero serious/critical); no manual screen-reader audit |
| CRM production build | Clean; route-level code splitting (entry ~91 kB gzip); `frontend/admin/` committed |
| CRUD/storefront UX follow-ups | Banner artwork upload UI + E2E, responsive polish, CRM KPI cards, filter drawer Escape PASS |
| Deployment check | Clean except HSTS subdomain/preload, intentionally opt-in |
| CRM browser routes | All 12 modules render; full browser sweep 16/16 PASS |
| Phone validation | Aligned client/server: 7–15 digits with optional `+` country code (migration `0007`) |

**Remaining blockers / honest limits**
- Live Khalti/eSewa sandbox E2E: **BLOCKED** on merchant credentials (and sandbox hosts were
  unreachable from this network); test-mode E2E is PASS. The eSewa QR fallback works without
  gateway credentials but relies on finance staff confirming receipt manually.
- No external penetration test or manual screen-reader (VoiceOver/NVDA) audit recorded.
- `drf-spectacular` non-fatal warnings / some generic `object` response schemas.
- No automated React component test runner; optional image optimisation/CDN remains a
  production follow-up.
