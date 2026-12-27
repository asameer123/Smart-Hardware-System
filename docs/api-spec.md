# Smart Hardware System — API Specification (v1)

**Last updated:** 2026-12-27 (post-delivery hardening + eSewa QR fallback: phone rule relaxed to 7–15 digits, OpenAPI schema added, PostgreSQL verified, manual eSewa QR flow)
**Implementation:** Django 4.2 · Django REST Framework 3.16 · SimpleJWT
**Base URL:** `/api/v1`
**Machine-readable schema:** [`docs/openapi.yaml`](openapi.yaml) — OpenAPI 3.0.3, 143 paths, 248 operations, 192 schemas; live YAML at `GET /api/schema/` (staff-only).
**Status:** This document describes the contract **as implemented and tested**: 295 backend tests (all pass on PostgreSQL 16; 292 pass + 3 PG-only skipped on SQLite), 33 Playwright E2E tests and 16 Node unit tests. Live gateway sandbox E2E against real Khalti/eSewa merchant keys has **not** been executed (no credentials available); provider HTTP calls are verified with mocked HTTP in automated tests. The eSewa **QR fallback** is verified end-to-end with finance manual confirmation. See §8 for remaining limits.

---

## 1. Conventions

| Topic | Contract |
|---|---|
| Format | JSON (`Content-Type: application/json`), except file uploads (`multipart/form-data`), CSV exports (`text/csv`), and HTML invoices (`text/html`). |
| Trailing slash | All collection and detail URLs end with `/`. Missing slash on `GET` redirects (APPEND_SLASH); non-GET requests must use the trailing slash. |
| Auth | `Authorization: Bearer <access_token>` (SimpleJWT). Access tokens are short-lived; refresh rotates and blacklists the old refresh token. Deactivated users are rejected immediately. |
| Error envelope | Every handled error is `{"error": {"code": "MACHINE_CODE", "message": "Human readable", "fields": {"field": ["..."]}}}` (`fields` only for validation errors). Codes include `VALIDATION_ERROR`, `UNAUTHENTICATED`, `FORBIDDEN`, `NOT_FOUND`, `METHOD_NOT_ALLOWED`, `THROTTLED`, `EMPTY_CART`, `INSUFFICIENT_STOCK`, `INVALID_STATUS`, `INVALID_IMAGE`, `FILE_REQUIRED`, `INVALID_CSV`, `CATEGORY_IN_USE`, `BRAND_IN_USE`, `CANNOT_MODIFY_SELF`, `REFUND_EXCEEDS`, `INVALID_DATE`, `INVALID_DATE_RANGE`, `INVALID_INTERVAL`, `INVALID_CARD_CONFIG`, etc. |
| Pagination | DRF `PageNumberPagination` on list endpoints (`count`, `next`, `previous`, `results`). `page_size` query param supported (max 100). Public `/categories/` and `/brands/` return plain lists (no pagination). |
| Throttling | `ScopedRateThrottle`: `auth` scope on login/register/refresh, `public` scope on catalog/storefront/reviews/shipping/coupon-validate, `payment` scope on all `/payments/...` endpoints (including public callbacks and webhooks). Returns `429` with `THROTTLED` envelope. |
| Pricing/stock | Server-authoritative. `cost_price`, supplier contact and payment secrets are never returned in public responses. `OrderItem.unit_price` / `unit_cost` are snapshots taken at order creation. |
| Money | Decimal strings with 2 decimal places (e.g. `"1230.00"`), currency NPR. |
| Roles | `User.role` ∈ `customer`, `owner`, `store_admin`, `store_manager`, `product_manager`, `inventory_manager`, `sales_manager`, `support`, `accountant`. Superusers and `owner` bypass CRM role checks. |

---

## 2. Health

| Method | Path | Auth | Notes |
|---|---|---|---|
| GET | `/health` | Public | `{"status": "healthy", "service": "smart-hardware-api"}` |

---

## 3. Authentication & profile

| Method | Path | Auth | Body / Notes |
|---|---|---|---|
| POST | `/api/v1/auth/register/` | Public | `{name, email, phone, password, [password_confirm], [address], [city]}`. Customer registration requires a Gmail/Google address (`@gmail.com` / `@googlemail.com`); staff emails are unrestricted. Phone accepts 7–15 digits with an optional leading `+` country code; spaces, brackets, slashes, dashes, parentheses and dots are stripped before validation (`9812345678`, `+977 98-1234-5678`, `+1 (415) 555-2671`). Creates `CustomerProfile` + activity. Returns `201 {user, access, refresh}`. |
| POST | `/api/v1/auth/login/` | Public | `{email, password}` → `200 {access, refresh, user}`. |
| POST | `/api/v1/auth/refresh/` | Public | `{refresh}` → rotated `{access, refresh}`; old refresh blacklisted. |
| POST | `/api/v1/auth/logout/` | Bearer | `{refresh}` → `205`; blacklists refresh token. |
| GET | `/api/v1/auth/me/` | Bearer | Current user profile incl. `role`, `name`, `phone`, addresses. Anonymous → `401`. |
| PATCH | `/api/v1/auth/me/` | Bearer | Update own profile (`name`, `phone`, `address`, `city`, etc.). Phone validated as 7–15 digits with optional `+` country code (separators stripped). |

---

## 4. Public storefront API

### 4.1 Catalogue

| Method | Path | Notes |
|---|---|---|
| GET | `/api/v1/products/` | Active products. Query params: `search` (name, sku, short description, category, brand), `category` (includes direct child categories), `brand`, `min_price`, `max_price`, `min_rating`, `in_stock=true`, `is_featured`, `is_bestseller`, `ordering` (`price`, `rating`, `review_count`, `created_at`, `name`; prefix `-` to reverse), `page`, `page_size`. Returns summaries with `selling_price`, `discount_percent`, `available_stock`, `stock_status`, `card_config`? (card config is resolved on detail). No `cost_price`/supplier data. |
| GET | `/api/v1/products/{id}/` | Detail: images, variants, specifications, related products, approved `reviews`, `available_stock`, resolved `card_config` (defaults → published global preset → `card_override` → published per-product preset). |
| GET | `/api/v1/categories/` | Plain list of active root categories with nested active `children` (2 levels prefetched) and real `product_count` (active products, annotated — no N+1). |
| GET | `/api/v1/categories/{id}/` | Single category. |
| GET | `/api/v1/brands/` | Plain list of active brands. |
| GET | `/api/v1/brands/{id}/` | Single brand. |
| GET | `/api/v1/products/{product_id}/reviews/` | `200 {count, results:[{id, rating, title, comment, user_name, created_at}]}` — approved reviews only. |
| POST | `/api/v1/products/{product_id}/reviews/` | Bearer. `{rating: 1..5, [title], [comment]}`. Creates or updates the caller's review (one per product/user) and recalculates `Product.rating` / `review_count` from approved reviews. `201` created / `200` updated. Reviews are auto-approved and can be hidden via CRM moderation. |

### 4.2 Wishlist (auth required)

| Method | Path | Notes |
|---|---|---|
| GET | `/api/v1/wishlist/` | Paginated wishlist for the caller; each item includes a public product summary. |
| POST | `/api/v1/wishlist/` | `{product_id}`. Idempotent: `201` when added, `200` if already present; `404` for unknown/inactive product; `400` invalid id. |
| DELETE | `/api/v1/wishlist/item/{product_id}/` | `204` removed; `404 ITEM_NOT_FOUND` if not in wishlist. |

### 4.3 Cart (auth required)

| Method | Path | Notes |
|---|---|---|
| GET | `/api/v1/cart/` | Server cart with merged items, DB prices, `subtotal`, `item_count`, available stock checks. |
| POST | `/api/v1/cart/items/` | `{product_id, quantity}` (strict integer). Validates active product + available stock; merges quantity. |
| PATCH | `/api/v1/cart/items/{product_id}/` | `{quantity}`; quantity `0` removes the item. |
| DELETE | `/api/v1/cart/items/{product_id}/` | Remove line. |
| POST | `/api/v1/cart/clear/` | Empty cart. |

### 4.4 Shipping

| Method | Path | Notes |
|---|---|---|
| GET | `/api/v1/shipping/` | List shipping zones (`name`, `description`, `base_fee`, `per_kg_fee`, `free_above`). |
| POST | `/api/v1/shipping/calculate/` | `{city, subtotal, total_weight_kg?}` → `{zone, fee, is_free, estimated_days, free_above}`. Unknown city falls back to the default zone. |

### 4.5 Coupons & storefront content

| Method | Path | Notes |
|---|---|---|
| POST | `/api/v1/coupons/validate/` | Bearer. `{code}`. Uses the server cart subtotal (non-empty cart required) and validates window/limits/min-purchase inside a transaction **without** consuming usage. Returns `{code, valid, description, discount_type, discount_value, subtotal, discount_amount, message}` or service error (`COUPON_*` codes). |
| GET | `/api/v1/storefront/` | Public CMS/settings content: `business_name`, `logo_url`, brand colours, `currency`, contact fields, `social_links`, `hero`, `navigation`, `footer`, `homepage_sections`, `pages`, `tax_rate`, `free_shipping_threshold`, `payment_methods`, and active, in-window `banners` sorted by `sort_order`. Internals (`notification_templates`, `email_settings`, credentials) are **not** exposed. |

### 4.6 Orders (auth required)

| Method | Path | Notes |
|---|---|---|
| POST | `/api/v1/orders/quote/` | `{city}` or `{shipping_address: {city}}`, optional `coupon_code`. Prices the current cart: `subtotal`, `discount_amount`, `tax` (tax rate on discounted goods only), `delivery_fee`, `total`, `coupon_code`, `shipping:{zone, fee, is_free, estimated_days}`. **No** order is created, no stock reserved, no coupon consumed, cart untouched. |
| POST | `/api/v1/orders/` | `{shipping_address:{full_name, phone, address, city, [landmark]}, payment_method: cod|ewallet|bank|khalti|esewa, [coupon_code], [notes]}`. Creates order atomically: reserves/commits stock per method (COD commits immediately; ewallet/khalti/esewa/bank reserve with 30-minute expiry), snapshots item price + `unit_cost`, consumes coupon, creates `Payment` (pending; COD stays pending until delivery capture), clears cart, writes `OrderStatusHistory` + notification. Payment methods disabled in `StorefrontSettings.payment_methods` (`{key: {enabled: bool}}`) are rejected with `400 PAYMENT_METHOD_DISABLED` (keys `cod`, `bank`, `ewallet`, `khalti`, `esewa`; `khalti`/`esewa` fall back to the `ewallet` toggle when they have no own entry). `khalti`/`esewa` are explicit gateways; legacy `ewallet` resolves to test mode if enabled, else eSewa if configured, else Khalti if configured, else eSewa (unavailable). |
| GET | `/api/v1/orders/` | Caller's own orders, newest first. |
| GET | `/api/v1/orders/{id}/` | Own order detail: items, totals, payment, `status_history`; other users' orders → `404`. |
| POST | `/api/v1/orders/{id}/cancel/` | Own cancellable order (`pending`/`confirmed`/`packed`); releases/restores stock, cancels payment, adds history. |
| GET | `/api/v1/orders/{id}/invoice/` | Own order printable HTML invoice (`text/html`), all dynamic values HTML-escaped. Other users → `404`. |

### 4.7 Notifications (auth required)

| Method | Path | Notes |
|---|---|---|
| GET | `/api/v1/notifications/` | Caller's notifications (read-only). |
| POST | `/api/v1/notifications/{id}/read/` | Mark one as read. |
| POST | `/api/v1/notifications/mark_all_read/` | Mark all read (alias `mark-all-read/`). |
| DELETE/PUT | any notifications route | `405` (read-only viewset). |

### 4.8 Payments (Phase 3)

**Security model (enforced and tested):**
- A browser redirect/callback query string is **never** trusted to mark a payment successful.
  It is only used to locate the initiation attempt (Khalti `pidx`, eSewa signed `data`, or
  test-mode `reference`). The final decision always comes from a server-side verification
  call/stored provider state, and the verified **amount, currency and order reference** are
  compared with our own records before the payment becomes `success`.
- Finalization is transactional and idempotent (`select_for_update` on Payment/Order;
  duplicate callbacks/webhooks return the existing state without double-committing stock or
  writing duplicate ledger/status history). `Payment.provider_reference` is unique.
- Provider secrets are read only from environment settings, never logged, never stored in
  `PaymentAttempt` payloads (secret-looking keys are stripped) and never returned by any API.
- On verified failure/cancellation the pending order is cancelled, stock reservations are
  released/restored, coupon usage is decremented and `order.payment_status` becomes `failed`.
- `PaymentAttempt` invariant: the initiation attempt carries the provider reference; all
  verification/refund log rows have `reference=""` so lookups are unambiguous.
- **eSewa QR fallback (manual):** when `ESEWA_PRODUCT_CODE` + `ESEWA_SECRET_KEY` are absent and
  `ESEWA_QR_ENABLED=true`, eSewa initiation returns non-secret QR `instructions` and leaves the
  payment `pending` (attempt `instructions_issued`, reference `QR-<order_number>`); no redirect
  or browser state can mark it paid. Customer `/payments/verify/` refuses QR payments
  (`PAYMENT_NOT_VERIFIABLE`), reconciliation skips them, and only finance-write staff can
  confirm receipt via `POST /crm/payments/{id}/verify/` (audited, idempotent, duplicate-reference
  guarded). Gateway credentials always take precedence; gateway eSewa payments can never be
  verified manually.

| Method | Path | Auth | Notes |
|---|---|---|---|
| GET | `/api/v1/payments/methods/` | Public | `{test_mode, methods: {cod, khalti, esewa, test, bank}, bank_details, esewa_qr}`. Each method: `{label, enabled, available, provider}` (`bank` also has non-secret `instructions` when configured; `esewa` has `mode: "gateway"|"qr"|""` and, in QR mode, non-secret `instructions: {mode:"qr", image_url, account_name, phone, available}`). `esewa_qr` mirrors QR availability/details. `enabled` reflects CRM toggles; `available` reflects server configuration (`test` is available only when `PAYMENTS_TEST_MODE=true`; `esewa` is available if either ePay credentials or QR fallback are configured). |
| POST | `/api/v1/payments/initiate/` | Bearer | `{order_id}` for the caller's own pending order. Returns `{payment_id, order_id, order_number, method, requested_method, provider, status, amount, currency, redirect_url, fields, http_method, reference, [instructions]}`. COD → `400 PAYMENT_NOT_REQUIRED`; disabled → `400 PAYMENT_METHOD_DISABLED`; unconfigured gateway → `400 PAYMENT_PROVIDER_UNAVAILABLE`; paid/cancelled/non-pending order → `400 INVALID_PAYMENT_STATE`/`PAYMENT_ALREADY_PAID`. `fields` is a form field map for eSewa gateway (`http_method: "POST"`, auto-submit to `redirect_url`) and `null` for GET redirects (Khalti/test), bank, and eSewa QR. Bank returns non-secret `instructions` and leaves the payment `pending`. eSewa QR mode returns `redirect_url/fields/http_method = null`, `reference: "QR-<order_number>"`, `instructions: {mode:"qr", image_url, account_name, phone, amount, order_number, currency, message}`, and leaves the payment `pending` (attempt `instructions_issued`, verified manually by finance staff). |
| POST | `/api/v1/payments/verify/` | Bearer (owner) | `{order_id, [payload]}`. Verifies the order's latest provider attempt server-side (payload is optional; redirect params may be passed for eSewa `data`). Returns `{provider, outcome: success|pending|failed, verified, status, payment_status, order_status, order_id, order_number, payment_id, provider_reference, message, idempotent}`. Other users' orders → `404`; COD/bank and eSewa QR payments → `400 PAYMENT_NOT_VERIFIABLE`; no initiation attempt → `400 PAYMENT_NOT_INITIATED`. |
| GET/POST | `/api/v1/payments/callback/khalti/` | Public, CSRF-exempt, rate-limited | Khalti browser return URL. Reads `pidx` → finds attempt → calls Khalti **lookup** API server-to-server and validates status/amount/currency/order reference. Returns the verification result JSON. Unknown `pidx` → `404 PAYMENT_NOT_FOUND`. |
| GET/POST | `/api/v1/payments/callback/esewa/` | Public, CSRF-exempt, rate-limited | eSewa success/failure return URL (`?data=<base64 JSON>`). Verifies the eSewa HMAC signature (invalid/tampered → `400 INVALID_SIGNATURE`, provider status API not called), then calls eSewa **status** API server-to-server and validates `COMPLETE`/amount/product code/transaction UUID. Missing/malformed `data` → `400 INVALID_PAYLOAD`; unknown transaction → `404`. |
| GET | `/api/v1/payments/callback/test/` | Public, CSRF-exempt, rate-limited | Test-mode browser redirect (`?reference=...`). Only triggers verification of simulated provider state; a bare redirect (even with forged `state=success` query params) returns `outcome: "pending"` and never marks the order paid until a correctly signed test webhook updates provider state. Returns `404 PAYMENT_PROVIDER_UNAVAILABLE` when test mode is off. |
| POST | `/api/v1/payments/webhook/test/` | Public, CSRF-exempt, rate-limited, HMAC-signed | Raw JSON body `{reference, state: success|failed|cancelled, [amount], [order_number], [transaction_id]}`, header `X-Payment-Signature: hex(HMAC-SHA256(secret, raw_body))` where secret = `PAYMENTS_WEBHOOK_SECRET` (fallback `SECRET_KEY`). Bad signature → `401 INVALID_SIGNATURE`; malformed body → `400 INVALID_PAYLOAD`; unknown reference → `404`. Updates simulated provider state, then runs the normal server-side verification/finalization path (idempotent on duplicates). Disabled → `404 PAYMENT_PROVIDER_UNAVAILABLE`. |

**Providers:**

| Provider | Initiate | Server-side verification | Automated refund (`/crm/refunds/{id}/execute/`) | Notes |
|---|---|---|---|---|
| `khalti` | `POST {KHALTI_BASE_URL}/epayment/initiate/` with `Authorization: Key <secret>`, amount in **paisa**, `purchase_order_id = order_number`, `return_url`, `website_url`, `customer_info` → `{pidx, payment_url}` | `POST {base}/epayment/lookup/` with `{pidx}`. Success only if `status == "Completed"` and lookup `total_amount/100 == payment.amount`, `purchase_order_id == order.order_number`. Provider reference = `transaction_id` (fallback `pidx`) | `POST {base}/epayment/refund/` with `{transaction_id, amount}` (amount in paisa). Refund call shape follows the documented ePayment API and is covered by mocked-HTTP tests only — **live sandbox validation is BLOCKED** until merchant keys are provided | Base: sandbox `https://dev.khalti.com/api/v2`, production `https://khalti.com/api/v2`, or `KHALTI_BASE_URL` override |
| `esewa` (gateway) | When both `ESEWA_PRODUCT_CODE` and `ESEWA_SECRET_KEY` are set (gateway takes precedence over QR): no HTTP call; returns signed form fields for `POST {base}/api/epay/main/v2/form`: `amount`, `tax_amount=0`, `total_amount`, `product_service_charge=0`, `product_delivery_charge=0`, `product_code`, `transaction_uuid`, `success_url`, `failure_url`, `signed_field_names="total_amount,transaction_uuid,product_code"`, `signature` = base64(HMAC-SHA256(secret, `"total_amount=...,transaction_uuid=...,product_code=..."`)) | Verifies callback `data` signature with constant-time compare (required signed fields must include `transaction_uuid`, `total_amount`, `product_code`), then `GET {base}/api/epay/transaction/status/?product_code=&total_amount=&transaction_uuid=`. Success only if `status == "COMPLETE"`, returned amount/product code/UUID match. Provider reference = `ref_id` (fallback `transaction_uuid`) | Not supported (`400 REFUND_NOT_SUPPORTED`; use manual `/complete/`) | Base: sandbox `https://rc-epay.esewa.com.np`, production `https://epay.esewa.com.np`, or `ESEWA_BASE_URL` override. Requires both `ESEWA_PRODUCT_CODE` and `ESEWA_SECRET_KEY` |
| `esewa` (QR fallback) | Active only when gateway credentials are absent and `ESEWA_QR_ENABLED=true` with an image URL. No HTTP call/redirect; returns QR `instructions` (image, account name/phone, exact amount, order number) and keeps payment `pending`; attempt `instructions_issued` with `reference=QR-<order_number>` | No automated verification (customer `/payments/verify/` → `400 PAYMENT_NOT_VERIFIABLE`; reconcile skips). Manual verification by finance-write staff via `POST /crm/payments/{id}/verify/` only after QR instructions were issued; gateway eSewa is never manually verifiable | Not supported | QR image is public (`frontend/assets/img/payments/esewa-qr.jpeg` by default; env-overridable). Disable with `ESEWA_QR_ENABLED=false` |
| `cod` | `400 PAYMENT_NOT_REQUIRED` (COD order is confirmed at creation; payment captured on delivery via CRM status transition) | n/a | Not supported | — |
| `bank` | Returns offline instructions from `BANK_*` env settings; payment remains `pending`; attempt status `instructions_issued` | Manual verification only by finance-write staff via `POST /crm/payments/{id}/verify/` | Not supported | Manual verify is refused for all other methods (`400 MANUAL_VERIFY_NOT_ALLOWED`) except the guarded eSewa QR fallback |
| `test` | Requires `PAYMENTS_TEST_MODE=true`; generates `TEST-...` reference and redirect URL to `/payments/callback/test/?reference=...`; payment `method` becomes `test`, status `initiated` | Reads the canonical attempt's simulated provider state, which is only changed by the HMAC-signed test webhook; validates state/amount/order reference | Simulated success (`TEST-RF-...`) | Off by default. Refused at settings load when `ENVIRONMENT=production` (`ValueError`). Never enable in production |

**Environment variables (backend `.env`, see `.env.example`):** `ENVIRONMENT` (`development|staging|production`, default `development`), `SITE_URL`, `FRONTEND_URL`, `KHALTI_SECRET_KEY`, `KHALTI_ENV` (`sandbox|production`), `KHALTI_BASE_URL`, `ESEWA_PRODUCT_CODE`, `ESEWA_SECRET_KEY`, `ESEWA_ENV`, `ESEWA_BASE_URL`, `ESEWA_QR_ENABLED` (default `true`), `ESEWA_QR_IMAGE_URL` (default `/assets/img/payments/esewa-qr.jpeg`), `ESEWA_QR_ACCOUNT_NAME` (default `Sameer Ahmad`), `ESEWA_QR_PHONE` (default `9805927375`), `PAYMENTS_TEST_MODE` (default `false`), `PAYMENTS_WEBHOOK_SECRET`, `BANK_NAME`, `BANK_ACCOUNT_NAME`, `BANK_ACCOUNT_NUMBER`, `BANK_BRANCH`.

**Expiry management command:** `python manage.py expire_payments [--dry-run]` — marks overdue active reservations expired and transactionally cancels their unpaid `pending` orders (also done for orders whose reservations are already expired): payment → `cancelled`, `order.payment_status` → `cancelled`, attempt → `cancelled`, coupon usage restored, reservation released, customer notified. `--dry-run` reports candidate count without changing any rows. Safe to re-run (idempotent).

---

## 5. CRM API — `/api/v1/crm/...`

All CRM routes require an authenticated staff user (`IsCRMStaff` + `HasCRMRole`). Anonymous →
`401`; customer or disallowed role → `403`; deactivated staff token → `401`.

### 5.1 Role matrix (implemented and covered by an executed 36-endpoint × 7-role test)

Roles shorthand: `owner` (always allowed + superuser), `admin` = `store_admin`, `mgr` = `store_manager`,
`prod` = `product_manager`, `inv` = `inventory_manager`, `sales` = `sales_manager`,
`supp` = `support`, `acct` = `accountant`.

| Module / endpoint | Read roles | Write roles |
|---|---|---|
| Dashboard, analytics summary/sales/top-products | owner, admin, mgr, sales, acct | — |
| Analytics inventory-health | owner, admin, mgr, sales, acct, inv | — |
| Products, product-variants, categories, brands | all 8 staff roles | owner, admin, mgr, prod |
| Inventory, low-stock, valuation, warehouses, stock-transfers | owner, admin, mgr, inv, prod | owner, admin, mgr, inv |
| Stock movements (ledger) | owner, admin, mgr, inv, acct | — (ledger written via services only) |
| Suppliers, purchase-orders | owner, admin, mgr, inv, acct | owner, admin, mgr, inv |
| Supplier payments | owner, admin, mgr, inv, acct | owner, admin, mgr, inv, acct |
| Orders, returns | owner, admin, mgr, sales, supp | owner, admin, mgr, sales, supp |
| Customers | owner, admin, mgr, sales, supp, acct | owner, admin, mgr, sales, supp |
| Coupons, promotions, banners | owner, admin, mgr, sales | owner, admin, mgr |
| Payments (read-only), finance summary | owner, admin, mgr, acct | — |
| Refunds, expenses | owner, admin, mgr, acct | owner, admin, acct |
| Shipping zones, notification templates, staff, audit logs, settings | owner, admin | owner, admin |
| CMS | owner, admin, mgr, prod | owner, admin, mgr |
| Product card settings | all 8 staff roles | owner, admin, mgr, prod |
| Reviews | all 8 staff roles | owner, admin, mgr, prod |

Additional guards: only `owner` (or superuser) can create/modify another `owner` or assign the
`owner` role; no one can change their own role or deactivate themselves (`CANNOT_MODIFY_SELF`);
`DELETE /crm/staff/{id}/` deactivates instead of deleting. Support and Sales Manager never
receive `cost_price` in any CRM product payload (hidden in `CRMProductSerializer.to_representation`);
CSV product export/import requires product write roles. `audit-logs` exposes mutation history
(create/update/delete/archive/status/stock/refund/receive/etc.) with field names only, never values.

### 5.2 Staff & audit logs

| Method | Path | Notes |
|---|---|---|
| GET/POST | `/crm/staff/` | List (staff accounts only; includes owner) / create staff. Body: `{first_name, [last_name], email, role, password, [phone]}`. Password validated by Django validators; email unique (case-insensitive, non-Gmail allowed for staff); phone validated as 7–15 digits with optional `+`. |
| GET/PATCH/PUT/DELETE | `/crm/staff/{id}/` | Update / deactivate (soft). Guards above apply. |
| GET | `/crm/audit-logs/` | Read-only. Filters: `action`, `model_name`, `user` (id), `search`. Ordered newest first. |

### 5.3 Products

| Method | Path | Notes |
|---|---|---|
| GET/POST | `/crm/products/` | List: filters `category`, `brand`, `supplier`, `is_active`, `is_featured`, `is_bestseller`, `stock_status=in_stock|low_stock|out_of_stock`, `search`, `ordering`. Returns `cost_price` only to permitted roles. Create accepts `initial_stock` (write-only) which writes an `incoming` `StockMovement` (`reference="INITIAL"`) and sets `stock_quantity`; `stock_quantity` itself is read-only. `slug` auto-generated when blank. `discount_price` must be `< price` when provided. |
| GET/PATCH/PUT/DELETE | `/crm/products/{id}/` | Detail includes `images`, `variants`, `available_stock`. `DELETE` **archives** (`is_active=false`, returns `204`). Sending `initial_stock` on update is rejected (`400`). |
| POST | `/crm/products/{id}/restore/` | Re-activate archived product. |
| POST | `/crm/products/{id}/duplicate/` | Copies fields into an inactive draft with unique `-COPY` SKU, fresh slug, zero stock, cleared barcode, same image URL. |
| POST | `/crm/products/{id}/images/` | Multipart `image` (+ optional `alt_text`, `is_primary`). Validated: ≤5 MB, JPG/PNG/WEBP content-type/extension/Pillow format, 50–6000 px dimensions. First image becomes primary; max 10 per product; primary switching is atomic. |
| PATCH/DELETE | `/crm/products/{id}/images/{image_id}/` | PATCH `alt_text`, `sort_order`, `is_primary`. DELETE promotes another image to primary when needed. |
| POST | `/crm/products/{id}/images/reorder/` | `{image_ids:[...] , [primary_id]}` — `image_ids` must be the exact set of the product's image IDs. |
| GET/PATCH | `/crm/products/{id}/card-config/` | GET returns `{product_id, card_override, effective_config, preset, defaults}`. PATCH `{card_override: {...}|{}}` validates against the whitelisted schema (unknown keys/wrong types/invalid enums/colours/ranges → `400 INVALID_CARD_CONFIG`) and stores only the overridden keys (empty object clears). |
| GET | `/crm/products/export/` | CSV of the filtered product list (includes `cost_price`, `price`, stock flags). Requires product write role. |
| POST | `/crm/products/import/` | Multipart `file` (UTF-8 CSV ≤2 MB). Required headers: `sku, name, price, cost_price, category`. Optional: `barcode, brand, supplier, stock_quantity, low_stock_threshold, short_description, is_active, is_featured, is_bestseller`. Upserts by `sku`; unknown category/brand are created; unknown supplier is a row error; `stock_quantity` is applied as a ledger adjustment (`reference="CSV_IMPORT"`). Returns `{created, updated, failed, total_rows, errors:[{row, sku, error}]}`; valid rows commit even when others fail. |
| GET/POST | `/crm/product-variants/` | CRUD for `ProductVariant` (`product`, `name`, `sku` unique, `price>0`, `stock_quantity>=0`, `options`). Filter by `product`, `is_active`, `search`. |

### 5.4 Categories, brands, suppliers

| Method | Path | Notes |
|---|---|---|
| GET/POST | `/crm/categories/` | CRUD; `product_count` (active products, annotated) and `children_count`; filters `parent` (id or `root`), `is_active`, `is_featured`; image upload validated; slug auto-generated; self/descendant parent cycles rejected (`400`); delete blocked while products or children exist (`CATEGORY_IN_USE`). |
| GET/POST | `/crm/brands/` | CRUD; `product_count` annotated; logo upload validated; slug auto-generated; delete blocked while products exist (`BRAND_IN_USE`). |
| GET/POST | `/crm/suppliers/` | CRUD; search; `purchase_orders_count`; deleting a supplier referenced by products/POs deactivates it instead (`204`). |

### 5.5 Inventory, warehouses, transfers

Product stock remains authoritative on `Product.stock_quantity` (physical on-hand). `reserved`
and `available = max(0, on_hand − active_reservations)` are computed with a single annotated
subquery (no N+1).

| Method | Path | Notes |
|---|---|---|
| GET | `/crm/inventory/` | Paginated rows `{product_id, name, sku, category, quantity, reserved, available, low_stock_threshold, reorder_quantity, status, cost_price, price, stock_value, updated_at}`. Filters: `status` (`in_stock|low_stock|out_of_stock`), `search`, `category`, `ordering` (`name`, `stock`, `sku`, ±). |
| GET | `/crm/inventory/{product_id}/` | Single row. |
| GET | `/crm/inventory/low-stock/` | Paginated low-stock rows ordered by quantity. |
| GET | `/crm/inventory/valuation/` | `{total_skus, units, cost_value, retail_value, potential_margin, by_category:[...]}` over active products. |
| POST | `/crm/inventory/{product_id}/adjust/` | `{change: nonzero int, reason: incoming|outgoing|adjustment|damaged|return, [reference], [note]}`. Atomic `select_for_update`; negative result → `400 INSUFFICIENT_STOCK`; writes `StockMovement` + audit log. Returns `{product, movement}`. |
| GET | `/crm/inventory/{product_id}/history/` | Paginated `StockMovement` ledger for the product. |
| GET | `/crm/stock-movements/` | Read-only ledger. Filters: `product`, `movement_type`, `warehouse`, `from`, `to`, `search`. |
| GET/POST | `/crm/warehouses/` | CRUD (`name`, `code`, `address`, `city`, `is_active`), filter `is_active`, search. |
| GET/POST | `/crm/stock-transfers/` | CRUD. Body: `{from_warehouse, to_warehouse, note?, items_input:[{product, quantity}]}`. Warehouse must differ; items non-empty; only `pending` transfers editable/deletable. `items_input` replaces lines on update. |
| POST | `/crm/stock-transfers/{id}/complete/` | `pending → completed`; writes paired `transfer_out` (−qty) and `transfer_in` (+qty) movements per item (`reference="TRANSFER:{id}"`); global `stock_quantity` is unchanged. |
| POST | `/crm/stock-transfers/{id}/cancel/` | `pending → cancelled`. |

### 5.6 Purchasing

| Method | Path | Notes |
|---|---|---|
| GET/POST | `/crm/purchase-orders/` | CRUD. Body: `{supplier, status?, order_date?, expected_date?, notes?, items_input:[{product, quantity, unit_cost}]}`. Auto `order_number` (`PO-…`), `subtotal`/`total = Σ quantity×unit_cost`, `line_total` per item. `expected_date >= order_date` validated. Filters `status`, `supplier`, `search`. Received/cancelled POs are immutable; only draft/cancelled can be deleted. |
| POST | `/crm/purchase-orders/{id}/receive/` | `{items?:[{order_item_id?|product_id?, quantity}], reference?, notes?}`. Without `items`, receives all remaining quantities. Over-receive → `400 INVALID_QUANTITY`; status becomes `partial` or `received`; each receipt writes an `incoming` movement (`reference="PO:{order_number}"`), increments `received_quantity`, creates a `GoodsReceipt` with item snapshot. Returns `{purchase_order, receipt}`. |
| POST | `/crm/purchase-orders/{id}/cancel/` | Only non-received, non-cancelled POs. |
| GET/POST | `/crm/supplier-payments/` | CRUD payment records (`supplier`, optional `purchase_order` which must belong to the supplier, `amount>0`, `method`, `reference`, `note`); `created_by` set server-side; filters `supplier`, `method`, `from`, `to`. |

### 5.7 Orders & returns

| Method | Path | Notes |
|---|---|---|
| GET | `/crm/orders/` | Paginated list with `item_count`, customer info, status, payment info, totals. Filters: `status`, `payment_status`, `payment_method`, `search` (order number, customer name/email, phone), `from`, `to`, `ordering`. |
| GET | `/crm/orders/{id}/` | Detail: items (incl. `unit_cost` snapshot), `shipping_zone_name`, `payment`, `coupon_code`, `status_history`, `notes`, return requests. |
| POST/PATCH | `/crm/orders/{id}/status/` | `{status, note?}`. Validated state machine: `pending → confirmed|cancelled`; `confirmed → packed|cancelled`; `packed → shipped|cancelled`; `shipped → delivered|returned`; `delivered → returned`; `returned → refunded`. Side effects: confirming commits reservations; delivered COD captures payment (`payment_status=paid`); invalid transitions → `400 INVALID_STATUS`. Adds `OrderStatusHistory`, notification, audit log. |
| POST | `/crm/orders/{id}/cancel/` | Cancels via order service (restock/release, payment cancelled); `{note?}`. |
| GET/POST | `/crm/orders/{id}/notes/` | Internal notes (latest first) / add note `{body}`. |
| GET | `/crm/orders/{id}/invoice/` | HTML invoice (escaped) for staff. |
| GET/POST | `/crm/returns/` | List/detail CRUD. Create body: `{order, order_item?, reason}`. `order_item` must belong to the order. Status transitions below. |
| POST | `/crm/returns/{id}/approve/` | `requested → approved` (optional `note`). |
| POST | `/crm/returns/{id}/reject/` | `requested → rejected`. |
| POST | `/crm/returns/{id}/receive/` | `approved → received`; restocks `order_item.quantity` with a `return` movement (`reference="RETURN:{id}"`) when an item is linked. |
| POST | `/crm/returns/{id}/refund/` | `approved|received → refunded`. Amount = `order_item.line_total` or full `order.total`. Refundable balance = `payment.amount − Σ non-failed refunds`; overflow → `400 REFUND_EXCEEDS`. Creates a successful `Refund`; full refund marks payment `refunded` and moves the order through `returned → refunded` (history entries added); partial refund sets `order.payment_status=partially_refunded`. |

### 5.8 Customers

| Method | Path | Notes |
|---|---|---|
| GET | `/crm/customers/` | Annotated stats: `orders_count` and `total_spent` over billable orders (excludes `cancelled`/`refunded`), `last_order_at`, profile `segment`, `discount_percent`, `is_contractor`. Filters: `search`, `segment`, `is_contractor`, `city`. Customers only (`role=customer`). |
| GET/PATCH/PUT | `/crm/customers/{id}/` | Detail includes profile, notes, addresses. PATCH accepts `name` (split into first/last), `phone` (7–15 digits, optional `+`), `city`, `address`, `is_contractor`, `segment`, `discount_percent` (0–100), `notes`; writes audit log. |
| GET | `/crm/customers/{id}/orders/` | Paginated order history incl. cancelled orders. |
| GET/POST | `/crm/customers/{id}/notes/` | CRM-only notes (`{body}`). |
| GET/POST | `/crm/customers/{id}/activity/` | Timeline. POST `{activity_type?, description, metadata?}`; server records `metadata.created_by_id`. |
| GET | `/crm/customers/export/` | CSV of filtered customers with stats columns. |

### 5.9 Marketing

| Method | Path | Notes |
|---|---|---|
| GET/POST | `/crm/coupons/` | CRUD. Code normalized upper-case and unique (case-insensitive); `discount_value>0`; percent ≤100; `expires_at > starts_at`; `used_count` read-only. Filters `is_active`, `discount_type`, `search`. |
| GET/POST | `/crm/promotions/` | CRUD. Targets `products:[ids]`, `categories:[ids]`; same value/percent/date validations; `priority`; filters `is_active`, `search`. |
| GET/POST | `/crm/banners/` | CRUD; image is a multipart `image` field validated on create/update (JPG/PNG/WEBP ≤5 MB; omission of `is_active` keeps default `true`); `expires_at > starts_at`; filters `placement`, `is_active`, `search`; active/in-window banners also appear in `/storefront/`. CRM Marketing → Banners has a per-row artwork upload action (PATCH multipart). |
| PATCH product | `/crm/products/{id}/` | `is_featured` / `is_bestseller` flags are the merchandising selectors consumed by public product filters. |

### 5.10 Finance

| Method | Path | Notes |
|---|---|---|
| GET | `/crm/payments/` | Read-only transaction list (`order_number`, `customer_*`, `method` ∈ `cod|bank|esewa|khalti|test`, `status`, `amount`, `provider_reference`, timestamps, `manual_verifiable`). `manual_verifiable` is true for pending/initiated bank payments and pending/initiated eSewa QR payments whose QR instructions were issued (gateway eSewa is never manual). Filters `status`, `method`, `search`, `from`, `to`. Detail includes `attempts` and `refunds`. Read roles: owner, store_admin, store_manager, accountant. **Write actions below require finance-write roles (owner, store_admin, accountant — store_manager is read-only).** |
| POST | `/crm/payments/{id}/verify/` | **Offline manual verification: bank transfer or eSewa QR fallback.** Body `{provider_reference?, note?}`. Marks a pending bank payment `success` (reference defaults to `BANK-<order_number>`) or an eSewa QR payment `success` (reference defaults to `ESEWA-QR-<order_number>`; requires QR mode active and an `instructions_issued` attempt). Duplicate reference on another payment → `400 DUPLICATE_PROVIDER_REFERENCE`. Confirms the order, commits stock, writes a `verified` attempt log + audit `payment_verified`; idempotent if already `success`. Gateway eSewa / Khalti / test / COD, and eSewa QR before instructions are issued → `400 MANUAL_VERIFY_NOT_ALLOWED`; non-pending order → `400 INVALID_PAYMENT_STATE`. Returns `{payment, verification}`. |
| POST | `/crm/payments/reconcile/` | Reconciles pending/initiated online payments (`cod`/`bank` excluded). Optional body `{payment_ids?: [int]}` (max 100; default all pending/initiated online payments, up to 100 per call). For each payment with an online provider attempt: runs the same server-side provider verification as callbacks and finalizes/fails idempotently. eSewa QR payments have no online provider attempt and are reported as `skipped` ("Offline payment is verified by finance staff"). Per-payment errors are captured (not raised). Returns `{checked, updated, errors, skipped, pending, results: [{payment_id, order_number, provider, previous_status, status, outcome: success|pending|failed|error|skipped, message}]}`. Audit `payment_reconcile`. |
| POST | `/crm/payments/{id}/reconcile/` | Reconcile a single payment (same rules); audit `payment_reconciled`. Already-settled payments return `200 {outcome: "skipped", ...}`. |
| GET | `/crm/refunds/` | List refunds; filters `status`, `payment`. |
| POST | `/crm/refunds/` | Create pending refund `{payment, amount, reason}`. Validation: `amount>0` and ≤ remaining refundable balance (`payment.amount − Σ non-failed refunds`). |
| POST | `/crm/refunds/{id}/execute/` | Execute a **provider-supported** refund (`khalti`/`test`): calls the provider refund API while the refund is `pending`. On provider success: refund `success` with provider reference, then applies the same payment/order updates as `/complete/`; logs attempt `refund_success`; audit `refund_executed`. On provider error/rejection: refund is persisted `failed` (so the balance is freed) and the API returns the provider error (`502 REFUND_PROVIDER_ERROR` / `400 REFUND_PROVIDER_FAILED`); attempt `refund_failed` logged. Unsupported methods (eSewa/COD/bank) or non-`success` payments → `400 REFUND_NOT_SUPPORTED` / `400 INVALID_PAYMENT_STATE`; only pending refunds → `400 INVALID_STATUS`. |
| POST | `/crm/refunds/{id}/complete/` | Manual completion (`pending → success`); optional `provider_reference`; sets `processed_by`. Recomputes total refunded: full → payment `refunded` + order `payment_status=refunded` and status moved to `refunded` (via `returned` when shipped/delivered); partial → `order.payment_status=partially_refunded`. Audit log written. Use for offline/manual refunds. |
| POST | `/crm/refunds/{id}/fail/` | `pending → failed`; failed refunds free the reserved balance. |
| GET/POST | `/crm/expenses/` | CRUD (`category` ∈ rent/utilities/salaries/marketing/logistics/other, `description`, `amount>0`, `incurred_on`); `created_by` server-side; filters `category`, `from`, `to`, `search`. |
| GET | `/crm/finance/summary/` | Live aggregates, see §5.12. |

### 5.11 CMS, settings, product card designer, reviews

| Method | Path | Notes |
|---|---|---|
| GET/PATCH/PUT | `/crm/cms/` | Storefront CMS: `business_name`, `logo_url`, colours (6-digit hex), contact fields, `social_links` (dict), `hero` (dict), `navigation` (list), `footer` (dict), `homepage_sections` (list), `pages` (dict), read-only `category_order` (active root category ids by sort). PATCH `category_order:[ids]` (must be list of ints) reorders root categories' `sort_order`. Type and colour validation enforced; audit logged. |
| GET/PATCH/PUT | `/crm/settings/` | Full `StorefrontSettings` including `tax_rate` (0–1), `free_shipping_threshold` (≥0), `payment_methods` (dict), `notification_templates` (dict), `email_settings` (dict), colours, identity. Read-only `payment_credentials` booleans (`khalti_configured`, `esewa_configured` gateway, `esewa_qr_configured` QR fallback, `bank_configured`, `email_configured` — derived from env, never secret values) and `shipping_zones`. Changing `tax_rate` affects new quotes/orders immediately. |
| GET/POST | `/crm/shipping-zones/` | CRUD zones (`name`, `description`, `base_fee`, `per_kg_fee`, `free_above`). |
| GET/POST | `/crm/notification-templates/` | CRUD templates (`key` unique, `name`, `channel`, `subject`, `body`, `is_active`); filters `channel`, `search`. |
| GET/POST | `/crm/card-settings/` | Product Card Designer presets/overrides: `{name, product?, is_default, is_published, config}`. `config` validated against the whitelisted schema (keys: `image_ratio` ∈ 1:1/4:3/3:4/16:9, `image_fit` ∈ cover/contain, boolean visibility flags `show_*`, `add_to_cart_text` ≤40, `button_style` ∈ primary/secondary/outline/ghost, hex colours `background_color`/`text_color`/`border_color`, `border_radius` 0–48, `font_family` ∈ body/heading/mono, `spacing` ∈ compact/comfortable/spacious, `badge_text` ≤40, `view` ∈ grid/list). Invalid → `400`. Global default switching is atomic; only global presets may be default; one per-product override per product; when `config` omitted on create the defaults are stored. `effective_config` merges defaults + config. Filters `product` (id or `global`), `is_default`, `is_published`. |
| POST | `/crm/card-settings/{id}/publish/` / `unpublish/` | Toggle `is_published` (only published presets affect storefront resolution) and audit. |
| GET/DELETE | `/crm/reviews/` | Moderation list (filters `product`, `is_approved`, `search`) / delete. |
| POST | `/crm/reviews/{id}/approve/` / `reject/` | Set `is_approved` and recompute `Product.rating` / `review_count` from approved reviews; audit logged. |

### 5.12 Dashboard, analytics & finance metrics (definitions)

| Method | Path | Response |
|---|---|---|
| GET | `/crm/dashboard/` | `{summary, sales_trend[6 months], best_sellers[≤5], recent_orders[≤5], alerts[], low_stock[≤5]}`. |
| GET | `/crm/analytics/summary/` | `{summary, alerts}`. |
| GET | `/crm/analytics/sales/` | Query `from`, `to` (YYYY-MM-DD, default last 30 days), `interval=daily|weekly|monthly`. → `{from, to, interval, results:[{date, revenue, orders}]}`. Invalid date/interval/range → `400` (`INVALID_DATE`, `INVALID_INTERVAL`, `INVALID_DATE_RANGE`). |
| GET | `/crm/analytics/top-products/` | Query `limit` (1–50, default 5), `from`, `to` → `{results:[{product_id, name, sku, units_sold, revenue}]}`. |
| GET | `/crm/analytics/inventory-health/` | `{total_skus, in_stock, low_stock, out_of_stock, stock_value, retail_value, slow_movers[≤5]}` over active products; slow movers = in-stock active products with no billable sale in the last 30 days. |
| GET | `/crm/finance/summary/` | `{collected, pending, failed_or_cancelled, refunds_total, refunds_pending, expenses_total, net_cash, cod_pending_count, cod_pending_amount, by_status, by_method, transactions_count}`. |

**Business definitions (used in tests and CRM):**
- **Billable order** = order whose status is not `cancelled` or `refunded`.
- **Gross sales / total_sales / total_revenue** = Σ `Order.total` over billable orders.
- **Net profit** = (Σ `Order.subtotal` − Σ `Order.discount_amount`) − Σ(`OrderItem.unit_cost × quantity`) over billable orders. `unit_cost` is snapshotted at order creation, so later cost changes do not rewrite history; tax and delivery are excluded.
- **AOV** = gross sales ÷ billable order count.
- **Collected** = Σ payments in `success` or `refunded` status (cash actually received, including later-refunded payments).
- **Pending** = Σ payments in `pending`/`initiated`. **Failed or cancelled** = `failed`/`cancelled`.
- **Net cash** = collected − successful refunds − expenses.
- **COD pending** = count/amount of `cod` payments still `pending`.
- **total_customers** = users with role `customer`; **new_customers_30d** = those joined in the last 30 days.
- **Low stock** = active product with `0 < stock_quantity ≤ low_stock_threshold`; **out of stock** = active product with `stock_quantity = 0`.

---

## 6. Phase 4 storefront additions (executed)

- **Saved addresses:** `GET/POST /addresses/`, `GET/PATCH/DELETE /addresses/{id}/` (auth,
  owner-scoped, max 20 → `ADDRESS_LIMIT`, first address auto-default, default promoted on
  delete). Fields: `id,label,full_name,phone,address,city,landmark,is_default,created_at`;
  phone validated as 7–15 digits with optional `+` country code (separators stripped).
- **Password flows:** `POST /auth/password/change/` (auth; `current_password`, `new_password`,
  `confirm_password`), `POST /auth/password/reset/` (public; always generic 200 response;
  emails a link to `{FRONTEND_URL}/storefront/reset-password.html?uid=&token=` when the account
  exists), `POST /auth/password/reset/confirm/` (`uid`, `token`, `new_password`,
  `confirm_password`; tokens single-use). Public registration remains Gmail-only; staff emails
  are unrestricted.
- **Product lists:** every list item now includes `card_config` — the published
  `ProductCardSettings` resolution (global default merged with per-product override; unpublished
  presets ignored; internal pricing such as `cost_price` never exposed). `?brand=` accepts
  comma-separated ids (`brand=1,2`).
- **Orders:** customer order list accepts `?status=<status>` (owner-scoped).
- **Payment callbacks (browser):** when `Accept: text/html`, provider callbacks 302 to
  `{FRONTEND_URL}/storefront/order-confirmation.html?order_id=<id>&payment=<outcome>`
  (`success|failed|cancelled|pending`, `error` on verification failure); JSON/API clients keep
  receiving the JSON result. `POST /payments/test/simulate/` (auth, owner-scoped, test-mode
  only) applies a signed test result (`success|failed|cancelled`).
- **Email config (env):** `EMAIL_BACKEND` (default console), `EMAIL_HOST`, `EMAIL_PORT`,
  `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `EMAIL_USE_TLS`, `DEFAULT_FROM_EMAIL`.
- **Profile:** `GET /auth/me/` also returns `is_superuser` (Phase 5) so the CRM can mirror the
  backend owner/superuser role bypass for seeded superusers whose `role` is `customer`.

## 7. Machine-readable OpenAPI schema

- **`docs/openapi.yaml`** — OpenAPI 3.0.3 generated from the DRF views/serializers with
  `drf-spectacular` 0.30.0: **143 paths, 248 operations, 192 schemas**, JWT bearer security
  scheme (`jwtAuth`), validated with `openapi-spec-validator` (valid OpenAPI 3).
- **Regenerate:** `cd backend && ./venv/bin/python manage.py generate_api_schema` (writes
  `docs/openapi.yaml`). Settings: `DEFAULT_SCHEMA_CLASS = drf_spectacular.openapi.AutoSchema`,
  `SERVE_INCLUDE_SCHEMA=False`, `COMPONENT_SPLIT_REQUEST=True`.
- **Live endpoint:** `GET /api/schema/` returns YAML and requires `IsCRMStaff` (staff roles or
  owner/superuser); anonymous → 401, customer → 403.
- **Tests:** `store/tests/test_openapi_schema.py` (5 tests) assert schema coverage of all API
  paths, typed request/response bodies (no untyped `200`/`201` except documented body-less
  writes), register/JWT scheme presence, and `/api/schema/` permissions.
- **Honest caveats:** generation prints non-fatal `drf-spectacular` warnings (e.g.
  `SerializerMethodField` type hints defaulting to string, an unsupported CMS parameter), and
  some response fields fall back to generic `object` schemas. Three `operationId` collisions
  (`inventory` list/retrieve, `payments.reconcile` collection/detail, notification mark-all-read
  alias) are resolved with numeral suffixes. Every endpoint is present and request bodies are
  typed.

---

## 8. Remaining limits / not built

- **Live Khalti/eSewa sandbox E2E — BLOCKED:** no merchant credentials; the eSewa sandbox hosts
  (`rc-epay.esewa.com.np`, `uat.esewa.com.np`) timed out and `dev.khalti.com` was unreachable
  from the build network. Provider HTTP shapes are tested with mocked HTTP; the signed test-mode
  provider covers the full callback/webhook flow in E2E.
- No external penetration test and no manual screen-reader (VoiceOver/NVDA) audit recorded.
  Automated keyboard/focus/ARIA checks and axe WCAG A/AA scans pass across storefront flows and
  all 12 CRM modules (see `QA_REPORT.md`).
- eSewa QR payments are confirmed by finance staff in the CRM after checking the eSewa
  account; they are not automatically reconciled by eSewa (automatic verification requires
  ePay gateway credentials). Live Khalti/eSewa gateway sandbox E2E remains BLOCKED.
- No React component test runner (storefront/API utilities are covered by 16 Node unit tests;
  UI flows by 33 Playwright tests). Image optimisation/CDN delivery is an optional follow-up.
- Optional/product decisions not implemented: guest-cart merge on login (buying is login-gated
  by requirement); real email delivery requires production SMTP configuration (reset links
  print to the console backend by default); recently-viewed history is localStorage-only and
  not browser-asserted with seeded history.

---

## 9. Verification snapshot (executed 2026-12-27)

- `manage.py check` → clean; `makemigrations --check --dry-run` → no changes (migrations
  `0001`–`0007`; `0007_alter_user_phone` aligns the DB validator with the 7–15 digit rule).
- Backend on SQLite: `manage.py test store` → **292 passed, 3 skipped** (PostgreSQL-only
  concurrency tests; 295 total). Backend on PostgreSQL 16.15 (`DATABASE_URL=postgres://...`):
  **295/295 passed**, including 3 real row-lock concurrency tests in
  `store/tests/test_concurrency.py` (last-unit oversell, direct reservations, duplicate
  signed webhooks finalizing exactly once).
- OpenAPI tests: **5/5 passed**; `docs/openapi.yaml` regenerated and validated (143 paths, 248
  operations, 192 schemas).
- Frontend unit tests: `cd frontend && npm test` → **16/16 passed** (Node built-in runner).
- Playwright E2E: `cd frontend/crm && npm run test:e2e` → **33/33 passed** (matrix 1–25,
  security, responsive, keyboard, expanded axe, banner artwork upload, eSewa QR fallback).
- CRM production build: code-split via route-level `React.lazy` + `Suspense`; initial entry
  chunk ~91 kB gzip (was ~250 kB in a single 915 kB bundle); Dashboard (with Recharts) loads
  as a separate ~127 kB gzip chunk after login.
- Honest gaps: see §8.
