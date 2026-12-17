# Smart Hardware CRM (React + TypeScript + Vite)

Staff back-office for the Smart Hardware store: dashboard/analytics, products, Product Card
Designer, categories/brands, inventory, suppliers/purchasing, orders/returns, customers,
marketing, finance/payments, website CMS and settings. It talks to the Django CRM API under
`/api/v1/crm/` (see `../../docs/api-spec.md`).

## Develop

```bash
npm install
npm run dev        # http://localhost:5173 — /api is proxied to Django on :8000
```

Start the backend first (`../start.sh` from the repo root, or `manage.py runserver 8000` in
`backend/`). Sign in with a staff account (seeded dev admin:
`admin@smarthardware.com.np` / `admin123`). Customer accounts are rejected by design.

## Build & serve (production shape used by this repo)

```bash
npm run build      # type-checks, then emits ../admin/ (frontend/admin/)
```

`vite.config.ts` sets `outDir: "../admin"`, so the repo's static frontend server serves the
CRM at `http://localhost:8080/admin/`. The built output is committed to `frontend/admin/`;
rebuild and commit it whenever `src/` changes. Routing uses HashRouter so deep links work on a
plain static file server. API base resolution: `:8080` → `http://<host>:8000/api/v1`,
`:5173` (Vite dev) → proxied `/api/v1`; override with `VITE_API_BASE`.

## Notes

- Session tokens are shared with the storefront on the same origin (`access_token` /
  `refresh_token` / `sh_user` in localStorage), with single-flight refresh on 401.
- Role visibility in the sidebar mirrors the backend permission classes; the server remains
  authoritative (403s surface as inline errors/toasts).
- Payment credentials are never displayed — Settings shows only configured/not-configured
  booleans derived from environment variables.
