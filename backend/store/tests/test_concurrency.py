"""Real concurrency tests for row-level locking (`SELECT ... FOR UPDATE`).

These tests require a PostgreSQL backend: SQLite serializes writers at the
database level, so it cannot prove that product/payment locks prevent oversell
or duplicate finalization under truly concurrent transactions. On SQLite the
test class is skipped; on PostgreSQL it runs with real threads and independent
database connections.

Run against PostgreSQL:
    DATABASE_URL=postgres://user@127.0.0.1:55432/smart_hardware \
        ./venv/bin/python manage.py test store.tests.test_concurrency
"""
import json
import threading
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from unittest import skipUnless

from django.contrib.auth import get_user_model
from django.db import close_old_connections, connection
from django.test import Client, TransactionTestCase, override_settings

from store.models import (
    Brand, Category, Order, Payment, PaymentAttempt, Product, StockMovement,
    StockReservation, StorefrontSettings,
)
from store.permissions import Role
from store.services import cart as cart_service
from store.services import inventory as inventory_service
from store.services import orders as order_service
from store.services import payments as payments_service
from store.services.errors import ServiceError
from store.shipping import ensure_default_zones

User = get_user_model()

SHIPPING = {
    'full_name': 'Aarav Sharma',
    'phone': '9812345678',
    'address': 'Lazimpat',
    'city': 'Kathmandu',
}


def _run_concurrently(worker, count):
    """Run ``worker(index)`` in ``count`` threads released by a common barrier."""
    barrier = threading.Barrier(count)
    results = [None] * count

    def run(index):
        close_old_connections()
        try:
            barrier.wait(timeout=10)
            results[index] = worker(index)
        finally:
            connection.close()
        return results[index]

    with ThreadPoolExecutor(max_workers=count) as pool:
        list(pool.map(run, range(count)))
    return results


@skipUnless(connection.vendor == 'postgresql', 'Concurrency tests require PostgreSQL row locks.')
class StockAndPaymentConcurrencyTests(TransactionTestCase):
    reset_sequences = True

    def setUp(self):
        ensure_default_zones()
        StorefrontSettings.load()
        self.category = Category.objects.create(name='Electrical', slug='electrical')
        self.brand = Brand.objects.create(name='Bosch', slug='bosch')
        self.product = Product.objects.create(
            sku='CONC-1', name='Last Unit Drill', price=Decimal('1000.00'),
            cost_price=Decimal('700.00'), weight_kg=Decimal('1.00'),
            category=self.category, brand=self.brand, stock_quantity=1,
            low_stock_threshold=0,
        )

    def _customer(self, index):
        return User.objects.create_user(
            username=f'concurrent{index}',
            email=f'concurrent{index}@gmail.com',
            password='StrongPass!234',
            role=Role.CUSTOMER,
        )

    def test_concurrent_order_creation_never_oversells_last_unit(self):
        customers = [self._customer(i) for i in range(5)]
        for user in customers:
            cart_service.add_item(user, self.product.id, 1)

        def worker(index):
            try:
                order = order_service.create_order(
                    customers[index], SHIPPING, payment_method=Order.PaymentMethod.EWALLET,
                )
                return ('ok', order.order_number)
            except ServiceError as exc:
                return ('error', exc.code)

        results = _run_concurrently(worker, len(customers))

        successes = [r for r in results if r[0] == 'ok']
        failures = [r for r in results if r[0] == 'error']
        self.assertEqual(len(successes), 1, results)
        self.assertEqual(len(failures), 4, results)
        self.assertTrue(all(code == 'INSUFFICIENT_STOCK' for _, code in failures), failures)

        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, 1, 'e-wallet order must not commit stock before payment')
        self.assertEqual(Order.objects.count(), 1)
        active = StockReservation.objects.filter(
            product=self.product, status=StockReservation.Status.ACTIVE,
        )
        self.assertEqual(active.count(), 1)
        self.assertEqual(active.first().quantity, 1)

    def test_concurrent_direct_reservations_only_one_wins_last_unit(self):
        def worker(index):
            try:
                reservation = inventory_service.reserve_stock(self.product, 1)
                return ('ok', reservation.pk)
            except ServiceError as exc:
                return ('error', exc.code)

        results = _run_concurrently(worker, 8)

        self.assertEqual(len([r for r in results if r[0] == 'ok']), 1, results)
        self.assertEqual(len([r for r in results if r == ('error', 'INSUFFICIENT_STOCK')]), 7, results)
        active_qty = sum(
            StockReservation.objects.filter(
                product=self.product, status=StockReservation.Status.ACTIVE,
            ).values_list('quantity', flat=True)
        )
        self.assertEqual(active_qty, 1)

    @override_settings(PAYMENTS_TEST_MODE=True, PAYMENTS_WEBHOOK_SECRET='concurrency-webhook-secret')
    def test_concurrent_duplicate_webhooks_finalize_exactly_once(self):
        user = self._customer(99)
        cart_service.add_item(user, self.product.id, 1)
        order = order_service.create_order(user, SHIPPING, payment_method=Order.PaymentMethod.EWALLET)
        payment = Payment.objects.get(order=order)

        initiated, _attempt = payments_service.initiate_payment(
            payment,
            callbacks={'test': 'http://testserver/api/v1/payments/callback/test/'},
            website_url='http://testserver',
        )
        reference = initiated['reference']
        raw = json.dumps({
            'reference': reference,
            'state': 'success',
            'amount': str(order.total),
            'order_number': order.order_number,
            'transaction_id': 'TEST-TXN-CONCURRENT',
        }).encode('utf-8')
        signature = payments_service.webhook_signature(
            payments_service._webhook_secret(), raw,
        )

        def worker(index):
            client = Client()
            response = client.post(
                '/api/v1/payments/webhook/test/', data=raw,
                content_type='application/json', HTTP_X_PAYMENT_SIGNATURE=signature,
            )
            return response.status_code, response.json() if response.status_code == 200 else response.content

        results = _run_concurrently(worker, 5)

        self.assertTrue(all(status == 200 for status, _ in results), results)
        payloads = [payload for _, payload in results]
        self.assertTrue(all(p['verified'] is True and p['outcome'] == 'success' for p in payloads), payloads)
        non_idempotent = [p for p in payloads if not p['idempotent']]
        self.assertEqual(len(non_idempotent), 1, payloads)

        order.refresh_from_db()
        payment.refresh_from_db()
        self.product.refresh_from_db()
        self.assertEqual(order.status, Order.Status.CONFIRMED)
        self.assertEqual(order.payment_status, Order.PaymentStatus.PAID)
        self.assertEqual(payment.status, Payment.Status.SUCCESS)
        self.assertEqual(payment.provider_reference, 'TEST-TXN-CONCURRENT')
        self.assertEqual(self.product.stock_quantity, 0)
        self.assertEqual(
            StockMovement.objects.filter(product=self.product, movement_type=StockMovement.Type.OUTGOING).count(), 1,
        )
        self.assertEqual(
            PaymentAttempt.objects.filter(payment=payment, status='verified').count(), 1,
        )
        self.assertEqual(order.status_entries.count(), 2, 'pending + one confirmed transition only')
