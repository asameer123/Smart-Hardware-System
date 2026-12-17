from decimal import Decimal

from django.db import connection
from django.test.utils import CaptureQueriesContext

from store.models import (
    AuditLog, CustomerActivity, CustomerAddress, CustomerNote, CustomerProfile, Order,
    OrderNote, Payment, Product, Refund, ReturnRequest, StockMovement, StockReservation,
)
from store.permissions import Role

from .base_crm import CRMBaseTestCase

ORDERS_CRM = '/api/v1/crm/orders/'
RETURNS_CRM = '/api/v1/crm/returns/'
CUSTOMERS_CRM = '/api/v1/crm/customers/'


class CRMOrderTests(CRMBaseTestCase):
    def place(self, user=None, method='cod', quantity=1, product=None, **shipping):
        user = user or self.customer
        self.add_to_cart(user, product or self.product, quantity)
        res = self.place_order(user, method, **shipping)
        self.assertEqual(res.status_code, 201, res.data)
        return res.data

    def set_status(self, order_id, new_status, note='', role=Role.SALES_MANAGER):
        return self.client.post(
            f'{ORDERS_CRM}{order_id}/status/', {'status': new_status, 'note': note},
            format='json', **self.staff_headers[role],
        )

    def test_order_list_detail_filters_and_search(self):
        o1 = self.place(method='cod', quantity=2)
        o2 = self.place(method='ewallet', quantity=1)
        headers = self.staff_headers[Role.SUPPORT]
        res = self.client.get(ORDERS_CRM, **headers)
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(res.data['count'], 2)
        # Newest first.
        self.assertEqual(res.data['results'][0]['id'], o2['id'])
        self.assertEqual(res.data['results'][0]['customer_email'], self.customer.email)
        self.assertEqual(res.data['results'][0]['item_count'], 1)
        res = self.client.get(ORDERS_CRM, {'status': 'confirmed'}, **headers)
        self.assertEqual([r['id'] for r in res.data['results']], [o1['id']])
        res = self.client.get(ORDERS_CRM, {'payment_method': 'ewallet'}, **headers)
        self.assertEqual([r['id'] for r in res.data['results']], [o2['id']])
        res = self.client.get(ORDERS_CRM, {'payment_status': 'pending'}, **headers)
        self.assertEqual({r['id'] for r in res.data['results']}, {o1['id'], o2['id']})
        res = self.client.get(ORDERS_CRM, {'search': o2['order_number']}, **headers)
        self.assertEqual(res.data['count'], 1)
        res = self.client.get(ORDERS_CRM, {'search': self.customer.email}, **headers)
        self.assertEqual(res.data['count'], 2)
        res = self.client.get(ORDERS_CRM, {'search': '9812345678'}, **headers)
        self.assertEqual(res.data['count'], 2)
        # Date filters.
        from django.utils import timezone
        today = timezone.localdate().isoformat()
        res = self.client.get(ORDERS_CRM, {'from': today, 'to': today}, **headers)
        self.assertEqual(res.data['count'], 2)
        res = self.client.get(ORDERS_CRM, {'from': '2020-01-01', 'to': '2020-01-02'}, **headers)
        self.assertEqual(res.data['count'], 0)
        res = self.client.get(ORDERS_CRM, {'from': 'not-a-date'}, **headers)
        self.assertEqual(res.status_code, 400)
        # Detail.
        res = self.client.get(f'{ORDERS_CRM}{o1["id"]}/', **headers)
        self.assertEqual(res.status_code, 200, res.data)
        data = res.data
        self.assertEqual(data['order_number'], o1['order_number'])
        self.assertEqual(data['items'][0]['unit_cost'], '700.00')
        self.assertEqual(data['items'][0]['product_sku'], 'BOS-1')
        self.assertEqual(data['shipping_city'], 'Kathmandu')
        self.assertEqual(data['shipping_zone_name'], 'Kathmandu Valley')
        self.assertEqual(data['payment']['method'], 'cod')
        self.assertEqual([h['status'] for h in data['status_history']], ['pending', 'confirmed'])
        self.assertIsNone(data['coupon_code'])
        self.assertEqual(data['notes'], [])
        # Product manager cannot access orders.
        self.assertEqual(self.client.get(ORDERS_CRM, **self.staff_headers[Role.PRODUCT_MANAGER]).status_code, 403)

    def test_status_transitions_commit_reservations_and_validate_state_machine(self):
        order = self.place(method='ewallet', quantity=2)
        self.assertEqual(order['status'], 'pending')
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, 10)  # reserved only
        # Invalid jump.
        res = self.set_status(order['id'], 'delivered')
        self.assertEqual(res.status_code, 400, res.data)
        self.assertEqual(res.data['error']['code'], 'INVALID_STATUS')
        # Confirm commits the reservation.
        res = self.set_status(order['id'], 'confirmed', note='Verified payment')
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(res.data['status'], 'confirmed')
        self.assertEqual([h['status'] for h in res.data['status_history']], ['pending', 'confirmed'])
        self.assertEqual(res.data['status_history'][-1]['note'], 'Verified payment')
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, 8)
        reservation = StockReservation.objects.get(order_id=order['id'])
        self.assertEqual(reservation.status, StockReservation.Status.COMMITTED)
        self.assertTrue(AuditLog.objects.filter(
            action='status_change', model_name='Order', object_id=str(order['id']),
        ).exists())
        # Pack / ship / deliver.
        self.assertEqual(self.set_status(order['id'], 'packed').data['status'], 'packed')
        self.assertEqual(self.set_status(order['id'], 'shipped').data['status'], 'shipped')
        res = self.set_status(order['id'], 'delivered')
        self.assertEqual(res.data['status'], 'delivered')
        # Delivered+COD marks payment paid only for COD; ewallet stays pending.
        payment = Payment.objects.get(order_id=order['id'])
        self.assertEqual(payment.status, Payment.Status.PENDING)
        self.assertEqual(res.data['payment_status'], 'pending')
        # Cannot cancel delivered order.
        res = self.set_status(order['id'], 'cancelled')
        self.assertEqual(res.status_code, 400)
        # Support can also change status.
        order2 = self.place(method='ewallet', quantity=1)
        res = self.set_status(order2['id'], 'confirmed', role=Role.SUPPORT)
        self.assertEqual(res.status_code, 200, res.data)

    def test_cod_delivery_marks_payment_paid_and_cancel_releases_stock(self):
        order = self.place(method='cod', quantity=1)
        self.assertEqual(order['status'], 'confirmed')
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, 9)
        for status_value in ('packed', 'shipped'):
            self.assertEqual(self.set_status(order['id'], status_value).status_code, 200)
        res = self.set_status(order['id'], 'delivered', note='Handed over')
        self.assertEqual(res.data['status'], 'delivered')
        self.assertEqual(res.data['payment_status'], 'paid')
        payment = Payment.objects.get(order_id=order['id'])
        self.assertEqual(payment.status, Payment.Status.SUCCESS)
        self.assertIsNotNone(payment.paid_at)
        # Pending ewallet order cancellation releases reservation and cancels payment.
        pending = self.place(method='ewallet', quantity=2)
        res = self.client.post(
            f'{ORDERS_CRM}{pending["id"]}/cancel/', {'note': 'Customer changed mind'},
            format='json', **self.staff_headers[Role.SUPPORT],
        )
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(res.data['status'], 'cancelled')
        self.assertEqual(res.data['payment']['status'], 'cancelled')
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, 9)  # released, not decremented
        res = self.client.post(f'{ORDERS_CRM}{pending["id"]}/cancel/', {}, format='json', **self.staff_headers[Role.SUPPORT])
        self.assertEqual(res.status_code, 400)
        # Product manager forbidden from cancelling.
        res = self.client.post(f'{ORDERS_CRM}{order["id"]}/cancel/', {}, format='json', **self.staff_headers[Role.PRODUCT_MANAGER])
        self.assertEqual(res.status_code, 403)

    def test_internal_notes_and_crm_invoice(self):
        order = self.place(method='cod', full_name='<b>Bad</b> Name')
        url = f'{ORDERS_CRM}{order["id"]}/notes/'
        headers = self.staff_headers[Role.SUPPORT]
        self.assertEqual(self.client.get(url, **headers).data, [])
        res = self.client.post(url, {'body': 'Customer requested evening delivery'}, format='json', **headers)
        self.assertEqual(res.status_code, 201, res.data)
        self.assertEqual(res.data['body'], 'Customer requested evening delivery')
        self.assertTrue(res.data['author_name'])
        res = self.client.post(url, {'body': '   '}, format='json', **headers)
        self.assertEqual(res.status_code, 400)
        res = self.client.get(url, **headers)
        self.assertEqual(len(res.data), 1)
        self.assertTrue(OrderNote.objects.filter(order_id=order['id']).exists())
        detail = self.client.get(f'{ORDERS_CRM}{order["id"]}/', **headers).data
        self.assertEqual(len(detail['notes']), 1)
        # Invoice HTML is escaped.
        res = self.client.get(f'{ORDERS_CRM}{order["id"]}/invoice/', **headers)
        self.assertEqual(res.status_code, 200)
        html = res.content.decode()
        self.assertIn(order['order_number'], html)
        self.assertIn('&lt;b&gt;Bad&lt;/b&gt; Name', html)
        self.assertNotIn('<b>Bad</b>', html)


class CRMReturnRequestTests(CRMBaseTestCase):
    def place_delivered(self, quantity=2, **shipping):
        self.add_to_cart(self.customer, self.product, quantity)
        res = self.place_order(self.customer, 'cod', **shipping)
        self.assertEqual(res.status_code, 201, res.data)
        order = res.data
        headers = self.staff_headers[Role.SALES_MANAGER]
        for status_value in ('packed', 'shipped', 'delivered'):
            res = self.client.post(
                f'{ORDERS_CRM}{order["id"]}/status/', {'status': status_value}, format='json', **headers,
            )
            self.assertEqual(res.status_code, 200, res.data)
        return Order.objects.get(pk=order['id'])

    def test_partial_item_return_restock_and_partial_refund(self):
        order = self.place_delivered(quantity=2)
        item = order.items.first()
        headers = self.staff_headers[Role.SUPPORT]
        # Validation: item from another order.
        other = self.place_delivered(quantity=1)
        other_item_id = other.items.first().id
        res = self.client.post(
            RETURNS_CRM, {'order': order.id, 'order_item': other_item_id, 'reason': 'Wrong item'},
            format='json', **headers,
        )
        self.assertEqual(res.status_code, 400)
        res = self.client.post(
            RETURNS_CRM, {'order': order.id, 'order_item': item.id, 'reason': 'Defective motor'},
            format='json', **headers,
        )
        self.assertEqual(res.status_code, 201, res.data)
        req_id = res.data['id']
        self.assertEqual(res.data['status'], 'requested')
        self.assertEqual(res.data['order_item_name'], 'Bosch Drill')
        # Cannot receive or refund before approval.
        self.assertEqual(self.client.post(f'{RETURNS_CRM}{req_id}/receive/', {}, format='json', **headers).status_code, 400)
        self.assertEqual(self.client.post(f'{RETURNS_CRM}{req_id}/refund/', {}, format='json', **headers).status_code, 400)
        res = self.client.post(f'{RETURNS_CRM}{req_id}/approve/', {'note': 'Approved for inspection'}, format='json', **headers)
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(res.data['status'], 'approved')
        self.assertEqual(res.data['resolution_note'], 'Approved for inspection')
        # Re-approve/reject invalid once approved.
        self.assertEqual(self.client.post(f'{RETURNS_CRM}{req_id}/reject/', {}, format='json', **headers).status_code, 400)
        self.assertEqual(self.client.post(f'{RETURNS_CRM}{req_id}/approve/', {}, format='json', **headers).status_code, 400)
        # Receive restocks.
        self.product.refresh_from_db()
        stock_before = self.product.stock_quantity  # 10 - 2 (order) - 1 (other order) = 7
        res = self.client.post(f'{RETURNS_CRM}{req_id}/receive/', {'note': 'Goods checked'}, format='json', **headers)
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(res.data['status'], 'received')
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, stock_before + 2)
        mv = StockMovement.objects.get(product=self.product, reference=f'RETURN:{req_id}')
        self.assertEqual(mv.quantity, 2)
        self.assertEqual(mv.movement_type, StockMovement.Type.RETURN)
        # Refund (item line total = 2000; order total includes tax+delivery = 2380 → partial).
        res = self.client.post(f'{RETURNS_CRM}{req_id}/refund/', {'note': 'REF-123'}, format='json', **headers)
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(res.data['status'], 'refunded')
        self.assertEqual(res.data['resolution_note'], 'REF-123')
        order.refresh_from_db()
        self.assertEqual(order.payment_status, Order.PaymentStatus.PARTIALLY_REFUNDED)
        payment = Payment.objects.get(order=order)
        self.assertEqual(payment.status, Payment.Status.SUCCESS)  # not fully refunded
        refund = Refund.objects.get(payment=payment)
        self.assertEqual(refund.amount, Decimal('2000.00'))
        self.assertEqual(refund.status, Refund.Status.SUCCESS)
        self.assertEqual(refund.provider_reference, 'REF-123')
        # Cannot refund twice.
        self.assertEqual(self.client.post(f'{RETURNS_CRM}{req_id}/refund/', {}, format='json', **headers).status_code, 400)
        # List & filter.
        res = self.client.get(RETURNS_CRM, {'order': order.id}, **headers)
        self.assertEqual(res.data['count'], 1)

    def test_full_return_refunds_payment_and_updates_order_statuses(self):
        order = self.place_delivered(quantity=1)
        headers = self.staff_headers[Role.SALES_MANAGER]
        res = self.client.post(RETURNS_CRM, {'order': order.id, 'reason': 'Damaged on arrival'}, format='json', **headers)
        self.assertEqual(res.status_code, 201, res.data)
        req_id = res.data['id']
        # Approved returns can be refunded directly (no restock without item).
        self.client.post(f'{RETURNS_CRM}{req_id}/approve/', {}, format='json', **headers)
        res = self.client.post(f'{RETURNS_CRM}{req_id}/refund/', {}, format='json', **headers)
        self.assertEqual(res.status_code, 200, res.data)
        order.refresh_from_db()
        payment = Payment.objects.get(order=order)
        self.assertEqual(payment.status, Payment.Status.REFUNDED)
        self.assertEqual(order.payment_status, Order.PaymentStatus.REFUNDED)
        self.assertEqual(order.status, Order.Status.REFUNDED)
        self.assertEqual(
            [h.status for h in order.status_entries.order_by('id')],
            ['pending', 'confirmed', 'packed', 'shipped', 'delivered', 'returned', 'refunded'],
        )
        refund = Refund.objects.get(payment=payment)
        self.assertEqual(refund.amount, order.total)
        self.assertEqual(float(refund.amount), 1230.0)
        self.assertTrue(AuditLog.objects.filter(action='return_refunded', object_id=str(req_id)).exists())

    def test_reject_and_role_guards(self):
        order = self.place_delivered(quantity=1)
        headers = self.staff_headers[Role.SUPPORT]
        res = self.client.post(RETURNS_CRM, {'order': order.id, 'reason': 'Changed mind'}, format='json', **headers)
        req_id = res.data['id']
        res = self.client.post(f'{RETURNS_CRM}{req_id}/reject/', {'note': 'Outside return window'}, format='json', **headers)
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(res.data['status'], 'rejected')
        self.assertEqual(self.client.post(f'{RETURNS_CRM}{req_id}/approve/', {}, format='json', **headers).status_code, 400)
        # Product manager cannot access returns.
        self.assertEqual(self.client.get(RETURNS_CRM, **self.staff_headers[Role.PRODUCT_MANAGER]).status_code, 403)
        self.assertEqual(self.client.post(RETURNS_CRM, {'order': order.id, 'reason': 'x'}, format='json', **self.staff_headers[Role.PRODUCT_MANAGER]).status_code, 403)


class CRMCustomerTests(CRMBaseTestCase):
    def setUp(self):
        super().setUp()
        self.other_customer = self.make_user(email='other.customer@gmail.com', role=Role.CUSTOMER)
        CustomerProfile.objects.create(user=self.other_customer, segment=CustomerProfile.Segment.VIP, notes='Big spender')
        CustomerAddress.objects.create(
            user=self.other_customer, label='Home', full_name='Other Customer', phone='9811111111',
            address='Baneshwor', city='Kathmandu', is_default=True,
        )

    def place(self, user, quantity=1, method='cod'):
        self.add_to_cart(user, self.product, quantity)
        res = self.place_order(user, method)
        self.assertEqual(res.status_code, 201, res.data)
        return res.data

    def test_customer_list_stats_and_detail(self):
        order = self.place(self.customer, quantity=2)  # total 2380
        cancelled = self.place(self.customer, quantity=1)
        res = self.client.post(f'/api/v1/orders/{cancelled["id"]}/cancel/', {}, format='json', **self.auth(self.customer))
        self.assertEqual(res.status_code, 200, res.data)
        self.place(self.other_customer, quantity=1)  # total 1250
        headers = self.staff_headers[Role.SUPPORT]
        res = self.client.get(CUSTOMERS_CRM, **headers)
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(res.data['count'], 2)
        by_email = {row['email']: row for row in res.data['results']}
        me = by_email[self.customer.email]
        self.assertEqual(me['orders_count'], 1)
        self.assertEqual(me['total_spent'], '2380.00')
        self.assertIsNotNone(me['last_order_at'])
        self.assertEqual(me['segment'], 'new')
        other = by_email[self.other_customer.email]
        self.assertEqual(other['orders_count'], 1)
        self.assertEqual(other['total_spent'], '1230.00')
        self.assertEqual(other['segment'], 'vip')
        self.assertEqual(other['discount_percent'], '0.00')
        # Filters.
        res = self.client.get(CUSTOMERS_CRM, {'segment': 'vip'}, **headers)
        self.assertEqual([r['email'] for r in res.data['results']], [self.other_customer.email])
        res = self.client.get(CUSTOMERS_CRM, {'search': 'other.customer'}, **headers)
        self.assertEqual(res.data['count'], 1)
        res = self.client.get(CUSTOMERS_CRM, {'is_contractor': 'false'}, **headers)
        self.assertEqual(res.data['count'], 2)
        # Detail.
        res = self.client.get(f'{CUSTOMERS_CRM}{self.other_customer.id}/', **headers)
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(res.data['profile_notes'], 'Big spender')
        self.assertEqual(len(res.data['addresses']), 1)
        self.assertEqual(res.data['addresses'][0]['city'], 'Kathmandu')
        # Orders action.
        res = self.client.get(f'{CUSTOMERS_CRM}{self.customer.id}/orders/', **headers)
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data['count'], 2)  # includes cancelled order in history
        self.assertEqual(res.data['results'][0]['order_number'], cancelled['order_number'])

    def test_customer_update_validation_and_profile(self):
        url = f'{CUSTOMERS_CRM}{self.customer.id}/'
        headers = self.staff_headers[Role.SALES_MANAGER]
        res = self.client.patch(
            url,
            {
                'name': 'Aarav Sharma', 'phone': '9800000001', 'city': 'Lalitpur',
                'address': 'Jawalakhel', 'is_contractor': True, 'segment': 'wholesale',
                'discount_percent': '7.50', 'notes': 'Bulk buyer',
            },
            format='json', **headers,
        )
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(res.data['name'], 'Aarav Sharma')
        self.assertEqual(res.data['phone'], '9800000001')
        self.assertEqual(res.data['city'], 'Lalitpur')
        self.assertTrue(res.data['is_contractor'])
        self.assertEqual(res.data['segment'], 'wholesale')
        self.assertEqual(res.data['discount_percent'], '7.50')
        self.assertEqual(res.data['profile_notes'], 'Bulk buyer')
        self.customer.refresh_from_db()
        self.assertEqual(self.customer.first_name, 'Aarav')
        self.assertEqual(self.customer.last_name, 'Sharma')
        # Invalid phone / segment / discount.
        self.assertEqual(self.client.patch(url, {'phone': '12345'}, format='json', **headers).status_code, 400)
        self.assertEqual(self.client.patch(url, {'segment': 'platinum'}, format='json', **headers).status_code, 400)
        self.assertEqual(self.client.patch(url, {'discount_percent': '150'}, format='json', **headers).status_code, 400)
        # Accountant can read, not write.
        self.assertEqual(self.client.get(url, **self.staff_headers[Role.ACCOUNTANT]).status_code, 200)
        self.assertEqual(self.client.patch(url, {'city': 'Bhaktapur'}, format='json', **self.staff_headers[Role.ACCOUNTANT]).status_code, 403)
        # Product manager denied.
        self.assertEqual(self.client.get(url, **self.staff_headers[Role.PRODUCT_MANAGER]).status_code, 403)

    def test_customer_notes_and_activity_timeline(self):
        base = f'{CUSTOMERS_CRM}{self.customer.id}/'
        headers = self.staff_headers[Role.SUPPORT]
        res = self.client.post(f'{base}notes/', {'body': 'Prefers WhatsApp updates'}, format='json', **headers)
        self.assertEqual(res.status_code, 201, res.data)
        self.assertEqual(res.data['body'], 'Prefers WhatsApp updates')
        self.assertTrue(res.data['created_by_name'])
        self.assertTrue(CustomerNote.objects.filter(customer=self.customer, body='Prefers WhatsApp updates').exists())
        res = self.client.post(f'{base}notes/', {'body': ''}, format='json', **headers)
        self.assertEqual(res.status_code, 400)
        self.assertEqual(len(self.client.get(f'{base}notes/', **headers).data), 1)
        res = self.client.post(
            f'{base}activity/',
            {'activity_type': 'support', 'description': 'Call about drill warranty', 'metadata': {'channel': 'phone'}},
            format='json', **headers,
        )
        self.assertEqual(res.status_code, 201, res.data)
        self.assertEqual(res.data['activity_type'], 'support')
        self.assertTrue(res.data['created_by_name'])
        activity = CustomerActivity.objects.get(customer=self.customer)
        self.assertEqual(activity.metadata['created_by_id'], self.staff[Role.SUPPORT].id)
        self.assertEqual(activity.metadata['channel'], 'phone')
        res = self.client.post(f'{base}activity/', {'description': ''}, format='json', **headers)
        self.assertEqual(res.status_code, 400)
        res = self.client.get(f'{base}activity/', **headers)
        self.assertEqual(len(res.data), 1)

    def test_customer_export_csv(self):
        self.place(self.customer, quantity=1)
        res = self.client.get(f'{CUSTOMERS_CRM}export/', **self.staff_headers[Role.SUPPORT])
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res['Content-Type'].startswith('text/csv'))
        text = res.content.decode()
        self.assertIn('customers.csv', res['Content-Disposition'])
        self.assertIn(self.customer.email, text)
        self.assertIn('1230.00', text)
        self.assertEqual(self.client.get(f'{CUSTOMERS_CRM}export/', **self.staff_headers[Role.PRODUCT_MANAGER]).status_code, 403)

    def test_customer_list_query_count_stable(self):
        headers = self.owner_headers
        with CaptureQueriesContext(connection) as ctx_small:
            res = self.client.get(CUSTOMERS_CRM, **headers)
        self.assertEqual(res.status_code, 200)
        for i in range(4):
            user = self.make_user(email=f'extra{i}@gmail.com', role=Role.CUSTOMER)
            CustomerProfile.objects.create(user=user, segment='regular')
        with CaptureQueriesContext(connection) as ctx_large:
            res = self.client.get(CUSTOMERS_CRM, **headers)
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data['count'], 6)
        self.assertEqual(len(ctx_large), len(ctx_small))
