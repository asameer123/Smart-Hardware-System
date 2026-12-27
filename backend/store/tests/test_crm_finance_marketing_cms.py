from datetime import timedelta
from decimal import Decimal

from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone

from store.models import (
    AuditLog, Banner, Category, Coupon, Expense, NotificationTemplate, Order, Payment,
    Product, ProductCardSettings, ProductReview, Promotion, Refund, ReturnRequest,
    ShippingZone, StorefrontSettings,
)
from store.permissions import Role
from store.services.product_cards import default_card_config

from .base_crm import CRMBaseTestCase, make_png

ORDERS_CRM = '/api/v1/crm/orders/'
PAYMENTS_CRM = '/api/v1/crm/payments/'
REFUNDS_CRM = '/api/v1/crm/refunds/'
EXPENSES_CRM = '/api/v1/crm/expenses/'


class FinanceBase(CRMBaseTestCase):
    def place(self, user=None, method='cod', quantity=1, product=None, **shipping):
        user = user or self.customer
        self.add_to_cart(user, product or self.product, quantity)
        res = self.place_order(user, method, **shipping)
        self.assertEqual(res.status_code, 201, res.data)
        return res.data

    def deliver(self, order_id):
        headers = self.staff_headers[Role.SALES_MANAGER]
        for status_value in ('packed', 'shipped', 'delivered'):
            res = self.client.post(
                f'{ORDERS_CRM}{order_id}/status/', {'status': status_value}, format='json', **headers,
            )
            self.assertEqual(res.status_code, 200, res.data)
        return Order.objects.get(pk=order_id)

    def three_orders(self):
        paid = self.place(method='cod', quantity=1)       # 1230, becomes paid on delivery
        self.deliver(paid['id'])
        self.place(method='ewallet', quantity=1)          # 1230, payment pending
        self.place(method='cod', quantity=1)              # 1230, COD pending
        return paid


class FinanceSummaryTests(FinanceBase):
    def test_finance_summary_and_payments_api(self):
        paid = self.three_orders()
        headers = self.staff_headers[Role.ACCOUNTANT]
        res = self.client.get('/api/v1/crm/finance/summary/', **headers)
        self.assertEqual(res.status_code, 200, res.data)
        data = res.data
        self.assertEqual(data['collected'], '1230.00')
        self.assertEqual(data['pending'], '2460.00')
        self.assertEqual(data['failed_or_cancelled'], '0.00')
        self.assertEqual(data['refunds_total'], '0.00')
        self.assertEqual(data['refunds_pending'], '0.00')
        self.assertEqual(data['expenses_total'], '0.00')
        self.assertEqual(data['net_cash'], '1230.00')
        self.assertEqual(data['cod_pending_count'], 1)
        self.assertEqual(data['cod_pending_amount'], '1230.00')
        self.assertEqual(data['transactions_count'], 3)
        self.assertEqual(data['by_status']['success'], {'count': 1, 'total': '1230.00'})
        self.assertEqual(data['by_status']['pending'], {'count': 2, 'total': '2460.00'})
        methods = {(row['method'], row['status']): row for row in data['by_method']}
        self.assertEqual(methods[('cod', 'success')]['total'], '1230.00')
        self.assertEqual(methods[('cod', 'pending')]['total'], '1230.00')
        self.assertEqual(methods[('esewa', 'pending')]['count'], 1)
        # Payments listing.
        res = self.client.get(PAYMENTS_CRM, **headers)
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(res.data['count'], 3)
        res = self.client.get(PAYMENTS_CRM, {'status': 'success'}, **headers)
        self.assertEqual(res.data['count'], 1)
        self.assertEqual(res.data['results'][0]['order_number'], paid['order_number'])
        res = self.client.get(PAYMENTS_CRM, {'method': 'esewa'}, **headers)
        self.assertEqual(res.data['count'], 1)
        res = self.client.get(PAYMENTS_CRM, {'search': self.customer.email}, **headers)
        self.assertEqual(res.data['count'], 3)
        res = self.client.get(PAYMENTS_CRM, {'search': paid['order_number']}, **headers)
        self.assertEqual(res.data['count'], 1)
        res = self.client.get(PAYMENTS_CRM, {'from': 'not-a-date'}, **headers)
        self.assertEqual(res.status_code, 400)
        payment = Payment.objects.get(order_id=paid['id'])
        res = self.client.get(f'{PAYMENTS_CRM}{payment.id}/', **headers)
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(res.data['refunds'], [])
        self.assertEqual(res.data['attempts'], [])
        self.assertTrue(res.data['customer_name'])
        # Permissions.
        self.assertEqual(self.client.get(PAYMENTS_CRM, **self.staff_headers[Role.SUPPORT]).status_code, 403)
        self.assertEqual(self.client.get(PAYMENTS_CRM, **self.staff_headers[Role.STORE_MANAGER]).status_code, 200)
        self.assertEqual(self.client.get('/api/v1/crm/finance/summary/', **self.staff_headers[Role.SALES_MANAGER]).status_code, 403)

    def test_expenses_crud_and_finance_summary_reflect_expenses(self):
        self.three_orders()
        headers = self.staff_headers[Role.ACCOUNTANT]
        res = self.client.post(
            EXPENSES_CRM,
            {'category': 'rent', 'description': 'Shop rent December', 'amount': '200.00', 'incurred_on': '2026-12-01'},
            format='json', **headers,
        )
        self.assertEqual(res.status_code, 201, res.data)
        expense_id = res.data['id']
        self.assertTrue(res.data['created_by_name'])
        self.assertEqual(res.data['incurred_on'], '2026-12-01')
        # Validation.
        self.assertEqual(self.client.post(EXPENSES_CRM, {'category': 'rent', 'description': 'x', 'amount': '0'}, format='json', **headers).status_code, 400)
        self.assertEqual(self.client.post(EXPENSES_CRM, {'category': 'bribes', 'description': 'x', 'amount': '10'}, format='json', **headers).status_code, 400)
        self.assertEqual(self.client.post(EXPENSES_CRM, {'category': 'rent', 'description': '', 'amount': '10'}, format='json', **headers).status_code, 400)
        self.assertEqual(
            self.client.post(EXPENSES_CRM, {'category': 'rent', 'description': 'x', 'amount': '10'}, format='json', **self.staff_headers[Role.STORE_MANAGER]).status_code,
            403,
        )
        # Update.
        res = self.client.patch(f'{EXPENSES_CRM}{expense_id}/', {'amount': '250.00'}, format='json', **headers)
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(res.data['amount'], '250.00')
        summary = self.client.get('/api/v1/crm/finance/summary/', **headers).data
        self.assertEqual(summary['expenses_total'], '250.00')
        self.assertEqual(summary['net_cash'], '980.00')
        # List filters.
        res = self.client.get(EXPENSES_CRM, {'category': 'rent', 'from': '2026-12-01', 'to': '2026-12-31'}, **headers)
        self.assertEqual(res.data['count'], 1)
        res = self.client.get(EXPENSES_CRM, {'from': '2027-01-01'}, **headers)
        self.assertEqual(res.data['count'], 0)
        res = self.client.get(EXPENSES_CRM, {'search': 'rent'}, **headers)
        self.assertEqual(res.data['count'], 1)
        # Delete.
        self.assertEqual(self.client.delete(f'{EXPENSES_CRM}{expense_id}/', **headers).status_code, 204)
        self.assertFalse(Expense.objects.filter(pk=expense_id).exists())
        summary = self.client.get('/api/v1/crm/finance/summary/', **headers).data
        self.assertEqual(summary['expenses_total'], '0.00')

    def test_refund_lifecycle_and_finance_updates(self):
        paid = self.three_orders()
        payment = Payment.objects.get(order_id=paid['id'])
        headers = self.staff_headers[Role.ACCOUNTANT]
        # Validation: too large, zero, store manager forbidden.
        res = self.client.post(REFUNDS_CRM, {'payment': payment.id, 'amount': '1230.01', 'reason': 'Too much'}, format='json', **headers)
        self.assertEqual(res.status_code, 400)
        res = self.client.post(REFUNDS_CRM, {'payment': payment.id, 'amount': '0', 'reason': 'Zero'}, format='json', **headers)
        self.assertEqual(res.status_code, 400)
        res = self.client.post(REFUNDS_CRM, {'payment': payment.id, 'amount': '100.00', 'reason': 'Nope'}, format='json', **self.staff_headers[Role.STORE_MANAGER])
        self.assertEqual(res.status_code, 403)
        # Partial refund 230.
        res = self.client.post(REFUNDS_CRM, {'payment': payment.id, 'amount': '230.00', 'reason': 'Price adjustment'}, format='json', **headers)
        self.assertEqual(res.status_code, 201, res.data)
        refund_id = res.data['id']
        self.assertEqual(res.data['status'], 'pending')
        self.assertEqual(res.data['order_number'], paid['order_number'])
        summary = self.client.get('/api/v1/crm/finance/summary/', **headers).data
        self.assertEqual(summary['refunds_pending'], '230.00')
        self.assertEqual(summary['refunds_total'], '0.00')
        self.assertEqual(summary['net_cash'], '1230.00')
        # Another pending refund is counted against the refundable balance.
        res = self.client.post(REFUNDS_CRM, {'payment': payment.id, 'amount': '1001.00', 'reason': 'Too much'}, format='json', **headers)
        self.assertEqual(res.status_code, 400)
        # Complete partial refund.
        res = self.client.post(f'{REFUNDS_CRM}{refund_id}/complete/', {'provider_reference': 'RF-001'}, format='json', **headers)
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(res.data['status'], 'success')
        self.assertEqual(res.data['provider_reference'], 'RF-001')
        self.assertTrue(res.data['processed_by_name'])
        self.assertEqual(self.client.post(f'{REFUNDS_CRM}{refund_id}/complete/', {}, format='json', **headers).status_code, 400)
        self.assertEqual(self.client.post(f'{REFUNDS_CRM}{refund_id}/fail/', {}, format='json', **headers).status_code, 400)
        payment.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.SUCCESS)
        order = Order.objects.get(pk=paid['id'])
        self.assertEqual(order.payment_status, Order.PaymentStatus.PARTIALLY_REFUNDED)
        summary = self.client.get('/api/v1/crm/finance/summary/', **headers).data
        self.assertEqual(summary['refunds_total'], '230.00')
        self.assertEqual(summary['refunds_pending'], '0.00')
        self.assertEqual(summary['net_cash'], '1000.00')
        # Failed refund frees its reserved balance.
        res = self.client.post(REFUNDS_CRM, {'payment': payment.id, 'amount': '1000.00', 'reason': 'Full refund'}, format='json', **headers)
        self.assertEqual(res.status_code, 201, res.data)
        fail_id = res.data['id']
        res = self.client.post(f'{REFUNDS_CRM}{fail_id}/fail/', {'provider_reference': 'ERR'}, format='json', **headers)
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(res.data['status'], 'failed')
        self.assertEqual(self.client.post(f'{REFUNDS_CRM}{fail_id}/complete/', {}, format='json', **headers).status_code, 400)
        # Retry the full remaining refund and complete it.
        res = self.client.post(REFUNDS_CRM, {'payment': payment.id, 'amount': '1000.00', 'reason': 'Full refund retry'}, format='json', **headers)
        self.assertEqual(res.status_code, 201, res.data)
        final_id = res.data['id']
        res = self.client.post(f'{REFUNDS_CRM}{final_id}/complete/', {'provider_reference': 'RF-002'}, format='json', **headers)
        self.assertEqual(res.status_code, 200, res.data)
        payment.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.REFUNDED)
        order.refresh_from_db()
        self.assertEqual(order.payment_status, Order.PaymentStatus.REFUNDED)
        self.assertEqual(order.status, Order.Status.REFUNDED)
        summary = self.client.get('/api/v1/crm/finance/summary/', **headers).data
        self.assertEqual(summary['refunds_total'], '1230.00')
        self.assertEqual(summary['net_cash'], '0.00')
        # The fully refunded payment is no longer counted as success.
        self.assertNotIn('success', summary['by_status'])
        self.assertEqual(summary['by_status']['refunded'], {'count': 1, 'total': '1230.00'})
        # Refund listing filters and detail.
        res = self.client.get(REFUNDS_CRM, {'payment': payment.id}, **headers)
        self.assertEqual(res.data['count'], 3)
        res = self.client.get(REFUNDS_CRM, {'status': 'failed'}, **headers)
        self.assertEqual(res.data['count'], 1)
        res = self.client.get(f'{PAYMENTS_CRM}{payment.id}/', **headers)
        self.assertEqual(len(res.data['refunds']), 3)
        self.assertTrue(AuditLog.objects.filter(model_name='Refund', action='refund_completed', object_id=str(final_id)).exists())
        self.assertEqual(self.client.get(REFUNDS_CRM, **self.staff_headers[Role.SUPPORT]).status_code, 403)
        self.assertEqual(self.client.get(REFUNDS_CRM, **self.staff_headers[Role.SALES_MANAGER]).status_code, 403)


class MarketingTests(CRMBaseTestCase):
    def test_coupon_crud_and_validation(self):
        url = '/api/v1/crm/coupons/'
        headers = self.staff_headers[Role.STORE_MANAGER]
        res = self.client.post(
            url,
            {
                'code': 'welcome10', 'description': 'New customer offer', 'discount_type': 'percent',
                'discount_value': '10.00', 'min_purchase': '500.00', 'max_discount': '300.00',
                'usage_limit': 100, 'per_user_limit': 1, 'is_active': True,
            },
            format='json', **headers,
        )
        self.assertEqual(res.status_code, 201, res.data)
        self.assertEqual(res.data['code'], 'WELCOME10')
        coupon_id = res.data['id']
        # Duplicate code (case-insensitive) rejected.
        res = self.client.post(
            url, {'code': 'Welcome10', 'discount_type': 'fixed', 'discount_value': '50.00'}, format='json', **headers,
        )
        self.assertEqual(res.status_code, 400)
        # Percent > 100 rejected, zero value rejected.
        res = self.client.post(
            url, {'code': 'BADP', 'discount_type': 'percent', 'discount_value': '120.00'}, format='json', **headers,
        )
        self.assertEqual(res.status_code, 400)
        res = self.client.post(
            url, {'code': 'BADZ', 'discount_type': 'fixed', 'discount_value': '0.00'}, format='json', **headers,
        )
        self.assertEqual(res.status_code, 400)
        # Expiry before start rejected.
        now = timezone.now()
        res = self.client.post(
            url,
            {
                'code': 'BADT', 'discount_type': 'fixed', 'discount_value': '50.00',
                'starts_at': (now + timedelta(days=2)).isoformat(), 'expires_at': now.isoformat(),
            },
            format='json', **headers,
        )
        self.assertEqual(res.status_code, 400)
        # List, search, filter.
        self.client.post(url, {'code': 'FLAT50', 'discount_type': 'fixed', 'discount_value': '50.00', 'is_active': False}, format='json', **headers)
        res = self.client.get(url, {'search': 'welcome'}, **self.staff_headers[Role.SALES_MANAGER])
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data['count'], 1)
        res = self.client.get(url, {'is_active': 'false'}, **headers)
        self.assertEqual([r['code'] for r in res.data['results']], ['FLAT50'])
        res = self.client.get(url, {'discount_type': 'fixed'}, **headers)
        self.assertEqual(res.data['count'], 1)
        # Update; used_count is read-only.
        res = self.client.patch(f'{url}{coupon_id}/', {'description': 'Updated', 'used_count': 99}, format='json', **headers)
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(res.data['description'], 'Updated')
        self.assertEqual(res.data['used_count'], 0)
        res = self.client.patch(f'{url}{coupon_id}/', {'discount_value': '150.00'}, format='json', **headers)
        self.assertEqual(res.status_code, 400)
        self.assertEqual(self.client.delete(f'{url}{coupon_id}/', **headers).status_code, 204)
        self.assertFalse(Coupon.objects.filter(pk=coupon_id).exists())
        # Sales manager read-only.
        self.assertEqual(self.client.post(url, {'code': 'NOPE', 'discount_type': 'fixed', 'discount_value': '5.00'}, format='json', **self.staff_headers[Role.SALES_MANAGER]).status_code, 403)

    def test_promotion_crud_with_targets(self):
        url = '/api/v1/crm/promotions/'
        headers = self.staff_headers[Role.STORE_MANAGER]
        now = timezone.now()
        payload = {
            'name': 'Winter Sale', 'description': 'Seasonal', 'discount_type': 'percent',
            'discount_value': '15.00', 'products': [self.product.id], 'categories': [self.category.id],
            'starts_at': now.isoformat(), 'ends_at': (now + timedelta(days=7)).isoformat(),
            'is_active': True, 'priority': 5,
        }
        res = self.client.post(url, payload, format='json', **headers)
        self.assertEqual(res.status_code, 201, res.data)
        promotion_id = res.data['id']
        self.assertEqual(res.data['products'], [self.product.id])
        self.assertEqual(res.data['categories'], [self.category.id])
        self.assertEqual(Promotion.objects.get(pk=promotion_id).products.count(), 1)
        # Validation.
        res = self.client.post(
            url, {**payload, 'name': 'Bad', 'discount_value': '200.00'}, format='json', **headers,
        )
        self.assertEqual(res.status_code, 400)
        res = self.client.post(
            url,
            {**payload, 'name': 'Bad Dates', 'starts_at': (now + timedelta(days=3)).isoformat(),
             'ends_at': (now + timedelta(days=1)).isoformat()},
            format='json', **headers,
        )
        self.assertEqual(res.status_code, 400)
        res = self.client.post(
            url, {**payload, 'name': 'Bad Product', 'products': [999999]}, format='json', **headers,
        )
        self.assertEqual(res.status_code, 400)
        # Update targets.
        res = self.client.patch(f'{url}{promotion_id}/', {'products': [], 'priority': 9}, format='json', **headers)
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(res.data['products'], [])
        self.assertEqual(res.data['priority'], 9)
        # List & filter.
        res = self.client.get(url, {'search': 'Winter'}, **self.staff_headers[Role.SALES_MANAGER])
        self.assertEqual(res.data['count'], 1)
        res = self.client.get(url, {'is_active': 'true'}, **headers)
        self.assertEqual(res.data['count'], 1)
        self.assertEqual(self.client.delete(f'{url}{promotion_id}/', **headers).status_code, 204)

    def test_banner_crud_upload_validation_and_public_visibility(self):
        url = '/api/v1/crm/banners/'
        headers = self.staff_headers[Role.STORE_MANAGER]
        res = self.client.post(
            url,
            {'title': 'Dashain Offer', 'subtitle': 'Up to 30% off', 'placement': 'hero', 'sort_order': 1, 'image': make_png('banner.png')},
            format='multipart', **headers,
        )
        self.assertEqual(res.status_code, 201, res.data)
        banner_id = res.data['id']
        self.assertTrue(res.data['image_url'])
        res = self.client.post(
            url, {'title': 'Home Strip', 'placement': 'home', 'sort_order': 0}, format='json', **headers,
        )
        self.assertEqual(res.status_code, 201, res.data)
        home_id = res.data['id']
        # Invalid image rejected.
        bad = SimpleUploadedFile('bad.png', b'not-an-image', content_type='image/png')
        res = self.client.post(url, {'title': 'Bad', 'image': bad}, format='multipart', **headers)
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res.data['error']['code'], 'INVALID_IMAGE')
        # Invalid dates.
        now = timezone.now()
        res = self.client.post(
            url,
            {'title': 'Bad Dates', 'starts_at': (now + timedelta(days=1)).isoformat(), 'expires_at': now.isoformat()},
            format='json', **headers,
        )
        self.assertEqual(res.status_code, 400)
        # Filters & update.
        res = self.client.get(url, {'placement': 'hero'}, **self.staff_headers[Role.SALES_MANAGER])
        self.assertEqual(res.data['count'], 1)
        self.assertEqual(res.data['results'][0]['title'], 'Dashain Offer')
        res = self.client.get(url, {'is_active': 'true'}, **headers)
        self.assertEqual(res.data['count'], 2)
        # Public storefront shows both banners sorted by sort_order.
        res = self.client.get('/api/v1/storefront/')
        titles = [b['title'] for b in res.data['banners']]
        self.assertEqual(titles, ['Home Strip', 'Dashain Offer'])
        # Deactivate one -> hidden publicly.
        res = self.client.patch(f'{url}{home_id}/', {'is_active': False}, format='json', **headers)
        self.assertEqual(res.status_code, 200, res.data)
        res = self.client.get('/api/v1/storefront/')
        self.assertEqual([b['title'] for b in res.data['banners']], ['Dashain Offer'])
        self.assertEqual(self.client.delete(f'{url}{banner_id}/', **headers).status_code, 204)
        self.assertEqual(self.client.delete(f'{url}{home_id}/', **headers).status_code, 204)
        self.assertFalse(Banner.objects.exists())

    def test_featured_and_bestseller_flags_on_products(self):
        headers = self.staff_headers[Role.PRODUCT_MANAGER]
        self.assertFalse(self.product.is_featured)
        res = self.client.patch(
            f'/api/v1/crm/products/{self.product.id}/', {'is_featured': True, 'is_bestseller': True},
            format='json', **headers,
        )
        self.assertEqual(res.status_code, 200, res.data)
        self.assertTrue(res.data['is_featured'])
        self.assertTrue(res.data['is_bestseller'])
        res = self.client.get('/api/v1/products/', {'is_featured': 'true'})
        self.assertEqual([r['sku'] for r in res.data['results']], ['BOS-1'])
        res = self.client.get('/api/v1/products/', {'is_bestseller': 'true'})
        self.assertEqual([r['sku'] for r in res.data['results']], ['BOS-1'])


class CMSAndSettingsTests(CRMBaseTestCase):
    def test_cms_get_patch_and_category_order(self):
        lighting = Category.objects.create(name='Lighting', slug='lighting', sort_order=7)
        headers = self.staff_headers[Role.STORE_MANAGER]
        res = self.client.get('/api/v1/crm/cms/', **headers)
        self.assertEqual(res.status_code, 200, res.data)
        self.assertIn('hero', res.data)
        self.assertIn('category_order', res.data)
        self.assertEqual(res.data['category_order'], [self.category.id, lighting.id])
        res = self.client.patch(
            '/api/v1/crm/cms/',
            {
                'business_name': 'Smart Hardware Nepal', 'hero': {'title': 'Built for Nepal', 'cta': 'Shop now'},
                'brand_primary_color': '#F26A1B', 'social_links': {'facebook': 'https://fb.example/sh'},
                'category_order': [lighting.id, self.category.id],
            },
            format='json', **headers,
        )
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(res.data['business_name'], 'Smart Hardware Nepal')
        self.assertEqual(res.data['hero']['title'], 'Built for Nepal')
        self.assertEqual(res.data['category_order'], [lighting.id, self.category.id])
        self.category.refresh_from_db()
        lighting.refresh_from_db()
        self.assertEqual(self.category.sort_order, 1)
        self.assertEqual(lighting.sort_order, 0)
        self.assertTrue(AuditLog.objects.filter(model_name='StorefrontSettings', action='update').exists())
        # Validation.
        self.assertEqual(self.client.patch('/api/v1/crm/cms/', {'brand_primary_color': 'orange'}, format='json', **headers).status_code, 400)
        self.assertEqual(self.client.patch('/api/v1/crm/cms/', {'hero': 'not-an-object'}, format='json', **headers).status_code, 400)
        self.assertEqual(self.client.patch('/api/v1/crm/cms/', {'social_links': []}, format='json', **headers).status_code, 400)
        self.assertEqual(self.client.patch('/api/v1/crm/cms/', {'category_order': 'nope'}, format='json', **headers).status_code, 400)
        self.assertEqual(self.client.patch('/api/v1/crm/cms/', {'category_order': ['a']}, format='json', **headers).status_code, 400)
        # Public storefront reflects CMS content.
        res = self.client.get('/api/v1/storefront/')
        self.assertEqual(res.data['business_name'], 'Smart Hardware Nepal')
        self.assertEqual(res.data['hero']['title'], 'Built for Nepal')
        # Sales manager cannot even read CMS.
        self.assertEqual(self.client.get('/api/v1/crm/cms/', **self.staff_headers[Role.SALES_MANAGER]).status_code, 403)

    def test_site_settings_get_patch_and_effects(self):
        url = '/api/v1/crm/settings/'
        owner_headers = self.owner_headers
        res = self.client.get(url, **owner_headers)
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(
            set(res.data['payment_credentials'].keys()),
            {
                'khalti_configured', 'esewa_configured', 'esewa_qr_configured',
                'bank_configured', 'email_configured',
            },
        )
        for value in res.data['payment_credentials'].values():
            self.assertIsInstance(value, bool)
        self.assertGreaterEqual(len(res.data['shipping_zones']), 1)
        res = self.client.patch(
            url,
            {
                'business_name': 'Smart Hardware Pvt Ltd', 'contact_email': 'hello@smarthardware.com.np',
                'contact_phone': '01-1234567', 'tax_rate': '0.10', 'free_shipping_threshold': '5000.00',
                'brand_primary_color': '#F26A1B', 'payment_methods': {'cod': {'enabled': True}, 'ewallet': {'enabled': False}},
                'hero': {'title': 'Tools'}, 'pages': {'about': 'Who we are'},
            },
            format='json', **owner_headers,
        )
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(res.data['business_name'], 'Smart Hardware Pvt Ltd')
        self.assertEqual(Decimal(res.data['tax_rate']), Decimal('0.10'))
        self.assertEqual(Decimal(res.data['free_shipping_threshold']), Decimal('5000.00'))
        self.assertEqual(res.data['payment_methods']['ewallet']['enabled'], False)
        site = StorefrontSettings.load()
        self.assertEqual(site.business_name, 'Smart Hardware Pvt Ltd')
        # Validation.
        self.assertEqual(self.client.patch(url, {'tax_rate': '1.5'}, format='json', **owner_headers).status_code, 400)
        self.assertEqual(self.client.patch(url, {'tax_rate': '-0.1'}, format='json', **owner_headers).status_code, 400)
        self.assertEqual(self.client.patch(url, {'free_shipping_threshold': '-5'}, format='json', **owner_headers).status_code, 400)
        self.assertEqual(self.client.patch(url, {'brand_primary_color': 'red'}, format='json', **owner_headers).status_code, 400)
        self.assertEqual(self.client.patch(url, {'payment_methods': []}, format='json', **owner_headers).status_code, 400)
        self.assertEqual(self.client.patch(url, {'hero': []}, format='json', **owner_headers).status_code, 400)
        # Public storefront reflects settings and hides internals.
        res = self.client.get('/api/v1/storefront/')
        self.assertEqual(Decimal(res.data['tax_rate']), Decimal('0.10'))
        self.assertEqual(res.data['payment_methods']['ewallet']['enabled'], False)
        self.assertEqual(res.data['contact_email'], 'hello@smarthardware.com.np')
        self.assertNotIn('email_settings', res.data)
        # Orders use the updated tax rate.
        self.add_to_cart(self.customer, self.product, 1)
        res = self.place_order(self.customer, 'cod')
        self.assertEqual(res.status_code, 201, res.data)
        self.assertEqual(Decimal(res.data['tax']), Decimal('100.00'))
        self.assertEqual(Decimal(res.data['total']), Decimal('1200.00'))

    def test_settings_restricted_to_owner_and_store_admin(self):
        url = '/api/v1/crm/settings/'
        for role in (Role.STORE_MANAGER, Role.ACCOUNTANT, Role.SALES_MANAGER, Role.PRODUCT_MANAGER, Role.INVENTORY_MANAGER, Role.SUPPORT):
            self.assertEqual(self.client.get(url, **self.staff_headers[role]).status_code, 403, role)
            self.assertEqual(self.client.patch(url, {'business_name': 'X'}, format='json', **self.staff_headers[role]).status_code, 403, role)
        res = self.client.patch(url, {'business_name': 'Admin Edited'}, format='json', **self.staff_headers[Role.STORE_ADMIN])
        self.assertEqual(res.status_code, 200, res.data)

    def test_shipping_zones_crud(self):
        url = '/api/v1/crm/shipping-zones/'
        headers = self.staff_headers[Role.STORE_ADMIN]
        res = self.client.get(url, **headers)
        self.assertEqual(res.status_code, 200)
        initial = res.data['count']
        res = self.client.post(
            url,
            {'name': 'Pokhara Zone', 'description': 'Kaski district', 'base_fee': '150.00', 'per_kg_fee': '25.00', 'free_above': None},
            format='json', **headers,
        )
        self.assertEqual(res.status_code, 201, res.data)
        zone_id = res.data['id']
        self.assertEqual(res.data['name'], 'Pokhara Zone')
        res = self.client.patch(f'{url}{zone_id}/', {'base_fee': '175.00'}, format='json', **headers)
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(res.data['base_fee'], '175.00')
        self.assertEqual(self.client.get(url, **headers).data['count'], initial + 1)
        self.assertEqual(self.client.delete(f'{url}{zone_id}/', **headers).status_code, 204)
        self.assertFalse(ShippingZone.objects.filter(pk=zone_id).exists())
        # Store manager cannot manage settings-level zones.
        self.assertEqual(self.client.get(url, **self.staff_headers[Role.STORE_MANAGER]).status_code, 403)

    def test_notification_templates_crud(self):
        url = '/api/v1/crm/notification-templates/'
        headers = self.staff_headers[Role.STORE_ADMIN]
        res = self.client.post(
            url,
            {'key': 'order_shipped', 'name': 'Order Shipped', 'channel': 'email', 'subject': 'Your order is on the way', 'body': 'Hi {{name}}, order {{order_number}} has shipped.'},
            format='json', **headers,
        )
        self.assertEqual(res.status_code, 201, res.data)
        template_id = res.data['id']
        # Duplicate key rejected.
        res = self.client.post(url, {'key': 'order_shipped', 'name': 'Dup', 'body': 'x'}, format='json', **headers)
        self.assertEqual(res.status_code, 400)
        # Missing body rejected.
        res = self.client.post(url, {'key': 'no_body', 'name': 'No Body'}, format='json', **headers)
        self.assertEqual(res.status_code, 400)
        self.client.post(url, {'key': 'order_placed', 'name': 'Order Placed', 'channel': 'in_app', 'body': 'Placed'}, format='json', **headers)
        res = self.client.get(url, {'channel': 'email'}, **headers)
        self.assertEqual(res.data['count'], 1)
        self.assertEqual(res.data['results'][0]['key'], 'order_shipped')
        res = self.client.get(url, {'search': 'Placed'}, **headers)
        self.assertEqual(res.data['count'], 1)
        res = self.client.patch(f'{url}{template_id}/', {'subject': 'Shipped!'}, format='json', **headers)
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(res.data['subject'], 'Shipped!')
        self.assertEqual(self.client.delete(f'{url}{template_id}/', **headers).status_code, 204)
        self.assertFalse(NotificationTemplate.objects.filter(pk=template_id).exists())


class ProductCardDesignerTests(CRMBaseTestCase):
    def setUp(self):
        super().setUp()
        self.url = '/api/v1/crm/card-settings/'
        self.headers = self.staff_headers[Role.PRODUCT_MANAGER]

    def test_presets_validation_default_switching_and_effective_config(self):
        res = self.client.get(self.url, **self.staff_headers[Role.SUPPORT])
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data['count'], 0)
        # Support cannot create.
        res = self.client.post(self.url, {'name': 'Nope'}, format='json', **self.staff_headers[Role.SUPPORT])
        self.assertEqual(res.status_code, 403)
        invalid_configs = [
            {'bogus_key': True},
            {'border_radius': 100},
            {'show_image': 'yes'},
            {'button_style': 'fancy'},
            {'background_color': 'white'},
            {'add_to_cart_text': 'x' * 41},
            {'image_ratio': '5:4'},
        ]
        for bad in invalid_configs:
            res = self.client.post(self.url, {'name': 'Bad', 'config': bad}, format='json', **self.headers)
            self.assertEqual(res.status_code, 400, bad)
        # Create global default with partial config; merged with defaults.
        res = self.client.post(
            self.url,
            {'name': 'Global Default', 'is_default': True, 'is_published': True,
             'config': {'border_radius': 24, 'button_style': 'outline', 'show_quick_view': True}},
            format='json', **self.headers,
        )
        self.assertEqual(res.status_code, 201, res.data)
        preset_id = res.data['id']
        self.assertIsNone(res.data['product'])
        self.assertEqual(res.data['effective_config']['border_radius'], 24)
        self.assertEqual(res.data['effective_config']['image_ratio'], '1:1')
        self.assertTrue(res.data['effective_config']['show_add_to_cart'])
        self.assertTrue(res.data['updated_by_name'])
        # Default config when omitted.
        res = self.client.post(self.url, {'name': 'Default Config Preset'}, format='json', **self.headers)
        self.assertEqual(res.status_code, 201, res.data)
        self.assertEqual(res.data['config'], default_card_config())
        self.assertFalse(res.data['is_default'])
        # New default switches the flag atomically.
        res = self.client.post(self.url, {'name': 'Second Default', 'is_default': True}, format='json', **self.headers)
        self.assertEqual(res.status_code, 201, res.data)
        second_id = res.data['id']
        self.assertFalse(ProductCardSettings.objects.get(pk=preset_id).is_default)
        self.assertTrue(ProductCardSettings.objects.get(pk=second_id).is_default)
        # Restore first as default.
        res = self.client.patch(f'{self.url}{preset_id}/', {'is_default': True}, format='json', **self.headers)
        self.assertEqual(res.status_code, 200, res.data)
        self.assertFalse(ProductCardSettings.objects.get(pk=second_id).is_default)
        # Publish / unpublish reachable & audited.
        res = self.client.post(f'{self.url}{preset_id}/unpublish/', **self.headers)
        self.assertEqual(res.status_code, 200, res.data)
        self.assertFalse(res.data['is_published'])
        res = self.client.post(f'{self.url}{preset_id}/publish/', **self.headers)
        self.assertEqual(res.status_code, 200, res.data)
        self.assertTrue(res.data['is_published'])
        self.assertTrue(AuditLog.objects.filter(model_name='ProductCardSettings', action='publish').exists())
        # Filters.
        res = self.client.get(self.url, {'product': 'global', 'is_published': 'true'}, **self.headers)
        self.assertEqual(res.data['count'], 3)
        res = self.client.get(self.url, {'is_default': 'true'}, **self.headers)
        self.assertEqual([r['id'] for r in res.data['results']], [preset_id])

    def test_product_override_card_config_and_resolution(self):
        # Global default preset: border_radius 24.
        res = self.client.post(
            self.url,
            {'name': 'Global', 'is_default': True, 'is_published': True, 'config': {'border_radius': 24}},
            format='json', **self.headers,
        )
        self.assertEqual(res.status_code, 201)
        # Product preset, initially unpublished: border_radius 4.
        res = self.client.post(
            self.url,
            {'product': self.product.id, 'name': 'Drill Card', 'is_published': False, 'config': {'border_radius': 4}},
            format='json', **self.headers,
        )
        self.assertEqual(res.status_code, 201, res.data)
        product_preset_id = res.data['id']
        self.assertEqual(res.data['product_name'], 'Bosch Drill')
        # Only one override per product.
        res = self.client.post(self.url, {'product': self.product.id, 'name': 'Dup'}, format='json', **self.headers)
        self.assertEqual(res.status_code, 400)
        # Per-product cannot be default.
        res = self.client.post(
            self.url, {'product': self.product.id, 'name': 'X', 'is_default': True}, format='json', **self.headers,
        )
        self.assertEqual(res.status_code, 400)
        # Public detail: unpublished product preset ignored -> global border_radius 24.
        res = self.client.get(f'/api/v1/products/{self.product.id}/')
        self.assertEqual(res.data['card_config']['border_radius'], 24)
        # Publish product preset -> wins over global.
        self.client.post(f'{self.url}{product_preset_id}/publish/', **self.headers)
        res = self.client.get(f'/api/v1/products/{self.product.id}/')
        self.assertEqual(res.data['card_config']['border_radius'], 4)

    def test_product_card_config_endpoint(self):
        res = self.client.get(f'/api/v1/crm/products/{self.product.id}/card-config/', **self.staff_headers[Role.SUPPORT])
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(res.data['card_override'], {})
        self.assertEqual(res.data['defaults'], default_card_config())
        self.assertIsNone(res.data['preset'])
        res = self.client.patch(
            f'/api/v1/crm/products/{self.product.id}/card-config/',
            {'card_override': {'button_style': 'ghost', 'border_radius': 8}}, format='json', **self.headers,
        )
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(res.data['card_override'], {'button_style': 'ghost', 'border_radius': 8})
        self.assertEqual(res.data['effective_config']['button_style'], 'ghost')
        self.assertEqual(res.data['effective_config']['border_radius'], 8)
        # Invalid override rejected.
        res = self.client.patch(
            f'/api/v1/crm/products/{self.product.id}/card-config/', {'card_override': {'nope': 1}},
            format='json', **self.headers,
        )
        self.assertEqual(res.status_code, 400)
        self.assertEqual(self.client.patch(
            f'/api/v1/crm/products/{self.product.id}/card-config/', {'card_override': {'border_radius': 8}},
            format='json', **self.staff_headers[Role.SUPPORT],
        ).status_code, 403)
        # Clearing override resets effective config.
        res = self.client.patch(
            f'/api/v1/crm/products/{self.product.id}/card-config/', {'card_override': {}},
            format='json', **self.headers,
        )
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(res.data['effective_config']['button_style'], 'primary')
        self.assertFalse(ProductCardSettings.objects.filter(product=self.product).exists())
        # Public product detail exposes resolved card_config.
        res = self.client.get(f'/api/v1/products/{self.product.id}/')
        self.assertEqual(res.data['card_config']['button_style'], 'primary')


class CRMReviewModerationTests(CRMBaseTestCase):
    def test_review_moderation_recomputes_product_rating(self):
        url = f'/api/v1/products/{self.product.id}/reviews/'
        self.client.post(url, {'rating': 4, 'title': 'Good', 'comment': 'Works'}, format='json', **self.auth(self.customer))
        other = self.make_user(email='reviewer2@gmail.com')
        self.client.post(url, {'rating': 2, 'title': 'Meh', 'comment': 'Loud'}, format='json', **self.auth(other))
        self.product.refresh_from_db()
        self.assertEqual(self.product.review_count, 2)
        self.assertEqual(str(self.product.rating), '3.0')
        crm_url = '/api/v1/crm/reviews/'
        res = self.client.get(crm_url, **self.staff_headers[Role.SUPPORT])
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data['count'], 2)
        reviews = {r['rating']: r for r in res.data['results']}
        # Support cannot moderate.
        self.assertEqual(self.client.post(f'{crm_url}{reviews[2]["id"]}/reject/', **self.staff_headers[Role.SUPPORT]).status_code, 403)
        headers = self.staff_headers[Role.PRODUCT_MANAGER]
        res = self.client.post(f'{crm_url}{reviews[2]["id"]}/reject/', **headers)
        self.assertEqual(res.status_code, 200, res.data)
        self.assertFalse(res.data['is_approved'])
        self.product.refresh_from_db()
        self.assertEqual(self.product.review_count, 1)
        self.assertEqual(str(self.product.rating), '4.0')
        res = self.client.get(url)
        self.assertEqual(res.data['count'], 1)
        res = self.client.post(f'{crm_url}{reviews[2]["id"]}/approve/', **headers)
        self.assertEqual(res.status_code, 200)
        self.product.refresh_from_db()
        self.assertEqual(self.product.review_count, 2)
        self.assertEqual(str(self.product.rating), '3.0')
        # Filters.
        res = self.client.get(crm_url, {'product': self.product.id, 'is_approved': 'true'}, **headers)
        self.assertEqual(res.data['count'], 2)
        res = self.client.get(crm_url, {'search': 'Loud'}, **headers)
        self.assertEqual(res.data['count'], 1)
        # Delete recomputes aggregates.
        res = self.client.delete(f'{crm_url}{reviews[2]["id"]}/', **headers)
        self.assertEqual(res.status_code, 204)
        self.product.refresh_from_db()
        self.assertEqual(self.product.review_count, 1)
        self.assertEqual(str(self.product.rating), '4.0')
        self.assertTrue(AuditLog.objects.filter(model_name='ProductReview', action='reject').exists())


class DashboardAndAnalyticsTests(FinanceBase):
    def setUp(self):
        super().setUp()
        self.delivered = self.place(method='cod', quantity=2)  # 2380, profit 600, cost snapshot 700*2
        self.deliver(self.delivered['id'])
        self.pending = self.place(method='ewallet', quantity=1)  # 1230, profit 300
        self.cancelled = self.place(method='cod', quantity=1)
        res = self.client.post(f'/api/v1/orders/{self.cancelled["id"]}/cancel/', {}, format='json', **self.auth(self.customer))
        self.assertEqual(res.status_code, 200, res.data)
        self.second_customer = self.make_user(email='second@gmail.com', role=Role.CUSTOMER)
        # Low stock & out of stock products.
        self.low = self.new_product(sku='RPT-LOW', name='Report Low', stock=1, low_stock_threshold=2, price='400.00', cost_price='250.00')
        self.out = self.new_product(sku='RPT-OUT', name='Report Out', stock=0, price='900.00', cost_price='600.00')
        # Pending return request on delivered order.
        self.return_req = ReturnRequest.objects.create(
            order=Order.objects.get(pk=self.delivered['id']), reason='Check', requested_by=self.customer,
        )
        # Change cost price after orders: reports must use snapshot unit_cost.
        Product.objects.filter(pk=self.product.pk).update(cost_price=Decimal('9999.00'))

    def test_dashboard_summary_aggregates(self):
        headers = self.staff_headers[Role.SALES_MANAGER]
        res = self.client.get('/api/v1/crm/dashboard/', **headers)
        self.assertEqual(res.status_code, 200, res.data)
        data = res.data
        summary = data['summary']
        # Billable: delivered (2380) + pending (1230) = 3610; cancelled excluded.
        self.assertEqual(summary['total_sales'], '3610.00')
        self.assertEqual(summary['total_revenue'], '3610.00')
        # Profit = (2000-1400) + (1000-700) = 900 using unit_cost snapshots, not new cost price.
        self.assertEqual(summary['net_profit'], '900.00')
        self.assertEqual(summary['order_count'], 2)
        self.assertEqual(summary['total_orders'], 3)
        self.assertEqual(summary['pending_orders'], 1)
        self.assertEqual(summary['completed_orders'], 1)
        self.assertEqual(summary['cancelled_orders'], 1)
        self.assertEqual(summary['average_order_value'], '1805.00')
        self.assertEqual(summary['total_customers'], 2)
        self.assertEqual(summary['new_customers_30d'], 2)
        self.assertEqual(summary['low_stock_count'], 1)
        self.assertEqual(summary['out_of_stock_count'], 1)
        # Sales trend: 6 months, current month has the revenue.
        trend = data['sales_trend']
        self.assertEqual(len(trend), 6)
        current = timezone.localtime(timezone.now()).strftime('%Y-%m')
        self.assertEqual(trend[-1]['period'], current)
        self.assertEqual(trend[-1]['revenue'], '3610.00')
        self.assertEqual(trend[-1]['orders'], 2)
        self.assertEqual(sum(t['orders'] for t in trend), 2)
        self.assertEqual(trend[0]['revenue'], '0.00')
        # Best sellers: 2 + 1 = 3 units, line revenue 3000.
        self.assertEqual(len(data['best_sellers']), 1)
        best = data['best_sellers'][0]
        self.assertEqual(best['product_id'], self.product.id)
        self.assertEqual(best['name'], 'Bosch Drill')
        self.assertEqual(best['units_sold'], 3)
        self.assertEqual(best['revenue'], '3000.00')
        # Recent orders: all 3, newest first.
        self.assertEqual(len(data['recent_orders']), 3)
        self.assertEqual(data['recent_orders'][0]['id'], self.cancelled['id'])
        self.assertEqual(data['recent_orders'][1]['id'], self.pending['id'])
        self.assertEqual(data['recent_orders'][0]['customer_email'], self.customer.email)
        # Alerts and low-stock list.
        alert_types = {a['type'] for a in data['alerts']}
        self.assertEqual(alert_types, {'pending_orders', 'low_stock', 'out_of_stock', 'pending_returns'})
        self.assertEqual([p['sku'] for p in data['low_stock']], ['RPT-LOW'])
        self.assertEqual(data['low_stock'][0]['stock_quantity'], 1)
        # Access.
        self.assertEqual(self.client.get('/api/v1/crm/dashboard/', **self.staff_headers[Role.ACCOUNTANT]).status_code, 200)
        for role in (Role.SUPPORT, Role.PRODUCT_MANAGER, Role.INVENTORY_MANAGER):
            self.assertEqual(self.client.get('/api/v1/crm/dashboard/', **self.staff_headers[role]).status_code, 403, role)

    def test_analytics_summary_sales_series_and_top_products(self):
        headers = self.staff_headers[Role.ACCOUNTANT]
        res = self.client.get('/api/v1/crm/analytics/summary/', **headers)
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(res.data['summary']['total_sales'], '3610.00')
        self.assertTrue(res.data['alerts'])
        today = timezone.localdate().isoformat()
        res = self.client.get('/api/v1/crm/analytics/sales/', {'from': today, 'to': today, 'interval': 'daily'}, **headers)
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(res.data['results'], [{'date': today, 'revenue': '3610.00', 'orders': 2}])
        # Monthly series.
        res = self.client.get('/api/v1/crm/analytics/sales/', {'interval': 'monthly'}, **headers)
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(len(res.data['results']), 1)
        self.assertEqual(res.data['results'][0]['date'], today[:7])
        res = self.client.get('/api/v1/crm/analytics/sales/', {'interval': 'weekly'}, **headers)
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(res.data['results'][0]['revenue'], '3610.00')
        # Validation.
        res = self.client.get('/api/v1/crm/analytics/sales/', {'interval': 'hourly'}, **headers)
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res.data['error']['code'], 'INVALID_INTERVAL')
        res = self.client.get('/api/v1/crm/analytics/sales/', {'from': 'bad-date'}, **headers)
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res.data['error']['code'], 'INVALID_DATE')
        res = self.client.get('/api/v1/crm/analytics/sales/', {'from': '2026-12-10', 'to': '2026-12-01'}, **headers)
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res.data['error']['code'], 'INVALID_DATE_RANGE')
        # Empty range returns no rows.
        res = self.client.get('/api/v1/crm/analytics/sales/', {'from': '2020-01-01', 'to': '2020-01-31'}, **headers)
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data['results'], [])
        # Top products.
        res = self.client.get('/api/v1/crm/analytics/top-products/', {'limit': 1}, **headers)
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(len(res.data['results']), 1)
        self.assertEqual(res.data['results'][0]['units_sold'], 3)
        res = self.client.get('/api/v1/crm/analytics/top-products/', {'limit': 'abc'}, **headers)
        self.assertEqual(res.status_code, 400)
        res = self.client.get('/api/v1/crm/analytics/top-products/', {'from': '2020-01-01', 'to': '2020-01-31'}, **headers)
        self.assertEqual(res.data['results'], [])
        # Analytics access denied for support.
        self.assertEqual(self.client.get('/api/v1/crm/analytics/summary/', **self.staff_headers[Role.SUPPORT]).status_code, 403)

    def test_inventory_health_report(self):
        headers = self.staff_headers[Role.INVENTORY_MANAGER]
        res = self.client.get('/api/v1/crm/analytics/inventory-health/', **headers)
        self.assertEqual(res.status_code, 200, res.data)
        data = res.data
        # Active products: Bosch Drill (7 left), Report Low (1), Report Out (0).
        self.assertEqual(data['total_skus'], 3)
        self.assertEqual(data['in_stock'], 1)
        self.assertEqual(data['low_stock'], 1)
        self.assertEqual(data['out_of_stock'], 1)
        # Bosch stock is 8 (10 - 2 delivered; the cancelled COD order was restocked)
        # and cost was updated to 9999 => 8*9999 + 1*250 = 80242; retail = 8*1000 + 400 = 8400.
        self.assertEqual(data['stock_value'], '80242.00')
        self.assertEqual(data['retail_value'], '8400.00')
        # Slow movers: Bosch was sold recently; Report Low never sold; Report Out has no stock.
        self.assertEqual([m['sku'] for m in data['slow_movers']], ['RPT-LOW'])
        mover = data['slow_movers'][0]
        self.assertTrue(mover['never_sold'])
        self.assertEqual(mover['quantity'], 1)
        self.assertIsNone(mover['last_sold_at'])
        # Support and sales manager cannot read inventory health.
        self.assertEqual(self.client.get('/api/v1/crm/analytics/inventory-health/', **self.staff_headers[Role.SUPPORT]).status_code, 403)
        self.assertEqual(self.client.get('/api/v1/crm/analytics/inventory-health/', **self.staff_headers[Role.PRODUCT_MANAGER]).status_code, 403)
        self.assertEqual(self.client.get('/api/v1/crm/analytics/inventory-health/', **self.staff_headers[Role.ACCOUNTANT]).status_code, 200)
