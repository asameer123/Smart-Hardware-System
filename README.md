# Smart Hardware Store

A web platform that digitizes inventory, sales, orders and analytics for small-to-medium hardware stores.

## Tech Stack

- **Frontend:** HTML, CSS, JavaScript (vanilla, no framework)
- **Backend:** Python, Django, Django REST Framework
- **Database:** PostgreSQL (SQLite for local dev)
- **Auth:** JWT (SimpleJWT)
- **Deployment:** TBD

## Project Structure

```
smart-hardware-store/
├── docs/
│   └── api-spec.md          # API contract
├── frontend/
│   ├── storefront/           # Customer-facing pages
│   │   ├── index.html
│   │   ├── products.html
│   │   ├── product-detail.html
│   │   ├── cart.html
│   │   ├── checkout.html
│   │   ├── order-confirmation.html
│   │   └── login.html
│   ├── admin/                # Admin CRM pages (Phase 2+)
│   │   └── README.md
│   └── assets/
│       ├── css/
│       │   ├── tokens.css    # Design tokens (colors, fonts, spacing)
│       │   ├── base.css      # Reset + typography
│       │   ├── components.css
│       │   └── *.css         # Per-page styles
│       ├── js/
│       │   ├── api.js        # Fetch wrapper (mock -> real switch)
│       │   ├── mock-data.js  # Fake products/orders for now
│       │   ├── header.js     # Shared header/footer renderer
│       │   ├── cart.js       # Cart state + rendering
│       │   └── utils.js      # Formatters, validators, toasts
│       └── img/
│           ├── products/     # Product photos
│           └── branding/     # Logo, icons
└── backend/                  # Django project (Phase 3+)
```

HTML pages live in `storefront/` and `admin/` — never inside `assets/`.
Both sit at the same depth, so every page uses identical asset paths:
`../assets/css/...` and `../assets/js/...`

## Getting Started

### Frontend (Phase 1-2)

Serve from the `frontend/` directory so both `storefront/` and `admin/` resolve:

```bash
cd frontend
python3 -m http.server 8080
```

Then open:

- Storefront: http://localhost:8080/storefront/index.html
- Admin: http://localhost:8080/admin/ (Phase 2)

> Do **not** serve from inside `storefront/`. Asset paths use `../assets/`, which
> would escape the server root and return 404.

### Backend (Phase 3+)

```bash
cd backend
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py runserver
```

## API

See `docs/api-spec.md` for the full API contract.

## License

Private — All rights reserved.
