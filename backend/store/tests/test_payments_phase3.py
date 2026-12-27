import base64
import json
from datetime import timedelta
from decimal import Decimal
from io import StringIO
from unittest import mock

from django.core.management import call_command
from django.test import Client, override_settings
from django.utils import timezone

from store.models import (
    Coupon, Notification, Order, OrderStatusHistory, Payment, PaymentAttempt,
    Product, Refund, StockMovement, StockReservation, StorefrontSettings,
)
from store.permissions import Role
from store.services import inventory as inventory_service
from store.services import payments as payments_service
from store.services.errors import ServiceError
from store.services.payments import ProviderHTTPError

from .base_crm import CRMBaseTestCase

ORDERS_URL = '/api/v1/orders/'
METHODS_URL = '/api/v1/payments/methods/'
INITIATE_URL = '/api/v1/payments/initiate/'
VERIFY_URL = '/api/v1/payments/verify/'
KHALTI_CB = '/api/v1/payments/callback/khalti/'
ESEWA_CB = '/api/v1/payments/callback/esewa/'
TEST_CB = '/api/v1/payments/callback/test/'
TEST_HOOK = '/api/v1/payments/webhook/test/'
CRM = '/api/v1/crm'
PAYMENTS_CRM = f'{CRM}/payments/'
REFUNDS_CRM = f'{CRM}/refunds/'
SETTINGS_CRM = f'{CRM}/settings/'
HTTP_TARGET = 'store.services.payments._http_json'

KH_SECRET = 'kh-secret-test-key'
ES_SECRET = 'esewa-secret-test-key'


class PaymentsBaseTestCase(CRMBaseTestCase):
    def setUp(self):
        super().setUp()
        self.customer_headers = self.auth(self.customer)

    # -- order helpers ----------------------------------------------------
    def place(self, method='khalti', qty=1, user=None, coupon_code=None):
        user = user or self.customer
        self.add_to_cart(user, self.product, qty)
        res = self.place_order(user, method, coupon_code=coupon_code)
        self.assertEqual(res.status_code, 201, res.data)
        return Order.objects.get(pk=res.data['id'])

    def initiate(self, order, user=None):
        return self.client.post(
            INITIATE_URL, {'order_id': order.id}, format='json', **self.auth(user or self.customer),
        )

    def payment_of(self, order):
        return Payment.objects.get(order=order)

    def reserve_of(self, order):
        return StockReservation.objects.filter(order=order).order_by('-id').first()

    def khalti_env(self):
        return override_settings(
            KHALTI_SECRET_KEY=KH_SECRET, KHALTI_ENV='sandbox', KHALTI_BASE_URL='',
            PAYMENTS_TEST_MODE=False,
        )

    def esewa_env(self):
        return override_settings(
            ESEWA_PRODUCT_CODE='EPAYTEST', ESEWA_SECRET_KEY=ES_SECRET,
            ESEWA_ENV='sandbox', ESEWA_BASE_URL='', PAYMENTS_TEST_MODE=False,
        )

    def qr_env(self, **extra):
        values = dict(
            ESEWA_PRODUCT_CODE='', ESEWA_SECRET_KEY='',
            ESEWA_QR_ENABLED=True,
            ESEWA_QR_IMAGE_URL='/assets/img/payments/esewa-qr.jpeg',
            ESEWA_QR_ACCOUNT_NAME='Sameer Ahmad', ESEWA_QR_PHONE='9805927375',
            PAYMENTS_TEST_MODE=False,
        )
        values.update(extra)
        return override_settings(**values)

    def test_env(self):
        return override_settings(PAYMENTS_TEST_MODE=True)

    def khalti_initiate(self, order, pidx='PIDX-001', envelope=None):
        envelope = envelope or {
            'pidx': pidx,
            'payment_url': f'https://test-pay.khalti.com/?pidx={pidx}',
            'expires_at': '2026-12-17T14:30:00+05:45',
            'expires_in': 1800,
        }
        with mock.patch(HTTP_TARGET, return_value=envelope) as http:
            res = self.initiate(order)
        self.assertEqual(res.status_code, 200, res.data)
        return res, http

    def khalti_lookup(self, pidx, order, status='Completed', total_paisa=None, transaction_id='KH-TXN-1', order_ref='same', extra=None):
        data = {
            'pidx': pidx,
            'total_amount': int(order.total * 100) if total_paisa is None else total_paisa,
            'status': status,
            'transaction_id': transaction_id,
            'purchase_order_id': order.order_number if order_ref == 'same' else order_ref,
            'fee': 0,
            'refunded': False,
        }
        if extra:
            data.update(extra)
        return data

    # -- webhook helpers --------------------------------------------------
    def post_webhook(self, data, secret=None, signature=None):
        raw = json.dumps(data).encode('utf-8')
        if signature is None:
            signature = payments_service.webhook_signature(
                secret or payments_service._webhook_secret(), raw,
            )
        return self.client.post(
            TEST_HOOK, data=raw, content_type='application/json',
            HTTP_X_PAYMENT_SIGNATURE=signature,
        )

    def test_mode_paid_order(self, qty=1, transaction_id=None):
        with self.test_env():
            order = self.place('ewallet', qty=qty)
            res = self.initiate(order)
            self.assertEqual(res.status_code, 200, res.data)
            reference = res.data['reference']
            res = self.post_webhook({
                'reference': reference,
                'state': 'success',
                'amount': str(order.total),
                'order_number': order.order_number,
                'transaction_id': transaction_id or f'TEST-TXN-{order.id}',
            })
            self.assertEqual(res.status_code, 200, res.data)
            self.assertTrue(res.data['verified'])
        order.refresh_from_db()
        return order

    def esewa_callback_payload(self, ref, total='1230.00', status='COMPLETE',
                              product_code='EPAYTEST', secret=ES_SECRET, mutate=None):
        data = {
            'transaction_code': '000ABC',
            'status': status,
            'total_amount': total,
            'transaction_uuid': ref,
            'product_code': product_code,
            'signed_field_names': 'transaction_code,status,total_amount,transaction_uuid,product_code,signed_field_names',
        }
        data['signature'] = payments_service.esewa_sign_fields(
            data, data['signed_field_names'], secret,
        )
        if mutate:
            mutate(data)
        encoded = base64.b64encode(json.dumps(data).encode('utf-8')).decode('ascii')
        return encoded, data


class MethodAndConfigTests(PaymentsBaseTestCase):
    def test_defaults_and_methods_endpoint_hide_secrets(self):
        self.assertFalse(payments_service.test_mode_enabled())
        with override_settings(
            KHALTI_SECRET_KEY='', ESEWA_PRODUCT_CODE='', ESEWA_SECRET_KEY='',
            ESEWA_QR_ENABLED=False, BANK_ACCOUNT_NUMBER='', PAYMENTS_TEST_MODE=False,
        ):
            res = self.client.get(METHODS_URL)
        self.assertEqual(res.status_code, 200, res.data)
        methods = res.data['methods']
        self.assertTrue(methods['cod']['enabled'])
        self.assertTrue(methods['cod']['available'])
        self.assertTrue(methods['khalti']['enabled'])
        self.assertFalse(methods['khalti']['available'])
        self.assertFalse(methods['esewa']['available'])
        self.assertEqual(methods['esewa']['mode'], '')
        self.assertFalse(methods['test']['enabled'])
        self.assertFalse(methods['test']['available'])
        self.assertEqual(methods['bank']['instructions'], {})
        self.assertEqual(res.data['bank_details'], {})
        self.assertFalse(res.data['esewa_qr']['available'])
        self.assertFalse(res.data['test_mode'])

        with override_settings(
            KHALTI_SECRET_KEY=KH_SECRET, ESEWA_PRODUCT_CODE='EPAYTEST',
            ESEWA_SECRET_KEY=ES_SECRET, BANK_ACCOUNT_NUMBER='123456789',
            BANK_NAME='Nabil Bank', BANK_ACCOUNT_NAME='Smart Hardware', PAYMENTS_TEST_MODE=True,
        ):
            res = self.client.get(METHODS_URL)
        self.assertEqual(res.status_code, 200)
        body = res.content.decode()
        for secret in (KH_SECRET, ES_SECRET):
            self.assertNotIn(secret, body)
        methods = res.data['methods']
        self.assertTrue(methods['khalti']['available'])
        self.assertTrue(methods['esewa']['available'])
        self.assertEqual(methods['esewa']['mode'], 'gateway')
        self.assertTrue(methods['test']['available'])
        self.assertEqual(methods['bank']['instructions']['account_number'], '123456789')
        self.assertEqual(res.data['bank_details']['bank_name'], 'Nabil Bank')
        self.assertTrue(res.data['esewa_qr']['available'])
        self.assertTrue(res.data['test_mode'])

    def test_methods_endpoint_respects_storefront_toggles(self):
        site = StorefrontSettings.load()
        site.payment_methods = {
            'cod': {'enabled': False},
            'ewallet': {'enabled': False},
            'bank': {'enabled': False},
        }
        site.save()
        res = self.client.get(METHODS_URL)
        self.assertEqual(res.status_code, 200)
        methods = res.data['methods']
        self.assertFalse(methods['cod']['enabled'])
        self.assertFalse(methods['khalti']['enabled'])
        self.assertFalse(methods['esewa']['enabled'])
        self.assertFalse(methods['bank']['enabled'])

    def test_order_creation_and_initiate_respect_payment_toggles_and_new_methods(self):
        site = StorefrontSettings.load()
        site.payment_methods = {'khalti': {'enabled': False}}
        site.save()
        self.add_to_cart(self.customer, self.product, 1)
        res = self.place_order(self.customer, 'khalti')
        self.assertEqual(res.status_code, 400, res.data)
        self.assertEqual(res.data['error']['code'], 'PAYMENT_METHOD_DISABLED')
        # eSewa is still enabled and accepted even without credentials (order is pending).
        res = self.place_order(self.customer, 'esewa')
        self.assertEqual(res.status_code, 201, res.data)
        order = Order.objects.get(pk=res.data['id'])
        self.assertEqual(order.payment_method, 'esewa')
        self.assertEqual(order.payment.method, Payment.Method.ESEWA)
        self.assertEqual(order.status, Order.Status.PENDING)

        site.payment_methods = {'cod': {'enabled': False}}
        site.save()
        self.add_to_cart(self.customer, self.product, 1)
        res = self.place_order(self.customer, 'cod')
        self.assertEqual(res.status_code, 400, res.data)
        self.assertEqual(res.data['error']['code'], 'PAYMENT_METHOD_DISABLED')

        # Re-enable khalti and verify initiate refuses once disabled again later.
        site.payment_methods = {'khalti': {'enabled': True}}
        site.save()
        order2 = self.place('khalti')
        site.payment_methods = {'khalti': {'enabled': False}}
        site.save()
        with self.khalti_env():
            res = self.initiate(order2)
        self.assertEqual(res.status_code, 400, res.data)
        self.assertEqual(res.data['error']['code'], 'PAYMENT_METHOD_DISABLED')

    def test_initiate_auth_ownership_and_state_errors(self):
        order = self.place('ewallet')
        res = self.client.post(INITIATE_URL, {'order_id': order.id}, format='json')
        self.assertEqual(res.status_code, 401)
        other = self.make_user(email='other@gmail.com')
        res = self.client.post(INITIATE_URL, {'order_id': order.id}, format='json', **self.auth(other))
        self.assertEqual(res.status_code, 404)
        with override_settings(
            KHALTI_SECRET_KEY='', ESEWA_PRODUCT_CODE='', ESEWA_SECRET_KEY='',
            ESEWA_QR_ENABLED=False, PAYMENTS_TEST_MODE=False,
        ):
            res = self.initiate(order)
        self.assertEqual(res.status_code, 400, res.data)
        self.assertEqual(res.data['error']['code'], 'PAYMENT_PROVIDER_UNAVAILABLE')

        cod_order = self.place('cod')
        res = self.initiate(cod_order)
        self.assertEqual(res.status_code, 400, res.data)
        self.assertEqual(res.data['error']['code'], 'PAYMENT_NOT_REQUIRED')

        pending_again = self.place('ewallet', qty=1)
        res = self.client.post(f'{ORDERS_URL}{pending_again.id}/cancel/', {}, format='json', **self.customer_headers)
        self.assertEqual(res.status_code, 200, res.data)
        res = self.initiate(pending_again)
        self.assertEqual(res.status_code, 400, res.data)
        self.assertEqual(res.data['error']['code'], 'INVALID_PAYMENT_STATE')

    def test_provider_base_urls_and_provider_resolution(self):
        with override_settings(KHALTI_SECRET_KEY='k', KHALTI_ENV='sandbox', KHALTI_BASE_URL=''):
            self.assertEqual(payments_service.khalti_config()['base'], 'https://dev.khalti.com/api/v2')
        with override_settings(KHALTI_SECRET_KEY='k', KHALTI_ENV='production', KHALTI_BASE_URL=''):
            self.assertEqual(payments_service.khalti_config()['base'], 'https://khalti.com/api/v2')
        with override_settings(KHALTI_SECRET_KEY='k', KHALTI_BASE_URL='https://custom.example/api'):
            self.assertEqual(payments_service.khalti_config()['base'], 'https://custom.example/api')
        with override_settings(ESEWA_PRODUCT_CODE='EPAYTEST', ESEWA_SECRET_KEY='s', ESEWA_ENV='sandbox', ESEWA_BASE_URL=''):
            cfg = payments_service.esewa_config()
            self.assertEqual(cfg['form_url'], 'https://rc-epay.esewa.com.np/api/epay/main/v2/form')
            self.assertEqual(cfg['status_url'], 'https://rc-epay.esewa.com.np/api/epay/transaction/status/')
        with override_settings(ESEWA_PRODUCT_CODE='EPAYTEST', ESEWA_SECRET_KEY='s', ESEWA_ENV='production', ESEWA_BASE_URL=''):
            cfg = payments_service.esewa_config()
            self.assertEqual(cfg['form_url'], 'https://epay.esewa.com.np/api/epay/main/v2/form')
            self.assertTrue(cfg['configured'])
        with override_settings(ESEWA_PRODUCT_CODE='EPAYTEST', ESEWA_SECRET_KEY='', ESEWA_BASE_URL=''):
            self.assertFalse(payments_service.esewa_config()['configured'])

        # resolve_provider_code precedence for legacy 'ewallet'
        order = self.place('ewallet')
        payment = self.payment_of(order)
        payment.order.refresh_from_db()
        with override_settings(PAYMENTS_TEST_MODE=True):
            self.assertEqual(payments_service.resolve_provider_code(payment), 'test')
        with override_settings(
            PAYMENTS_TEST_MODE=False, ESEWA_PRODUCT_CODE='EPAYTEST', ESEWA_SECRET_KEY='s',
            KHALTI_SECRET_KEY='',
        ):
            self.assertEqual(payments_service.resolve_provider_code(payment), 'esewa')
        with override_settings(
            PAYMENTS_TEST_MODE=False, ESEWA_PRODUCT_CODE='', ESEWA_SECRET_KEY='',
            KHALTI_SECRET_KEY='k',
        ):
            self.assertEqual(payments_service.resolve_provider_code(payment), 'khalti')
        with override_settings(
            PAYMENTS_TEST_MODE=False, ESEWA_PRODUCT_CODE='', ESEWA_SECRET_KEY='', KHALTI_SECRET_KEY='',
        ):
            self.assertEqual(payments_service.resolve_provider_code(payment), 'esewa')
        # Cod provider refuses initiation with a clean error.
        with self.assertRaises(ServiceError) as ctx:
            payments_service.get_provider('cod').initiate(payment, {'callbacks': {}})
        self.assertEqual(ctx.exception.code, 'PAYMENT_NOT_REQUIRED')

    def test_crm_settings_credentials_flags_never_leak_secrets(self):
        with override_settings(
            KHALTI_SECRET_KEY=KH_SECRET, ESEWA_PRODUCT_CODE='EPAYTEST',
            ESEWA_SECRET_KEY=ES_SECRET, BANK_ACCOUNT_NUMBER='987654321',
        ):
            res = self.client.get(SETTINGS_CRM, **self.owner_headers)
        self.assertEqual(res.status_code, 200, res.data)
        creds = res.data['payment_credentials']
        self.assertEqual(
            set(creds.keys()),
            {'khalti_configured', 'esewa_configured', 'esewa_qr_configured', 'bank_configured', 'email_configured'},
        )
        self.assertTrue(creds['khalti_configured'])
        self.assertTrue(creds['esewa_configured'])
        self.assertTrue(creds['bank_configured'])
        body = res.content.decode()
        for secret in (KH_SECRET, ES_SECRET, '987654321'):
            self.assertNotIn(secret, body)


class KhaltiTests(PaymentsBaseTestCase):
    def test_khalti_initiate_creates_attempt_and_returns_redirect_without_secrets(self):
        with self.khalti_env():
            order = self.place('khalti', qty=2)
            self.assertEqual(str(order.total), '2380.00')
            res, http = self.khalti_initiate(order, pidx='PIDX-KH-1')

        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(res.data['provider'], 'khalti')
        self.assertEqual(res.data['method'], 'khalti')
        self.assertEqual(res.data['status'], 'initiated')
        self.assertEqual(res.data['reference'], 'PIDX-KH-1')
        self.assertEqual(res.data['redirect_url'], 'https://test-pay.khalti.com/?pidx=PIDX-KH-1')
        self.assertIsNone(res.data['fields'])
        self.assertNotIn(KH_SECRET, json.dumps(res.data, default=str))
        self.assertNotIn(KH_SECRET, res.content.decode())

        http.assert_called_once()
        args, kwargs = http.call_args
        method, url = args[0], args[1]
        payload = kwargs.get('payload')
        headers = kwargs.get('headers')
        self.assertEqual(method, 'POST')
        self.assertEqual(url, 'https://dev.khalti.com/api/v2/epayment/initiate/')
        self.assertEqual(headers['Authorization'], f'Key {KH_SECRET}')
        self.assertEqual(payload['amount'], 238000)  # paisa
        self.assertEqual(payload['purchase_order_id'], order.order_number)
        self.assertTrue(payload['return_url'].endswith(KHALTI_CB))
        self.assertEqual(payload['customer_info']['email'], self.customer.email)

        payment = self.payment_of(order)
        self.assertEqual(payment.status, Payment.Status.INITIATED)
        self.assertEqual(payment.method, Payment.Method.KHALTI)
        self.assertIsNone(payment.provider_reference)
        attempt = payment.attempts.get()
        self.assertEqual(attempt.provider, 'khalti')
        self.assertEqual(attempt.reference, 'PIDX-KH-1')
        self.assertEqual(attempt.status, 'initiated')
        self.assertNotIn(KH_SECRET, json.dumps(attempt.request_payload))
        self.assertNotIn(KH_SECRET, json.dumps(attempt.response_payload))
        self.assertNotIn('Authorization', attempt.request_payload)
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.PENDING)
        self.assertEqual(order.payment_status, Order.PaymentStatus.PENDING)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, 10)
        self.assertEqual(self.reserve_of(order).status, StockReservation.Status.ACTIVE)

    def test_khalti_initiate_http_error_returns_502_and_rolls_back(self):
        with self.khalti_env():
            order = self.place('khalti')
            with mock.patch(HTTP_TARGET, side_effect=ProviderHTTPError('boom', status=500)):
                res = self.initiate(order)
        self.assertEqual(res.status_code, 502, res.data)
        self.assertEqual(res.data['error']['code'], 'PAYMENT_PROVIDER_ERROR')
        payment = self.payment_of(order)
        self.assertEqual(payment.status, Payment.Status.PENDING)
        self.assertEqual(payment.attempts.count(), 0)
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.PENDING)
        self.assertEqual(order.payment_status, Order.PaymentStatus.PENDING)

    def test_khalti_callback_verifies_amount_and_finalizes_idempotently(self):
        with self.khalti_env():
            order = self.place('khalti', qty=2)
            init_res, _ = self.khalti_initiate(order, pidx='PIDX-KH-2')
            pidx = init_res.data['reference']
            lookup = self.khalti_lookup(pidx, order, transaction_id='KH-TXN-ABC')
            with mock.patch(HTTP_TARGET, return_value=lookup) as http:
                # Forged-looking query params must be ignored: only pidx is used.
                res = self.client.get(
                    f'{KHALTI_CB}?pidx={pidx}&status=Completed&amount=1&transaction_id=EVIL',
                )
            self.assertEqual(res.status_code, 200, res.data)
            self.assertTrue(res.data['verified'])
            self.assertEqual(res.data['outcome'], 'success')
            self.assertEqual(res.data['payment_status'], 'paid')
            self.assertEqual(res.data['order_status'], 'confirmed')
            self.assertEqual(res.data['provider_reference'], 'KH-TXN-ABC')
            http.assert_called_once()
            args, kwargs = http.call_args
            self.assertEqual(args[0], 'POST')
            self.assertEqual(args[1], 'https://dev.khalti.com/api/v2/epayment/lookup/')
            self.assertEqual(kwargs['payload'], {'pidx': pidx})
            self.assertEqual(kwargs['headers']['Authorization'], f'Key {KH_SECRET}')

            payment = self.payment_of(order)
            payment.refresh_from_db()
            self.assertEqual(payment.status, Payment.Status.SUCCESS)
            self.assertEqual(payment.provider_reference, 'KH-TXN-ABC')
            self.assertIsNotNone(payment.paid_at)
            order.refresh_from_db()
            self.assertEqual(order.status, Order.Status.CONFIRMED)
            self.assertEqual(order.payment_status, Order.PaymentStatus.PAID)
            self.product.refresh_from_db()
            self.assertEqual(self.product.stock_quantity, 8)
            self.assertEqual(self.reserve_of(order).status, StockReservation.Status.COMMITTED)
            self.assertEqual(StockMovement.objects.filter(product=self.product).count(), 1)
            self.assertTrue(Notification.objects.filter(user=self.customer, type=Notification.Type.PAYMENT).exists())
            canonical = PaymentAttempt.objects.get(reference=pidx)
            self.assertEqual(canonical.status, 'success')
            logs = payment.attempts.filter(reference='', status='verified')
            self.assertEqual(logs.count(), 1)
            self.assertEqual(OrderStatusHistory.objects.filter(order=order, status='confirmed').count(), 1)

            # Duplicate callback is idempotent: no double stock commit/ledger/history.
            with mock.patch(HTTP_TARGET, return_value=lookup):
                res2 = self.client.get(f'{KHALTI_CB}?pidx={pidx}')
            self.assertEqual(res2.status_code, 200, res2.data)
            self.assertTrue(res2.data['idempotent'])
            self.assertTrue(res2.data['verified'])
            self.product.refresh_from_db()
            self.assertEqual(self.product.stock_quantity, 8)
            self.assertEqual(StockMovement.objects.filter(product=self.product).count(), 1)
            self.assertEqual(OrderStatusHistory.objects.filter(order=order, status='confirmed').count(), 1)
            self.assertEqual(payment.attempts.filter(reference='', status='verified').count(), 1)

    def test_khalti_callback_wrong_amount_is_not_paid(self):
        with self.khalti_env():
            order = self.place('khalti')
            init_res, _ = self.khalti_initiate(order, pidx='PIDX-KH-AMT')
            pidx = init_res.data['reference']
            lookup = self.khalti_lookup(pidx, order, total_paisa=100, transaction_id='KH-AMT')
            with mock.patch(HTTP_TARGET, return_value=lookup):
                res = self.client.get(f'{KHALTI_CB}?pidx={pidx}&status=Completed')
        self.assertEqual(res.status_code, 400, res.data)
        self.assertEqual(res.data['error']['code'], 'PAYMENT_AMOUNT_MISMATCH')
        payment = self.payment_of(order)
        self.assertEqual(payment.status, Payment.Status.INITIATED)
        self.assertIsNone(payment.provider_reference)
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.PENDING)
        self.assertEqual(order.payment_status, Order.PaymentStatus.PENDING)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, 10)
        self.assertEqual(StockMovement.objects.filter(product=self.product).count(), 0)
        self.assertEqual(self.reserve_of(order).status, StockReservation.Status.ACTIVE)
        self.assertTrue(payment.attempts.filter(reference='', status='amount_mismatch').exists())

    def test_khalti_callback_order_reference_mismatch_is_not_paid(self):
        with self.khalti_env():
            order = self.place('khalti')
            init_res, _ = self.khalti_initiate(order, pidx='PIDX-KH-ORD')
            pidx = init_res.data['reference']
            lookup = self.khalti_lookup(pidx, order, order_ref='SOME-OTHER-ORDER', transaction_id='KH-ORD')
            with mock.patch(HTTP_TARGET, return_value=lookup):
                res = self.client.get(f'{KHALTI_CB}?pidx={pidx}')
        self.assertEqual(res.status_code, 400, res.data)
        self.assertEqual(res.data['error']['code'], 'PAYMENT_ORDER_MISMATCH')
        payment = self.payment_of(order)
        self.assertEqual(payment.status, Payment.Status.INITIATED)
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.PENDING)
        self.assertEqual(order.payment_status, Order.PaymentStatus.PENDING)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, 10)
        self.assertTrue(payment.attempts.filter(reference='', status='order_mismatch').exists())

    def test_khalti_pending_lookup_is_not_paid_even_if_query_says_completed(self):
        with self.khalti_env():
            order = self.place('khalti')
            init_res, _ = self.khalti_initiate(order, pidx='PIDX-KH-PEND')
            pidx = init_res.data['reference']
            pending = self.khalti_lookup(pidx, order, status='Pending', transaction_id='')
            with mock.patch(HTTP_TARGET, return_value=pending):
                res = self.client.get(
                    f'{KHALTI_CB}?pidx={pidx}&status=Completed&amount={order.total}&transaction_id=EVIL',
                )
            self.assertEqual(res.status_code, 200, res.data)
            self.assertFalse(res.data['verified'])
            self.assertEqual(res.data['outcome'], 'pending')
            payment = self.payment_of(order)
            self.assertEqual(payment.status, Payment.Status.INITIATED)
            order.refresh_from_db()
            self.assertEqual(order.status, Order.Status.PENDING)
            self.assertEqual(order.payment_status, Order.PaymentStatus.PENDING)
            self.product.refresh_from_db()
            self.assertEqual(self.product.stock_quantity, 10)
            self.assertEqual(self.reserve_of(order).status, StockReservation.Status.ACTIVE)

            # Later server-side lookup confirms completion -> paid.
            done = self.khalti_lookup(pidx, order, status='Completed', transaction_id='KH-DONE')
            with mock.patch(HTTP_TARGET, return_value=done):
                res = self.client.get(f'{KHALTI_CB}?pidx={pidx}')
            self.assertEqual(res.status_code, 200, res.data)
            self.assertTrue(res.data['verified'])
            self.product.refresh_from_db()
            self.assertEqual(self.product.stock_quantity, 9)

    def test_khalti_unknown_reference_returns_404(self):
        with self.khalti_env():
            res = self.client.get(f'{KHALTI_CB}?pidx=UNKNOWN')
            self.assertEqual(res.status_code, 404, res.data)
            self.assertEqual(res.data['error']['code'], 'PAYMENT_NOT_FOUND')
            res = self.client.get(KHALTI_CB)
            self.assertEqual(res.status_code, 404)

    def test_khalti_failed_payment_cancels_order_and_releases_coupon_and_stock(self):
        with self.khalti_env():
            coupon = Coupon.objects.create(
                code='SAVE10', discount_type=Coupon.DiscountType.PERCENT,
                discount_value=Decimal('10'), is_active=True,
            )
            order = self.place('khalti', qty=2, coupon_code='SAVE10')
            coupon.refresh_from_db()
            self.assertEqual(coupon.used_count, 1)
            self.assertEqual(str(order.total), '2154.00')
            self.assertEqual(inventory_service.available_stock(self.product), 8)
            init_res, _ = self.khalti_initiate(order, pidx='PIDX-KH-FAIL')
            pidx = init_res.data['reference']
            lookup = self.khalti_lookup(pidx, order, status='User canceled', transaction_id='')
            with mock.patch(HTTP_TARGET, return_value=lookup):
                res = self.client.get(f'{KHALTI_CB}?pidx={pidx}')
            self.assertEqual(res.status_code, 200, res.data)
            self.assertFalse(res.data['verified'])
            self.assertEqual(res.data['outcome'], 'failed')
            self.assertEqual(res.data['payment_status'], 'failed')
            self.assertEqual(res.data['order_status'], 'cancelled')

            payment = self.payment_of(order)
            self.assertEqual(payment.status, Payment.Status.FAILED)
            order.refresh_from_db()
            self.assertEqual(order.status, Order.Status.CANCELLED)
            self.assertEqual(order.payment_status, Order.PaymentStatus.FAILED)
            self.assertEqual(self.reserve_of(order).status, StockReservation.Status.RELEASED)
            self.product.refresh_from_db()
            self.assertEqual(self.product.stock_quantity, 10)
            self.assertEqual(inventory_service.available_stock(self.product), 10)
            coupon.refresh_from_db()
            self.assertEqual(coupon.used_count, 0)
            self.assertEqual(PaymentAttempt.objects.get(reference=pidx).status, 'failed')

            # Duplicate failure callback is idempotent.
            with mock.patch(HTTP_TARGET, return_value=lookup):
                res2 = self.client.get(f'{KHALTI_CB}?pidx={pidx}')
            self.assertEqual(res2.status_code, 200, res2.data)
            self.assertTrue(res2.data['idempotent'])
            coupon.refresh_from_db()
            self.assertEqual(coupon.used_count, 0)
            self.product.refresh_from_db()
            self.assertEqual(self.product.stock_quantity, 10)

    def test_khalti_lookup_http_error_returns_502_and_does_not_mark_paid(self):
        with self.khalti_env():
            order = self.place('khalti')
            init_res, _ = self.khalti_initiate(order, pidx='PIDX-KH-ERR')
            pidx = init_res.data['reference']
            with mock.patch(HTTP_TARGET, side_effect=ProviderHTTPError('timeout')):
                res = self.client.get(f'{KHALTI_CB}?pidx={pidx}&status=Completed')
        self.assertEqual(res.status_code, 502, res.data)
        self.assertEqual(res.data['error']['code'], 'PAYMENT_PROVIDER_ERROR')
        payment = self.payment_of(order)
        self.assertEqual(payment.status, Payment.Status.INITIATED)
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.PENDING)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, 10)
        self.assertTrue(payment.attempts.filter(reference='', status='provider_error').exists())


class EsewaTests(PaymentsBaseTestCase):
    def test_esewa_initiate_form_fields_and_signature(self):
        with self.esewa_env():
            order = self.place('esewa')
            with mock.patch(HTTP_TARGET) as http:
                res = self.initiate(order)
        self.assertEqual(res.status_code, 200, res.data)
        http.assert_not_called()
        self.assertEqual(res.data['provider'], 'esewa')
        self.assertEqual(res.data['method'], 'esewa')
        self.assertEqual(res.data['status'], 'initiated')
        self.assertEqual(res.data['redirect_url'], 'https://rc-epay.esewa.com.np/api/epay/main/v2/form')
        self.assertEqual(res.data['http_method'], 'POST')
        fields = res.data['fields']
        self.assertEqual(fields['amount'], '1230.00')
        self.assertEqual(fields['total_amount'], '1230.00')
        self.assertEqual(fields['product_code'], 'EPAYTEST')
        self.assertEqual(fields['signed_field_names'], 'total_amount,transaction_uuid,product_code')
        self.assertTrue(fields['transaction_uuid'].startswith(order.order_number))
        self.assertTrue(fields['success_url'].endswith(ESEWA_CB))
        self.assertTrue(fields['failure_url'].endswith(ESEWA_CB))
        expected_sig = payments_service.esewa_sign_fields(
            fields, fields['signed_field_names'], ES_SECRET,
        )
        self.assertEqual(fields['signature'], expected_sig)
        self.assertNotIn(ES_SECRET, res.content.decode())

        payment = self.payment_of(order)
        self.assertEqual(payment.status, Payment.Status.INITIATED)
        attempt = payment.attempts.get()
        self.assertEqual(attempt.provider, 'esewa')
        self.assertEqual(attempt.reference, fields['transaction_uuid'])
        self.assertEqual(attempt.status, 'initiated')
        self.assertNotIn(ES_SECRET, json.dumps(attempt.request_payload))

    def test_esewa_initiate_unconfigured_returns_400(self):
        with override_settings(
            ESEWA_PRODUCT_CODE='', ESEWA_SECRET_KEY='', ESEWA_QR_ENABLED=False,
            PAYMENTS_TEST_MODE=False,
        ):
            order = self.place('esewa')
            res = self.initiate(order)
        self.assertEqual(res.status_code, 400, res.data)
        self.assertEqual(res.data['error']['code'], 'PAYMENT_PROVIDER_UNAVAILABLE')
        self.assertEqual(self.payment_of(order).status, Payment.Status.PENDING)

    def test_esewa_callback_signature_and_status_complete_finalizes(self):
        with self.esewa_env():
            order = self.place('esewa')
            res = self.initiate(order)
            self.assertEqual(res.status_code, 200, res.data)
            ref = res.data['fields']['transaction_uuid']
            encoded, decoded = self.esewa_callback_payload(ref)
            status_payload = {
                'product_code': 'EPAYTEST',
                'transaction_uuid': ref,
                'total_amount': '1230.00',
                'status': 'COMPLETE',
                'ref_id': 'ESW-REF-1',
            }
            with mock.patch(HTTP_TARGET, return_value=status_payload) as http:
                res = self.client.get(f'{ESEWA_CB}?data={encoded}')
            self.assertEqual(res.status_code, 200, res.data)
            self.assertTrue(res.data['verified'])
            self.assertEqual(res.data['outcome'], 'success')
            self.assertEqual(res.data['provider_reference'], 'ESW-REF-1')
            args, kwargs = http.call_args
            self.assertEqual(args[0], 'GET')
            self.assertEqual(args[1], 'https://rc-epay.esewa.com.np/api/epay/transaction/status/')
            self.assertEqual(kwargs['payload'], {
                'product_code': 'EPAYTEST', 'total_amount': '1230.00', 'transaction_uuid': ref,
            })
            payment = self.payment_of(order)
            self.assertEqual(payment.status, Payment.Status.SUCCESS)
            self.assertEqual(payment.provider_reference, 'ESW-REF-1')
            order.refresh_from_db()
            self.assertEqual(order.status, Order.Status.CONFIRMED)
            self.assertEqual(order.payment_status, Order.PaymentStatus.PAID)
            self.product.refresh_from_db()
            self.assertEqual(self.product.stock_quantity, 9)
            self.assertEqual(self.reserve_of(order).status, StockReservation.Status.COMMITTED)

            # Duplicate callback is safe.
            with mock.patch(HTTP_TARGET, return_value=status_payload):
                res2 = self.client.get(f'{ESEWA_CB}?data={encoded}')
            self.assertEqual(res2.status_code, 200, res2.data)
            self.assertTrue(res2.data['idempotent'])
            self.product.refresh_from_db()
            self.assertEqual(self.product.stock_quantity, 9)
            self.assertEqual(StockMovement.objects.filter(product=self.product).count(), 1)

    def test_esewa_invalid_signature_or_tampering_is_rejected_without_paid(self):
        with self.esewa_env():
            order = self.place('esewa')
            res = self.initiate(order)
            ref = res.data['fields']['transaction_uuid']
            # Invalid signature.
            encoded, _ = self.esewa_callback_payload(ref)
            tampered_data = json.loads(base64.b64decode(encoded + '==').decode())
            tampered_data['signature'] = 'not-a-valid-signature'
            bad_encoded = base64.b64encode(json.dumps(tampered_data).encode()).decode()
            with mock.patch(HTTP_TARGET) as http:
                res = self.client.get(f'{ESEWA_CB}?data={bad_encoded}')
            self.assertEqual(res.status_code, 400, res.data)
            self.assertEqual(res.data['error']['code'], 'INVALID_SIGNATURE')
            http.assert_not_called()
            self.assertEqual(self.payment_of(order).status, Payment.Status.INITIATED)

            # Tampered amount but signed amount was different (signature mismatch).
            def tamper(data):
                data['total_amount'] = '10.00'
            encoded2, _ = self.esewa_callback_payload(ref, mutate=tamper)
            with mock.patch(HTTP_TARGET) as http:
                res = self.client.get(f'{ESEWA_CB}?data={encoded2}')
            self.assertEqual(res.status_code, 400, res.data)
            self.assertEqual(res.data['error']['code'], 'INVALID_SIGNATURE')
            http.assert_not_called()
            self.assertEqual(self.payment_of(order).status, Payment.Status.INITIATED)
            order.refresh_from_db()
            self.assertEqual(order.status, Order.Status.PENDING)
            self.product.refresh_from_db()
            self.assertEqual(self.product.stock_quantity, 10)

    def test_esewa_callback_malformed_missing_and_unknown_reference(self):
        with self.esewa_env():
            res = self.client.get(ESEWA_CB)
            self.assertEqual(res.status_code, 400, res.data)
            res = self.client.get(f'{ESEWA_CB}?data=%%%not-base64%%%')
            self.assertEqual(res.status_code, 400, res.data)
            encoded, _ = self.esewa_callback_payload('NO-SUCH-UUID')
            res = self.client.get(f'{ESEWA_CB}?data={encoded}')
            self.assertEqual(res.status_code, 404, res.data)

    def test_esewa_status_failures_and_wrong_amount_are_not_paid(self):
        scenarios = [
            ('CANCELED', '1230.00', 'failed'),
            ('PENDING', '1230.00', 'pending'),
        ]
        for provider_status, total, expected_outcome in scenarios:
            with self.subTest(provider_status=provider_status):
                with self.esewa_env():
                    order = self.place('esewa')
                    res = self.initiate(order)
                    ref = res.data['fields']['transaction_uuid']
                    encoded, _ = self.esewa_callback_payload(ref)
                    status_payload = {
                        'product_code': 'EPAYTEST', 'transaction_uuid': ref,
                        'total_amount': total, 'status': provider_status, 'ref_id': 'ESW-X',
                    }
                    with mock.patch(HTTP_TARGET, return_value=status_payload):
                        res = self.client.get(f'{ESEWA_CB}?data={encoded}')
                    self.assertEqual(res.status_code, 200, res.data)
                    self.assertFalse(res.data['verified'])
                    self.assertEqual(res.data['outcome'], expected_outcome)
                    payment = self.payment_of(order)
                    order.refresh_from_db()
                    if expected_outcome == 'failed':
                        self.assertEqual(payment.status, Payment.Status.FAILED)
                        self.assertEqual(order.status, Order.Status.CANCELLED)
                        self.assertEqual(order.payment_status, Order.PaymentStatus.FAILED)
                        self.assertEqual(self.reserve_of(order).status, StockReservation.Status.RELEASED)
                        self.product.refresh_from_db()
                        self.assertEqual(self.product.stock_quantity, 10)
                        self.assertEqual(inventory_service.available_stock(self.product), 10)
                    else:
                        self.assertEqual(payment.status, Payment.Status.INITIATED)
                        self.assertEqual(order.status, Order.Status.PENDING)
                        self.assertEqual(self.reserve_of(order).status, StockReservation.Status.ACTIVE)
                    # Reset stock availability for the next sub-test iteration.
                    if expected_outcome == 'pending':
                        self.client.post(
                            f'{ORDERS_URL}{order.id}/cancel/', {}, format='json', **self.customer_headers,
                        )

        with self.esewa_env():
            order = self.place('esewa')
            res = self.initiate(order)
            ref = res.data['fields']['transaction_uuid']
            encoded, _ = self.esewa_callback_payload(ref)
            status_payload = {
                'product_code': 'EPAYTEST', 'transaction_uuid': ref,
                'total_amount': '10.00', 'status': 'COMPLETE', 'ref_id': 'ESW-BAD-AMT',
            }
            with mock.patch(HTTP_TARGET, return_value=status_payload):
                res = self.client.get(f'{ESEWA_CB}?data={encoded}')
            self.assertEqual(res.status_code, 400, res.data)
            self.assertEqual(res.data['error']['code'], 'PAYMENT_AMOUNT_MISMATCH')
            self.assertEqual(self.payment_of(order).status, Payment.Status.INITIATED)
            order.refresh_from_db()
            self.assertEqual(order.status, Order.Status.PENDING)
            self.product.refresh_from_db()
            self.assertEqual(self.product.stock_quantity, 10)

    def test_esewa_signature_helpers(self):
        fields = {'total_amount': '100.00', 'transaction_uuid': 'ABC', 'product_code': 'EPAYTEST'}
        names = 'total_amount,transaction_uuid,product_code'
        sig = payments_service.esewa_sign_fields(fields, names, 'secret')
        self.assertTrue(sig)
        self.assertNotEqual(sig, payments_service.esewa_sign_fields(fields, names, 'other'))
        signed = dict(fields, signed_field_names=names, signature=sig)
        self.assertTrue(payments_service.esewa_verify_signature(signed, 'secret'))
        self.assertFalse(payments_service.esewa_verify_signature(signed, 'wrong'))
        self.assertFalse(payments_service.esewa_verify_signature(dict(signed, total_amount='1.00'), 'secret'))
        self.assertFalse(payments_service.esewa_verify_signature({'signed_field_names': 'product_code', 'product_code': 'EPAYTEST', 'signature': 'x'}, 'secret'))
        self.assertIsNone(payments_service.decode_esewa_data('not-base64!!'))


class EsewaQrTests(PaymentsBaseTestCase):
    def test_methods_expose_qr_fallback_and_gateway_takes_precedence(self):
        with self.qr_env():
            res = self.client.get(METHODS_URL)
        self.assertEqual(res.status_code, 200, res.data)
        esewa = res.data['methods']['esewa']
        self.assertTrue(esewa['available'])
        self.assertEqual(esewa['mode'], 'qr')
        self.assertEqual(esewa['instructions']['image_url'], '/assets/img/payments/esewa-qr.jpeg')
        self.assertEqual(esewa['instructions']['account_name'], 'Sameer Ahmad')
        self.assertEqual(esewa['instructions']['phone'], '9805927375')
        self.assertTrue(res.data['esewa_qr']['available'])
        self.assertNotIn('secret', json.dumps(res.data, default=str).lower())

        with self.qr_env(ESEWA_PRODUCT_CODE='EPAYTEST', ESEWA_SECRET_KEY=ES_SECRET):
            res = self.client.get(METHODS_URL)
            order = self.place('esewa')
            with mock.patch(HTTP_TARGET) as http:
                init = self.initiate(order)
        self.assertEqual(res.data['methods']['esewa']['mode'], 'gateway')
        self.assertNotIn('instructions', res.data['methods']['esewa'])
        self.assertEqual(init.status_code, 200, init.data)
        self.assertEqual(init.data['http_method'], 'POST')
        self.assertTrue(init.data['fields']['signature'])
        http.assert_not_called()
        self.assertNotIn(ES_SECRET, res.content.decode() + init.content.decode())

        with self.qr_env(ESEWA_QR_ENABLED=False):
            res = self.client.get(METHODS_URL)
        self.assertFalse(res.data['methods']['esewa']['available'])
        self.assertEqual(res.data['methods']['esewa']['mode'], '')
        self.assertFalse(res.data['esewa_qr']['available'])

    def test_qr_initiate_issues_instructions_without_redirect_or_paid_status(self):
        with self.qr_env():
            order = self.place('esewa')
            with mock.patch(HTTP_TARGET) as http:
                res = self.initiate(order)
        self.assertEqual(res.status_code, 200, res.data)
        http.assert_not_called()
        self.assertEqual(res.data['provider'], 'esewa')
        self.assertEqual(res.data['method'], 'esewa')
        self.assertEqual(res.data['status'], 'pending')
        self.assertIsNone(res.data['redirect_url'])
        self.assertIsNone(res.data['fields'])
        self.assertIsNone(res.data['http_method'])
        self.assertEqual(res.data['reference'], f'QR-{order.order_number}')
        instructions = res.data['instructions']
        self.assertEqual(instructions['mode'], 'qr')
        self.assertEqual(instructions['image_url'], '/assets/img/payments/esewa-qr.jpeg')
        self.assertEqual(instructions['account_name'], 'Sameer Ahmad')
        self.assertEqual(instructions['phone'], '9805927375')
        self.assertEqual(instructions['amount'], str(order.total))
        self.assertEqual(instructions['order_number'], order.order_number)
        self.assertIn(order.order_number, instructions['message'])

        payment = self.payment_of(order)
        self.assertEqual(payment.status, Payment.Status.PENDING)
        attempt = payment.attempts.get()
        self.assertEqual(attempt.provider, 'esewa')
        self.assertEqual(attempt.status, 'instructions_issued')
        self.assertEqual(attempt.reference, f'QR-{order.order_number}')
        self.assertTrue(attempt.response_payload['instructions_issued'])
        self.assertIsNone(payments_service.latest_provider_attempt(payment))
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.PENDING)
        self.assertEqual(order.payment_status, Order.PaymentStatus.PENDING)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, 10)
        self.assertEqual(self.reserve_of(order).status, StockReservation.Status.ACTIVE)

        crm = self.client.get(f'{PAYMENTS_CRM}{payment.id}/', **self.staff_headers[Role.ACCOUNTANT])
        self.assertTrue(crm.data['manual_verifiable'])

        # A browser/customer verification call can never mark a QR payment paid.
        with self.qr_env():
            verify = self.client.post(VERIFY_URL, {'order_id': order.id}, format='json', **self.customer_headers)
        self.assertEqual(verify.status_code, 400, verify.data)
        self.assertEqual(verify.data['error']['code'], 'PAYMENT_NOT_VERIFIABLE')
        self.assertEqual(self.payment_of(order).status, Payment.Status.PENDING)

    def test_qr_manual_verification_permissions_finalization_and_idempotency(self):
        with self.qr_env():
            order = self.place('esewa')
            res = self.initiate(order)
            self.assertEqual(res.status_code, 200, res.data)
            payment = self.payment_of(order)

            res = self.client.post(f'{PAYMENTS_CRM}{payment.id}/verify/', {}, format='json', **self.customer_headers)
            self.assertEqual(res.status_code, 403)
            for role in (Role.SUPPORT, Role.STORE_MANAGER, Role.PRODUCT_MANAGER, Role.INVENTORY_MANAGER, Role.SALES_MANAGER):
                res = self.client.post(
                    f'{PAYMENTS_CRM}{payment.id}/verify/', {}, format='json', **self.staff_headers[role],
                )
                self.assertEqual(res.status_code, 403, f'{role}: {res.data}')
            res = self.client.post(f'{PAYMENTS_CRM}{payment.id}/verify/', {}, format='json')
            self.assertEqual(res.status_code, 401)

            headers = self.staff_headers[Role.ACCOUNTANT]
            res = self.client.post(
                f'{PAYMENTS_CRM}{payment.id}/verify/',
                {'provider_reference': 'ESEWA-QR-REF-1', 'note': 'Scanned QR at counter'},
                format='json', **headers,
            )
            self.assertEqual(res.status_code, 200, res.data)
            self.assertEqual(res.data['payment']['status'], 'success')
            self.assertEqual(res.data['payment']['provider_reference'], 'ESEWA-QR-REF-1')
            self.assertTrue(res.data['verification']['verified'])
            self.assertEqual(res.data['verification']['provider'], 'esewa')
            payment.refresh_from_db()
            order.refresh_from_db()
            self.assertEqual(payment.status, Payment.Status.SUCCESS)
            self.assertEqual(payment.provider_reference, 'ESEWA-QR-REF-1')
            self.assertIsNotNone(payment.paid_at)
            self.assertEqual(order.status, Order.Status.CONFIRMED)
            self.assertEqual(order.payment_status, Order.PaymentStatus.PAID)
            self.product.refresh_from_db()
            self.assertEqual(self.product.stock_quantity, 9)
            self.assertEqual(self.reserve_of(order).status, StockReservation.Status.COMMITTED)
            self.assertEqual(payment.attempts.get(reference=f'QR-{order.order_number}').status, 'success')
            self.assertEqual(payment.attempts.filter(reference='', status='verified').count(), 1)
            self.assertTrue(
                self.staff[Role.ACCOUNTANT].audit_logs.filter(
                    action='payment_verified', object_id=str(payment.id),
                ).exists()
            )

            # Repeat verification is idempotent.
            res = self.client.post(
                f'{PAYMENTS_CRM}{payment.id}/verify/', {'provider_reference': 'OTHER'},
                format='json', **headers,
            )
            self.assertEqual(res.status_code, 200, res.data)
            self.assertTrue(res.data['verification']['idempotent'])
            payment.refresh_from_db()
            self.assertEqual(payment.provider_reference, 'ESEWA-QR-REF-1')
            self.product.refresh_from_db()
            self.assertEqual(self.product.stock_quantity, 9)
            self.assertEqual(payment.attempts.filter(reference='', status='verified').count(), 1)

            # Duplicate reference on another QR order is rejected.
            order2 = self.place('esewa')
            self.assertEqual(self.initiate(order2).status_code, 200)
            payment2 = self.payment_of(order2)
            res = self.client.post(
                f'{PAYMENTS_CRM}{payment2.id}/verify/', {'provider_reference': 'ESEWA-QR-REF-1'},
                format='json', **headers,
            )
            self.assertEqual(res.status_code, 400, res.data)
            self.assertEqual(res.data['error']['code'], 'DUPLICATE_PROVIDER_REFERENCE')
            self.assertEqual(payment2.status, Payment.Status.PENDING)

            # Blank reference defaults to ESEWA-QR-<order_number>.
            res = self.client.post(f'{PAYMENTS_CRM}{payment2.id}/verify/', {}, format='json', **headers)
            self.assertEqual(res.status_code, 200, res.data)
            self.assertEqual(res.data['payment']['provider_reference'], f'ESEWA-QR-{order2.order_number}')

    def test_manual_verification_forbidden_for_gateway_or_unissued_qr(self):
        headers = self.staff_headers[Role.ACCOUNTANT]
        with self.esewa_env():
            gateway_order = self.place('esewa')
            self.assertEqual(self.initiate(gateway_order).status_code, 200)
            gateway_payment = self.payment_of(gateway_order)
            self.assertFalse(payments_service.manual_verifiable_payment(gateway_payment))
            res = self.client.post(f'{PAYMENTS_CRM}{gateway_payment.id}/verify/', {}, format='json', **headers)
            self.assertEqual(res.status_code, 400, res.data)
            self.assertEqual(res.data['error']['code'], 'MANUAL_VERIFY_NOT_ALLOWED')
            self.assertEqual(gateway_payment.status, Payment.Status.INITIATED)

        with self.qr_env():
            # No QR instructions issued yet -> cannot be self-confirmed by staff.
            unissued_order = self.place('esewa')
            unissued_payment = self.payment_of(unissued_order)
            self.assertFalse(payments_service.manual_verifiable_payment(unissued_payment))
            res = self.client.post(f'{PAYMENTS_CRM}{unissued_payment.id}/verify/', {}, format='json', **headers)
            self.assertEqual(res.status_code, 400, res.data)
            self.assertEqual(res.data['error']['code'], 'MANUAL_VERIFY_NOT_ALLOWED')
            self.assertEqual(unissued_payment.status, Payment.Status.PENDING)

    def test_qr_payment_initiated_before_gateway_switch_stays_manually_verifiable(self):
        with self.qr_env():
            order = self.place('esewa')
            self.assertEqual(self.initiate(order).status_code, 200)
            payment = self.payment_of(order)
        with self.qr_env(ESEWA_PRODUCT_CODE='EPAYTEST', ESEWA_SECRET_KEY=ES_SECRET):
            methods = self.client.get(METHODS_URL).data
            self.assertEqual(methods['methods']['esewa']['mode'], 'gateway')
            # Customer verification still refuses the QR payment after a config switch.
            res = self.client.post(VERIFY_URL, {'order_id': order.id}, format='json', **self.customer_headers)
            self.assertEqual(res.status_code, 400, res.data)
            self.assertEqual(res.data['error']['code'], 'PAYMENT_NOT_VERIFIABLE')
            self.assertTrue(payments_service.manual_verifiable_payment(payment))
            res = self.client.post(
                f'{PAYMENTS_CRM}{payment.id}/verify/', {'provider_reference': 'ESEWA-QR-SWITCH'},
                format='json', **self.staff_headers[Role.ACCOUNTANT],
            )
            self.assertEqual(res.status_code, 200, res.data)
            self.assertEqual(res.data['payment']['status'], 'success')
            self.assertEqual(res.data['payment']['provider_reference'], 'ESEWA-QR-SWITCH')
            # A genuine gateway-initiated eSewa payment in the same config stays forbidden.
            gateway_order = self.place('esewa')
            self.assertEqual(self.initiate(gateway_order).status_code, 200)
            gateway_payment = self.payment_of(gateway_order)
            self.assertFalse(payments_service.manual_verifiable_payment(gateway_payment))
            res = self.client.post(
                f'{PAYMENTS_CRM}{gateway_payment.id}/verify/', {},
                format='json', **self.staff_headers[Role.ACCOUNTANT],
            )
            self.assertEqual(res.status_code, 400, res.data)
            self.assertEqual(res.data['error']['code'], 'MANUAL_VERIFY_NOT_ALLOWED')
            self.assertEqual(gateway_payment.status, Payment.Status.INITIATED)

    def test_qr_reconcile_is_skipped_and_expiry_releases_order(self):
        with self.qr_env():
            order = self.place('esewa')
            self.assertEqual(self.initiate(order).status_code, 200)
            payment = self.payment_of(order)
            with mock.patch(HTTP_TARGET) as http:
                result = payments_service.reconcile_payment(payment)
                bulk = payments_service.reconcile_payments()
            http.assert_not_called()
            self.assertEqual(result['outcome'], 'skipped')
            self.assertEqual(bulk['errors'], 0)
            self.assertGreaterEqual(bulk['skipped'], 1)
            self.assertEqual(self.payment_of(order).status, Payment.Status.PENDING)

            StockReservation.objects.filter(order=order).update(expires_at=timezone.now() - timedelta(minutes=5))
            out = StringIO()
            call_command('expire_payments', stdout=out)
            self.assertIn('expired 1', out.getvalue())
            order.refresh_from_db()
            payment.refresh_from_db()
            self.assertEqual(order.status, Order.Status.CANCELLED)
            self.assertEqual(payment.status, Payment.Status.CANCELLED)
            self.assertEqual(payment.attempts.get(reference=f'QR-{order.order_number}').status, 'cancelled')
            self.assertEqual(self.reserve_of(order).status, StockReservation.Status.EXPIRED)
            self.product.refresh_from_db()
            self.assertEqual(self.product.stock_quantity, 10)
            res = self.client.post(
                f'{PAYMENTS_CRM}{payment.id}/verify/', {}, format='json',
                **self.staff_headers[Role.ACCOUNTANT],
            )
            self.assertEqual(res.status_code, 400, res.data)
            self.assertEqual(res.data['error']['code'], 'INVALID_PAYMENT_STATE')

    def test_qr_disabled_without_gateway_refuses_initiation(self):
        with self.qr_env(ESEWA_QR_ENABLED=False):
            order = self.place('esewa')
            res = self.initiate(order)
        self.assertEqual(res.status_code, 400, res.data)
        self.assertEqual(res.data['error']['code'], 'PAYMENT_PROVIDER_UNAVAILABLE')


class TestModeProviderTests(PaymentsBaseTestCase):
    def test_test_mode_disabled_by_default_rejects_test_endpoints(self):
        self.assertFalse(payments_service.test_mode_enabled())
        with override_settings(PAYMENTS_TEST_MODE=False, ESEWA_QR_ENABLED=False):
            res = self.client.get(f'{TEST_CB}?reference=TEST-ABC')
            self.assertEqual(res.status_code, 404, res.data)
            self.assertEqual(res.data['error']['code'], 'PAYMENT_PROVIDER_UNAVAILABLE')
            res = self.post_webhook({'reference': 'TEST-ABC', 'state': 'success'})
            self.assertEqual(res.status_code, 404, res.data)
            self.assertEqual(res.data['error']['code'], 'PAYMENT_PROVIDER_UNAVAILABLE')
            res = self.client.get(METHODS_URL)
            self.assertFalse(res.data['methods']['test']['available'])
            order = self.place('ewallet')
            res = self.initiate(order)
            self.assertEqual(res.status_code, 400, res.data)
            self.assertEqual(res.data['error']['code'], 'PAYMENT_PROVIDER_UNAVAILABLE')

    def test_test_mode_full_flow_redirect_alone_never_marks_paid(self):
        with self.test_env():
            order = self.place('ewallet')
            res = self.initiate(order)
            self.assertEqual(res.status_code, 200, res.data)
            self.assertEqual(res.data['provider'], 'test')
            self.assertEqual(res.data['method'], 'test')
            self.assertEqual(res.data['status'], 'initiated')
            ref = res.data['reference']
            self.assertTrue(ref.startswith('TEST-'))
            self.assertIn(TEST_CB, res.data['redirect_url'])
            self.assertIn(f'reference={ref}', res.data['redirect_url'])
            payment = self.payment_of(order)
            self.assertEqual(payment.method, Payment.Method.TEST)
            self.assertEqual(payment.status, Payment.Status.INITIATED)
            attempt = payment.attempts.get(reference=ref)
            self.assertEqual(attempt.provider, 'test')
            self.assertEqual(attempt.response_payload['state'], 'pending')

            # Browser redirect BEFORE the signed provider webhook -> still pending.
            res = self.client.get(f'{TEST_CB}?reference={ref}')
            self.assertEqual(res.status_code, 200, res.data)
            self.assertFalse(res.data['verified'])
            self.assertEqual(res.data['outcome'], 'pending')
            payment.refresh_from_db()
            order.refresh_from_db()
            self.assertEqual(payment.status, Payment.Status.INITIATED)
            self.assertEqual(order.status, Order.Status.PENDING)
            self.assertEqual(order.payment_status, Order.PaymentStatus.PENDING)
            self.product.refresh_from_db()
            self.assertEqual(self.product.stock_quantity, 10)
            self.assertEqual(self.reserve_of(order).status, StockReservation.Status.ACTIVE)

            # A forged query string on the redirect URL is ignored.
            res = self.client.get(
                f'{TEST_CB}?reference={ref}&state=success&status=Completed&outcome=success&amount=1230.00',
            )
            self.assertEqual(res.status_code, 200, res.data)
            self.assertFalse(res.data['verified'])
            self.assertEqual(res.data['outcome'], 'pending')
            self.assertEqual(self.payment_of(order).status, Payment.Status.INITIATED)

            # Unsigned / wrongly signed webhook is rejected.
            body = {
                'reference': ref, 'state': 'success', 'amount': '1230.00',
                'order_number': order.order_number, 'transaction_id': 'TEST-TXN-1',
            }
            res = self.post_webhook(body, signature='deadbeef')
            self.assertEqual(res.status_code, 401, res.data)
            self.assertEqual(res.data['error']['code'], 'INVALID_SIGNATURE')
            res = self.post_webhook(body, secret='wrong-secret')
            self.assertEqual(res.status_code, 401, res.data)
            self.assertEqual(self.payment_of(order).status, Payment.Status.INITIATED)
            order.refresh_from_db()
            self.assertEqual(order.status, Order.Status.PENDING)

            # Signed success webhook finalizes once.
            res = self.post_webhook(body)
            self.assertEqual(res.status_code, 200, res.data)
            self.assertTrue(res.data['verified'])
            self.assertEqual(res.data['outcome'], 'success')
            self.assertEqual(res.data['provider_reference'], 'TEST-TXN-1')
            payment.refresh_from_db()
            order.refresh_from_db()
            self.assertEqual(payment.status, Payment.Status.SUCCESS)
            self.assertEqual(payment.provider_reference, 'TEST-TXN-1')
            self.assertEqual(order.status, Order.Status.CONFIRMED)
            self.assertEqual(order.payment_status, Order.PaymentStatus.PAID)
            self.product.refresh_from_db()
            self.assertEqual(self.product.stock_quantity, 9)
            self.assertEqual(self.reserve_of(order).status, StockReservation.Status.COMMITTED)
            self.assertEqual(StockMovement.objects.filter(product=self.product).count(), 1)
            self.assertEqual(OrderStatusHistory.objects.filter(order=order, status='confirmed').count(), 1)
            self.assertTrue(Notification.objects.filter(user=self.customer, type=Notification.Type.PAYMENT).exists())
            self.assertEqual(PaymentAttempt.objects.get(reference=ref).status, 'success')

            # Duplicate webhook and callback are idempotent.
            res = self.post_webhook(body)
            self.assertEqual(res.status_code, 200, res.data)
            self.assertTrue(res.data['idempotent'])
            with mock.patch.object(payments_service.TestModeProvider, 'verify', wraps=payments_service.TestModeProvider().verify):
                res = self.client.get(f'{TEST_CB}?reference={ref}')
            self.assertEqual(res.status_code, 200, res.data)
            self.assertTrue(res.data['verified'])
            self.assertTrue(res.data['idempotent'])
            self.product.refresh_from_db()
            self.assertEqual(self.product.stock_quantity, 9)
            self.assertEqual(StockMovement.objects.filter(product=self.product).count(), 1)
            self.assertEqual(OrderStatusHistory.objects.filter(order=order, status='confirmed').count(), 1)
            self.assertEqual(payment.attempts.filter(reference='', status='verified').count(), 1)

            # Customer-authenticated verification returns the already-verified state.
            res = self.client.post(VERIFY_URL, {'order_id': order.id}, format='json', **self.customer_headers)
            self.assertEqual(res.status_code, 200, res.data)
            self.assertTrue(res.data['verified'])
            self.assertTrue(res.data['idempotent'])

    def test_test_mode_webhook_wrong_amount_and_order_reference_are_not_paid(self):
        with self.test_env():
            order = self.place('ewallet')
            res = self.initiate(order)
            ref = res.data['reference']
            # Wrong amount.
            res = self.post_webhook({
                'reference': ref, 'state': 'success', 'amount': '999.00',
                'order_number': order.order_number, 'transaction_id': 'TEST-BAD-AMT',
            })
            self.assertEqual(res.status_code, 400, res.data)
            self.assertEqual(res.data['error']['code'], 'PAYMENT_AMOUNT_MISMATCH')
            payment = self.payment_of(order)
            self.assertEqual(payment.status, Payment.Status.INITIATED)
            order.refresh_from_db()
            self.assertEqual(order.status, Order.Status.PENDING)
            self.assertEqual(order.payment_status, Order.PaymentStatus.PENDING)
            self.product.refresh_from_db()
            self.assertEqual(self.product.stock_quantity, 10)
            self.assertEqual(self.reserve_of(order).status, StockReservation.Status.ACTIVE)
            self.assertTrue(payment.attempts.filter(reference='', status='amount_mismatch').exists())
            # Wrong order reference with correct amount.
            res = self.post_webhook({
                'reference': ref, 'state': 'success', 'amount': '1230.00',
                'order_number': 'WRONG-ORDER', 'transaction_id': 'TEST-BAD-ORD',
            })
            self.assertEqual(res.status_code, 400, res.data)
            self.assertEqual(res.data['error']['code'], 'PAYMENT_ORDER_MISMATCH')
            self.assertEqual(self.payment_of(order).status, Payment.Status.INITIATED)
            order.refresh_from_db()
            self.assertEqual(order.status, Order.Status.PENDING)
            self.product.refresh_from_db()
            self.assertEqual(self.product.stock_quantity, 10)
            # Correct webhook now succeeds.
            res = self.post_webhook({
                'reference': ref, 'state': 'success', 'amount': '1230.00',
                'order_number': order.order_number, 'transaction_id': 'TEST-GOOD',
            })
            self.assertEqual(res.status_code, 200, res.data)
            self.assertTrue(res.data['verified'])
            self.product.refresh_from_db()
            self.assertEqual(self.product.stock_quantity, 9)

    def test_test_mode_failed_and_cancelled_webhooks_release_reservation(self):
        for state in ('failed', 'cancelled'):
            with self.subTest(state=state):
                with self.test_env():
                    order = self.place('ewallet')
                    res = self.initiate(order)
                    ref = res.data['reference']
                    res = self.post_webhook({'reference': ref, 'state': state, 'amount': '1230.00'})
                    self.assertEqual(res.status_code, 200, res.data)
                    self.assertFalse(res.data['verified'])
                    self.assertEqual(res.data['outcome'], 'failed')
                    payment = self.payment_of(order)
                    self.assertEqual(payment.status, Payment.Status.FAILED)
                    order.refresh_from_db()
                    self.assertEqual(order.status, Order.Status.CANCELLED)
                    self.assertEqual(order.payment_status, Order.PaymentStatus.FAILED)
                    self.assertEqual(self.reserve_of(order).status, StockReservation.Status.RELEASED)
                    self.product.refresh_from_db()
                    self.assertEqual(self.product.stock_quantity, 10)
                    self.assertEqual(inventory_service.available_stock(self.product), 10)
                    self.assertEqual(
                        PaymentAttempt.objects.get(reference=ref).status,
                        'cancelled' if state == 'cancelled' else 'failed',
                    )
                    self.assertTrue(
                        Notification.objects.filter(user=self.customer, type=Notification.Type.PAYMENT).exists()
                    )
                    # Duplicate failure webhook is idempotent.
                    res2 = self.post_webhook({'reference': ref, 'state': state, 'amount': '1230.00'})
                    self.assertEqual(res2.status_code, 200, res2.data)
                    self.assertTrue(res2.data['idempotent'])
                    self.product.refresh_from_db()
                    self.assertEqual(self.product.stock_quantity, 10)

    def test_test_mode_webhook_payload_validation_and_unknown_reference(self):
        with self.test_env():
            res = self.post_webhook({'reference': '', 'state': 'success'})
            self.assertEqual(res.status_code, 400, res.data)
            res = self.post_webhook({'reference': 'TEST-X', 'state': 'weird'})
            self.assertEqual(res.status_code, 400, res.data)
            res = self.post_webhook({'reference': 'TEST-UNKNOWN', 'state': 'success'})
            self.assertEqual(res.status_code, 404, res.data)
            self.assertEqual(res.data['error']['code'], 'PAYMENT_NOT_FOUND')
            # Signed but invalid JSON body.
            raw = b'{not-json'
            sig = payments_service.webhook_signature(payments_service._webhook_secret(), raw)
            res = self.client.post(TEST_HOOK, data=raw, content_type='application/json', HTTP_X_PAYMENT_SIGNATURE=sig)
            self.assertEqual(res.status_code, 400, res.data)
            self.assertEqual(res.data['error']['code'], 'INVALID_PAYLOAD')
            res = self.client.get(f'{TEST_CB}?reference=TEST-UNKNOWN')
            self.assertEqual(res.status_code, 404, res.data)

    def test_test_webhook_is_csrf_exempt(self):
        with self.test_env():
            csrf_client = Client(enforce_csrf_checks=True)
            raw = json.dumps({'reference': 'TEST-NOPE', 'state': 'success'}).encode()
            sig = payments_service.webhook_signature(payments_service._webhook_secret(), raw)
            # Would be 403 if CSRF were enforced; reaches the view and returns 404 for unknown ref.
            res = csrf_client.post(
                TEST_HOOK, data=raw, content_type='application/json',
                HTTP_X_PAYMENT_SIGNATURE=sig,
            )
            self.assertEqual(res.status_code, 404, res.data)
        with self.test_env():
            # With a valid signed reference it processes normally (no CSRF 403).
            order = self.place('ewallet')
            res = self.initiate(order)
            ref = res.data['reference']
            csrf_client = Client(enforce_csrf_checks=True)
            raw = json.dumps({'reference': ref, 'state': 'pending'}).encode()
            sig = payments_service.webhook_signature(payments_service._webhook_secret(), raw)
            res = csrf_client.post(
                TEST_HOOK, data=raw, content_type='application/json',
                HTTP_X_PAYMENT_SIGNATURE=sig,
            )
            self.assertEqual(res.status_code, 400, res.data)
            self.assertNotEqual(res.data['error']['code'], 'CSRF_FAILED')
            self.assertEqual(res.data['error']['code'], 'INVALID_PAYLOAD')

    def test_public_verify_endpoint_ownership_and_states(self):
        with self.test_env():
            order = self.place('ewallet')
            res = self.client.post(VERIFY_URL, {'order_id': order.id}, format='json')
            self.assertEqual(res.status_code, 401)
            other = self.make_user(email='verify-other@gmail.com')
            res = self.client.post(VERIFY_URL, {'order_id': order.id}, format='json', **self.auth(other))
            self.assertEqual(res.status_code, 404)
            # Not initiated yet (no attempt).
            res = self.client.post(VERIFY_URL, {'order_id': order.id}, format='json', **self.customer_headers)
            self.assertEqual(res.status_code, 400, res.data)
            self.assertEqual(res.data['error']['code'], 'PAYMENT_NOT_INITIATED')
            # Initiated but pending -> verify returns pending, never paid.
            init_res = self.initiate(order)
            ref = init_res.data['reference']
            res = self.client.post(VERIFY_URL, {'order_id': order.id}, format='json', **self.customer_headers)
            self.assertEqual(res.status_code, 200, res.data)
            self.assertFalse(res.data['verified'])
            self.assertEqual(res.data['outcome'], 'pending')
            self.assertEqual(self.payment_of(order).status, Payment.Status.INITIATED)
            # After signed webhook, verify returns success idempotently.
            res = self.post_webhook({
                'reference': ref, 'state': 'success', 'amount': '1230.00',
                'order_number': order.order_number, 'transaction_id': 'TEST-VERIFY',
            })
            self.assertEqual(res.status_code, 200, res.data)
            res = self.client.post(VERIFY_URL, {'order_id': order.id}, format='json', **self.customer_headers)
            self.assertEqual(res.status_code, 200, res.data)
            self.assertTrue(res.data['verified'])
            self.assertTrue(res.data['idempotent'])

            bank_order = self.place('bank')
            res = self.client.post(VERIFY_URL, {'order_id': bank_order.id}, format='json', **self.customer_headers)
            self.assertEqual(res.status_code, 400, res.data)
            self.assertEqual(res.data['error']['code'], 'PAYMENT_NOT_VERIFIABLE')
            cod_order = self.place('cod')
            res = self.client.post(VERIFY_URL, {'order_id': cod_order.id}, format='json', **self.customer_headers)
            self.assertEqual(res.status_code, 400, res.data)
            self.assertEqual(res.data['error']['code'], 'PAYMENT_NOT_VERIFIABLE')


class BankAndExpiryTests(PaymentsBaseTestCase):
    def test_bank_transfer_instructions_and_manual_verify(self):
        with override_settings(
            PAYMENTS_TEST_MODE=False, BANK_NAME='Nabil Bank', BANK_ACCOUNT_NAME='Smart Hardware Pvt Ltd',
            BANK_ACCOUNT_NUMBER='001122334455', BANK_BRANCH='Lazimpat',
        ):
            order = self.place('bank')
            res = self.initiate(order)
            self.assertEqual(res.status_code, 200, res.data)
            self.assertEqual(res.data['provider'], 'bank')
            self.assertEqual(res.data['method'], 'bank')
            self.assertIsNone(res.data['redirect_url'])
            self.assertIsNone(res.data['fields'])
            self.assertEqual(res.data['reference'], order.order_number)
            self.assertEqual(res.data['instructions']['bank_name'], 'Nabil Bank')
            self.assertEqual(res.data['instructions']['account_number'], '001122334455')
            payment = self.payment_of(order)
            self.assertEqual(payment.status, Payment.Status.PENDING)
            self.assertEqual(payment.attempts.get().provider, 'bank')
            self.assertEqual(payment.attempts.get().status, 'instructions_issued')
            # Customer cannot self-verify; staff without finance-write role cannot either.
            res = self.client.post(f'{PAYMENTS_CRM}{payment.id}/verify/', {}, format='json', **self.customer_headers)
            self.assertEqual(res.status_code, 403)
            for role in (Role.SUPPORT, Role.STORE_MANAGER, Role.PRODUCT_MANAGER, Role.INVENTORY_MANAGER, Role.SALES_MANAGER):
                res = self.client.post(
                    f'{PAYMENTS_CRM}{payment.id}/verify/', {}, format='json', **self.staff_headers[role],
                )
                self.assertEqual(res.status_code, 403, f'{role}: {res.data}')
            res = self.client.post(f'{PAYMENTS_CRM}{payment.id}/verify/', {}, format='json')
            self.assertEqual(res.status_code, 401)

            headers = self.staff_headers[Role.ACCOUNTANT]
            res = self.client.post(
                f'{PAYMENTS_CRM}{payment.id}/verify/',
                {'provider_reference': 'BANK-REF-9', 'note': 'Deposited at counter'},
                format='json', **headers,
            )
            self.assertEqual(res.status_code, 200, res.data)
            self.assertEqual(res.data['payment']['status'], 'success')
            self.assertEqual(res.data['payment']['provider_reference'], 'BANK-REF-9')
            self.assertTrue(res.data['verification']['verified'])
            payment.refresh_from_db()
            order.refresh_from_db()
            self.assertEqual(payment.status, Payment.Status.SUCCESS)
            self.assertEqual(payment.provider_reference, 'BANK-REF-9')
            self.assertIsNotNone(payment.paid_at)
            self.assertEqual(order.status, Order.Status.CONFIRMED)
            self.assertEqual(order.payment_status, Order.PaymentStatus.PAID)
            self.product.refresh_from_db()
            self.assertEqual(self.product.stock_quantity, 9)
            self.assertEqual(self.reserve_of(order).status, StockReservation.Status.COMMITTED)
            self.assertTrue(
                payment.attempts.filter(reference='', status='verified').exists()
            )
            self.assertTrue(
                self.staff[Role.ACCOUNTANT].audit_logs.filter(
                    action='payment_verified', object_id=str(payment.id),
                ).exists()
            )

            # Idempotent repeat verify keeps the original reference / stock.
            res = self.client.post(
                f'{PAYMENTS_CRM}{payment.id}/verify/', {'provider_reference': 'OTHER'}, format='json', **headers,
            )
            self.assertEqual(res.status_code, 200, res.data)
            self.assertTrue(res.data['verification']['idempotent'])
            payment.refresh_from_db()
            self.assertEqual(payment.provider_reference, 'BANK-REF-9')
            self.product.refresh_from_db()
            self.assertEqual(self.product.stock_quantity, 9)

            # Re-using the same bank reference on another payment is rejected.
            order2 = self.place('bank')
            payment2 = self.payment_of(order2)
            res = self.client.post(
                f'{PAYMENTS_CRM}{payment2.id}/verify/', {'provider_reference': 'BANK-REF-9'},
                format='json', **headers,
            )
            self.assertEqual(res.status_code, 400, res.data)
            self.assertEqual(res.data['error']['code'], 'DUPLICATE_PROVIDER_REFERENCE')
            self.assertEqual(self.payment_of(order2).status, Payment.Status.PENDING)
            order2.refresh_from_db()
            self.assertEqual(order2.status, Order.Status.PENDING)

            # Manual verification is forbidden for online methods.
            khalti_order = self.place('khalti')
            res = self.client.post(
                f'{PAYMENTS_CRM}{self.payment_of(khalti_order).id}/verify/', {},
                format='json', **headers,
            )
            self.assertEqual(res.status_code, 400, res.data)
            self.assertEqual(res.data['error']['code'], 'MANUAL_VERIFY_NOT_ALLOWED')

            # Cancelled bank order cannot be verified.
            order3 = self.place('bank')
            self.client.post(f'{ORDERS_URL}{order3.id}/cancel/', {}, format='json', **self.customer_headers)
            res = self.client.post(
                f'{PAYMENTS_CRM}{self.payment_of(order3).id}/verify/', {}, format='json', **headers,
            )
            self.assertEqual(res.status_code, 400, res.data)
            self.assertEqual(res.data['error']['code'], 'INVALID_PAYMENT_STATE')

    def test_expire_payments_command_cancels_overdue_unpaid_orders_only(self):
        with self.test_env():
            order1 = self.place('ewallet')
            res = self.initiate(order1)
            self.assertEqual(res.status_code, 200, res.data)
            ref1 = res.data['reference']
            payment1 = self.payment_of(order1)
            self.assertEqual(payment1.status, Payment.Status.INITIATED)
            order2 = self.place('bank')
            payment2 = self.payment_of(order2)
            order3 = self.place('bank')
            payment3 = self.payment_of(order3)
            # Confirm order3 manually so it must never be expired.
            res = self.client.post(
                f'{PAYMENTS_CRM}{payment3.id}/verify/', {}, format='json',
                **self.staff_headers[Role.ACCOUNTANT],
            )
            self.assertEqual(res.status_code, 200, res.data)

            now = timezone.now()
            StockReservation.objects.filter(order__in=[order1, order2]).update(expires_at=now - timedelta(minutes=5))
            StockReservation.objects.filter(order=order3).update(expires_at=now - timedelta(minutes=5))
            # order3 committed (physical stock 9). Do not call available_stock() here: it
            # lazily expires overdue reservations and would mask what the commands do.
            self.product.refresh_from_db()
            self.assertEqual(self.product.stock_quantity, 9)
            self.assertEqual(self.reserve_of(order1).status, StockReservation.Status.ACTIVE)

            out = StringIO()
            call_command('expire_payments', '--dry-run', stdout=out)
            self.assertIn('Checked 2', out.getvalue())
            self.assertIn('expired 2', out.getvalue())
            order1.refresh_from_db()
            self.assertEqual(order1.status, Order.Status.PENDING)
            self.assertEqual(self.reserve_of(order1).status, StockReservation.Status.ACTIVE)
            self.assertEqual(self.reserve_of(order2).status, StockReservation.Status.ACTIVE)
            self.assertEqual(Payment.objects.get(pk=payment1.pk).status, Payment.Status.INITIATED)

            out = StringIO()
            call_command('expire_payments', stdout=out)
            self.assertIn('expired 2', out.getvalue())
            order1.refresh_from_db()
            order2.refresh_from_db()
            order3.refresh_from_db()
            self.assertEqual(order1.status, Order.Status.CANCELLED)
            self.assertEqual(order1.payment_status, Order.PaymentStatus.CANCELLED)
            self.assertEqual(order2.status, Order.Status.CANCELLED)
            self.assertEqual(order2.payment_status, Order.PaymentStatus.CANCELLED)
            self.assertEqual(order3.status, Order.Status.CONFIRMED)
            self.assertEqual(order3.payment_status, Order.PaymentStatus.PAID)
            self.assertEqual(Payment.objects.get(pk=payment1.pk).status, Payment.Status.CANCELLED)
            self.assertEqual(Payment.objects.get(pk=payment2.pk).status, Payment.Status.CANCELLED)
            self.assertEqual(Payment.objects.get(pk=payment3.pk).status, Payment.Status.SUCCESS)
            self.assertEqual(self.reserve_of(order1).status, StockReservation.Status.EXPIRED)
            self.assertEqual(self.reserve_of(order2).status, StockReservation.Status.EXPIRED)
            self.assertEqual(self.reserve_of(order3).status, StockReservation.Status.COMMITTED)
            self.assertEqual(PaymentAttempt.objects.get(reference=ref1).status, 'cancelled')
            # Active reservations are gone; only the committed order3 sale reduced physical stock.
            self.product.refresh_from_db()
            self.assertEqual(self.product.stock_quantity, 9)
            self.assertEqual(inventory_service.available_stock(self.product), 9)
            self.assertTrue(
                Notification.objects.filter(user=self.customer, type=Notification.Type.STATUS_CHANGE).exists()
            )

            # Idempotent second run.
            out = StringIO()
            call_command('expire_payments', stdout=out)
            self.assertIn('expired 0', out.getvalue())
            order1.refresh_from_db()
            self.assertEqual(order1.status, Order.Status.CANCELLED)
            self.assertEqual(inventory_service.available_stock(self.product), 9)


class RefundAndReconcileTests(PaymentsBaseTestCase):
    def create_refund(self, payment, amount='1230.00', reason='Customer request'):
        return self.client.post(
            REFUNDS_CRM, {'payment': payment.id, 'amount': amount, 'reason': reason},
            format='json', **self.staff_headers[Role.ACCOUNTANT],
        )

    def test_refund_execute_test_mode_success_and_permissions(self):
        order = self.test_mode_paid_order()
        payment = self.payment_of(order)
        self.assertEqual(payment.status, Payment.Status.SUCCESS)
        self.assertEqual(payment.method, Payment.Method.TEST)
        res = self.create_refund(payment)
        self.assertEqual(res.status_code, 201, res.data)
        refund_id = res.data['id']

        # Read-only finance roles and non-finance roles cannot execute.
        for role in (Role.STORE_MANAGER, Role.SUPPORT, Role.SALES_MANAGER, Role.PRODUCT_MANAGER):
            res = self.client.post(
                f'{REFUNDS_CRM}{refund_id}/execute/', {}, format='json', **self.staff_headers[role],
            )
            self.assertEqual(res.status_code, 403, f'{role}: {res.data}')
        res = self.client.post(f'{REFUNDS_CRM}{refund_id}/execute/', {}, format='json')
        self.assertEqual(res.status_code, 401)

        with self.test_env():
            res = self.client.post(
                f'{REFUNDS_CRM}{refund_id}/execute/', {}, format='json',
                **self.staff_headers[Role.ACCOUNTANT],
            )
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(res.data['status'], 'success')
        self.assertTrue(res.data['provider_reference'].startswith('TEST-RF-'))
        refund = Refund.objects.get(pk=refund_id)
        self.assertEqual(refund.status, Refund.Status.SUCCESS)
        self.assertEqual(refund.processed_by_id, self.staff[Role.ACCOUNTANT].id)
        payment.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.REFUNDED)
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.REFUNDED)
        self.assertEqual(order.payment_status, Order.PaymentStatus.REFUNDED)
        self.assertTrue(payment.attempts.filter(reference='', status='refund_success').exists())
        # Executing again is rejected (not pending).
        with self.test_env():
            res = self.client.post(f'{REFUNDS_CRM}{refund_id}/execute/', {}, format='json', **self.staff_headers[Role.ACCOUNTANT])
        self.assertEqual(res.status_code, 400, res.data)
        self.assertEqual(res.data['error']['code'], 'INVALID_STATUS')

    def test_refund_execute_provider_failure_marks_refund_failed(self):
        order = self.test_mode_paid_order()
        payment = self.payment_of(order)
        res = self.create_refund(payment, amount='230.00')
        self.assertEqual(res.status_code, 201, res.data)
        refund_id = res.data['id']
        with self.test_env():
            with mock.patch.object(
                payments_service.TestModeProvider, 'refund',
                side_effect=ServiceError('REFUND_PROVIDER_ERROR', 'Test provider rejected refund.', status_code=502),
            ):
                res = self.client.post(
                    f'{REFUNDS_CRM}{refund_id}/execute/', {}, format='json',
                    **self.staff_headers[Role.ACCOUNTANT],
                )
        self.assertEqual(res.status_code, 502, res.data)
        self.assertEqual(res.data['error']['code'], 'REFUND_PROVIDER_ERROR')
        refund = Refund.objects.get(pk=refund_id)
        self.assertEqual(refund.status, Refund.Status.FAILED)
        self.assertEqual(refund.processed_by_id, self.staff[Role.ACCOUNTANT].id)
        payment.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.SUCCESS)
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.CONFIRMED)
        self.assertEqual(order.payment_status, Order.PaymentStatus.PAID)
        self.assertTrue(payment.attempts.filter(reference='', status='refund_failed').exists())

    def test_refund_execute_unsupported_for_manual_methods(self):
        order = self.place('cod')
        payment = self.payment_of(order)
        payment.status = Payment.Status.SUCCESS
        payment.provider_reference = 'COD-COLLECTED-1'
        payment.save(update_fields=['status', 'provider_reference'])
        res = self.create_refund(payment)
        self.assertEqual(res.status_code, 201, res.data)
        refund_id = res.data['id']
        res = self.client.post(
            f'{REFUNDS_CRM}{refund_id}/execute/', {}, format='json',
            **self.staff_headers[Role.ACCOUNTANT],
        )
        self.assertEqual(res.status_code, 400, res.data)
        self.assertEqual(res.data['error']['code'], 'REFUND_NOT_SUPPORTED')
        self.assertEqual(Refund.objects.get(pk=refund_id).status, Refund.Status.PENDING)
        # Manual complete still works for offline refunds (existing flow).
        res = self.client.post(
            f'{REFUNDS_CRM}{refund_id}/complete/', {'provider_reference': 'CASH-1'},
            format='json', **self.staff_headers[Role.ACCOUNTANT],
        )
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(res.data['status'], 'success')

    def test_khalti_refund_execute_mocked_success_and_failure(self):
        with self.khalti_env():
            order = self.place('khalti')
            init_res, _ = self.khalti_initiate(order, pidx='PIDX-RF-1')
            pidx = init_res.data['reference']
            lookup = self.khalti_lookup(pidx, order, transaction_id='KH-RF-TXN')
            with mock.patch(HTTP_TARGET, return_value=lookup):
                res = self.client.get(f'{KHALTI_CB}?pidx={pidx}')
            self.assertEqual(res.status_code, 200, res.data)
            self.assertTrue(res.data['verified'])
            payment = self.payment_of(order)
            self.assertEqual(payment.provider_reference, 'KH-RF-TXN')
            res = self.create_refund(payment, amount='1000.00')
            self.assertEqual(res.status_code, 201, res.data)
            refund_id = res.data['id']
            refund_payload = {'transaction_id': 'KH-RF-TXN', 'refund_id': 'KH-RF-1', 'status': 'Refunded'}
            with mock.patch(HTTP_TARGET, return_value=refund_payload) as http:
                res = self.client.post(
                    f'{REFUNDS_CRM}{refund_id}/execute/', {}, format='json',
                    **self.staff_headers[Role.ACCOUNTANT],
                )
            self.assertEqual(res.status_code, 200, res.data)
            self.assertEqual(res.data['status'], 'success')
            self.assertEqual(res.data['provider_reference'], 'KH-RF-1')
            http.assert_called_once()
            args, kwargs = http.call_args
            self.assertEqual(args[0], 'POST')
            self.assertEqual(args[1], 'https://dev.khalti.com/api/v2/epayment/refund/')
            self.assertEqual(kwargs['payload'], {'transaction_id': 'KH-RF-TXN', 'amount': 100000})
            self.assertEqual(kwargs['headers']['Authorization'], f'Key {KH_SECRET}')
            payment.refresh_from_db()
            self.assertEqual(payment.status, Payment.Status.SUCCESS)
            order.refresh_from_db()
            self.assertEqual(order.payment_status, Order.PaymentStatus.PARTIALLY_REFUNDED)
            self.assertEqual(order.status, Order.Status.CONFIRMED)

            # Provider failure marks refund failed and keeps payment untouched.
            res = self.create_refund(payment, amount='230.00')
            self.assertEqual(res.status_code, 201, res.data)
            refund2_id = res.data['id']
            with mock.patch(HTTP_TARGET, side_effect=ProviderHTTPError('refund boom', status=400)):
                res = self.client.post(
                    f'{REFUNDS_CRM}{refund2_id}/execute/', {}, format='json',
                    **self.staff_headers[Role.ACCOUNTANT],
                )
            self.assertEqual(res.status_code, 400, res.data)
            self.assertEqual(res.data['error']['code'], 'REFUND_PROVIDER_ERROR')
            self.assertEqual(Refund.objects.get(pk=refund2_id).status, Refund.Status.FAILED)
            payment.refresh_from_db()
            self.assertEqual(payment.status, Payment.Status.SUCCESS)
            # Refundable balance is freed again by the failed refund.
            res = self.create_refund(payment, amount='230.00')
            self.assertEqual(res.status_code, 201, res.data)

    def test_reconcile_endpoint_updates_pending_payments_and_handles_errors(self):
        with self.khalti_env():
            order1 = self.place('khalti')
            order2 = self.place('khalti')
            p1 = self.payment_of(order1)
            p2 = self.payment_of(order2)
            envelopes = {
                order1.order_number: {
                    'pidx': 'PIDX-REC-1', 'payment_url': 'https://test-pay.khalti.com/?pidx=PIDX-REC-1',
                },
                order2.order_number: {
                    'pidx': 'PIDX-REC-2', 'payment_url': 'https://test-pay.khalti.com/?pidx=PIDX-REC-2',
                },
            }

            def initiate_side_effect(method, url, payload=None, headers=None, timeout=15):
                return envelopes[payload['purchase_order_id']]

            with mock.patch(HTTP_TARGET, side_effect=initiate_side_effect):
                res1 = self.initiate(order1)
                res2 = self.initiate(order2)
            self.assertEqual(res1.status_code, 200, res1.data)
            self.assertEqual(res2.status_code, 200, res2.data)

            def lookup_side_effect(method, url, payload=None, headers=None, timeout=15):
                pidx = payload['pidx']
                if pidx == 'PIDX-REC-1':
                    return self.khalti_lookup(pidx, order1, transaction_id='KH-REC-1')
                if pidx == 'PIDX-REC-2':
                    return self.khalti_lookup(pidx, order2, status='Pending', transaction_id='')
                raise ProviderHTTPError('lookup down')

            # Permissions: support/store-manager cannot reconcile (finance write only).
            for role in (Role.SUPPORT, Role.STORE_MANAGER, Role.SALES_MANAGER, Role.PRODUCT_MANAGER, Role.INVENTORY_MANAGER):
                res = self.client.post(f'{PAYMENTS_CRM}reconcile/', {}, format='json', **self.staff_headers[role])
                self.assertEqual(res.status_code, 403, f'{role}: {res.data}')
            res = self.client.post(f'{PAYMENTS_CRM}reconcile/', {}, format='json')
            self.assertEqual(res.status_code, 401)

            headers = self.staff_headers[Role.ACCOUNTANT]
            with mock.patch(HTTP_TARGET, side_effect=lookup_side_effect):
                res = self.client.post(f'{PAYMENTS_CRM}reconcile/', {}, format='json', **headers)
            self.assertEqual(res.status_code, 200, res.data)
            self.assertEqual(res.data['checked'], 2)
            self.assertEqual(res.data['updated'], 1)
            self.assertEqual(res.data['pending'], 1)
            self.assertEqual(res.data['errors'], 0)
            by_order = {row['order_number']: row for row in res.data['results']}
            self.assertEqual(by_order[order1.order_number]['outcome'], 'success')
            self.assertEqual(by_order[order1.order_number]['status'], 'success')
            self.assertEqual(by_order[order2.order_number]['outcome'], 'pending')
            self.assertEqual(by_order[order2.order_number]['status'], 'initiated')
            p1.refresh_from_db()
            order1.refresh_from_db()
            self.assertEqual(p1.status, Payment.Status.SUCCESS)
            self.assertEqual(p1.provider_reference, 'KH-REC-1')
            self.assertEqual(order1.payment_status, Order.PaymentStatus.PAID)
            self.product.refresh_from_db()
            self.assertEqual(self.product.stock_quantity, 9)
            self.assertEqual(StockMovement.objects.filter(product=self.product).count(), 1)
            p2.refresh_from_db()
            self.assertEqual(p2.status, Payment.Status.INITIATED)

            # Provider error on reconcile is reported per payment and doesn't abort others.
            def error_side_effect(method, url, payload=None, headers=None, timeout=15):
                if payload.get('pidx') == 'PIDX-REC-2':
                    raise ProviderHTTPError('timeout')
                return self.khalti_lookup(payload['pidx'], order1, transaction_id='KH-REC-1')

            with mock.patch(HTTP_TARGET, side_effect=error_side_effect):
                res = self.client.post(
                    f'{PAYMENTS_CRM}reconcile/', {'payment_ids': [p2.id]}, format='json', **headers,
                )
            self.assertEqual(res.status_code, 200, res.data)
            self.assertEqual(res.data['checked'], 1)
            self.assertEqual(res.data['errors'], 1)
            self.assertEqual(res.data['results'][0]['outcome'], 'error')
            p2.refresh_from_db()
            self.assertEqual(p2.status, Payment.Status.INITIATED)

            # Detail reconcile confirms the second payment once the provider completes.
            def done_side_effect(method, url, payload=None, headers=None, timeout=15):
                return self.khalti_lookup(payload['pidx'], order2, transaction_id='KH-REC-2')

            with mock.patch(HTTP_TARGET, side_effect=done_side_effect):
                res = self.client.post(f'{PAYMENTS_CRM}{p2.id}/reconcile/', {}, format='json', **headers)
            self.assertEqual(res.status_code, 200, res.data)
            self.assertEqual(res.data['outcome'], 'success')
            self.assertEqual(res.data['status'], 'success')
            p2.refresh_from_db()
            order2.refresh_from_db()
            self.assertEqual(p2.status, Payment.Status.SUCCESS)
            self.assertEqual(order2.payment_status, Order.PaymentStatus.PAID)
            self.product.refresh_from_db()
            self.assertEqual(self.product.stock_quantity, 8)
            self.assertEqual(StockMovement.objects.filter(product=self.product).count(), 2)
            # Already-successful payments are skipped on reconcile.
            res = self.client.post(f'{PAYMENTS_CRM}{p2.id}/reconcile/', {}, format='json', **headers)
            self.assertEqual(res.status_code, 200, res.data)
            self.assertEqual(res.data['outcome'], 'skipped')

    def test_payload_sanitizer_and_webhook_signature_helpers(self):
        raw = {
            'secret': 'x', 'Authorization': 'Key abc', 'access_token': 't',
            'nested': {'api_secret': 's', 'ok': 'keep'}, 'amount': Decimal('10.00'),
        }
        cleaned = payments_service._safe_payload(raw)
        self.assertNotIn('secret', cleaned)
        self.assertNotIn('Authorization', cleaned)
        self.assertNotIn('access_token', cleaned)
        self.assertNotIn('api_secret', cleaned['nested'])
        self.assertEqual(cleaned['nested']['ok'], 'keep')
        self.assertEqual(cleaned['amount'], '10.00')
        sig1 = payments_service.webhook_signature('secret', b'{"a":1}')
        sig2 = payments_service.webhook_signature('secret', '{"a":1}')
        self.assertEqual(sig1, sig2)
        self.assertNotEqual(sig1, payments_service.webhook_signature('other', b'{"a":1}'))
        with override_settings(PAYMENTS_WEBHOOK_SECRET=''):
            self.assertEqual(payments_service._webhook_secret(), str(__import__('django.conf', fromlist=['settings']).settings.SECRET_KEY))
        with override_settings(PAYMENTS_WEBHOOK_SECRET='custom-hook-secret'):
            self.assertEqual(payments_service._webhook_secret(), 'custom-hook-secret')
