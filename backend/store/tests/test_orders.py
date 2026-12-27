from decimal import Decimal

from store.models import (
    Coupon, Notification, Order, OrderItem, Payment, StockMovement, StockReservation,
)
from store.services import inventory, orders as order_service
from store.services.errors import ServiceError

from .base import BaseAPITestCase

ORDERS_URL = '/api/v1/orders/'


class OrderCreationTests(BaseAPITestCase):
    def setUp(self):
        super().setUp()
        self.user = self.make_user(email='buyer@gmail.com')

    def test_orders_require_authentication(self):
        res = self.client.get(ORDERS_URL)
        self.assertEqual(res.status_code, 401)
        res = self.client.post(ORDERS_URL, self.order_payload(), format='json')
        self.assertEqual(res.status_code, 401)

    def test_empty_cart_rejected(self):
        res = self.place_order(self.user)
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res.data['error']['code'], 'EMPTY_CART')

    def test_cod_order_is_confirmed_commits_stock_and_snapshots_items(self):
        self.add_to_cart(self.user, self.product, 2)
        res = self.place_order(self.user, 'cod')
        self.assertEqual(res.status_code, 201, res.data)
        data = res.data

        self.assertEqual(data['status'], 'confirmed')
        self.assertEqual(data['payment_status'], 'pending')
        self.assertEqual(data['subtotal'], '2000.00')
        self.assertEqual(data['discount_amount'], '0.00')
        self.assertEqual(data['delivery_fee'], '120.00')
        self.assertEqual(data['tax'], '260.00')
        self.assertEqual(data['total'], '2380.00')
        self.assertEqual(data['shipping_zone_name'], 'Kathmandu Valley')
        self.assertEqual([h['status'] for h in data['status_history']], ['pending', 'confirmed'])
        self.assertEqual(data['payment']['method'], 'cod')
        self.assertEqual(data['payment']['status'], 'pending')

        item = data['items'][0]
        self.assertEqual(item['product_name'], 'Bosch Drill')
        self.assertEqual(item['product_sku'], 'BOS-1')
        self.assertEqual(item['unit_price'], '1000.00')
        self.assertEqual(item['quantity'], 2)
        self.assertEqual(item['line_total'], '2000.00')

        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, 8)
        movement = StockMovement.objects.get(product=self.product)
        self.assertEqual(movement.quantity, -2)
        self.assertEqual(movement.movement_type, StockMovement.Type.OUTGOING)

        order = Order.objects.get()
        self.assertEqual(
            order.reservations.filter(status=StockReservation.Status.COMMITTED).count(), 1,
        )
        cart = self.client.get('/api/v1/cart/', **self.auth(self.user))
        self.assertEqual(cart.data['items'], [])
        self.assertTrue(Notification.objects.filter(user=self.user, type=Notification.Type.NEW_ORDER).exists())

    def test_ewallet_order_waits_for_payment_and_reserves_stock(self):
        self.add_to_cart(self.user, self.product, 2)
        res = self.place_order(self.user, 'ewallet')
        self.assertEqual(res.status_code, 201, res.data)
        self.assertEqual(res.data['status'], 'pending')
        self.assertEqual(res.data['payment_method'], 'ewallet')
        self.assertEqual(res.data['payment']['method'], 'esewa')
        self.assertEqual(res.data['payment']['status'], 'pending')
        self.assertEqual([h['status'] for h in res.data['status_history']], ['pending'])

        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, 10)  # reserved, not yet decremented
        self.assertEqual(inventory.available_stock(self.product), 8)
        order = Order.objects.get()
        self.assertEqual(order.reservations.filter(status=StockReservation.Status.ACTIVE).count(), 1)

    def test_server_recomputes_totals_and_ignores_client_amounts(self):
        self.add_to_cart(self.user, self.product, 2)
        payload = self.order_payload('cod')
        payload.update({'subtotal': '1.00', 'total': '1.00', 'tax': '0.00', 'delivery_fee': '0.00'})
        res = self.client.post(ORDERS_URL, payload, format='json', **self.auth(self.user))
        self.assertEqual(res.status_code, 201, res.data)
        self.assertEqual(res.data['subtotal'], '2000.00')
        self.assertEqual(res.data['total'], '2380.00')

    def test_order_item_snapshot_survives_product_changes(self):
        self.add_to_cart(self.user, self.product, 1)
        created = self.place_order(self.user, 'cod').data
        self.product.name = 'Renamed Drill'
        self.product.price = Decimal('5000.00')
        self.product.save()
        res = self.client.get(f"{ORDERS_URL}{created['id']}/", **self.auth(self.user))
        self.assertEqual(res.status_code, 200)
        item = res.data['items'][0]
        self.assertEqual(item['product_name'], 'Bosch Drill')
        self.assertEqual(item['unit_price'], '1000.00')
        self.assertEqual(res.data['total'], '1230.00')  # 1000 + 130 tax + 100 delivery

    def test_free_shipping_above_zone_threshold(self):
        self.add_to_cart(self.user, self.product, 5)  # subtotal 5000, weight 5kg
        res = self.place_order(self.user, 'cod')
        self.assertEqual(res.status_code, 201, res.data)
        self.assertEqual(res.data['subtotal'], '5000.00')
        self.assertEqual(res.data['delivery_fee'], '0.00')
        self.assertEqual(res.data['tax'], '650.00')
        self.assertEqual(res.data['total'], '5650.00')

    def test_shipping_by_city_outside_valley(self):
        self.add_to_cart(self.user, self.product, 1)
        res = self.place_order(self.user, 'cod', city='Pokhara')
        self.assertEqual(res.status_code, 201, res.data)
        self.assertEqual(res.data['shipping_zone_name'], 'Outside Valley')
        self.assertEqual(res.data['delivery_fee'], '250.00')
        self.assertEqual(res.data['tax'], '130.00')
        self.assertEqual(res.data['total'], '1380.00')

    def test_insufficient_stock_during_checkout_rolls_back(self):
        self.add_to_cart(self.user, self.product, 5)
        self.product.stock_quantity = 2
        self.product.save()
        res = self.place_order(self.user, 'cod')
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res.data['error']['code'], 'INSUFFICIENT_STOCK')
        self.assertEqual(Order.objects.count(), 0)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, 2)
        cart = self.client.get('/api/v1/cart/', **self.auth(self.user))
        self.assertEqual(cart.data['item_count'], 5)

    def test_inactive_product_rejected_at_checkout(self):
        self.add_to_cart(self.user, self.product, 1)
        self.product.is_active = False
        self.product.save()
        res = self.place_order(self.user, 'cod')
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res.data['error']['code'], 'PRODUCT_UNAVAILABLE')

    def test_invalid_payment_method_rejected(self):
        self.add_to_cart(self.user, self.product, 1)
        res = self.place_order(self.user, 'bitcoin')
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res.data['error']['code'], 'VALIDATION_ERROR')
        self.assertIn('payment_method', res.data['error']['fields'])

    def test_shipping_validation(self):
        self.add_to_cart(self.user, self.product, 1)
        bad_city = self.place_order(self.user, 'cod', city='')
        self.assertEqual(bad_city.status_code, 400)

        bad_phone = self.place_order(self.user, 'cod', phone='12345')
        self.assertEqual(bad_phone.status_code, 400)
        self.assertIn('shipping_address', bad_phone.data['error']['fields'])

        normalized = self.place_order(self.user, 'cod', phone='+977 981-234-5678')
        self.assertEqual(normalized.status_code, 201, normalized.data)
        self.assertEqual(normalized.data['shipping_phone'], '+9779812345678')

    def test_coupon_applied_and_usage_incremented(self):
        coupon = Coupon.objects.create(
            code='SAVE10', discount_type=Coupon.DiscountType.PERCENT,
            discount_value=Decimal('10.00'),
        )
        self.add_to_cart(self.user, self.product, 2)
        res = self.place_order(self.user, 'cod', coupon_code='save10')
        self.assertEqual(res.status_code, 201, res.data)
        self.assertEqual(res.data['coupon_code'], 'SAVE10')
        self.assertEqual(res.data['discount_amount'], '200.00')
        self.assertEqual(res.data['tax'], '234.00')
        self.assertEqual(res.data['total'], '2154.00')
        coupon.refresh_from_db()
        self.assertEqual(coupon.used_count, 1)

    def test_invalid_coupon_rolls_back_whole_order(self):
        self.add_to_cart(self.user, self.product, 2)
        res = self.place_order(self.user, 'cod', coupon_code='NOPE')
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res.data['error']['code'], 'COUPON_NOT_FOUND')
        self.assertEqual(Order.objects.count(), 0)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, 10)
        cart = self.client.get('/api/v1/cart/', **self.auth(self.user))
        self.assertEqual(cart.data['item_count'], 2)

    def test_order_list_and_detail_are_scoped_to_owner(self):
        self.add_to_cart(self.user, self.product, 1)
        order_id = self.place_order(self.user, 'cod').data['id']
        other = self.make_user(email='other.buyer@gmail.com')
        self.add_to_cart(other, self.product, 1)
        self.place_order(other, 'cod')

        mine = self.client.get(ORDERS_URL, **self.auth(self.user))
        self.assertEqual(mine.status_code, 200)
        self.assertEqual(mine.data['count'], 1)
        self.assertEqual(mine.data['results'][0]['id'], order_id)

        foreign = self.client.get(f'{ORDERS_URL}{order_id}/', **self.auth(other))
        self.assertEqual(foreign.status_code, 404)


class OrderLifecycleTests(BaseAPITestCase):
    def setUp(self):
        super().setUp()
        self.user = self.make_user(email='lifecycle@gmail.com')

    def create_pending_order(self, quantity=2):
        self.add_to_cart(self.user, self.product, quantity)
        res = self.place_order(self.user, 'ewallet')
        self.assertEqual(res.status_code, 201, res.data)
        return Order.objects.get(pk=res.data['id'])

    def test_cancel_pending_order_releases_reservation_and_payment(self):
        order = self.create_pending_order()
        res = self.client.post(f'{ORDERS_URL}{order.id}/cancel/', {}, format='json', **self.auth(self.user))
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(res.data['status'], 'cancelled')
        self.assertEqual(res.data['payment']['status'], 'cancelled')
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, 10)
        self.assertEqual(inventory.available_stock(self.product), 10)
        self.assertIn('cancelled', [h['status'] for h in res.data['status_history']])

    def test_cancel_confirmed_cod_order_restores_stock(self):
        self.add_to_cart(self.user, self.product, 2)
        order_id = self.place_order(self.user, 'cod').data['id']
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, 8)

        res = self.client.post(f'{ORDERS_URL}{order_id}/cancel/', {}, format='json', **self.auth(self.user))
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(res.data['status'], 'cancelled')
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, 10)
        self.assertTrue(StockMovement.objects.filter(
            product=self.product, movement_type=StockMovement.Type.RETURN, quantity=2,
        ).exists())

    def test_cancel_another_users_order_returns_404(self):
        order = self.create_pending_order()
        other = self.make_user(email='intruder@gmail.com')
        res = self.client.post(f'{ORDERS_URL}{order.id}/cancel/', {}, format='json', **self.auth(other))
        self.assertEqual(res.status_code, 404)

    def test_full_fulfilment_transitions_and_cod_payment_capture(self):
        self.add_to_cart(self.user, self.product, 1)
        order_id = self.place_order(self.user, 'cod').data['id']
        order = Order.objects.get(pk=order_id)

        order = order_service.transition_order(order, Order.Status.PACKED, user=self.user)
        order = order_service.transition_order(order, Order.Status.SHIPPED, user=self.user)
        order = order_service.transition_order(order, Order.Status.DELIVERED, user=self.user)
        self.assertEqual(order.status, Order.Status.DELIVERED)
        self.assertEqual(order.payment_status, Order.PaymentStatus.PAID)
        payment = Payment.objects.get(order=order)
        self.assertEqual(payment.status, Payment.Status.SUCCESS)
        self.assertIsNotNone(payment.paid_at)
        self.assertEqual(
            [h.status for h in order.status_entries.all()],
            ['pending', 'confirmed', 'packed', 'shipped', 'delivered'],
        )

    def test_delivered_order_cannot_be_cancelled(self):
        self.add_to_cart(self.user, self.product, 1)
        order_id = self.place_order(self.user, 'cod').data['id']
        order = Order.objects.get(pk=order_id)
        for status in (Order.Status.PACKED, Order.Status.SHIPPED, Order.Status.DELIVERED):
            order = order_service.transition_order(order, status)

        res = self.client.post(f'{ORDERS_URL}{order_id}/cancel/', {}, format='json', **self.auth(self.user))
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res.data['error']['code'], 'INVALID_STATUS')

        again = self.client.post(f'{ORDERS_URL}{order_id}/cancel/', {}, format='json', **self.auth(self.user))
        self.assertEqual(again.status_code, 400)

    def test_invalid_transitions_are_rejected(self):
        order = self.create_pending_order(quantity=1)
        with self.assertRaisesMessage(ServiceError, 'Cannot change order status'):
            order_service.transition_order(order, Order.Status.SHIPPED)
        order = order_service.transition_order(order, Order.Status.CONFIRMED)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, 9)
        self.assertEqual(inventory.available_stock(self.product), 9)
        with self.assertRaises(ServiceError):
            order_service.transition_order(order, Order.Status.DELIVERED)
        with self.assertRaises(ServiceError):
            order_service.transition_order(order, 'bogus')

    def test_transition_creates_notification(self):
        order = self.create_pending_order(quantity=1)
        Notification.objects.all().delete()
        order_service.transition_order(order, Order.Status.CONFIRMED)
        note = Notification.objects.get(user=self.user)
        self.assertEqual(note.type, Notification.Type.STATUS_CHANGE)
        self.assertIn('confirmed', note.message)

    def test_order_notes(self):
        order = self.create_pending_order(quantity=1)
        with self.assertRaisesMessage(ServiceError, 'cannot be empty'):
            order_service.add_order_note(order, self.user, '   ')
        note = order_service.add_order_note(order, self.user, 'Customer will pick up.')
        self.assertEqual(note.author, self.user)
        self.assertEqual(order.notes.count(), 1)


class NotificationApiTests(BaseAPITestCase):
    def setUp(self):
        super().setUp()
        self.user = self.make_user(email='notif@gmail.com')
        self.other = self.make_user(email='notif.other@gmail.com')
        self.n1 = Notification.objects.create(user=self.user, type='new_order', message='Order placed')
        self.n2 = Notification.objects.create(user=self.user, type='status_change', message='Order confirmed')
        self.foreign = Notification.objects.create(user=self.other, type='new_order', message='Other')

    def test_list_only_own_notifications(self):
        res = self.client.get('/api/v1/notifications/', **self.auth(self.user))
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data['count'], 2)

    def test_mark_single_notification_read(self):
        res = self.client.patch(f'/api/v1/notifications/{self.n1.id}/read/', {}, format='json', **self.auth(self.user))
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.data['is_read'])
        self.n1.refresh_from_db()
        self.assertTrue(self.n1.is_read)

    def test_cannot_mark_other_users_notification(self):
        res = self.client.patch(f'/api/v1/notifications/{self.foreign.id}/read/', {}, format='json', **self.auth(self.user))
        self.assertEqual(res.status_code, 404)

    def test_mark_all_read_and_alias(self):
        res = self.client.post('/api/v1/notifications/mark_all_read/', {}, format='json', **self.auth(self.user))
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data['marked'], 2)
        self.assertFalse(Notification.objects.filter(user=self.user, is_read=False).exists())
        self.assertFalse(Notification.objects.get(pk=self.foreign.pk).is_read)

        self.n1.is_read = False
        self.n1.save()
        alias = self.client.post('/api/v1/notifications/mark-all-read/', {}, format='json', **self.auth(self.user))
        self.assertEqual(alias.status_code, 200)
        self.assertEqual(alias.data['marked'], 1)

    def test_notifications_read_only(self):
        res = self.client.delete(f'/api/v1/notifications/{self.n1.id}/', **self.auth(self.user))
        self.assertEqual(res.status_code, 405)
