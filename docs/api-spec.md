# Smart Hardware Store — API Specification

**Version:** 1.0
**Base URL:** `/api/v1/`
**Auth:** JWT Bearer Token (SimpleJWT)

---

## Conventions

### Auth
All protected endpoints require header:
```
Authorization: Bearer <access_token>
```

### Pagination
List endpoints accept `?page=` and `?page_size=` (default 20, max 100).

Response shape:
```json
{
  "count": 100,
  "next": "http://...?page=2",
  "previous": null,
  "results": [...]
}
```

### Error Format
```json
{
  "error": {
    "code": "VALIDATION_ERROR",
    "message": "Human-readable message",
    "fields": { "field_name": ["Error detail"] }
  }
}
```

### Standard HTTP Codes
- `200` OK
- `201` Created
- `400` Bad Request (validation)
- `401` Unauthorized
- `403` Forbidden
- `404` Not Found
- `500` Server Error

---

## Auth Endpoints

### POST /auth/register
Register a new customer.

**Request:**
```json
{
  "name": "string",
  "email": "string",
  "phone": "string",
  "password": "string",
  "confirm_password": "string"
}
```

**Response (201):**
```json
{
  "user": {
    "id": 1,
    "name": "string",
    "email": "string",
    "phone": "string",
    "role": "customer"
  },
  "access": "jwt_token",
  "refresh": "jwt_token"
}
```

### POST /auth/login
**Request:**
```json
{
  "email": "string",
  "password": "string"
}
```

**Response (200):**
```json
{
  "user": { "id": 1, "name": "string", "email": "string", "role": "customer" },
  "access": "jwt_token",
  "refresh": "jwt_token"
}
```

### POST /auth/refresh
**Request:**
```json
{ "refresh": "jwt_token" }
```

**Response (200):**
```json
{ "access": "new_jwt_token" }
```

### GET /auth/me
Returns current user profile.

**Response (200):**
```json
{
  "id": 1,
  "name": "string",
  "email": "string",
  "phone": "string",
  "role": "customer",
  "addresses": []
}
```

---

## Catalog Endpoints

### GET /products
Public product listing with search, filter, sort, pagination.

**Query params:**
- `search` — string
- `category` — int (category ID)
- `min_price` — decimal
- `max_price` — decimal
- `in_stock` — boolean
- `sort` — `popular` | `price_asc` | `price_desc` | `newest`
- `page` — int

**Response (200):**
```json
{
  "count": 100,
  "next": "...",
  "previous": null,
  "results": [
    {
      "id": 1,
      "sku": "BOS-500-DRL",
      "name": "Bosch 500W Cordless Drill",
      "description": "...",
      "price": "8450.00",
      "cost_price": "7200.00",
      "category": { "id": 1, "name": "Tools" },
      "supplier": { "id": 1, "name": "Bosch Nepal" },
      "image": "/media/products/drill.jpg",
      "is_active": true,
      "stock": { "quantity": 14, "low_stock_threshold": 5, "status": "in_stock" },
      "rating": 4.5,
      "review_count": 23
    }
  ]
}
```

### GET /products/{id}
Public product detail.

**Response (200):**
```json
{
  "id": 1,
  "sku": "BOS-500-DRL",
  "name": "Bosch 500W Cordless Drill",
  "description": "...",
  "price": "8450.00",
  "old_price": "9200.00",
  "category": { "id": 1, "name": "Tools", "parent": null },
  "supplier": { "id": 1, "name": "Bosch Nepal" },
  "images": ["/media/products/drill-1.jpg", "..."],
  "is_active": true,
  "stock": { "quantity": 14, "low_stock_threshold": 5, "status": "in_stock" },
  "rating": 4.5,
  "review_count": 23,
  "specifications": { "Voltage": "18V", "Chuck Size": "13mm" },
  "related_products": [2, 3, 4, 5]
}
```

### GET /categories
**Response (200):**
```json
[
  {
    "id": 1,
    "name": "Electrical",
    "parent": null,
    "product_count": 45,
    "children": [
      { "id": 2, "name": "Switches", "parent": 1, "product_count": 12 }
    ]
  }
]
```

---

## Cart Endpoints

### GET /cart
Returns current user's cart.

**Response (200):**
```json
{
  "id": 1,
  "items": [
    {
      "id": 1,
      "product": { "id": 1, "name": "...", "sku": "...", "price": "8450.00", "image": "..." },
      "quantity": 2,
      "line_total": "16900.00"
    }
  ],
  "subtotal": "16900.00",
  "item_count": 2
}
```

### POST /cart/items
**Request:**
```json
{ "product_id": 1, "quantity": 2 }
```

**Response (201):** Updated cart (same shape as GET /cart)

### PATCH /cart/items/{id}
**Request:**
```json
{ "quantity": 3 }
```

**Response (200):** Updated cart

### DELETE /cart/items/{id}
**Response (204):** No content

---

## Order Endpoints

### POST /orders (Checkout)
Creates order from cart. Validates stock, locks rows, decrements inventory.

**Request:**
```json
{
  "shipping_address": {
    "full_name": "string",
    "phone": "string",
    "address": "string",
    "city": "string",
    "landmark": "string",
    "notes": "string"
  },
  "payment_method": "cod"
}
```

**Response (201):**
```json
{
  "id": 1,
  "order_number": "SH-10482",
  "status": "pending",
  "items": [...],
  "subtotal": "16900.00",
  "delivery_fee": "200.00",
  "tax": "0.00",
  "total": "17100.00",
  "payment": { "method": "cod", "status": "pending" },
  "shipping_address": { ... },
  "created_at": "2026-10-05T10:30:00Z"
}
```

### GET /orders
Customer's own orders.

**Response (200):** Paginated list of orders (summary shape)

### GET /orders/{id}
Order detail with items, status timeline, payment info.

**Response (200):**
```json
{
  "id": 1,
  "order_number": "SH-10482",
  "status": "confirmed",
  "items": [...],
  "subtotal": "16900.00",
  "delivery_fee": "200.00",
  "total": "17100.00",
  "payment": { "method": "cod", "status": "pending" },
  "shipping_address": { ... },
  "status_history": [
    { "status": "pending", "timestamp": "2026-10-05T10:30:00Z" },
    { "status": "confirmed", "timestamp": "2026-10-05T11:00:00Z" }
  ],
  "created_at": "2026-10-05T10:30:00Z"
}
```

---

## Admin Endpoints

All `/admin/*` endpoints require `role=admin` or `role=staff`.

### GET /admin/products
Admin product listing (same as public but includes cost_price, supplier, is_active).

### POST /admin/products
**Request:**
```json
{
  "name": "string",
  "sku": "string",
  "description": "string",
  "price": "8450.00",
  "cost_price": "7200.00",
  "category_id": 1,
  "supplier_id": 1,
  "is_active": true
}
```

### PUT /admin/products/{id}
Update product. Same shape as POST.

### DELETE /admin/products/{id}
Soft delete (sets `is_active=false`).

### GET /admin/inventory
**Response (200):**
```json
{
  "count": 100,
  "results": [
    {
      "product_id": 1,
      "name": "Bosch 500W Cordless Drill",
      "sku": "BOS-500-DRL",
      "quantity": 14,
      "low_stock_threshold": 5,
      "reorder_quantity": 20,
      "status": "in_stock",
      "last_updated": "2026-10-05T09:00:00Z"
    }
  ]
}
```

### POST /admin/inventory/{product_id}/adjust
**Request:**
```json
{
  "change": 10,
  "reason": "purchase",
  "note": "Restocked from supplier"
}
```

**Response (200):** Updated inventory + new StockMovement

### GET /admin/inventory/low-stock
Returns products where `quantity <= low_stock_threshold`.

### GET /admin/orders
All orders with filters: `?status=`, `?from=`, `?to=`, `?search=`.

### PATCH /admin/orders/{id}/status
**Request:**
```json
{ "status": "confirmed" }
```

Valid transitions: `pending -> confirmed -> packed -> shipped -> delivered`, or `-> cancelled`

### GET /admin/customers
### GET /admin/suppliers
Standard CRUD list endpoints.

### GET /admin/analytics/summary
**Response (200):**
```json
{
  "total_sales": "482300.00",
  "order_count": 86,
  "average_order_value": "5608.14",
  "low_stock_count": 14,
  "revenue_this_month": "125000.00",
  "revenue_last_month": "98000.00"
}
```

### GET /admin/analytics/sales
**Query params:** `?from=2026-09-01&to=2026-10-01&interval=daily|weekly|monthly`

**Response (200):**
```json
[
  { "date": "2026-10-01", "revenue": "15000.00", "orders": 5 },
  { "date": "2026-10-02", "revenue": "12000.00", "orders": 4 }
]
```

### GET /admin/analytics/top-products
**Response (200):**
```json
[
  { "product_id": 1, "name": "Bosch Drill", "units_sold": 45, "revenue": "380250.00" }
]
```

### GET /admin/analytics/inventory-health
**Response (200):**
```json
{
  "total_skus": 100,
  "in_stock": 72,
  "low_stock": 14,
  "out_of_stock": 14,
  "stock_value": "2450000.00",
  "slow_movers": [
    { "product_id": 5, "name": "...", "quantity": 50, "days_without_sale": 45 }
  ]
}
```

---

## Notification Endpoints

### GET /notifications
**Response (200):**
```json
{
  "count": 5,
  "unread_count": 2,
  "results": [
    {
      "id": 1,
      "type": "order_confirmed",
      "message": "Your order #SH-10482 has been confirmed",
      "is_read": false,
      "created_at": "2026-10-05T11:00:00Z"
    }
  ]
}
```

### PATCH /notifications/{id}/read
**Response (200):** Updated notification

### POST /notifications/mark-all-read
**Response (200):** `{ "marked": 5 }`

---

## Status Values

### Order Status
`pending` -> `confirmed` -> `packed` -> `shipped` -> `delivered`
Any status -> `cancelled`

### Stock Status
- `in_stock` — quantity > low_stock_threshold
- `low_stock` — quantity <= low_stock_threshold
- `out_of_stock` — quantity == 0

### Payment Status
- `pending`
- `paid`
- `failed`
- `refunded`
