import base64
import json
from unittest import mock

from django.core import mail
from django.test import override_settings

from store.models import (
    CustomerAddress, Order, Payment, PaymentAttempt, ProductCardSettings,
    StockReservation,
)
from store.services import payments as payments_service

from .base_crm import CRMBaseTestCase

ADDRESSES_URL = '/api/v1/addresses/'
INITIATE_URL = '/api/v1/payments/initiate/'
KHALTI_CB = '/api/v1/payments/callback/khalti/'
ESEWA_CB = '/api/v1/payments/callback/esewa/'
TEST_CB = '/api/v1/payments/callback/test/'
TEST_SIMULATE = '/api/v1/payments/test/simulate/'
PASSWORD_CHANGE = '/api/v1/auth/password/change/'
PASSWORD_RESET = '/api/v1/auth/password/reset/'
PASSWORD_RESET_CONFIRM = '/api/v1/auth/password/reset/confirm/'
HTTP_TARGET = 'store.services.payments._http_json'
STRONG = 'StrongPass!234'
NEW_STRONG = 'NewStrong!5678'


class AddressBookTests(CRMBaseTestCase):
    def setUp(self):
        super().setUp()
        self.headers = self.auth(self.customer)
        self.payload = {
            'label': 'Home', 'full_name': 'Aarav Sharma', 'phone': '9812345678',
            'address': 'House 12, New Road', 'city': 'Kathmandu',
        }

    def test_requires_auth_and_scopes_to_owner(self):
        res = self.client.get(ADDRESSES_URL)
        self.assertEqual(res.status_code, 401)
        other = self.make_user(email='other@gmail.com')
        res = self.client.post(ADDRESSES_URL, self.payload, format='json', **self.auth(other))
        self.assertEqual(res.status_code, 201, res.data)
        other_address = CustomerAddress.objects.get(pk=res.data['id'])
        # Customer cannot see, edit or delete another user's address.
        res = self.client.get(ADDRESSES_URL, **self.headers)
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data, [])
        res = self.client.patch(f'{ADDRESSES_URL}{other_address.id}/', {'city': 'Pokhara'}, format='json', **self.headers)
        self.assertEqual(res.status_code, 404)
        res = self.client.delete(f'{ADDRESSES_URL}{other_address.id}/', **self.headers)
        self.assertEqual(res.status_code, 404)
        self.assertTrue(CustomerAddress.objects.filter(pk=other_address.id).exists())

    def test_first_address_is_default_and_default_switches(self):
        res = self.client.post(ADDRESSES_URL, self.payload, format='json', **self.headers)
        self.assertEqual(res.status_code, 201, res.data)
        self.assertTrue(res.data['is_default'])
        first_id = res.data['id']
        res = self.client.post(ADDRESSES_URL, {**self.payload, 'label': 'Site', 'is_default': True}, format='json', **self.headers)
        self.assertEqual(res.status_code, 201, res.data)
        second_id = res.data['id']
        self.assertFalse(CustomerAddress.objects.get(pk=first_id).is_default)
        self.assertTrue(CustomerAddress.objects.get(pk=second_id).is_default)

        # PATCH can move the default back.
        res = self.client.patch(f'{ADDRESSES_URL}{first_id}/', {'is_default': True}, format='json', **self.headers)
        self.assertEqual(res.status_code, 200, res.data)
        self.assertTrue(res.data['is_default'])
        self.assertFalse(CustomerAddress.objects.get(pk=second_id).is_default)

    def test_delete_default_promotes_next_and_validation(self):
        res = self.client.post(ADDRESSES_URL, self.payload, format='json', **self.headers)
        first_id = res.data['id']
        res = self.client.post(ADDRESSES_URL, {**self.payload, 'label': 'Site'}, format='json', **self.headers)
        second_id = res.data['id']
        res = self.client.delete(f'{ADDRESSES_URL}{first_id}/', **self.headers)
        self.assertEqual(res.status_code, 204)
        self.assertTrue(CustomerAddress.objects.get(pk=second_id).is_default)

        bad = self.client.post(ADDRESSES_URL, {**self.payload, 'phone': '12345'}, format='json', **self.headers)
        self.assertEqual(bad.status_code, 400)
        self.assertIn('phone', bad.data['error']['fields'])

        missing = self.client.post(ADDRESSES_URL, {'full_name': 'X'}, format='json', **self.headers)
        self.assertEqual(missing.status_code, 400)
        self.assertIn('city', missing.data['error']['fields'])

    def test_address_limit(self):
        CustomerAddress.objects.bulk_create([
            CustomerAddress(
                user=self.customer, label=f'A{i}', full_name='A', phone='9812345678',
                address='Street', city='Kathmandu', is_default=(i == 0),
            ) for i in range(20)
        ])
        res = self.client.post(ADDRESSES_URL, self.payload, format='json', **self.headers)
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res.data['error']['code'], 'ADDRESS_LIMIT')


class PasswordFlowTests(CRMBaseTestCase):
    def test_change_password_requires_current_and_strong_new(self):
        headers = self.auth(self.customer)
        res = self.client.post(PASSWORD_CHANGE, {
            'current_password': 'WrongPass!1', 'new_password': NEW_STRONG, 'confirm_password': NEW_STRONG,
        }, format='json', **headers)
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res.data['error']['code'], 'INVALID_PASSWORD')

        res = self.client.post(PASSWORD_CHANGE, {
            'current_password': STRONG, 'new_password': 'password', 'confirm_password': 'password',
        }, format='json', **headers)
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res.data['error']['code'], 'VALIDATION_ERROR')

        res = self.client.post(PASSWORD_CHANGE, {
            'current_password': STRONG, 'new_password': NEW_STRONG, 'confirm_password': 'Mismatch!123',
        }, format='json', **headers)
        self.assertEqual(res.status_code, 400)

        res = self.client.post(PASSWORD_CHANGE, {
            'current_password': STRONG, 'new_password': NEW_STRONG, 'confirm_password': NEW_STRONG,
        }, format='json', **headers)
        self.assertEqual(res.status_code, 200, res.data)
        self.customer.refresh_from_db()
        self.assertTrue(self.customer.check_password(NEW_STRONG))
        self.assertFalse(self.customer.check_password(STRONG))

    @override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
    def test_reset_request_sends_link_and_is_generic_for_unknown_email(self):
        res = self.client.post(PASSWORD_RESET, {'email': 'shopper@gmail.com'}, format='json')
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(len(mail.outbox), 1)
        message = mail.outbox[0]
        self.assertEqual(message.to, ['shopper@gmail.com'])
        self.assertIn('/storefront/reset-password.html?uid=', message.body)
        self.assertIn('token=', message.body)

        res = self.client.post(PASSWORD_RESET, {'email': 'nobody@gmail.com'}, format='json')
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(res.data['detail'], 'If an account exists for that email, password reset instructions have been sent.')

    @override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
    def test_reset_confirm_validates_token_and_sets_password(self):
        self.client.post(PASSWORD_RESET, {'email': 'shopper@gmail.com'}, format='json')
        body = mail.outbox[0].body
        query = body.split('/storefront/reset-password.html?', 1)[1].split()[0]
        params = dict(part.split('=', 1) for part in query.split('&'))
        payload = {
            'uid': params['uid'], 'token': params['token'],
            'new_password': NEW_STRONG, 'confirm_password': NEW_STRONG,
        }
        bad = self.client.post(PASSWORD_RESET_CONFIRM, {**payload, 'token': 'bad-token'}, format='json')
        self.assertEqual(bad.status_code, 400)
        self.assertEqual(bad.data['error']['code'], 'INVALID_TOKEN')

        res = self.client.post(PASSWORD_RESET_CONFIRM, payload, format='json')
        self.assertEqual(res.status_code, 200, res.data)
        self.customer.refresh_from_db()
        self.assertTrue(self.customer.check_password(NEW_STRONG))

        # Token is invalidated after a successful reset.
        reused = self.client.post(PASSWORD_RESET_CONFIRM, {
            **payload, 'new_password': 'AnotherPass!999', 'confirm_password': 'AnotherPass!999',
        }, format='json')
        self.assertEqual(reused.status_code, 400)
        self.assertEqual(reused.data['error']['code'], 'INVALID_TOKEN')


class CallbackRedirectAndSimulateTests(CRMBaseTestCase):
    def setUp(self):
        super().setUp()
        self.customer_headers = self.auth(self.customer)

    def place(self, method='khalti'):
        self.add_to_cart(self.customer, self.product, 1)
        res = self.place_order(self.customer, method)
        self.assertEqual(res.status_code, 201, res.data)
        return Order.objects.get(pk=res.data['id'])

    def initiate(self, order):
        return self.client.post(INITIATE_URL, {'order_id': order.id}, format='json', **self.customer_headers)

    def test_khalti_browser_callback_redirects_to_order_confirmation(self):
        khalti_env = dict(
            KHALTI_SECRET_KEY='kh-secret', KHALTI_ENV='sandbox', KHALTI_BASE_URL='',
            PAYMENTS_TEST_MODE=False, FRONTEND_URL='https://shop.test',
        )
        with override_settings(**khalti_env):
            order = self.place('khalti')
            envelope = {
                'pidx': 'PIDX-REDIR-1',
                'payment_url': 'https://test-pay.khalti.com/?pidx=PIDX-REDIR-1',
                'expires_at': '2026-12-17T14:30:00+05:45', 'expires_in': 1800,
            }
            with mock.patch(HTTP_TARGET, return_value=envelope):
                res = self.initiate(order)
            self.assertEqual(res.status_code, 200, res.data)
            lookup = {
                'pidx': 'PIDX-REDIR-1', 'total_amount': int(order.total * 100),
                'status': 'Completed', 'transaction_id': 'KH-REDIR-TXN',
                'purchase_order_id': order.order_number, 'fee': 0, 'refunded': False,
            }
            with mock.patch(HTTP_TARGET, return_value=lookup):
                res = self.client.get(
                    f'{KHALTI_CB}?pidx=PIDX-REDIR-1', HTTP_ACCEPT='text/html,application/xhtml+xml',
                )
        self.assertEqual(res.status_code, 302)
        self.assertEqual(
            res['Location'],
            f'https://shop.test/storefront/order-confirmation.html?order_id={order.id}&payment=success',
        )
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.CONFIRMED)
        self.assertEqual(order.payment_status, Order.PaymentStatus.PAID)

    def test_browser_callback_verification_failure_redirects_with_error(self):
        with override_settings(
            KHALTI_SECRET_KEY='kh-secret', KHALTI_ENV='sandbox', KHALTI_BASE_URL='',
            PAYMENTS_TEST_MODE=False, FRONTEND_URL='https://shop.test',
        ):
            order = self.place('khalti')
            envelope = {
                'pidx': 'PIDX-ERR-1', 'payment_url': 'https://test-pay.khalti.com/?pidx=PIDX-ERR-1',
                'expires_at': '2026-12-17T14:30:00+05:45', 'expires_in': 1800,
            }
            with mock.patch(HTTP_TARGET, return_value=envelope):
                self.initiate(order)
            lookup = {
                'pidx': 'PIDX-ERR-1', 'total_amount': 100,
                'status': 'Completed', 'transaction_id': 'KH-ERR-TXN',
                'purchase_order_id': order.order_number, 'fee': 0, 'refunded': False,
            }
            with mock.patch(HTTP_TARGET, return_value=lookup):
                res = self.client.get(f'{KHALTI_CB}?pidx=PIDX-ERR-1', HTTP_ACCEPT='text/html')
        self.assertEqual(res.status_code, 302)
        self.assertIn(f'order_id={order.id}&payment=error', res['Location'])
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.PENDING)
        self.assertNotEqual(order.payment_status, Order.PaymentStatus.PAID)

    def test_esewa_browser_callback_redirects(self):
        secret = 'esewa-secret'
        with override_settings(
            ESEWA_PRODUCT_CODE='EPAYTEST', ESEWA_SECRET_KEY=secret, ESEWA_ENV='sandbox',
            ESEWA_BASE_URL='', PAYMENTS_TEST_MODE=False, FRONTEND_URL='https://shop.test',
        ):
            order = self.place('esewa')
            init = self.initiate(order)
            ref = init.data['fields']['transaction_uuid']
            data = {
                'transaction_code': '000ABC', 'status': 'COMPLETE', 'total_amount': str(order.total),
                'transaction_uuid': ref, 'product_code': 'EPAYTEST',
                'signed_field_names': 'transaction_code,status,total_amount,transaction_uuid,product_code,signed_field_names',
            }
            data['signature'] = payments_service.esewa_sign_fields(data, data['signed_field_names'], secret)
            encoded = base64.b64encode(json.dumps(data).encode()).decode()
            status_payload = {
                'product_code': 'EPAYTEST', 'transaction_uuid': ref,
                'total_amount': str(order.total), 'status': 'COMPLETE', 'ref_id': 'ESW-REDIR-1',
            }
            with mock.patch(HTTP_TARGET, return_value=status_payload):
                res = self.client.get(f'{ESEWA_CB}?data={encoded}', HTTP_ACCEPT='text/html')
        self.assertEqual(res.status_code, 302)
        self.assertEqual(
            res['Location'],
            f'https://shop.test/storefront/order-confirmation.html?order_id={order.id}&payment=success',
        )

    def test_test_simulate_gating_owner_and_states(self):
        with override_settings(PAYMENTS_TEST_MODE=False):
            res = self.client.post(TEST_SIMULATE, {'order_id': 1}, format='json', **self.customer_headers)
            self.assertEqual(res.status_code, 404)
            self.assertEqual(res.data['error']['code'], 'PAYMENT_PROVIDER_UNAVAILABLE')

        with override_settings(PAYMENTS_TEST_MODE=True):
            order = self.place('ewallet')
            # Cannot simulate before initiation.
            res = self.client.post(TEST_SIMULATE, {'order_id': order.id}, format='json', **self.customer_headers)
            self.assertEqual(res.status_code, 400)
            self.assertEqual(res.data['error']['code'], 'PAYMENT_NOT_INITIATED')

            init = self.initiate(order)
            self.assertEqual(init.status_code, 200, init.data)
            # Other user gets 404.
            other = self.make_user(email='other@gmail.com')
            res = self.client.post(TEST_SIMULATE, {'order_id': order.id}, format='json', **self.auth(other))
            self.assertEqual(res.status_code, 404)
            # Invalid state rejected.
            res = self.client.post(TEST_SIMULATE, {'order_id': order.id, 'state': 'paid'}, format='json', **self.customer_headers)
            self.assertEqual(res.status_code, 400)
            self.assertEqual(res.data['error']['code'], 'INVALID_STATE')

            res = self.client.post(TEST_SIMULATE, {'order_id': order.id, 'state': 'success'}, format='json', **self.customer_headers)
            self.assertEqual(res.status_code, 200, res.data)
            self.assertTrue(res.data['verified'])
            self.assertEqual(res.data['outcome'], 'success')
            order.refresh_from_db()
            self.assertEqual(order.status, Order.Status.CONFIRMED)
            self.assertEqual(order.payment_status, Order.PaymentStatus.PAID)
            self.product.refresh_from_db()
            self.assertEqual(self.product.stock_quantity, 9)
            payment = Payment.objects.get(order=order)
            self.assertEqual(payment.status, Payment.Status.SUCCESS)
            self.assertTrue(PaymentAttempt.objects.filter(payment=payment, status='verified').exists())

    def test_test_simulate_failed_cancels_order_and_releases_stock(self):
        with override_settings(PAYMENTS_TEST_MODE=True):
            order = self.place('ewallet')
            init = self.initiate(order)
            self.assertEqual(init.status_code, 200, init.data)
            res = self.client.post(TEST_SIMULATE, {'order_id': order.id, 'state': 'failed'}, format='json', **self.customer_headers)
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(res.data['outcome'], 'failed')
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.CANCELLED)
        self.assertEqual(order.payment_status, Order.PaymentStatus.FAILED)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, 10)
        self.assertEqual(
            StockReservation.objects.filter(order=order).first().status,
            StockReservation.Status.RELEASED,
        )


class ProductCardConfigListTests(CRMBaseTestCase):
    def test_product_list_exposes_resolved_card_config(self):
        ProductCardSettings.objects.create(
            product=None, is_default=True, is_published=True,
            config={'border_radius': 6, 'button_style': 'outline'},
        )
        ProductCardSettings.objects.create(
            product=self.product, is_published=True,
            config={'border_radius': 20, 'show_sku': False},
        )
        res = self.client.get('/api/v1/products/')
        self.assertEqual(res.status_code, 200)
        item = res.data['results'][0]
        self.assertEqual(item['card_config']['border_radius'], 20)
        self.assertEqual(item['card_config']['button_style'], 'outline')
        self.assertFalse(item['card_config']['show_sku'])
        self.assertEqual(item['card_config']['show_title'], True)
        # No internal pricing leaked.
        self.assertNotIn('cost_price', item)

    def test_unpublished_presets_are_ignored(self):
        ProductCardSettings.objects.create(
            product=None, is_default=True, is_published=False,
            config={'border_radius': 30},
        )
        res = self.client.get('/api/v1/products/')
        item = res.data['results'][0]
        self.assertEqual(item['card_config']['border_radius'], 16)


class StorefrontListFilterTests(CRMBaseTestCase):
    def test_products_support_comma_separated_brand_filter(self):
        from store.models import Brand
        second_brand = Brand.objects.create(name='Makita', slug='makita')
        other = self.new_product(sku='MAK-1', name='Makita Grinder', brand=second_brand)
        res = self.client.get('/api/v1/products/')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data['count'], 2)

        res = self.client.get(f'/api/v1/products/?brand={self.brand.id},{second_brand.id}')
        self.assertEqual(res.status_code, 200)
        self.assertEqual({item['id'] for item in res.data['results']}, {self.product.id, other.id})

        res = self.client.get(f'/api/v1/products/?brand={second_brand.id}')
        self.assertEqual(res.status_code, 200)
        self.assertEqual([item['id'] for item in res.data['results']], [other.id])

        # Invalid brand IDs are ignored rather than crashing the list.
        res = self.client.get('/api/v1/products/?brand=abc')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data['count'], 2)

    def test_orders_support_status_filter_scoped_to_user(self):
        self.add_to_cart(self.customer, self.product, 1)
        first = self.place_order(self.customer, 'cod')
        self.assertEqual(first.status_code, 201, first.data)
        Order.objects.filter(pk=first.data['id']).update(status=Order.Status.CONFIRMED)

        other_user = self.make_user(email='other@gmail.com')
        self.add_to_cart(other_user, self.product, 1)
        second = self.place_order(other_user, 'cod')
        self.assertEqual(second.status_code, 201, second.data)

        headers = self.auth(self.customer)
        res = self.client.get('/api/v1/orders/?status=confirmed', **headers)
        self.assertEqual(res.status_code, 200)
        self.assertEqual([item['id'] for item in res.data['results']], [first.data['id']])

        res = self.client.get('/api/v1/orders/?status=pending', **headers)
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data['count'], 0)


class ProfileSuperuserFlagTests(CRMBaseTestCase):
    def test_me_exposes_is_superuser_for_crm_bypass(self):
        admin = self.make_user(email='root@smarthardware.com.np', is_staff=True, is_superuser=True)
        res = self.client.get('/api/v1/auth/me/', **self.auth(admin))
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.data['is_superuser'])
        self.assertTrue(res.data['is_crm_staff'])

        res = self.client.get('/api/v1/auth/me/', **self.auth(self.customer))
        self.assertEqual(res.status_code, 200)
        self.assertFalse(res.data['is_superuser'])
        self.assertFalse(res.data['is_crm_staff'])
