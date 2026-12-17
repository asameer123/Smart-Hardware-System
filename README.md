# Smart Hardware System

Smart Hardware System is a web platform for small-to-medium hardware stores to digitize product browsing, cart/checkout, customer accounts, and (in progress) inventory, orders, and store operations.

This repository currently contains a **Phase 1 customer storefront (static HTML/CSS/JS, mock-data driven)** and a **Django + DRF backend scaffold** with the core data model and API endpoints.

---

## Table of Contents

- [Product Overview](#product-overview)
- [Current Status](#current-status)
- [Features](#features)
- [Tech Stack](#tech-stack)
- [Project Structure](#project-structure)
- [Frontend (Storefront)](#frontend-storefront)
- [Backend (API)](#backend-api)
- [Data Model](#data-model)
- [API Reference](#api-reference)
- [Local Development Setup](#local-development-setup)
- [Environment Variables](#environment-variables)
- [Running the Project](#running-the-project)
- [Default Development Credentials](#default-development-credentials)
- [Validation & Business Rules](#validation--business-rules)
- [Design System](#design-system)
- [Known Notes / Next Steps](#known-notes--next-steps)
- [License](#license)

---

## Product Overview

**Goal:** give a hardware store a modern digital storefront and an operational backend for catalog, orders, and customer management.

**Primary users (Phase 1):**
- **Customer** — browses products, adds to cart, signs in, places an order.
- **Store admin** — backend/admin groundwork exists; admin UI is planned for Phase 2.

**Core flow (Phase 1):**
1. Customer browses home/listing/detail pages.
2. Customer attempts to buy/add to cart.
3. If not signed in, they are redirected to login/register and returned to their original page after auth.
4. Customer completes checkout (shipping + payment selection) and receives an order confirmation.

---

## Current Status

| Area | Status | Notes |
|---|---|---|
| Storefront UI (Phase 1 pages) | ✅ Implemented | Static HTML/CSS/JS, mock data by default |
| Auth gating (login required to buy) | ✅ Implemented | Centralized guard + safe `?next=` redirect |
| Nepali phone validation | ✅ Implemented | Frontend checkout/register |
| Google-only email validation | ✅ Implemented | Frontend login/register (`@gmail.com` / Google domains) |
| Cart / checkout (mock) | ✅ Implemented | localStorage-backed mock cart/orders |
| Django backend scaffold | ✅ Implemented | Models, serializers, views, migrations, seed command |
| REST API endpoints | ✅ Implemented (backend) | Not wired as the frontend default yet |
| Admin CRM UI | 🚧 Planned (Phase 2) | `frontend/admin/` placeholder only |
| Frontend ↔ real API integration | 🚧 Planned (Phase 3) | Flip `USE_MOCK` in `frontend/assets/js/api.js` |
| Production deployment | 🚧 TBD | No production config committed |

---

## Features

### Storefront (customer-facing)
- **Home page** — hero, category tiles, popular products, promo banner, trust/value section.
- **Product listing** — catalog browsing with category/price/rating filters and sort (client-side, mock data).
- **Product detail** — product info, specs, quantity selection, add-to-cart / buy-now.
- **Cart** — quantity update, remove item, order summary, delivery estimate.
- **Checkout** — 3-step flow: shipping → payment → review/confirm.
- **Order confirmation** — order summary after successful (mock) placement.
- **Auth** — login/register tabbed screen; post-login redirect back to intended page.
- **Account pages present** — `my-orders`, `profile`, `wishlist` pages exist (not part of the strict Phase 1 scope; may evolve).

### Platform / engineering
- **Mock/real API switch** — single wrapper (`frontend/assets/js/api.js`, `USE_MOCK = true`).
- **Auth guard** — centralized login requirement for buying/account actions.
- **Safe redirect** — `?next=` accepts only same-site relative `*.html` paths (open-redirect protection).
- **Local dev scripts** — `start.sh` / `stop.sh` to run frontend + backend together.
- **Seed data** — Django management command seeds categories, suppliers, products, shipping zones, demo users.

---

## Tech Stack

**Frontend**
- HTML5, CSS3, vanilla JavaScript (ES modules)
- No framework/build step
- localStorage for mock cart/orders/session state

**Backend**
- Python 3, Django 4.2+
- Django REST Framework
- SimpleJWT (JWT auth)
- django-cors-headers, django-filter
- SQLite for local development (PostgreSQL-ready dependency included)

**Tooling**
- `python3 -m http.server` for static frontend
- Django dev server for API

---

## Project Structure

```text
SMART-HARDWARE-PRODUCT/
├── README.md
├── start.sh                         # Start frontend + backend together
├── stop.sh                          # Stop both servers
├── .gitignore
├── docs/
│   ├── api-spec.md                  # API contract (target)
│   └── stitch_smart_hardware_design_system/  # UI design references
├── frontend/
│   ├── storefront/                  # Customer-facing pages
│   │   ├── index.html
│   │   ├── products.html
│   │   ├── product-detail.html
│   │   ├── cart.html
│   │   ├── checkout.html
│   │   ├── order-confirmation.html
│   │   ├── login.html
│   │   ├── my-orders.html
│   │   ├── profile.html
│   │   └── wishlist.html
│   ├── admin/                       # Admin CRM (Phase 2 placeholder)
│   │   └── README.md
│   └── assets/
│       ├── css/                     # tokens, base, components, per-page styles
│       ├── js/
│       │   ├── api.js               # Mock/real API wrapper (USE_MOCK toggle)
│       │   ├── mock-data.js         # Mock catalog/orders
│       │   ├── auth-guard.js        # Login gate + safe next= redirect
│       │   ├── cart.js              # Cart state (localStorage)
│       │   ├── header.js            # Shared header/footer render
│       │   ├── footer.js
│       │   ├── product-card.js
│       │   ├── utils.js             # Formatters/validators/helpers
│       │   └── wishlist.js
│       └── img/
│           ├── products/
│           └── branding/
└── backend/
    ├── manage.py
    ├── requirements.txt
    ├── .env.example
    ├── smart_hardware/              # Django project settings/urls
    └── store/                       # Core app (models, API, seed, migrations)
        ├── models.py
        ├── serializers.py
        ├── views.py
        ├── urls.py
        ├── shipping.py / shipping_urls.py
        ├── admin.py
        └── management/commands/seed.py
```

> **Important:** HTML pages live in `frontend/storefront/` and `frontend/admin/` (never inside `assets/`). Both sit at the same depth and use `../assets/...` paths.

---

## Frontend (Storefront)

### Pages

| Page | File | Purpose |
|---|---|---|
| Home | `frontend/storefront/index.html` | Landing, categories, popular products |
| Product listing | `frontend/storefront/products.html` | Browse/filter/sort products |
| Product detail | `frontend/storefront/product-detail.html` | Product info, add to cart / buy now |
| Cart | `frontend/storefront/cart.html` | Review cart, update quantities |
| Checkout | `frontend/storefront/checkout.html` | Shipping, payment, review, place order |
| Order confirmation | `frontend/storefront/order-confirmation.html` | Post-order summary |
| Login / Register | `frontend/storefront/login.html` | Auth (tabbed) |
| My orders | `frontend/storefront/my-orders.html` | Customer order history (account page) |
| Profile | `frontend/storefront/profile.html` | Customer profile (account page) |
| Wishlist | `frontend/storefront/wishlist.html` | Saved products (account page) |

### Frontend behavior notes
- The frontend runs in **mock mode by default** (`USE_MOCK = true` in `frontend/assets/js/api.js`).
- Mock cart/orders are persisted in `localStorage` (`sh_cart`, `sh_orders`) so they survive navigation.
- Buying is **login-gated**: add-to-cart / buy-now and account pages redirect to `login.html?next=...` when logged out.
- After login/register, the user is returned to the safe `next` page.
- Product name/image blocks are intentionally rendered as blank placeholders in the current UI pass (per product decision).

---

## Backend (API)

The backend is a Django/DRF project (`backend/`) exposing a versioned API under `/api/v1/`.

### Backend capabilities
- Custom user model (`store.User`, email as username field) with phone/address/city/contractor fields.
- Product catalog models: categories (hierarchical), suppliers, products.
- Cart model (per-user JSON cart snapshot).
- Orders + order items with status history, shipping details, totals calculation (13% tax).
- Shipping zones + shipping calculation endpoint.
- Notifications model.
- JWT auth (SimpleJWT) for login/refresh; register/me endpoints.
- Seed command for local demo data.

### Run backend only

```bash
cd backend
python3 -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env            # then set SECRET_KEY
python manage.py migrate
python manage.py seed           # optional but recommended for demo data
python manage.py runserver 8000
```

API base: `http://127.0.0.1:8000/api/v1/`  
Health check: `http://127.0.0.1:8000/health/`

---

## Data Model

Core models (see `backend/store/models.py`):

- **User** — email, phone, address, city, `is_contractor`, timestamps (extends Django `AbstractUser`, `USERNAME_FIELD = email`).
- **Category** — name, optional parent (self FK) for hierarchy, `product_count`.
- **Supplier** — name/contact/email/phone.
- **Product** — SKU, name, description, pricing (`price`, `old_price`, `cost_price`), weight, category, supplier, image URL, stock fields, rating/reviews, specifications (JSON), related products.
- **ShippingZone** — name, base/per-kg fee, free-above threshold.
- **Order** — order number, user, status, totals (`subtotal`, `delivery_fee`, `tax`, `total`), payment method, shipping fields, zone, status history (JSON).
- **OrderItem** — order, product, quantity, line total.
- **Cart** — one-to-one user cart, items JSON, subtotal, item count.
- **Notification** — user/type/title/message/read state.

---

## API Reference

Base URL: `/api/v1/`  
Auth: `Authorization: Bearer <access_token>` (JWT)

| Method | Endpoint | Auth | Description |
|---|---|---|---|
| POST | `/api/v1/auth/register/` | No | Register a new user |
| POST | `/api/v1/auth/login/` | No | Obtain JWT access/refresh tokens |
| POST | `/api/v1/auth/refresh/` | No | Refresh access token |
| GET | `/api/v1/auth/me/` | Yes | Current user profile |
| GET | `/api/v1/products/` | No | List products (supports search/filter/sort via API) |
| GET | `/api/v1/products/{id}/` | No | Product detail |
| GET | `/api/v1/categories/` | No | List categories |
| GET/POST/PATCH | `/api/v1/cart/` | Yes | User cart (view/update depending on implementation) |
| POST | `/api/v1/orders/` | Yes | Create order |
| GET | `/api/v1/orders/` | Yes | List user orders |
| GET | `/api/v1/orders/{id}/` | Yes | Order detail |
| POST | `/api/v1/orders/{id}/cancel/` | Yes | Cancel order |
| GET | `/api/v1/notifications/` | Yes | List notifications |
| POST | `/api/v1/notifications/mark_all_read/` | Yes | Mark notifications read |
| GET | `/api/v1/shipping/` | No | List shipping zones |
| POST | `/api/v1/shipping/calculate/` | No | Calculate shipping fee |

For request/response shapes, see [`docs/api-spec.md`](docs/api-spec.md). (The spec is the target contract; keep it aligned with backend/frontend as integration is completed.)

---

## Local Development Setup

### Prerequisites
- Python 3.10+ (3.11+ recommended)
- `pip`
- macOS/Linux shell (scripts are Bash). Windows can run backend/frontend manually.

### 1. Clone

```bash
git clone https://github.com/asameer123/Smart-Hardware-System.git
cd Smart-Hardware-System
```

### 2. Backend setup

```bash
cd backend
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Edit `backend/.env` and set a real `SECRET_KEY` (required by settings).

```bash
python manage.py migrate
python manage.py seed
cd ..
```

### 3. Frontend setup

No build step required. Serve the `frontend/` directory (not `frontend/storefront/`).

---

## Environment Variables

Create `backend/.env` from `backend/.env.example`:

```env
DEBUG=True
SECRET_KEY=change-me-in-production
DATABASE_URL=sqlite:///db.sqlite3
ALLOWED_HOSTS=localhost,127.0.0.1
CORS_ALLOWED_ORIGINS=http://localhost:8080,http://127.0.0.1:8080

# Optional tuning (defaults shown)
LOG_LEVEL=INFO
JWT_ACCESS_MINUTES=30
JWT_REFRESH_DAYS=7
THROTTLE_AUTH_RATE=60/min
THROTTLE_PUBLIC_RATE=600/min
THROTTLE_PAYMENT_RATE=120/min
```

Notes:
- `SECRET_KEY` is required (backend raises if missing).
- `DEBUG` defaults to `False` when unset; keep `DEBUG=True` only for local development.
- `DATABASE_URL` supports `sqlite:///db.sqlite3` (default) and `postgres://user:password@host:5432/dbname` (PostgreSQL). Percent-encode special characters in credentials.
- API errors share one envelope: `{"error": {"code", "message", "fields"?}}`.
- Access tokens last 30 minutes by default; refresh tokens rotate and are blacklisted on logout (`POST /api/v1/auth/logout/`).
- Auth/public/payment endpoints are rate-limited via the `THROTTLE_*` settings.
- Register requires a Google email (`@gmail.com`, `@googlemail.com`, or Google Workspace) and a Nepali mobile/landline phone number.

---

## Running the Project

### Option A — one command (recommended for local dev)

From the repo root:

```bash
./start.sh
```

This starts:
- Frontend: `http://localhost:8080/storefront/index.html`
- Backend API: `http://127.0.0.1:8000/api/v1/products/`
- Health: `http://127.0.0.1:8000/health/`
- Django admin: `http://127.0.0.1:8000/admin/`

Stop with `Ctrl+C` (or run `./stop.sh`).

Logs are written to `.logs/backend.log` and `.logs/frontend.log`.

### Option B — run separately

**Frontend** (serve from `frontend/`):

```bash
cd frontend
python3 -m http.server 8080
```

Open: `http://localhost:8080/storefront/index.html`

> Do **not** serve from inside `storefront/`. Asset paths use `../assets/` and will break.

**Backend**:

```bash
cd backend
source venv/bin/activate
python manage.py runserver 8000
```

### Switch frontend from mock to real API

In `frontend/assets/js/api.js`:

```js
const USE_MOCK = true;   // set to false to use backend
const API_BASE = '/api/v1';
```

When switching to real API, also align frontend request/response handling and auth token storage with backend endpoints.

---

## Default Development Credentials

Created by `python manage.py seed` (local dev only):

| Role | Email | Password |
|---|---|---|
| Admin (Django superuser) | `admin@smarthardware.com.np` | `admin123` |
| Demo customer | `demo@example.com` | `demo1234` |

> Change/remove these for any shared or production environment.

---

## Validation & Business Rules

### Frontend (currently enforced)
- **Login required to buy:** add-to-cart, buy-now, cart, checkout, wishlist, and account pages require authentication; unauthenticated users are redirected to login with a safe `next` return path.
- **Email:** must be a valid email and a Google-domain address (e.g. `@gmail.com`, `@googlemail.com`; Google subdomains allowed by validator).
- **Nepali phone number:** accepts
  - Mobile: `98XXXXXXXX` / `97XXXXXXXX` (10 digits)
  - Landline: `0` + area code + subscriber number (with spaces/dashes allowed)
  - `+977` prefix is accepted and normalized
- **Checkout:** shipping form validates required fields and Nepali phone before proceeding.
- **Redirect safety:** only same-site relative `*.html[?...]` targets are accepted for post-login redirect.

### Backend (currently enforced / modeled)
- **User phone (model validator):** generic `+?` digits, 7–15 chars (`store.User.phone`).
- **Order totals:** subtotal + delivery fee + 13% tax computed on save.
- **Stock status:** derived from `stock_quantity` / `low_stock_threshold`.
- **Auth:** JWT-protected endpoints require Bearer token.

> **Alignment note:** frontend phone/email rules are stricter than the current backend/API spec. When wiring Phase 3, mirror the same rules server-side.

---

## Design System

- Visual direction: professional blue UI palette (Phase 1 refinement).
- Design tokens and base styles live in `frontend/assets/css/tokens.css`, `base.css`, `components.css`.
- Reference screens/design artifacts are stored under `docs/stitch_smart_hardware_design_system/`.

---

## Known Notes / Next Steps

- **Phase 1 scope discipline:** only storefront core pages are considered Phase 1-complete; admin UI is not built yet.
- **Product display:** product names/images are intentionally blanked in the current UI pass; mock data still contains placeholder image URLs.
- **Mock mode is default:** frontend does not call the Django API unless `USE_MOCK` is switched off.
- **Post-login cart replay:** after redirect back to the intended page, a previously attempted add-to-cart is not auto-replayed.
- **Account pages:** `profile.html`, `my-orders.html`, `wishlist.html` exist but should be reviewed for Phase 1 scope/consistency before production use.
- **Rule parity:** mirror Nepali phone + Google-email validation server-side and update `docs/api-spec.md` during API integration.
- **Security/hardening for production:** real secret management, production DB config, DEBUG off, allowed hosts/CORS locked down, HTTPS, proper admin credentials.

---

## License

Private — All rights reserved.
