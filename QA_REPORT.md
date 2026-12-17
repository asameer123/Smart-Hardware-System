# Smart Hardware System — QA Report

**Report date:** 2026-12-17
**Scope:** Baseline (Phase 0) verification of the current repository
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

---

## 3. End-to-end test matrix (brief §11, tests 1–25)

**Overall status: NOT RUN / BLOCKED.** Playwright is not installed, the storefront is not wired
to the backend, CRM does not exist, and payment providers are not implemented. These must be
executed and recorded in later phases before the related acceptance criteria can be PASS.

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
| 14 | Login as CRM administrator | 1, 5 | **BLOCKED** (no CRM, no staff roles) |
| 15 | Create a new product | 2, 5 | **BLOCKED** (no CRM API/UI) |
| 16 | Upload product images | 2, 5 | **BLOCKED** (no image model/upload) |
| 17 | Customize a product card | 2, 5 | **BLOCKED** (no card config model/UI) |
| 18 | Publish its configuration | 2, 5 | **BLOCKED** |
| 19 | Confirm storefront reflects the change | 4, 5 | **BLOCKED** |
| 20 | Update inventory | 2, 5 | **BLOCKED** (no inventory ledger API/UI) |
| 21 | Change order status | 2, 5 | **BLOCKED** (no CRM status endpoint) |
| 22 | Verify reports and dashboard values | 2, 5 | **BLOCKED** (no analytics endpoints) |
| 23 | Verify unauthorized users cannot access CRM | 1, 2, 5 | **BLOCKED** (no CRM permissions) |
| 24 | Verify payment failure, cancellation, duplicate callbacks | 3 | **BLOCKED** (no payment architecture) |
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
| SEC-01 | High | Public product list exposes `cost_price` and supplier contact (email/phone) | `serializers.py:21-38`; probe A2 | OPEN |
| SEC-02 | High | `/auth/me/` allows anonymous access and crashes 500 | `views.py:21-22,42-45`; probe A7 | OPEN |
| SEC-03 | High | Storefront auth is mock: any valid-format Google email + any password logs in | `login.html:247-278` | OPEN |
| SEC-04 | Medium | No rate limiting / throttling on auth or public endpoints | `settings.py:87-105` | OPEN |
| SEC-05 | Medium | JWT stored in `localStorage` (XSS exfiltration risk); no refresh rotation/blacklist | `api.js:64-76`; `settings.py:97-100` | OPEN |
| SEC-06 | Medium | Order totals/stock/cart are trusted from client-side localStorage in the active flow | `cart.js`, `api.js:240-268`, `checkout.html` | OPEN |
| SEC-07 | Medium | `DEBUG` defaults to `True`; SQLite hardcoded in settings | `settings.py:13,60-65` | OPEN |
| SEC-08 | Medium | Client `NotificationViewSet` is a writable ModelViewSet (customers can create/delete) | `views.py:332-342` | OPEN |
| SEC-09 | Low | `cart.html` was viewable logged out (fixed Phase 0) | `cart.html` | FIXED |
| SEC-10 | Low | No audit log, no structured logging | — | OPEN |
| SEC-11 | Info | `.env`, `db.sqlite3`, `.logs/`, `venv/` correctly ignored and untracked | B6 | OK |
| SEC-12 | Info | `SECRET_KEY` required from environment (no hardcoded default) | `settings.py:9-11` | OK |
| SEC-13 | Info | `?next=` redirect restricted to same-site `*.html` destinations | `auth-guard.js:30-43`; earlier Chrome probes | OK |
| SEC-14 | Info | ORM used throughout (no raw SQL string interpolation observed) | backend code review | OK (recheck after new code) |

---

## 7. Existing functionality verified still working after Phase 0 edits

- All 10 storefront pages return HTTP 200 when served from `frontend/`.
- All 10 inline module scripts parse cleanly.
- All 9 shared JS modules parse cleanly.
- 11 existing backend tests still pass; no migration drift introduced.
- Login page tab switching, validation messages, and `?next=` notice still work (re-probed).

---

## 8. Next QA actions (Phase 1)

1. Add pytest or keep Django test runner; write model/serializer/auth/permission/pricing/inventory/order tests.
2. Add a tiny `npm` workspace for CRM + Playwright in Phase 5/6; install Chromium.
3. Add test-mode payment provider and callback/idempotency tests.
4. Add query-count tests to prevent N+1.
5. Re-run full suite after each phase and update this report with actual outputs.
