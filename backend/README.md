# Smart Hardware — Backend API

Django + Django REST Framework backend for the Smart Hardware Store.

## Setup

```bash
cd backend
python -m venv venv
source venv/bin/activate  # Windows: venv\Scripts\activate
pip install -r requirements.txt
```

## Configuration

Copy `.env.example` to `.env` and adjust:

```bash
cp .env.example .env
```

## Run

```bash
python manage.py migrate
python manage.py seed
python manage.py runserver
```

API runs at `http://localhost:8000/api/v1/`

## Default Credentials

| Role | Email | Password |
|---|---|---|
| Admin | admin@smarthardware.com.np | admin123 |
| Customer | demo@example.com | demo1234 |

## API Endpoints

| Method | Endpoint | Auth | Description |
|---|---|---|---|
| POST | /api/v1/auth/register/ | No | Register new user |
| POST | /api/v1/auth/login/ | No | Get JWT tokens |
| POST | /api/v1/auth/refresh/ | No | Refresh access token |
| GET | /api/v1/auth/me/ | Yes | Get current user profile |
| GET | /api/v1/products/ | No | List products (search, filter, sort) |
| GET | /api/v1/products/{id}/ | No | Product detail |
| GET | /api/v1/categories/ | No | List categories |
| GET | /api/v1/cart/ | Yes | Get user cart |
| POST | /api/v1/orders/ | Yes | Create order from cart |
| GET | /api/v1/orders/ | Yes | List user orders |
| GET | /api/v1/orders/{id}/ | Yes | Order detail |
| POST | /api/v1/orders/{id}/cancel/ | Yes | Cancel order |
| GET | /api/v1/notifications/ | Yes | List notifications |
| POST | /api/v1/notifications/mark_all_read/ | Yes | Mark all as read |
| GET | /api/v1/shipping/ | No | List shipping zones |
| POST | /api/v1/shipping/calculate/ | No | Calculate shipping fee |

## Shipping Zones

| Zone | Base Fee | Per Kg | Free Above | Est. Days |
|---|---|---|---|---|
| Kathmandu Valley | NPR 100 | NPR 20 | NPR 5,000 | 1 |
| Outside Valley | NPR 250 | NPR 50 | NPR 10,000 | 3 |
| Remote Areas | NPR 500 | NPR 100 | NPR 20,000 | 7 |

## Tech Stack

- Django 4.2+
- Django REST Framework
- SimpleJWT (authentication)
- django-cors-headers (CORS for frontend on :8080)
- SQLite (dev) / PostgreSQL (production)
