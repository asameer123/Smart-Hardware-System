# Smart Hardware — Operations Runbook

Operational procedures for deploying, backing up and running the Smart Hardware backend and
frontend. Commands assume the repository root unless noted. Replace example paths/secrets.

---

## 1. Environments & URLs

| Component | Local | Production shape |
|---|---|---|
| Storefront + CRM | `http://localhost:8080/storefront/`, `/admin/` | Static files served by a web server/CDN |
| API | `http://127.0.0.1:8000/api/v1/` | `https://<api-host>/api/v1/` behind HTTPS proxy |
| Health | `http://127.0.0.1:8000/health` | Same path on the API host |
| Django admin | `http://127.0.0.1:8000/admin/` | Restrict by network/IP or disable publicly |

Required environment: see `backend/.env.example` and the README configuration table. Set
`ENVIRONMENT=production`, `DEBUG=False`, a strong `SECRET_KEY`, real hosts/origins, SMTP and
payment credentials. Never enable `PAYMENTS_TEST_MODE` in production (settings refuse it).

---

## 2. Pre-deploy checklist

```bash
cd backend
source venv/bin/activate
python manage.py check
python manage.py makemigrations --check --dry-run     # must print: No changes detected
python manage.py test store                          # 292 pass + 3 PG-only skipped on SQLite
# Against PostgreSQL (recommended before release; runs all 295 incl. row-lock concurrency):
DATABASE_URL="postgres://user:pass@host:5432/dbname" python manage.py test store
python manage.py check --deploy                       # only documented HSTS opt-ins may remain
python manage.py migrate --plan                      # review pending migrations
```

Also verify the frontend if its source changed:

```bash
cd frontend
npm test               # 16 Node unit tests (storefront utils + API client)

cd crm
npm ci
npm run build          # emits ../admin/ (code-split with Vite)
npm run test:e2e       # 33 Playwright tests against isolated backend (needs Chromium)
```

Back up the database **before** migrating (section 3).

---

## 3. Backup & restore

### SQLite (development / small installs)

```bash
# Backup (use the real DB path; stop writes or use the online backup command)
sqlite3 backend/db.sqlite3 ".backup '/backups/smart-hardware-$(date +%F-%H%M).sqlite3'"

# Restore (stop the API first)
cp /backups/smart-hardware-YYYY-MM-DD-HHMM.sqlite3 backend/db.sqlite3
```

### PostgreSQL (recommended for production)

```bash
# Custom-format dump
pg_dump --format=custom --file=/backups/smart-hardware-$(date +%F-%H%M).dump "$DATABASE_URL"

# Restore into an empty database (stop the API first)
pg_restore --clean --if-exists --dbname="$DATABASE_URL" /backups/smart-hardware-YYYY-MM-DD-HHMM.dump
```

Keep at least daily backups with off-host copies and a tested retention policy. Media uploads
(`backend/media/`) must be backed up together with the database; a DB restore without media
leaves broken product/banner images.

Verify a backup regularly by restoring it into a scratch database and running
`python manage.py check` + a smoke request.

---

## 4. Deploy sequence

```bash
cd backend
source venv/bin/activate
# 1. backup database + media
# 2. fetch release
python manage.py migrate
python manage.py collectstatic --noinput
# 3. restart the WSGI server (gunicorn/uWSGI/systemd) and reload the proxy
# 4. smoke test
curl -fsS https://<api-host>/health
curl -fsS https://<api-host>/api/v1/storefront/ > /dev/null
```

Static frontend: publish `frontend/storefront/`, `frontend/assets/` and `frontend/admin/`.
No build step is needed for the storefront; the CRM build is committed in `frontend/admin/`.

---

## 5. Routine operations

### Expire unpaid orders (stock release)

Unpaid online orders reserve stock for 30 minutes. Run periodically (cron/systemd timer,
e.g. every 5 minutes):

```bash
cd backend && ./venv/bin/python manage.py expire_payments --dry-run   # inspect
cd backend && ./venv/bin/python manage.py expire_payments
```

### Payment reconciliation

- In the CRM → **Finance & Payments → Payments**, use **Reconcile** per payment or
  **Reconcile pending** for a batch. Results are audited.
- Bank transfers are verified manually (CRM → Payments → **Verify bank**) after checking the
  bank statement. This confirms the order and commits stock; it is idempotent.
- eSewa QR fallback payments (active when `ESEWA_PRODUCT_CODE`/`ESEWA_SECRET_KEY` are absent and
  `ESEWA_QR_ENABLED=true`) are confirmed manually from CRM → Payments → **Verify eSewa QR**
  after checking the store eSewa account against the quoted order number/amount and entering
  the eSewa transaction reference. Only finance-write roles can verify; gateway eSewa payments
  can never be verified manually. Replace the public QR image at
  `frontend/assets/img/payments/esewa-qr.jpeg` and update `ESEWA_QR_ACCOUNT_NAME` /
  `ESEWA_QR_PHONE` (or `ESEWA_QR_IMAGE_URL`) when the receiving account changes; set
  `ESEWA_QR_ENABLED=false` to disable the fallback.
- Refunds: create/execute/complete from **Finance → Refunds**. Provider-supported refunds
  (Khalti/test) use **Execute**; COD/bank/manual refunds use **Complete** after the money is
  sent outside the system.

### Password-reset email

Ensure `EMAIL_*` and `DEFAULT_FROM_EMAIL` are set. With the default console backend, reset
links are only printed to the server log (safe for development, not for production).

### Product cards / CMS

Changes in the CRM (Product Card Designer, Website CMS, Marketing banners) take effect on the
storefront immediately through the public API; no redeploy is needed.

### OpenAPI schema

The machine-readable contract lives in `docs/openapi.yaml` (OpenAPI 3.0.3, generated with
`drf-spectacular`). Regenerate and commit it whenever API views/serializers change:

```bash
cd backend
./venv/bin/python manage.py generate_api_schema   # rewrites docs/openapi.yaml
./venv/bin/python manage.py test store.tests.test_openapi_schema
```

Staff can also fetch the live YAML from `GET /api/schema/` (staff-only; anonymous → 401,
customer → 403). `docs/api-spec.md` remains the narrative guide.

---

## 6. Monitoring

- `/health` must return 200.
- Watch API 5xx/429 rates, payment callback errors, and the `expire_payments` job.
- CRM alerts surface pending orders, low/out-of-stock items and pending returns.
- Check disk space for SQLite/backups/media and log rotation (`.logs/` locally).

---

## 7. Incident response

| Incident | First actions |
|---|---|
| Suspected credential leak | Rotate `SECRET_KEY` (invalidates tokens), payment provider keys, SMTP and bank details; redeploy; review `AuditLog` and provider dashboards. |
| Payment charged but order not paid | Look up the payment/attempt in CRM; run **Reconcile**; if the provider confirms success, verify amount/order reference. Never mark paid from a browser report. If the order was cancelled, refund via the provider/manual process. |
| Callback replay / duplicate | Expected to be idempotent (unique provider reference, attempt logs). Confirm stock was committed once; escalate if payment rows duplicate. |
| Stock mismatch | Compare `Product.stock_quantity`, active `StockReservation`s and `StockMovement` ledger; use Inventory adjust with a reference and audit note rather than editing the DB directly. |
| Bad release | Restore the previous static build, redeploy the previous backend revision, and restore the DB backup only if migrations are incompatible (prefer a forward fix). |
| Data loss | Stop the API, restore the latest DB + media backup, run checks, then restart. |

---

## 8. Security notes

- Never commit `.env`, database files, media containing customer data, or provider secrets.
- Use HTTPS in production; the settings enable SSL redirect, secure cookies and HSTS when
  `ENVIRONMENT=production`. HSTS subdomains/preload are opt-in (irreversible for preload).
- Keep `PAYMENTS_TEST_MODE=false`; test wallet endpoints return 404 when off.
- Restrict `/admin/` (Django admin) and rotate the seeded development credentials.
- Backend permissions are the source of truth; the CRM UI only mirrors them.
