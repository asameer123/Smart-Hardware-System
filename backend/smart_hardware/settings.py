import os
from datetime import timedelta
from pathlib import Path
from urllib.parse import unquote, urlparse

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent

# Load backend/.env regardless of the current working directory.
load_dotenv(BASE_DIR / '.env')


def env_bool(name, default=False):
    return os.getenv(name, str(default)).strip().lower() in ('1', 'true', 'yes', 'on')


def env_list(name, default=''):
    return [item.strip() for item in os.getenv(name, default).split(',') if item.strip()]


SECRET_KEY = os.getenv('SECRET_KEY')
if not SECRET_KEY:
    raise ValueError('SECRET_KEY environment variable is required. Set it in .env')

DEBUG = env_bool('DEBUG', False)
ALLOWED_HOSTS = env_list('ALLOWED_HOSTS', 'localhost,127.0.0.1')


def database_from_url(url):
    """Resolve DATABASE_URL. SQLite stays the fallback for local development."""
    if not url:
        return {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': str(BASE_DIR / 'db.sqlite3'),
        }
    parsed = urlparse(url)
    scheme = parsed.scheme.lower()
    if scheme in ('sqlite', 'sqlite3'):
        # sqlite:///db.sqlite3 (relative to backend/) or sqlite:////abs/path
        raw = url.split(':///', 1)[1] if ':///' in url else ''
        if raw in ('', ':memory:'):
            name = ':memory:'
        elif raw.startswith('/'):
            name = raw
        else:
            name = str(BASE_DIR / raw)
        return {'ENGINE': 'django.db.backends.sqlite3', 'NAME': name}
    if scheme in ('postgres', 'postgresql'):
        return {
            'ENGINE': 'django.db.backends.postgresql',
            'NAME': parsed.path.lstrip('/'),
            'USER': unquote(parsed.username or ''),
            'PASSWORD': unquote(parsed.password or ''),
            'HOST': parsed.hostname or '',
            'PORT': str(parsed.port or ''),
            'CONN_MAX_AGE': int(os.getenv('DB_CONN_MAX_AGE', '60')),
        }
    raise ValueError(f'Unsupported DATABASE_URL scheme: {parsed.scheme}')


DATABASES = {'default': database_from_url(os.getenv('DATABASE_URL', ''))}

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'rest_framework',
    'rest_framework_simplejwt',
    'rest_framework_simplejwt.token_blacklist',
    'corsheaders',
    'django_filters',
    'drf_spectacular',
    'store',
]

MIDDLEWARE = [
    'corsheaders.middleware.CorsMiddleware',
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'smart_hardware.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'smart_hardware.wsgi.application'

AUTH_USER_MODEL = 'store.User'

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator', 'OPTIONS': {'min_length': 8}},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

LANGUAGE_CODE = 'en-us'
TIME_ZONE = 'Asia/Kathmandu'
USE_I18N = True
USE_TZ = True

STATIC_URL = 'static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'
MEDIA_URL = '/media/'
MEDIA_ROOT = BASE_DIR / 'media'

# Upload limits (product/banner images are validated further at upload time).
DATA_UPLOAD_MAX_MEMORY_SIZE = int(os.getenv('DATA_UPLOAD_MAX_MEMORY_SIZE', 10 * 1024 * 1024))
FILE_UPLOAD_MAX_MEMORY_SIZE = int(os.getenv('FILE_UPLOAD_MAX_MEMORY_SIZE', 10 * 1024 * 1024))

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': (
        'rest_framework_simplejwt.authentication.JWTAuthentication',
    ),
    'DEFAULT_PERMISSION_CLASSES': (
        'rest_framework.permissions.IsAuthenticated',
    ),
    'DEFAULT_PAGINATION_CLASS': 'store.pagination.StandardPagination',
    'PAGE_SIZE': 20,
    'DEFAULT_FILTER_BACKENDS': (
        'django_filters.rest_framework.DjangoFilterBackend',
        'rest_framework.filters.SearchFilter',
        'rest_framework.filters.OrderingFilter',
    ),
    'DEFAULT_THROTTLE_CLASSES': (
        'rest_framework.throttling.ScopedRateThrottle',
    ),
    'DEFAULT_THROTTLE_RATES': {
        'auth': os.getenv('THROTTLE_AUTH_RATE', '60/min'),
        'public': os.getenv('THROTTLE_PUBLIC_RATE', '600/min'),
        'payment': os.getenv('THROTTLE_PAYMENT_RATE', '120/min'),
    },
    'EXCEPTION_HANDLER': 'store.exceptions.api_exception_handler',
    'DEFAULT_SCHEMA_CLASS': 'drf_spectacular.openapi.AutoSchema',
}

# Machine-readable OpenAPI schema. Generated to docs/openapi.yaml by
# `manage.py generate_api_schema`; also served staff-only at /api/schema/.
SPECTACULAR_SETTINGS = {
    'TITLE': 'Smart Hardware API',
    'DESCRIPTION': (
        'E-commerce storefront and CRM API for Smart Hardware. '
        'All routes are versioned under /api/v1/ and require a trailing slash. '
        'Errors use the envelope {"error": {"code", "message", "fields"?}}.'
    ),
    'VERSION': '1.0.0',
    'SERVE_INCLUDE_SCHEMA': False,
    'COMPONENT_SPLIT_REQUEST': True,
    'SORT_OPERATIONS': False,
}

SIMPLE_JWT = {
    'ACCESS_TOKEN_LIFETIME': timedelta(minutes=int(os.getenv('JWT_ACCESS_MINUTES', '30'))),
    'REFRESH_TOKEN_LIFETIME': timedelta(days=int(os.getenv('JWT_REFRESH_DAYS', '7'))),
    'ROTATE_REFRESH_TOKENS': True,
    'BLACKLIST_AFTER_ROTATION': True,
    'UPDATE_LAST_LOGIN': True,
}

CORS_ALLOWED_ORIGINS = env_list(
    'CORS_ALLOWED_ORIGINS',
    'http://localhost:8080,http://127.0.0.1:8080',
)

# ---------------------------------------------------------------------------
# Payments — provider credentials come from the environment only.
# No secret is ever hardcoded, returned by an API, or written to logs.
# ---------------------------------------------------------------------------
ENVIRONMENT = os.getenv('ENVIRONMENT', 'development').strip().lower()
SITE_URL = os.getenv('SITE_URL', 'http://localhost:8000').rstrip('/')
FRONTEND_URL = os.getenv('FRONTEND_URL', 'http://localhost:8080').rstrip('/')

# HTTPS / cookie hardening for real deployments. Development keeps plain HTTP
# so the local storefront (:8080) and dev server keep working.
if ENVIRONMENT == 'production':
    SECURE_SSL_REDIRECT = env_bool('SECURE_SSL_REDIRECT', True)
    SESSION_COOKIE_SECURE = env_bool('SESSION_COOKIE_SECURE', True)
    CSRF_COOKIE_SECURE = env_bool('CSRF_COOKIE_SECURE', True)
    SECURE_HSTS_SECONDS = int(os.getenv('SECURE_HSTS_SECONDS', '31536000'))
    SECURE_HSTS_INCLUDE_SUBDOMAINS = env_bool('SECURE_HSTS_INCLUDE_SUBDOMAINS', False)
    SECURE_HSTS_PRELOAD = env_bool('SECURE_HSTS_PRELOAD', False)
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
    SECURE_CONTENT_TYPE_NOSNIFF = True
    SECURE_REFERRER_POLICY = 'strict-origin-when-cross-origin'
    X_FRAME_OPTIONS = 'DENY'

# Test-mode provider for automated tests and local demos. Off by default and
# refused when ENVIRONMENT=production.
PAYMENTS_TEST_MODE = env_bool('PAYMENTS_TEST_MODE', False)
if PAYMENTS_TEST_MODE and ENVIRONMENT == 'production':
    raise ValueError('PAYMENTS_TEST_MODE must never be enabled in production.')

KHALTI_SECRET_KEY = os.getenv('KHALTI_SECRET_KEY', '')
KHALTI_ENV = os.getenv('KHALTI_ENV', 'sandbox').strip().lower()
KHALTI_BASE_URL = os.getenv('KHALTI_BASE_URL', '').rstrip('/')

ESEWA_PRODUCT_CODE = os.getenv('ESEWA_PRODUCT_CODE', '')
ESEWA_SECRET_KEY = os.getenv('ESEWA_SECRET_KEY', '')
ESEWA_ENV = os.getenv('ESEWA_ENV', 'sandbox').strip().lower()
ESEWA_BASE_URL = os.getenv('ESEWA_BASE_URL', '').rstrip('/')

# eSewa QR fallback (manual verification): used when ePay v2 gateway credentials
# are absent, so customers can still pay by scanning the store's eSewa QR code.
# The QR image is public (non-secret) and served by the static frontend; finance
# staff confirm receipt in the CRM. Never marks a payment paid from the browser.
ESEWA_QR_ENABLED = env_bool('ESEWA_QR_ENABLED', True)
ESEWA_QR_IMAGE_URL = os.getenv('ESEWA_QR_IMAGE_URL', '/assets/img/payments/esewa-qr.jpeg').strip()
ESEWA_QR_ACCOUNT_NAME = os.getenv('ESEWA_QR_ACCOUNT_NAME', 'Sameer Ahmad').strip()
ESEWA_QR_PHONE = os.getenv('ESEWA_QR_PHONE', '9805927375').strip()

# HMAC secret used to sign test-mode webhooks (falls back to SECRET_KEY).
PAYMENTS_WEBHOOK_SECRET = os.getenv('PAYMENTS_WEBHOOK_SECRET', '')

# Offline bank-transfer instructions shown to customers when bank transfer is enabled.
BANK_NAME = os.getenv('BANK_NAME', '')
BANK_ACCOUNT_NAME = os.getenv('BANK_ACCOUNT_NAME', '')
BANK_ACCOUNT_NUMBER = os.getenv('BANK_ACCOUNT_NUMBER', '')
BANK_BRANCH = os.getenv('BANK_BRANCH', '')

# Transactional email (password reset). Console backend keeps local dev safe;
# production must set SMTP credentials via environment.
EMAIL_BACKEND = os.getenv(
    'EMAIL_BACKEND', 'django.core.mail.backends.console.EmailBackend',
)
EMAIL_HOST = os.getenv('EMAIL_HOST', '')
EMAIL_PORT = int(os.getenv('EMAIL_PORT', '587'))
EMAIL_HOST_USER = os.getenv('EMAIL_HOST_USER', '')
EMAIL_HOST_PASSWORD = os.getenv('EMAIL_HOST_PASSWORD', '')
EMAIL_USE_TLS = env_bool('EMAIL_USE_TLS', True)
DEFAULT_FROM_EMAIL = os.getenv('DEFAULT_FROM_EMAIL', 'Smart Hardware <no-reply@smarthardware.com.np>')

# Logging — never log request bodies or auth headers (secrets/tokens live there).
LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'formatters': {
        'standard': {
            'format': '[{asctime}] {levelname} {name}: {message}',
            'style': '{',
        },
    },
    'handlers': {
        'console': {
            'class': 'logging.StreamHandler',
            'formatter': 'standard',
        },
    },
    'root': {'handlers': ['console'], 'level': os.getenv('LOG_LEVEL', 'INFO')},
    'loggers': {
        'django.request': {'handlers': ['console'], 'level': 'WARNING', 'propagate': False},
        'store': {'handlers': ['console'], 'level': os.getenv('LOG_LEVEL', 'INFO'), 'propagate': False},
    },
}
