"""Payment provider abstraction + orchestration.

Security rules enforced here:
- A browser redirect or callback query string is NEVER trusted to mark a payment
  successful. Every online provider is verified server-to-server (Khalti lookup
  API, eSewa signature + status API, or the test-mode provider's signed webhook
  state) and the verified amount, currency and order reference are compared with
  our own records before anything changes.
- Finalization is transactional and idempotent: duplicate callbacks/webhooks
  return the existing state, stock is committed once, and provider references
  are unique.
- Failed / cancelled / expired payments cancel the pending order, release or
  restore stock reservations and restore coupon usage.
- Provider secrets only live in environment settings and are never written to
  PaymentAttempt payloads, API responses or logs.
"""
import base64
import hashlib
import hmac
import json
import logging
import uuid
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from urllib import error as urlerror
from urllib import parse as urlparse
from urllib import request as urlrequest

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import DecimalField, Sum, Value
from django.db.models.functions import Coalesce
from django.utils import timezone

from ..models import (
    Notification, Order, Payment, PaymentAttempt, Refund, StockReservation,
    StorefrontSettings,
)
from . import inventory as inventory_service
from . import orders as order_service
from .errors import ServiceError

logger = logging.getLogger(__name__)

MONEY_FIELD = DecimalField(max_digits=16, decimal_places=2)


def _money(value):
    try:
        return Decimal(str(value)).quantize(Decimal('0.01'))
    except (InvalidOperation, TypeError, ValueError):
        return None


def _safe_payload(value):
    """JSON-safe copy with secret-looking keys stripped (defense in depth)."""
    def scrub(obj):
        if isinstance(obj, dict):
            cleaned = {}
            for key, item in obj.items():
                lowered = str(key).lower()
                if any(token in lowered for token in ('secret', 'authorization', 'token', 'password')):
                    continue
                cleaned[str(key)] = scrub(item)
            return cleaned
        if isinstance(obj, (list, tuple)):
            return [scrub(item) for item in obj]
        if isinstance(obj, (str, int, float, bool)) or obj is None:
            return obj
        if isinstance(obj, Decimal):
            return str(obj)
        return str(obj)
    return scrub(value or {})


# ---------------------------------------------------------------------------
# Configuration helpers (always read from django.conf.settings so tests can
# override them cleanly).
# ---------------------------------------------------------------------------

def test_mode_enabled():
    return bool(getattr(settings, 'PAYMENTS_TEST_MODE', False))


def khalti_config():
    secret = str(getattr(settings, 'KHALTI_SECRET_KEY', '') or '').strip()
    env = str(getattr(settings, 'KHALTI_ENV', 'sandbox') or 'sandbox').strip().lower()
    base = str(getattr(settings, 'KHALTI_BASE_URL', '') or '').strip().rstrip('/')
    if not base:
        base = 'https://khalti.com/api/v2' if env == 'production' else 'https://dev.khalti.com/api/v2'
    return {'secret': secret, 'env': env, 'base': base, 'configured': bool(secret)}


def esewa_qr_details():
    """Public eSewa QR fallback details (no secrets)."""
    enabled = bool(getattr(settings, 'ESEWA_QR_ENABLED', True))
    image_url = str(getattr(settings, 'ESEWA_QR_IMAGE_URL', '') or '').strip()
    return {
        'mode': 'qr',
        'enabled': enabled,
        'image_url': image_url,
        'account_name': str(getattr(settings, 'ESEWA_QR_ACCOUNT_NAME', '') or '').strip(),
        'phone': str(getattr(settings, 'ESEWA_QR_PHONE', '') or '').strip(),
        'available': enabled and bool(image_url),
    }


def esewa_config():
    product_code = str(getattr(settings, 'ESEWA_PRODUCT_CODE', '') or '').strip()
    secret = str(getattr(settings, 'ESEWA_SECRET_KEY', '') or '').strip()
    env = str(getattr(settings, 'ESEWA_ENV', 'sandbox') or 'sandbox').strip().lower()
    base = str(getattr(settings, 'ESEWA_BASE_URL', '') or '').strip().rstrip('/')
    if not base:
        base = 'https://epay.esewa.com.np' if env == 'production' else 'https://rc-epay.esewa.com.np'
    qr = esewa_qr_details()
    gateway_configured = bool(product_code and secret)
    return {
        'product_code': product_code,
        'secret': secret,
        'env': env,
        'base': base,
        'form_url': f'{base}/api/epay/main/v2/form',
        'status_url': f'{base}/api/epay/transaction/status/',
        # 'configured' means the signed ePay gateway is configured; QR is separate.
        'gateway_configured': gateway_configured,
        'configured': gateway_configured,
        'qr': qr,
    }


def esewa_qr_instructions(payment, qr=None):
    """Non-secret QR payment instructions for one specific order/payment."""
    qr = qr or esewa_qr_details()
    return {
        **qr,
        'amount': f'{Decimal(payment.amount):.2f}',
        'order_number': payment.order.order_number,
        'currency': payment.currency or 'NPR',
        'message': (
            'Scan the eSewa QR code in the eSewa app, send the exact order total, '
            f'and include order number {payment.order.order_number} in the payment note. '
            'The store verifies the transfer manually and updates the order status.'
        ),
    }


def bank_details():
    return {
        'bank_name': str(getattr(settings, 'BANK_NAME', '') or '').strip(),
        'account_name': str(getattr(settings, 'BANK_ACCOUNT_NAME', '') or '').strip(),
        'account_number': str(getattr(settings, 'BANK_ACCOUNT_NUMBER', '') or '').strip(),
        'branch': str(getattr(settings, 'BANK_BRANCH', '') or '').strip(),
    }


# ---------------------------------------------------------------------------
# HTTP helper (patchable in tests; never logs secrets or bodies)
# ---------------------------------------------------------------------------

class ProviderHTTPError(Exception):
    def __init__(self, message, status=None, body=None):
        super().__init__(message)
        self.status = status
        self.body = body


def _http_json(method, url, payload=None, headers=None, timeout=15):
    method = method.upper()
    req_headers = {'Accept': 'application/json'}
    req_headers.update(headers or {})
    data = None
    if payload is not None and method == 'GET':
        query = urlparse.urlencode({k: '' if v is None else v for k, v in payload.items()})
        url = f'{url}{"&" if "?" in url else "?"}{query}'
    elif payload is not None:
        data = json.dumps(payload).encode('utf-8')
        req_headers['Content-Type'] = 'application/json'
    req = urlrequest.Request(url, data=data, headers=req_headers, method=method)
    try:
        with urlrequest.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
            status_code = getattr(resp, 'status', 200) or 200
    except urlerror.HTTPError as exc:
        body = None
        try:
            body = exc.read()[:1000]
        except Exception:
            body = None
        raise ProviderHTTPError(f'Provider returned HTTP {exc.code}.', status=exc.code, body=body) from None
    except Exception:
        raise ProviderHTTPError('Provider request failed.', status=None) from None
    if not raw:
        return {}
    try:
        parsed = json.loads(raw.decode('utf-8'))
    except (ValueError, UnicodeDecodeError):
        raise ProviderHTTPError('Provider returned an invalid response.', status=status_code)
    if status_code >= 400:
        raise ProviderHTTPError('Provider returned an error response.', status=status_code, body=parsed)
    if isinstance(parsed, dict):
        return parsed
    return {'data': parsed}


# ---------------------------------------------------------------------------
# Verification result + provider interface
# ---------------------------------------------------------------------------

@dataclass
class VerificationResult:
    outcome: str  # 'success' | 'pending' | 'failed' | 'cancelled'
    amount: Decimal = None
    currency: str = 'NPR'
    provider_reference: str = ''
    order_reference: str = ''
    message: str = ''
    raw: dict = field(default_factory=dict)


class PaymentProvider:
    code = ''
    label = ''
    supports_refund = False

    def is_configured(self):
        return True

    def initiate(self, payment, context):
        raise NotImplementedError

    def verify(self, payment, attempt, payload=None):
        raise NotImplementedError

    def refund(self, payment, refund):
        raise ServiceError(
            'REFUND_NOT_SUPPORTED',
            f'{self.label or self.code} does not support automated refunds.',
        )


# ---------------------------------------------------------------------------
# Khalti ePayment
# ---------------------------------------------------------------------------

class KhaltiProvider(PaymentProvider):
    code = 'khalti'
    label = 'Khalti'
    supports_refund = True

    def is_configured(self):
        return khalti_config()['configured']

    def _headers(self):
        return {'Authorization': f"Key {khalti_config()['secret']}"}

    def initiate(self, payment, context):
        cfg = khalti_config()
        if not cfg['configured']:
            raise ServiceError('PAYMENT_PROVIDER_UNAVAILABLE', 'Khalti is not configured.', status_code=400)
        order = payment.order
        amount_paisa = int((Decimal(payment.amount) * 100).to_integral_value())
        payload = {
            'return_url': context['callbacks']['khalti'],
            'website_url': context.get('website_url') or getattr(settings, 'SITE_URL', 'http://localhost:8000'),
            'amount': amount_paisa,
            'purchase_order_id': order.order_number,
            'purchase_order_name': f'Order #{order.order_number}',
            'customer_info': {
                'name': order.shipping_name or order.user.get_full_name().strip() or order.user.username,
                'email': order.user.email or 'customer@example.com',
                'phone': order.shipping_phone or getattr(order.user, 'phone', '') or '9800000000',
            },
        }
        try:
            data = _http_json('POST', f"{cfg['base']}/epayment/initiate/", payload=payload, headers=self._headers())
        except ProviderHTTPError:
            raise ServiceError(
                'PAYMENT_PROVIDER_ERROR',
                'Could not initiate Khalti payment. Please try again.',
                status_code=502,
            )
        pidx = str(data.get('pidx') or '').strip()
        payment_url = str(data.get('payment_url') or '').strip()
        if not pidx or not payment_url:
            raise ServiceError(
                'PAYMENT_PROVIDER_ERROR',
                'Khalti returned an incomplete initiation response.',
                status_code=502,
            )
        return {
            'reference': pidx,
            'redirect_url': payment_url,
            'fields': None,
            'http_method': 'GET',
            'request_payload': _safe_payload(payload),
            'response_payload': _safe_payload({
                'pidx': pidx,
                'payment_url': payment_url,
                'expires_at': data.get('expires_at'),
                'expires_in': data.get('expires_in'),
            }),
        }

    def verify(self, payment, attempt, payload=None):
        cfg = khalti_config()
        if not cfg['configured']:
            raise ServiceError('PAYMENT_PROVIDER_UNAVAILABLE', 'Khalti is not configured.', status_code=400)
        payload = payload or {}
        pidx = str((attempt.reference if attempt is not None else '') or payload.get('pidx') or '').strip()
        if not pidx:
            return VerificationResult(outcome='failed', message='Missing Khalti reference.')
        try:
            data = _http_json(
                'POST', f"{cfg['base']}/epayment/lookup/",
                payload={'pidx': pidx}, headers=self._headers(),
            )
        except ProviderHTTPError:
            raise ServiceError(
                'PAYMENT_PROVIDER_ERROR',
                'Could not verify Khalti payment. Please try again.',
                status_code=502,
            )
        raw = _safe_payload({
            key: data.get(key) for key in (
                'pidx', 'total_amount', 'status', 'transaction_id',
                'purchase_order_id', 'fee', 'refunded',
            ) if key in data
        })
        status = str(data.get('status') or '').strip()
        total_paisa = data.get('total_amount')
        amount = None
        if total_paisa is not None:
            try:
                amount = _money(Decimal(str(total_paisa)) / Decimal('100'))
            except InvalidOperation:
                amount = None
        transaction_id = str(data.get('transaction_id') or '').strip()
        if status == 'Completed':
            return VerificationResult(
                outcome='success',
                amount=amount,
                currency='NPR',
                provider_reference=transaction_id or pidx,
                order_reference=str(data.get('purchase_order_id') or '').strip(),
                raw=raw,
            )
        if status in ('Pending', 'Initiated'):
            return VerificationResult(
                outcome='pending', amount=amount, raw=raw,
                message='Waiting for Khalti confirmation.',
            )
        return VerificationResult(
            outcome='failed',
            amount=amount,
            provider_reference=transaction_id,
            order_reference=str(data.get('purchase_order_id') or '').strip(),
            message=f'Khalti payment {status or "failed"}.',
            raw=raw,
        )

    def refund(self, payment, refund):
        cfg = khalti_config()
        if not cfg['configured']:
            raise ServiceError('PAYMENT_PROVIDER_UNAVAILABLE', 'Khalti is not configured.', status_code=400)
        if not payment.provider_reference:
            raise ServiceError('REFUND_PROVIDER_ERROR', 'Khalti transaction reference is missing.', status_code=400)
        payload = {
            'transaction_id': payment.provider_reference,
            'amount': int((Decimal(refund.amount) * 100).to_integral_value()),
        }
        try:
            data = _http_json(
                'POST', f"{cfg['base']}/epayment/refund/",
                payload=payload, headers=self._headers(),
            )
        except ProviderHTTPError as exc:
            raise ServiceError(
                'REFUND_PROVIDER_ERROR',
                'Khalti rejected the refund request.',
                status_code=502 if exc.status is None or exc.status >= 500 else 400,
            )
        reference = str(
            data.get('refund_id') or data.get('transaction_id')
            or f'KHALTI-RF-{uuid.uuid4().hex[:12].upper()}'
        )
        return {
            'success': True,
            'provider_reference': reference,
            'raw': _safe_payload({k: data.get(k) for k in ('refund_id', 'transaction_id', 'status') if k in data}),
        }


# ---------------------------------------------------------------------------
# eSewa ePay v2
# ---------------------------------------------------------------------------

def esewa_sign_fields(fields, signed_field_names, secret):
    """HMAC-SHA256 (base64) over comma-joined ``name=value`` pairs in order."""
    names = [name.strip() for name in str(signed_field_names or '').split(',') if name.strip()]
    message = ','.join(f'{name}={fields.get(name, "")}' for name in names)
    digest = hmac.new(
        str(secret).encode('utf-8'), message.encode('utf-8'), hashlib.sha256,
    ).digest()
    return base64.b64encode(digest).decode('ascii')


def esewa_verify_signature(fields, secret):
    if not isinstance(fields, dict):
        return False
    signed_names = str(fields.get('signed_field_names') or '').strip()
    provided = str(fields.get('signature') or '').strip()
    names = [name.strip() for name in signed_names.split(',') if name.strip()]
    if not provided or not names:
        return False
    if not {'transaction_uuid', 'total_amount', 'product_code'}.issubset(set(names)):
        return False
    if any(name not in fields for name in names):
        return False
    expected = esewa_sign_fields(fields, signed_names, secret)
    return hmac.compare_digest(expected, provided)


def decode_esewa_data(encoded):
    """Decode eSewa's base64 callback payload. Returns dict or None."""
    if not encoded:
        return None
    try:
        padded = str(encoded) + '=' * (-len(str(encoded)) % 4)
        decoded = base64.b64decode(padded, validate=False).decode('utf-8')
        data = json.loads(decoded)
        return data if isinstance(data, dict) else None
    except Exception:
        return None


class EsewaProvider(PaymentProvider):
    code = 'esewa'
    label = 'eSewa'
    supports_refund = False

    def is_configured(self):
        cfg = esewa_config()
        return cfg['gateway_configured'] or cfg['qr']['available']

    def initiate(self, payment, context):
        cfg = esewa_config()
        order = payment.order
        if not cfg['gateway_configured'] and cfg['qr']['available']:
            # Manual eSewa QR mode: no gateway redirect, no browser-trusted
            # confirmation. The payment stays pending until finance verifies it.
            instructions = esewa_qr_instructions(payment, cfg['qr'])
            return {
                'reference': f'QR-{order.order_number}',
                'redirect_url': None,
                'fields': None,
                'http_method': None,
                'instructions': instructions,
                'request_payload': {'order_number': order.order_number, 'mode': 'qr'},
                'response_payload': {'instructions_issued': True, 'mode': 'qr'},
            }
        if not cfg['gateway_configured']:
            raise ServiceError('PAYMENT_PROVIDER_UNAVAILABLE', 'eSewa is not configured.', status_code=400)
        total = f'{Decimal(payment.amount):.2f}'
        transaction_uuid = f'{order.order_number}-{uuid.uuid4().hex[:10].upper()}'
        signed_field_names = 'total_amount,transaction_uuid,product_code'
        fields = {
            'amount': total,
            'tax_amount': '0',
            'total_amount': total,
            'product_service_charge': '0',
            'product_delivery_charge': '0',
            'product_code': cfg['product_code'],
            'transaction_uuid': transaction_uuid,
            'success_url': context['callbacks']['esewa'],
            'failure_url': context['callbacks']['esewa'],
            'signed_field_names': signed_field_names,
        }
        fields['signature'] = esewa_sign_fields(fields, signed_field_names, cfg['secret'])
        return {
            'reference': transaction_uuid,
            'redirect_url': cfg['form_url'],
            'fields': fields,
            'http_method': 'POST',
            'request_payload': _safe_payload(fields),
            'response_payload': {'form_url': cfg['form_url']},
        }

    def verify(self, payment, attempt, payload=None):
        cfg = esewa_config()
        if not cfg['configured']:
            raise ServiceError('PAYMENT_PROVIDER_UNAVAILABLE', 'eSewa is not configured.', status_code=400)
        payload = payload or {}
        decoded = None
        if payload.get('data'):
            decoded = decode_esewa_data(payload.get('data'))
            if decoded is None:
                return VerificationResult(outcome='failed', message='Invalid eSewa callback data.')
            if not esewa_verify_signature(decoded, cfg['secret']):
                raise ServiceError('INVALID_SIGNATURE', 'Invalid eSewa signature.', status_code=400)
        transaction_uuid = str(
            (decoded or {}).get('transaction_uuid') or payload.get('transaction_uuid')
            or (attempt.reference if attempt is not None else '') or ''
        ).strip()
        if not transaction_uuid:
            return VerificationResult(outcome='failed', message='Missing eSewa transaction reference.')
        if attempt is not None and attempt.reference and transaction_uuid != attempt.reference:
            return VerificationResult(
                outcome='failed',
                message='eSewa transaction reference does not match the initiated payment.',
                raw={'transaction_uuid': transaction_uuid},
            )
        try:
            data = _http_json('GET', cfg['status_url'], payload={
                'product_code': cfg['product_code'],
                'total_amount': f'{Decimal(payment.amount):.2f}',
                'transaction_uuid': transaction_uuid,
            })
        except ProviderHTTPError:
            raise ServiceError(
                'PAYMENT_PROVIDER_ERROR',
                'Could not verify eSewa payment. Please try again.',
                status_code=502,
            )
        raw = _safe_payload({
            key: data.get(key) for key in (
                'product_code', 'transaction_uuid', 'total_amount', 'status', 'ref_id',
            ) if key in data
        })
        status = str(data.get('status') or '').strip().upper()
        returned_uuid = str(data.get('transaction_uuid') or transaction_uuid).strip()
        returned_code = str(data.get('product_code') or '').strip()
        amount = _money(data.get('total_amount')) if data.get('total_amount') is not None else None
        if status == 'COMPLETE':
            if returned_uuid and returned_uuid != transaction_uuid:
                return VerificationResult(
                    outcome='failed', amount=amount, raw=raw,
                    message='eSewa returned a different transaction reference.',
                )
            if returned_code and returned_code != cfg['product_code']:
                return VerificationResult(
                    outcome='failed', amount=amount, raw=raw,
                    message='eSewa returned a different product code.',
                )
            return VerificationResult(
                outcome='success',
                amount=amount,
                currency='NPR',
                provider_reference=str(data.get('ref_id') or transaction_uuid),
                order_reference=payment.order.order_number,
                raw=raw,
            )
        if status in ('PENDING', 'AMBIGUOUS'):
            return VerificationResult(outcome='pending', amount=amount, raw=raw, message='Waiting for eSewa confirmation.')
        return VerificationResult(outcome='failed', amount=amount, message=f'eSewa payment {status or "failed"}.', raw=raw)


# ---------------------------------------------------------------------------
# Test-mode provider (simulated wallet; enabled only via PAYMENTS_TEST_MODE)
# ---------------------------------------------------------------------------

class TestModeProvider(PaymentProvider):
    code = 'test'
    label = 'Test Wallet (sandbox)'
    supports_refund = True

    def is_configured(self):
        return test_mode_enabled()

    def _require_enabled(self):
        if not test_mode_enabled():
            raise ServiceError(
                'PAYMENT_PROVIDER_UNAVAILABLE',
                'Test payment mode is disabled.',
                status_code=404,
            )

    def initiate(self, payment, context):
        self._require_enabled()
        order = payment.order
        reference = f'TEST-{uuid.uuid4().hex[:20].upper()}'
        callback = context['callbacks']['test']
        redirect_url = f'{callback}{"&" if "?" in callback else "?"}reference={reference}'
        return {
            'reference': reference,
            'redirect_url': redirect_url,
            'fields': None,
            'http_method': 'GET',
            'request_payload': {'order_number': order.order_number, 'amount': str(payment.amount), 'reference': reference},
            'response_payload': {
                'reference': reference,
                'state': 'pending',
                'amount': str(payment.amount),
                'order_number': order.order_number,
            },
        }

    def verify(self, payment, attempt, payload=None):
        self._require_enabled()
        if attempt is None:
            return VerificationResult(outcome='failed', message='Test payment attempt not found.')
        state_data = dict(attempt.response_payload or {})
        state = str(state_data.get('state') or 'pending').lower()
        amount = _money(state_data.get('amount')) if state_data.get('amount') is not None else None
        order_ref = str(state_data.get('order_number') or '')
        transaction_id = str(state_data.get('transaction_id') or '')
        raw = _safe_payload({
            'state': state,
            'amount': str(amount) if amount is not None else None,
            'order_number': order_ref,
            'transaction_id': transaction_id,
        })
        if state == 'success':
            return VerificationResult(
                outcome='success',
                amount=amount,
                currency='NPR',
                provider_reference=transaction_id or f'TEST-TXN-{attempt.reference}',
                order_reference=order_ref,
                raw=raw,
            )
        if state == 'failed':
            return VerificationResult(outcome='failed', amount=amount, raw=raw, message='Test payment failed.')
        if state == 'cancelled':
            return VerificationResult(outcome='cancelled', amount=amount, raw=raw, message='Test payment cancelled.')
        return VerificationResult(outcome='pending', amount=amount, raw=raw, message='Waiting for signed test webhook.')

    def refund(self, payment, refund):
        self._require_enabled()
        return {
            'success': True,
            'provider_reference': f'TEST-RF-{uuid.uuid4().hex[:12].upper()}',
            'raw': {'refunded': str(refund.amount)},
        }


# ---------------------------------------------------------------------------
# COD & Bank transfer
# ---------------------------------------------------------------------------

class CodProvider(PaymentProvider):
    code = 'cod'
    label = 'Cash on Delivery'
    supports_refund = False

    def initiate(self, payment, context):
        raise ServiceError(
            'PAYMENT_NOT_REQUIRED',
            'Cash on Delivery is collected when the order is delivered.',
            status_code=400,
        )

    def verify(self, payment, attempt, payload=None):
        return VerificationResult(outcome='pending', message='COD is collected on delivery.')


class BankTransferProvider(PaymentProvider):
    code = 'bank'
    label = 'Bank Transfer'
    supports_refund = False

    def initiate(self, payment, context):
        details = bank_details()
        return {
            'reference': payment.order.order_number,
            'redirect_url': None,
            'fields': None,
            'http_method': None,
            'instructions': details,
            'request_payload': {'order_number': payment.order.order_number},
            'response_payload': {'instructions_issued': True},
        }

    def verify(self, payment, attempt, payload=None):
        return VerificationResult(outcome='pending', message='Bank transfer is verified by finance staff.')


PROVIDERS = {
    'khalti': KhaltiProvider,
    'esewa': EsewaProvider,
    'test': TestModeProvider,
    'cod': CodProvider,
    'bank': BankTransferProvider,
}

METHOD_TO_PROVIDER = {
    Payment.Method.KHALTI: 'khalti',
    Payment.Method.ESEWA: 'esewa',
    Payment.Method.TEST: 'test',
    Payment.Method.BANK: 'bank',
    Payment.Method.COD: 'cod',
}

PROVIDER_TO_METHOD = {
    'khalti': Payment.Method.KHALTI,
    'esewa': Payment.Method.ESEWA,
    'test': Payment.Method.TEST,
    'bank': Payment.Method.BANK,
    'cod': Payment.Method.COD,
}


def get_provider(code):
    cls = PROVIDERS.get(str(code or '').strip().lower())
    if cls is None:
        raise ServiceError('INVALID_PAYMENT_PROVIDER', 'Unsupported payment provider.', status_code=400)
    return cls()


# ---------------------------------------------------------------------------
# Payment-method toggles & public methods info
# ---------------------------------------------------------------------------

def _toggle(payment_methods, key):
    if not isinstance(payment_methods, dict):
        return None
    entry = payment_methods.get(key)
    if isinstance(entry, dict) and 'enabled' in entry:
        return bool(entry['enabled'])
    return None


def is_method_enabled(method):
    """Whether the storefront settings allow this order payment method."""
    method = str(method or 'cod').strip().lower()
    site = StorefrontSettings.load()
    pm = site.payment_methods
    own = _toggle(pm, method)
    if own is not None:
        return own
    if method in ('khalti', 'esewa', 'ewallet'):
        legacy = _toggle(pm, 'ewallet')
        if legacy is not None:
            return legacy
    return True


def payment_methods_info():
    khalti = KhaltiProvider()
    esewa = EsewaProvider()
    esewa_cfg = esewa_config()
    qr = esewa_cfg['qr']
    gateway_mode = esewa_cfg['gateway_configured']
    qr_mode = not gateway_mode and qr['available']
    test_on = test_mode_enabled()
    details = bank_details()
    bank_configured = bool(details.get('account_number'))
    esewa_method = {
        'label': 'eSewa',
        'enabled': is_method_enabled('esewa'),
        'available': esewa.is_configured(),
        'provider': 'esewa',
        'mode': 'gateway' if gateway_mode else ('qr' if qr_mode else ''),
    }
    if qr_mode:
        esewa_method['instructions'] = qr
    return {
        'test_mode': test_on,
        'methods': {
            'cod': {
                'label': 'Cash on Delivery',
                'enabled': is_method_enabled('cod'),
                'available': True,
                'provider': 'cod',
            },
            'khalti': {
                'label': 'Khalti',
                'enabled': is_method_enabled('khalti'),
                'available': khalti.is_configured(),
                'provider': 'khalti',
            },
            'esewa': esewa_method,
            'test': {
                'label': 'Test Wallet (sandbox)',
                'enabled': test_on,
                'available': test_on,
                'provider': 'test',
            },
            'bank': {
                'label': 'Bank Transfer',
                'enabled': is_method_enabled('bank'),
                'available': True,
                'provider': 'bank',
                'instructions': details if bank_configured else {},
            },
        },
        'bank_details': details if bank_configured else {},
        'esewa_qr': qr,
    }


# ---------------------------------------------------------------------------
# Provider resolution for an order/payment
# ---------------------------------------------------------------------------

def resolve_provider_code(payment):
    order = payment.order
    method = str(order.payment_method or '').strip().lower()
    if method == Order.PaymentMethod.COD:
        return 'cod'
    if method == Order.PaymentMethod.BANK:
        return 'bank'
    if method == Order.PaymentMethod.KHALTI:
        return 'khalti'
    if method == Order.PaymentMethod.ESEWA:
        return 'esewa'
    # Legacy 'ewallet' method: prefer test mode (when explicitly enabled), then
    # a configured gateway, and finally fall back to eSewa so the error message
    # names a concrete provider.
    if method == Order.PaymentMethod.EWALLET:
        if test_mode_enabled():
            return 'test'
        if esewa_config()['configured']:
            return 'esewa'
        if khalti_config()['configured']:
            return 'khalti'
        return 'esewa'
    return method


def resolve_provider_for_payment(payment):
    return get_provider(resolve_provider_code(payment))


# ---------------------------------------------------------------------------
# Initiation
# ---------------------------------------------------------------------------

@transaction.atomic
def initiate_payment(payment, callbacks, website_url=''):
    """Create a provider session for a pending order payment.

    ``callbacks`` maps provider code -> absolute callback URL. Returns
    ``(response_dict, attempt)``.
    """
    payment = Payment.objects.select_for_update().select_related('order__user').get(pk=payment.pk)
    order = Order.objects.select_for_update().get(pk=payment.order_id)
    if payment.method == Payment.Method.COD or order.payment_method == Order.PaymentMethod.COD:
        raise ServiceError(
            'PAYMENT_NOT_REQUIRED',
            'Cash on Delivery is collected when the order is delivered.',
            status_code=400,
        )
    if payment.status in (Payment.Status.SUCCESS, Payment.Status.REFUNDED):
        raise ServiceError('PAYMENT_ALREADY_PAID', 'This payment has already been completed.', status_code=400)
    if payment.status == Payment.Status.CANCELLED:
        raise ServiceError('INVALID_PAYMENT_STATE', 'This payment is no longer payable.', status_code=400)
    if order.status != Order.Status.PENDING:
        raise ServiceError('INVALID_PAYMENT_STATE', 'This order is not awaiting payment.', status_code=400)
    if not is_method_enabled(order.payment_method):
        raise ServiceError('PAYMENT_METHOD_DISABLED', 'This payment method is currently unavailable.', status_code=400)

    provider = resolve_provider_for_payment(payment)
    if not provider.is_configured():
        raise ServiceError(
            'PAYMENT_PROVIDER_UNAVAILABLE',
            f'{provider.label} is not configured.',
            status_code=400,
        )
    context = {
        'callbacks': callbacks,
        'website_url': website_url or getattr(settings, 'SITE_URL', 'http://localhost:8000'),
    }
    try:
        result = provider.initiate(payment, context)
    except ServiceError:
        raise
    except Exception:
        logger.exception('Unexpected error initiating payment')
        raise ServiceError(
            'PAYMENT_PROVIDER_ERROR',
            'Could not initiate the payment. Please try again.',
            status_code=502,
        )

    new_method = PROVIDER_TO_METHOD.get(provider.code)
    if new_method and payment.method != new_method:
        payment.method = new_method
    instructions_only = result.get('instructions') is not None
    if provider.code not in ('bank', 'cod') and not instructions_only:
        payment.status = Payment.Status.INITIATED
    payment.save(update_fields=['method', 'status', 'updated_at'])

    attempt = PaymentAttempt.objects.create(
        payment=payment,
        provider=provider.code,
        status='instructions_issued' if instructions_only else 'initiated',
        reference=result.get('reference') or '',
        amount=payment.amount,
        request_payload=_safe_payload(result.get('request_payload') or {}),
        response_payload=_safe_payload(result.get('response_payload') or {}),
    )
    response = {
        'payment_id': payment.id,
        'order_id': order.id,
        'order_number': order.order_number,
        'method': payment.method,
        'requested_method': order.payment_method,
        'provider': provider.code,
        'status': payment.status,
        'amount': str(payment.amount),
        'currency': payment.currency,
        'redirect_url': result.get('redirect_url'),
        'fields': result.get('fields'),
        'http_method': result.get('http_method'),
        'reference': attempt.reference,
    }
    if result.get('instructions') is not None:
        response['instructions'] = result.get('instructions')
    return response, attempt


# ---------------------------------------------------------------------------
# Attempt lookups
# ---------------------------------------------------------------------------

def canonical_attempt(provider=None, reference=''):
    """Return the initiation attempt for a provider reference.

    Invariant: initiation attempts carry the provider reference; verification
    and refund log entries always have ``reference=''`` so they can never be
    mistaken for the canonical provider state.
    """
    reference = str(reference or '').strip()
    if not reference:
        return None
    qs = PaymentAttempt.objects.select_related('payment__order', 'payment__order__user').filter(reference=reference)
    if provider:
        qs = qs.filter(provider=provider)
    return qs.order_by('id').first()


def latest_provider_attempt(payment):
    # Offline instructions (bank transfer / eSewa QR) are verified by finance
    # staff, never by a customer-triggered provider lookup.
    return (
        payment.attempts.filter(reference__gt='')
        .exclude(provider__in=['cod', 'bank'])
        .exclude(status='instructions_issued')
        .order_by('-id').first()
    )


# ---------------------------------------------------------------------------
# Verification & finalization
# ---------------------------------------------------------------------------

def _notify_payment(order, message):
    try:
        Notification.objects.create(user=order.user, type=Notification.Type.PAYMENT, message=message)
    except Exception:
        logger.exception('Failed to create payment notification')


def _result_payload(payment, order, provider_code, outcome, message='', idempotent=False):
    return {
        'provider': provider_code,
        'outcome': outcome,
        'verified': outcome == 'success',
        'status': payment.status,
        'payment_status': order.payment_status,
        'order_status': order.status,
        'order_id': order.id,
        'order_number': order.order_number,
        'payment_id': payment.id,
        'provider_reference': payment.provider_reference or '',
        'message': message,
        'idempotent': idempotent,
    }


def apply_verification(payment, attempt, result, payload=None):
    """Validate a provider VerificationResult and finalize idempotently.

    Verification errors (amount/order/reference mismatch) are logged on the
    payment and raised as ServiceError *after* the log row is committed, so the
    payment is never marked paid on a mismatch.
    """
    if not isinstance(result, VerificationResult):
        raise ServiceError('PAYMENT_PROVIDER_ERROR', 'Invalid verification result.', status_code=502)
    provider_code = (attempt.provider if attempt is not None else '') or result.raw.get('provider') or ''
    error = None
    error_status = 400
    with transaction.atomic():
        payment = Payment.objects.select_for_update().select_related('order__user').get(pk=payment.pk)
        order = Order.objects.select_for_update().get(pk=payment.order_id)
        if not provider_code:
            provider_code = METHOD_TO_PROVIDER.get(payment.method, '')
        outcome = result.outcome
        message = result.message or ''
        idempotent = False

        if attempt is not None:
            try:
                attempt = PaymentAttempt.objects.select_for_update().get(pk=attempt.pk)
            except PaymentAttempt.DoesNotExist:
                attempt = None

        if outcome == 'success':
            if payment.status in (Payment.Status.SUCCESS, Payment.Status.REFUNDED):
                outcome = 'success'
                idempotent = True
                message = message or 'Payment was already verified.'
            else:
                expected_amount = _money(payment.amount)
                verified_amount = _money(result.amount) if result.amount is not None else None
                currency = str(result.currency or '').strip().upper()
                reference = str(result.provider_reference or '').strip()
                order_ref = str(result.order_reference or '').strip()
                if currency and currency not in ('NPR', 'NPR.'):
                    error = ('PAYMENT_CURRENCY_MISMATCH', f'Verified currency {currency} does not match NPR.')
                elif verified_amount is None or verified_amount != expected_amount:
                    error = (
                        'PAYMENT_AMOUNT_MISMATCH',
                        f'Verified amount {verified_amount} does not match the order total {expected_amount}.',
                    )
                elif order_ref != order.order_number:
                    error = (
                        'PAYMENT_ORDER_MISMATCH',
                        'Verified payment does not belong to this order.',
                    )
                elif not reference:
                    error = ('PAYMENT_REFERENCE_MISSING', 'Provider did not return a transaction reference.')
                elif Payment.objects.filter(provider_reference=reference).exclude(pk=payment.pk).exists():
                    error = ('DUPLICATE_PROVIDER_REFERENCE', 'This provider reference is already used by another payment.')
                elif order.status in (Order.Status.CANCELLED, Order.Status.REFUNDED):
                    error = ('ORDER_NOT_PAYABLE', 'This order is no longer payable.')
                else:
                    payment.status = Payment.Status.SUCCESS
                    payment.provider_reference = reference
                    payment.paid_at = timezone.now()
                    try:
                        with transaction.atomic():
                            payment.save(update_fields=['status', 'provider_reference', 'paid_at', 'updated_at'])
                    except IntegrityError:
                        error = ('DUPLICATE_PROVIDER_REFERENCE', 'This provider reference is already used by another payment.')
                    if error is None:
                        if order.status == Order.Status.PENDING:
                            order = order_service.transition_order(
                                order, Order.Status.CONFIRMED, user=None,
                                note=f'Payment verified ({provider_code})',
                            )
                            order.refresh_from_db()
                        if order.payment_status != Order.PaymentStatus.PAID:
                            order.payment_status = Order.PaymentStatus.PAID
                            order.save(update_fields=['payment_status', 'updated_at'])
                        if attempt is not None and attempt.reference and attempt.provider == provider_code:
                            attempt.status = 'success'
                            attempt.save(update_fields=['status'])
                        PaymentAttempt.objects.create(
                            payment=payment, provider=provider_code, status='verified',
                            reference='', amount=payment.amount,
                            response_payload=_safe_payload(result.raw),
                        )
                        _notify_payment(
                            order,
                            f'Payment of NPR {payment.amount} for order #{order.order_number} was received. '
                            f'Reference: {reference}.',
                        )
                        outcome = 'success'
                        message = message or 'Payment verified.'
                if error is not None:
                    PaymentAttempt.objects.create(
                        payment=payment, provider=provider_code,
                        status='amount_mismatch' if error[0] == 'PAYMENT_AMOUNT_MISMATCH'
                        else 'order_mismatch' if error[0] == 'PAYMENT_ORDER_MISMATCH'
                        else 'duplicate_reference' if error[0] == 'DUPLICATE_PROVIDER_REFERENCE'
                        else 'order_not_payable',
                        reference='',
                        amount=_money(result.amount) if result.amount is not None else None,
                        response_payload=_safe_payload(result.raw),
                    )
                    outcome = 'failed'
                    message = error[1]
                    error_message = error[1]
        elif outcome == 'pending':
            if payment.status in (Payment.Status.SUCCESS, Payment.Status.REFUNDED):
                outcome = 'success'
                idempotent = True
            else:
                if attempt is not None and attempt.reference and attempt.status == 'initiated':
                    attempt.status = 'pending'
                    attempt.save(update_fields=['status'])
                PaymentAttempt.objects.create(
                    payment=payment, provider=provider_code, status='pending',
                    reference='', amount=_money(result.amount) if result.amount is not None else None,
                    response_payload=_safe_payload(result.raw),
                )
                message = message or 'Payment is still pending at the provider.'
        else:  # failed / cancelled
            if payment.status in (Payment.Status.SUCCESS, Payment.Status.REFUNDED):
                outcome = 'success'
                idempotent = True
                message = message or 'Payment was already verified.'
                PaymentAttempt.objects.create(
                    payment=payment, provider=provider_code, status='late_failure_ignored',
                    reference='', amount=payment.amount,
                    response_payload=_safe_payload(result.raw),
                )
            elif payment.status in (Payment.Status.FAILED, Payment.Status.CANCELLED):
                outcome = 'failed'
                idempotent = True
                message = message or 'Payment had already failed.'
            else:
                payment.status = Payment.Status.FAILED
                payment.save(update_fields=['status', 'updated_at'])
                if attempt is not None and attempt.reference and attempt.status in ('initiated', 'pending'):
                    attempt.status = 'cancelled' if result.outcome == 'cancelled' else 'failed'
                    attempt.save(update_fields=['status'])
                PaymentAttempt.objects.create(
                    payment=payment, provider=provider_code, status='failed',
                    reference='', amount=_money(result.amount) if result.amount is not None else None,
                    response_payload=_safe_payload(result.raw),
                )
                if order.status == Order.Status.PENDING:
                    order = order_service.transition_order(
                        order, Order.Status.CANCELLED, user=None,
                        note=f'Payment {result.outcome}: {message or "provider declined"}'[:255],
                    )
                    order.refresh_from_db()
                    order.payment_status = Order.PaymentStatus.FAILED
                    order.save(update_fields=['payment_status', 'updated_at'])
                _notify_payment(
                    order,
                    f'Payment for order #{order.order_number} failed and the order was cancelled. '
                    'Your stock reservation was released.',
                )
                outcome = 'failed'
                message = message or 'Payment failed.'

        payment.refresh_from_db()
        order.refresh_from_db()
        response = _result_payload(payment, order, provider_code, outcome, message=message, idempotent=idempotent)
    if error is not None:
        raise ServiceError(error[0], error[1], status_code=error_status)
    return response


def verify_and_finalize_attempt(attempt, payload=None):
    """Verify an attempt server-side with its provider, then finalize."""
    if attempt is None:
        raise ServiceError('PAYMENT_NOT_FOUND', 'Unknown payment reference.', status_code=404)
    provider = get_provider(attempt.provider)
    try:
        result = provider.verify(attempt.payment, attempt, payload)
    except ServiceError as exc:
        PaymentAttempt.objects.create(
            payment_id=attempt.payment_id, provider=attempt.provider,
            status='provider_error', reference='',
            response_payload={'code': exc.code},
        )
        raise
    return apply_verification(attempt.payment, attempt, result, payload)


def verify_order_payment(order, payload=None):
    """Customer-authenticated verification of their own order's online payment."""
    try:
        payment = Payment.objects.select_related('order__user').get(order_id=order.pk)
    except Payment.DoesNotExist:
        raise ServiceError('PAYMENT_NOT_FOUND', 'This order has no payment record.', status_code=404)
    if payment.method in (Payment.Method.COD, Payment.Method.BANK):
        raise ServiceError(
            'PAYMENT_NOT_VERIFIABLE',
            'This payment method cannot be verified online.',
            status_code=400,
        )
    if payment.status in (Payment.Status.SUCCESS, Payment.Status.REFUNDED):
        attempt = latest_provider_attempt(payment)
        return _result_payload(
            payment, order, (attempt.provider if attempt else payment.method), 'success',
            message='Payment was already verified.', idempotent=True,
        )
    if payment.status in (Payment.Status.FAILED, Payment.Status.CANCELLED):
        attempt = latest_provider_attempt(payment)
        return _result_payload(
            payment, order, (attempt.provider if attempt else payment.method), 'failed',
            message='Payment failed or was cancelled.', idempotent=True,
        )
    if payment.method == Payment.Method.ESEWA and payment.attempts.filter(
        provider='esewa', status='instructions_issued',
    ).exists():
        raise ServiceError(
            'PAYMENT_NOT_VERIFIABLE',
            'This payment method cannot be verified online.',
            status_code=400,
        )
    attempt = latest_provider_attempt(payment)
    if attempt is None:
        raise ServiceError('PAYMENT_NOT_INITIATED', 'Start the payment before verifying it.', status_code=400)
    return verify_and_finalize_attempt(attempt, payload=payload)


# ---------------------------------------------------------------------------
# Manual verification (offline bank transfer & eSewa QR fallback)
# ---------------------------------------------------------------------------

def manual_verifiable_payment(payment):
    """Whether finance staff may verify this payment manually."""
    if payment.status not in (Payment.Status.PENDING, Payment.Status.INITIATED):
        return False
    if payment.method == Payment.Method.BANK:
        return True
    if payment.method == Payment.Method.ESEWA:
        # Only payments that actually received QR instructions (initiated in QR
        # mode) are manually verifiable; gateway eSewa attempts never are.
        return payment.attempts.filter(
            provider='esewa', status='instructions_issued', reference__gt='',
        ).exists()
    return False


@transaction.atomic
def manual_verify_offline_payment(payment, user=None, provider_reference='', note=''):
    """Finance-confirmed offline settlement (bank transfer or eSewa QR scan).

    Gateway eSewa / Khalti payments are never verifiable here — they must pass
    server-side signature + provider status checks.
    """
    payment = Payment.objects.select_for_update().select_related('order__user').get(pk=payment.pk)
    if payment.status in (Payment.Status.SUCCESS, Payment.Status.REFUNDED):
        provider_code = 'bank' if payment.method == Payment.Method.BANK else 'esewa'
        order = Order.objects.get(pk=payment.order_id)
        return _result_payload(
            payment, order, provider_code, 'success',
            message='Payment was already verified.', idempotent=True,
        )
    if payment.status not in (Payment.Status.PENDING, Payment.Status.INITIATED):
        raise ServiceError('INVALID_PAYMENT_STATE', 'This payment cannot be verified.', status_code=400)
    if payment.method == Payment.Method.BANK:
        provider_code = 'bank'
        message = 'Bank transfer verified by finance staff.'
        reference_label = 'bank'
        reference_prefix = 'BANK'
    elif payment.method == Payment.Method.ESEWA and payment.attempts.filter(
        provider='esewa', status='instructions_issued', reference__gt='',
    ).exists():
        provider_code = 'esewa'
        message = 'eSewa QR payment verified by finance staff.'
        reference_label = 'eSewa QR'
        reference_prefix = 'ESEWA-QR'
    else:
        raise ServiceError(
            'MANUAL_VERIFY_NOT_ALLOWED',
            'Only bank transfer and eSewa QR payments can be verified manually.',
            status_code=400,
        )
    order = Order.objects.select_for_update().get(pk=payment.order_id)
    if order.status != Order.Status.PENDING:
        raise ServiceError('INVALID_PAYMENT_STATE', 'This order is not awaiting payment.', status_code=400)
    reference = str(provider_reference or '').strip() or f'{reference_prefix}-{order.order_number}'
    if Payment.objects.filter(provider_reference=reference).exclude(pk=payment.pk).exists():
        raise ServiceError(
            'DUPLICATE_PROVIDER_REFERENCE',
            f'This {reference_label} reference is already used by another payment.',
            status_code=400,
        )
    result = VerificationResult(
        outcome='success',
        amount=payment.amount,
        currency=payment.currency or 'NPR',
        provider_reference=reference,
        order_reference=order.order_number,
        message=message,
        raw={
            'verified_by': getattr(user, 'pk', None),
            'note': note[:200] if note else '',
            'manual': True,
            'mode': 'bank' if provider_code == 'bank' else 'qr',
        },
    )
    attempt = payment.attempts.filter(
        provider=provider_code, status='instructions_issued', reference__gt='',
    ).order_by('-id').first()
    return apply_verification(payment, attempt, result, {'manual': True})


# ---------------------------------------------------------------------------
# Expiry
# ---------------------------------------------------------------------------

def expire_order_payment(order, now=None):
    """Cancel a pending order whose payment reservation has expired."""
    with transaction.atomic():
        order_pk = getattr(order, 'pk', order)
        # Lock payment first, then order (same order as apply_verification) to
        # avoid deadlocks. Locking the reverse OneToOne with select_related()
        # would also be invalid on PostgreSQL (`FOR UPDATE` on nullable outer join).
        payment = Payment.objects.select_for_update().filter(order_id=order_pk).first()
        if payment is None or payment.status not in (Payment.Status.PENDING, Payment.Status.INITIATED):
            return False
        order = Order.objects.select_for_update().select_related('user').get(pk=order_pk)
        if order.status != Order.Status.PENDING:
            return False
        order = order_service.transition_order(
            order, Order.Status.CANCELLED, user=None,
            note='Payment expired',
        )
        order.payment_status = Order.PaymentStatus.CANCELLED
        order.save(update_fields=['payment_status', 'updated_at'])
        PaymentAttempt.objects.filter(
            payment=payment, reference__gt='', status__in=['initiated', 'pending', 'instructions_issued'],
        ).update(status='cancelled')
        _notify_payment(
            order,
            f'Order #{order.order_number} was cancelled because payment was not completed in time.',
        )
        return True


def expire_stale_payments(now=None, dry_run=False):
    """Expire overdue reservations and cancel their unpaid pending orders."""
    from django.db.models import Q

    now = now or timezone.now()
    pending_filter = Q(
        order__status=Order.Status.PENDING,
        order__payment__status__in=[Payment.Status.PENDING, Payment.Status.INITIATED],
    )
    if dry_run:
        candidates = (
            StockReservation.objects.filter(pending_filter)
            .filter(
                Q(status=StockReservation.Status.EXPIRED)
                | Q(status=StockReservation.Status.ACTIVE, expires_at__isnull=False, expires_at__lte=now)
            )
            .values('order_id').distinct().count()
        )
        return {'candidates': candidates, 'expired_orders': candidates, 'dry_run': True}
    inventory_service.expire_reservations(now)
    order_ids = list(
        StockReservation.objects.filter(
            pending_filter & Q(status=StockReservation.Status.EXPIRED),
        ).values_list('order_id', flat=True).distinct()
    )
    expired = 0
    for order_id in order_ids:
        if expire_order_payment(order_id, now=now):
            expired += 1
    return {'candidates': len(order_ids), 'expired_orders': expired, 'dry_run': False}


# ---------------------------------------------------------------------------
# Test-mode signed webhook
# ---------------------------------------------------------------------------

def webhook_signature(secret, raw_body):
    return hmac.new(
        str(secret).encode('utf-8'), raw_body.encode('utf-8') if isinstance(raw_body, str) else raw_body,
        hashlib.sha256,
    ).hexdigest()


def _webhook_secret():
    return str(getattr(settings, 'PAYMENTS_WEBHOOK_SECRET', '') or '') or str(settings.SECRET_KEY)


def handle_test_webhook(raw_body, signature):
    """Process a signed test-mode webhook that simulates provider state.

    The signature is verified before parsing; the body only updates the
    simulated provider state on the canonical attempt. Verification/finalization
    then runs through the normal server-side path.
    """
    if not test_mode_enabled():
        raise ServiceError('PAYMENT_PROVIDER_UNAVAILABLE', 'Test payment mode is disabled.', status_code=404)
    if isinstance(raw_body, bytes):
        body_text = raw_body.decode('utf-8', errors='replace')
    else:
        body_text = str(raw_body or '')
    expected = webhook_signature(_webhook_secret(), raw_body)
    provided = str(signature or '').strip()
    if not provided or not hmac.compare_digest(expected, provided):
        raise ServiceError('INVALID_SIGNATURE', 'Invalid webhook signature.', status_code=401)
    try:
        data = json.loads(body_text) if body_text else None
    except ValueError:
        data = None
    if not isinstance(data, dict):
        raise ServiceError('INVALID_PAYLOAD', 'Webhook body must be valid JSON.', status_code=400)
    reference = str(data.get('reference') or '').strip()
    state = str(data.get('state') or data.get('status') or '').strip().lower()
    if not reference or state not in ('success', 'failed', 'cancelled'):
        raise ServiceError(
            'INVALID_PAYLOAD',
            'Webhook requires "reference" and "state" (success|failed|cancelled).',
            status_code=400,
        )
    attempt = canonical_attempt(provider='test', reference=reference)
    if attempt is None:
        raise ServiceError('PAYMENT_NOT_FOUND', 'Unknown payment reference.', status_code=404)
    with transaction.atomic():
        attempt = PaymentAttempt.objects.select_for_update().get(pk=attempt.pk)
        response_payload = dict(attempt.response_payload or {})
        response_payload['state'] = state
        if data.get('amount') is not None:
            response_payload['amount'] = str(data.get('amount'))
        if data.get('order_number'):
            response_payload['order_number'] = str(data.get('order_number'))
        if data.get('transaction_id'):
            response_payload['transaction_id'] = str(data.get('transaction_id'))
        attempt.response_payload = _safe_payload(response_payload)
        attempt.save(update_fields=['response_payload'])
    return verify_and_finalize_attempt(attempt)


def simulate_test_payment(order, state='success'):
    """Drive the signed test-mode webhook flow server-side for the caller's
    active test payment (local demos / automated tests only)."""
    if not test_mode_enabled():
        raise ServiceError(
            'PAYMENT_PROVIDER_UNAVAILABLE', 'Test payment mode is disabled.', status_code=404,
        )
    state = str(state or 'success').strip().lower()
    if state not in ('success', 'failed', 'cancelled'):
        raise ServiceError('INVALID_STATE', 'state must be success, failed or cancelled.')
    payment = Payment.objects.filter(order=order).first()
    if payment is None:
        raise ServiceError('PAYMENT_NOT_FOUND', 'This order has no payment record.', status_code=404)
    attempt = (
        PaymentAttempt.objects.filter(payment=payment, provider='test')
        .exclude(reference='').order_by('-id').first()
    )
    if attempt is None:
        raise ServiceError(
            'PAYMENT_NOT_INITIATED', 'Start the test payment before simulating it.', status_code=400,
        )
    payload = {'reference': attempt.reference, 'state': state}
    if state == 'success':
        payload.update({
            'amount': str(payment.amount),
            'order_number': order.order_number,
            'transaction_id': f'TEST-TXN-{attempt.reference}',
        })
    raw = json.dumps(payload, separators=(',', ':'), sort_keys=True)
    signature = webhook_signature(_webhook_secret(), raw)
    return handle_test_webhook(raw, signature)


# ---------------------------------------------------------------------------
# Refunds (manual completion, provider execution) & reconciliation
# ---------------------------------------------------------------------------

@transaction.atomic
def complete_refund(refund, user=None, provider_reference=''):
    """Mark a pending refund successful and sync payment/order state."""
    refund = Refund.objects.select_for_update().select_related('payment__order').get(pk=refund.pk)
    if refund.status != Refund.Status.PENDING:
        raise ServiceError('INVALID_STATUS', 'Only pending refunds can be completed.')
    actor = user if getattr(user, 'is_authenticated', False) else None
    refund.status = Refund.Status.SUCCESS
    refund.processed_by = actor
    if provider_reference:
        refund.provider_reference = provider_reference
    refund.save(update_fields=['status', 'processed_by', 'provider_reference', 'updated_at'])

    payment = Payment.objects.select_for_update().select_related('order').get(pk=refund.payment_id)
    total_refunded = payment.refunds.filter(status=Refund.Status.SUCCESS).aggregate(
        value=Coalesce(Sum('amount'), Value(Decimal('0.00'), output_field=MONEY_FIELD)),
    )['value']
    full = total_refunded >= payment.amount
    if full:
        payment.status = Payment.Status.REFUNDED
        payment.save(update_fields=['status', 'updated_at'])
    order = Order.objects.select_for_update().get(pk=payment.order_id)
    if full:
        if order.status not in (Order.Status.CANCELLED, Order.Status.REFUNDED):
            if order.status in (Order.Status.SHIPPED, Order.Status.DELIVERED):
                order = order_service.transition_order(
                    order, Order.Status.RETURNED, user=actor,
                    note=f'Refund #{refund.pk}',
                )
            if order.status == Order.Status.RETURNED:
                order = order_service.transition_order(
                    order, Order.Status.REFUNDED, user=actor,
                    note=f'Refund #{refund.pk}',
                )
            else:
                order.status = Order.Status.REFUNDED
                order.payment_status = Order.PaymentStatus.REFUNDED
                order.save(update_fields=['status', 'payment_status', 'updated_at'])
                order_service.add_status_history(order, Order.Status.REFUNDED, user=actor, note=f'Refund #{refund.pk}')
        else:
            order.payment_status = Order.PaymentStatus.REFUNDED
            order.save(update_fields=['payment_status', 'updated_at'])
    else:
        order.payment_status = Order.PaymentStatus.PARTIALLY_REFUNDED
        order.save(update_fields=['payment_status', 'updated_at'])
    return refund


def _refund_provider(payment):
    attempt = payment.attempts.filter(reference__gt='').exclude(provider__in=['cod', 'bank']).order_by('-id').first()
    code = attempt.provider if attempt and attempt.provider in PROVIDERS else METHOD_TO_PROVIDER.get(payment.method)
    if not code:
        raise ServiceError(
            'REFUND_NOT_SUPPORTED',
            'Automated refunds are not supported for this payment method.',
            status_code=400,
        )
    return get_provider(code)


def execute_refund(refund, user=None):
    """Execute a provider-supported refund, then mark it completed."""
    refund = Refund.objects.select_related('payment__order').get(pk=refund.pk)
    if refund.status != Refund.Status.PENDING:
        raise ServiceError('INVALID_STATUS', 'Only pending refunds can be executed.')
    payment = refund.payment
    if payment.status != Payment.Status.SUCCESS:
        raise ServiceError(
            'INVALID_PAYMENT_STATE',
            'Only successful payments can be refunded through the provider.',
            status_code=400,
        )
    provider = _refund_provider(payment)
    if not provider.supports_refund:
        raise ServiceError(
            'REFUND_NOT_SUPPORTED',
            f'{provider.label} does not support automated refunds; use manual completion.',
            status_code=400,
        )
    actor = user if getattr(user, 'is_authenticated', False) else None
    try:
        result = provider.refund(payment, refund)
    except ServiceError as exc:
        Refund.objects.filter(pk=refund.pk).update(
            status=Refund.Status.FAILED, processed_by=actor, updated_at=timezone.now(),
        )
        PaymentAttempt.objects.create(
            payment=payment, provider=provider.code, status='refund_failed', reference='',
            amount=refund.amount, response_payload={'code': exc.code},
        )
        raise
    if not isinstance(result, dict) or not result.get('success'):
        Refund.objects.filter(pk=refund.pk).update(
            status=Refund.Status.FAILED, processed_by=actor, updated_at=timezone.now(),
        )
        PaymentAttempt.objects.create(
            payment=payment, provider=provider.code, status='refund_failed', reference='',
            amount=refund.amount, response_payload=_safe_payload(result or {}),
        )
        raise ServiceError('REFUND_PROVIDER_FAILED', 'The provider rejected the refund.', status_code=400)
    PaymentAttempt.objects.create(
        payment=payment, provider=provider.code, status='refund_success', reference='',
        amount=refund.amount, response_payload=_safe_payload(result.get('raw') or {}),
    )
    return complete_refund(refund, user=user, provider_reference=result.get('provider_reference') or '')


def reconcile_payment(payment):
    """Sync one pending payment with its online provider."""
    payment = Payment.objects.select_related('order').get(pk=payment.pk)
    previous_status = payment.status

    def base(outcome, status_value=None, message=''):
        return {
            'payment_id': payment.id,
            'order_number': payment.order.order_number,
            'provider': attempt_provider,
            'previous_status': previous_status,
            'status': status_value or payment.status,
            'outcome': outcome,
            'message': message,
        }

    attempt = latest_provider_attempt(payment)
    attempt_provider = attempt.provider if attempt is not None else payment.method
    if payment.status not in (Payment.Status.PENDING, Payment.Status.INITIATED):
        return base('skipped', message='Payment is not awaiting confirmation.')
    if attempt is None:
        if manual_verifiable_payment(payment):
            return base('skipped', message='Offline payment is verified by finance staff.')
        return base('skipped', message='No online provider attempt to reconcile.')
    provider = get_provider(attempt.provider)
    if not provider.is_configured():
        return base('skipped', message='Provider is not configured.')
    try:
        result = verify_and_finalize_attempt(attempt)
    except ServiceError as exc:
        current = Payment.objects.get(pk=payment.pk)
        return base('error', status_value=current.status, message=exc.message)
    return base(result['outcome'], status_value=result['status'], message=result.get('message', ''))


def reconcile_payments(payment_ids=None, limit=100):
    qs = Payment.objects.select_related('order').filter(
        status__in=[Payment.Status.PENDING, Payment.Status.INITIATED],
    ).exclude(method__in=[Payment.Method.COD, Payment.Method.BANK]).order_by('created_at', 'id')
    if payment_ids:
        qs = qs.filter(pk__in=payment_ids)
    results = []
    for payment in qs[:limit]:
        results.append(reconcile_payment(payment))
    updated = sum(1 for row in results if row['outcome'] in ('success', 'failed') and row['status'] != row['previous_status'])
    errors = sum(1 for row in results if row['outcome'] == 'error')
    skipped = sum(1 for row in results if row['outcome'] == 'skipped')
    pending = sum(1 for row in results if row['outcome'] == 'pending')
    return {
        'checked': len(results),
        'updated': updated,
        'errors': errors,
        'skipped': skipped,
        'pending': pending,
        'results': results,
    }
