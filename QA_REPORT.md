# Smart Hardware System — QA Report

**Report date:** 2026-12-17
**Scope:** Baseline (Phase 0), Phase 1, Phase 2 and Phase 3 verification of the backend and repository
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
- Validators (Google email, Nepali phone normalization/landline/mobile, password strength)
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
- **Not executed — OpenAPI schema:** `docs/api-spec.md` is accurate, but no machine-readable OpenAPI/`drf-spectacular` schema exists.
- **Not executed — live PostgreSQL / true concurrency:** all 209 tests ran on SQLite; row locks are tested sequentially only.
- **Blocked — payment providers:** no Khalti/eSewa credentials or provider integration yet (Phase 3 test-mode provider planned).
- **Blocked — Playwright/E2E 1–25:** no `package.json`/Playwright; storefront remains mock/localStorage (Phase 4) and CRM UI does not exist (Phase 5).
- **Not executed — frontend unit tests:** no JS test runner installed.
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

## 3. End-to-end test matrix (brief §11, tests 1–25)

**Overall status: NOT RUN / BLOCKED.** Playwright is not installed, the storefront is not wired
to the backend, the React CRM UI does not exist, and payment providers are not implemented.
These must be executed and recorded in later phases before the related acceptance criteria can be
PASS. Phases 1–2 delivered backend models/services/APIs and passing backend API tests for the
prerequisites (stock reservation, image upload endpoint, card-config API + resolution, CRM
permissions, inventory/order/analytics endpoints), but **none of these end-to-end browser flows
have been executed**. The matrix below is unchanged in status; notes show which *backend*
prerequisite now exists.

| # | E2E Test | Phase required | Status |
|---|---|---|---|
| 1 | Customer registration and login | 1, 4 | NOT RUN |
| 2 | Browse products | 2, 4 | NOT RUN |
| 3 | Search and filter products | 2, 4 | NOT RUN |
| 4 | Open product details | 2, 4 | NOT RUN |
| 5 | Add a product to cart | 2, 4 | NOT RUN |
| 6 | Change quantity | 2, 4 | NOT RUN |
| 7 | Remove an item | 2, 4 | NOT RUN |
| 8 | Complete checkout | 2, 3, 4 | NOT RUN |
| 9 | Execute a sandbox payment | 3 | **BLOCKED** (no provider integration; no credentials) |
| 10 | Verify payment on the backend | 3 | **BLOCKED** (no provider integration) |
| 11 | Verify order confirmation | 2, 4 | NOT RUN |
| 12 | Verify customer order history | 2, 4 | NOT RUN |
| 13 | Verify inventory reservation and final stock | 2, 3 | NOT RUN |
| 14 | Login as CRM administrator | 1, 5 | **BLOCKED** (staff auth/roles API exists; CRM UI not built) |
| 15 | Create a new product | 2, 5 | **BLOCKED** (CRM product API tested; CRM UI not built) |
| 16 | Upload product images | 2, 5 | **BLOCKED** (upload API validated & tested; CRM UI not built) |
| 17 | Customize a product card | 2, 5 | **BLOCKED** (card-settings/card-config API tested; CRM UI not built) |
| 18 | Publish its configuration | 2, 5 | **BLOCKED** (publish API tested; CRM UI not built) |
| 19 | Confirm storefront reflects the change | 4, 5 | **BLOCKED** (public detail resolves `card_config` in API tests; storefront still mock, CRM UI not built) |
| 20 | Update inventory | 2, 5 | **BLOCKED** (inventory adjust/ledger API tested; CRM UI not built) |
| 21 | Change order status | 2, 5 | **BLOCKED** (status transition API tested; CRM UI not built) |
| 22 | Verify reports and dashboard values | 2, 5 | **BLOCKED** (dashboard/analytics APIs tested with real aggregates; CRM UI not built) |
| 23 | Verify unauthorized users cannot access CRM | 1, 2, 5 | **BLOCKED** (36-endpoint × role matrix API tests pass; browser-level check needs CRM UI) |
| 24 | Verify payment failure, cancellation, duplicate callbacks | 3 | **BLOCKED** for browser E2E (no storefront/CRM UI); backend API behavior is executed in 51 payment tests with mocked providers and test-mode provider. Live provider sandbox E2E **BLOCKED** (no credentials) |
| 25 | Verify responsive layouts | 4, 5, 6 | NOT RUN |

---

## 4. Responsive testing report

**Status: NOT RUN.** The storefront has responsive CSS media queries, and the login page was
previously probed at 390×844 in an earlier session, but no systematic matrix has been executed
for this audit. CRM does not exist. The matrix (320, 375, 768, 1024, 1280, 1440+) will be run
with Playwright in Phase 6 and recorded here. Do not treat the UI as responsive-verified.

---

## 5. Automated frontend tests

| Area | Status | Notes |
|---|---|---|
| Component tests | BLOCKED | No JS test runner / package.json exists |
| API client tests | BLOCKED | No test runner; `api.js` route mismatches discovered by manual probes |
| Form validation tests | NOT RUN | Validators exist in `utils.js` (tested only indirectly via login browser probe) |
| Cart interaction tests | NOT RUN | localStorage-only |
| Product card config tests | BLOCKED | Feature does not exist |
| Loading/error state tests | NOT RUN | — |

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

## 8. Next QA actions (Phase 6)

Phase 5 items completed and executed: React + TypeScript + Vite CRM scaffolded in
`frontend/crm/` with all 12 modules, production build to `frontend/admin/` clean, backend
277/277 passing, Chrome CDP browser probes 16/16 PASS (one real sidebar role bug found via the
seeded superuser, fixed with an `is_superuser` profile field, and re-verified). See the Phase 5
verification table above.

Next:
1. Phase 6: install Playwright + Chromium and execute E2E tests 1–25 (storefront + CRM),
   responsive matrix 320–1440, accessibility pass, security review and performance checks.
2. Obtain Khalti/eSewa sandbox credentials and execute live sandbox E2E (initiate, callback,
   reconcile, refund) and record results here.
3. Phase 5/6: scaffold React CRM (`frontend/crm` → `frontend/admin`), add npm workspace +
   Playwright/Chromium, execute E2E tests 1–25 and responsive/accessibility checks.
4. Obtain live PostgreSQL instance and add a concurrency test for stock reservations/callbacks.
5. Generate machine-readable OpenAPI schema (or document as explicit non-requirement).
6. Re-run full suite after each phase and update this report with actual outputs.
