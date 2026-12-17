from datetime import timedelta
from decimal import Decimal

from django.utils import timezone

from store.models import (
    Banner, Coupon, CustomerActivity, Order, Product, ProductReview, StorefrontSettings,
    WishlistItem,
)
from store.permissions import Role

from .base import BaseAPITestCase


class PublicCatalogPhase2Tests(BaseAPITestCase):
    def setUp(self):
        super().setUp()
        self.user = self.make_user(email='buyer@gmail.com')

    def test_product_detail_includes_reviews_and_no_cost_price(self):
        ProductReview.objects.create(
            product=self.product, user=self.user, rating=4, title='Solid', comment='Works well',
            is_approved=True,
        )
        res = self.client.get(f'/api/v1/products/{self.product.id}/')
        self.assertEqual(res.status_code, 200)
        self.assertNotIn('cost_price', res.data)
        self.assertNotIn('supplier', res.data)
        self.assertEqual(len(res.data['reviews']), 1)
        self.assertEqual(res.data['reviews'][0]['rating'], 4)
        self.assertTrue(res.data['reviews'][0]['user_name'])
        self.assertIn('available_stock', res.data)

    def test_reviews_get_and_create_updates_aggregate(self):
        url = f'/api/v1/products/{self.product.id}/reviews/'
        res = self.client.get(url)
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data['count'], 0)
        # Anonymous cannot create.
        res = self.client.post(url, {'rating': 5, 'title': 'Great', 'comment': 'Loved it'}, format='json')
        self.assertEqual(res.status_code, 401)
        # Authenticated create.
        res = self.client.post(url, {'rating': 4, 'title': 'Good', 'comment': 'Nice drill'}, format='json', **self.auth(self.user))
        self.assertEqual(res.status_code, 201, res.data)
        self.product.refresh_from_db()
        self.assertEqual(self.product.review_count, 1)
        self.assertEqual(str(self.product.rating), '4.0')
        # Second user.
        other = self.make_user(email='other@gmail.com')
        res = self.client.post(url, {'rating': 2, 'comment': 'Meh'}, format='json', **self.auth(other))
        self.assertEqual(res.status_code, 201, res.data)
        self.product.refresh_from_db()
        self.assertEqual(self.product.review_count, 2)
        self.assertEqual(str(self.product.rating), '3.0')
        # Update own review instead of creating a duplicate.
        res = self.client.post(url, {'rating': 5, 'comment': 'Changed my mind'}, format='json', **self.auth(other))
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(ProductReview.objects.filter(product=self.product, user=other).count(), 1)
        self.product.refresh_from_db()
        self.assertEqual(str(self.product.rating), '4.5')
        # Validation.
        res = self.client.post(url, {'rating': 9}, format='json', **self.auth(other))
        self.assertEqual(res.status_code, 400)
        # Listing returns all approved.
        res = self.client.get(url)
        self.assertEqual(res.data['count'], 2)
        # Unapproved reviews are hidden.
        ProductReview.objects.filter(product=self.product, user=other).update(is_approved=False)
        res = self.client.get(url)
        self.assertEqual(res.data['count'], 1)

    def test_product_filters_min_rating_and_child_category(self):
        child = self.category.__class__.objects.create(name='Power Tools', slug='power-tools', parent=self.category)
        child_product = self.new_product_helper('SKU-CHILD', 'Child Product', category=child, rating=Decimal('4.8'))
        res = self.client.get('/api/v1/products/', {'category': self.category.id})
        skus = {row['sku'] for row in res.data['results']}
        self.assertEqual(skus, {'BOS-1', 'SKU-CHILD'})
        res = self.client.get('/api/v1/products/', {'min_rating': '4.5'})
        self.assertEqual([row['sku'] for row in res.data['results']], ['SKU-CHILD'])
        res = self.client.get('/api/v1/products/', {'ordering': 'price'})
        self.assertEqual([row['sku'] for row in res.data['results']], ['SKU-CHILD', 'BOS-1'])
        self.assertEqual(child_product.category.parent_id, self.category.id)

    def new_product_helper(self, sku, name, category=None, rating=Decimal('0.0')):
        return Product.objects.create(
            sku=sku, name=name, price=Decimal('500.00'), cost_price=Decimal('200.00'),
            category=category or self.category, stock_quantity=4, rating=rating,
        )

    def test_categories_product_count_reflects_real_active_products(self):
        self.new_product_helper('SKU-ACT', 'Active', rating=Decimal('4.0'))
        self.new_product_helper('SKU-INACT', 'Inactive')
        Product.objects.filter(sku='SKU-INACT').update(is_active=False)
        child = self.category.__class__.objects.create(name='Cordless', slug='cordless', parent=self.category)
        self.new_product_helper('SKU-CH', 'Child active', category=child)
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        with CaptureQueriesContext(connection) as ctx:
            res = self.client.get('/api/v1/categories/')
        self.assertEqual(res.status_code, 200)
        self.assertLessEqual(len(ctx), 3, [q['sql'] for q in ctx])
        root = res.data[0]
        # BOS-1 + SKU-ACT are active in root (SKU-INACT inactive); child product not counted in root.
        self.assertEqual(root['product_count'], 2)
        child_data = root['children'][0]
        self.assertEqual(child_data['name'], 'Cordless')
        self.assertEqual(child_data['product_count'], 1)


class WishlistTests(BaseAPITestCase):
    def setUp(self):
        super().setUp()
        self.user = self.make_user(email='wish@gmail.com')

    def test_wishlist_requires_auth(self):
        self.assertEqual(self.client.get('/api/v1/wishlist/').status_code, 401)
        self.assertEqual(self.client.post('/api/v1/wishlist/', {'product_id': self.product.id}, format='json').status_code, 401)

    def test_wishlist_add_list_remove(self):
        headers = self.auth(self.user)
        res = self.client.post('/api/v1/wishlist/', {'product_id': self.product.id}, format='json', **headers)
        self.assertEqual(res.status_code, 201, res.data)
        self.assertEqual(res.data['product']['id'], self.product.id)
        self.assertNotIn('cost_price', res.data['product'])
        # Idempotent add.
        res = self.client.post('/api/v1/wishlist/', {'product_id': self.product.id}, format='json', **headers)
        self.assertEqual(res.status_code, 200)
        self.assertEqual(WishlistItem.objects.filter(user=self.user).count(), 1)
        # List.
        res = self.client.get('/api/v1/wishlist/', **headers)
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data['count'], 1)
        # Invalid product id.
        res = self.client.post('/api/v1/wishlist/', {'product_id': 'abc'}, format='json', **headers)
        self.assertEqual(res.status_code, 400)
        res = self.client.post('/api/v1/wishlist/', {'product_id': 999999}, format='json', **headers)
        self.assertEqual(res.status_code, 404)
        # Remove.
        res = self.client.delete(f'/api/v1/wishlist/item/{self.product.id}/', **headers)
        self.assertEqual(res.status_code, 204)
        res = self.client.delete(f'/api/v1/wishlist/item/{self.product.id}/', **headers)
        self.assertEqual(res.status_code, 404)


class CouponValidateTests(BaseAPITestCase):
    def setUp(self):
        super().setUp()
        self.user = self.make_user(email='coupon@gmail.com')
        self.coupon = Coupon.objects.create(
            code='SAVE10', discount_type=Coupon.DiscountType.PERCENT, discount_value=Decimal('10.00'),
            min_purchase=Decimal('500.00'), usage_limit=5,
        )

    def test_coupon_validate_requires_auth_and_cart(self):
        res = self.client.post('/api/v1/coupons/validate/', {'code': 'SAVE10'}, format='json')
        self.assertEqual(res.status_code, 401)
        headers = self.auth(self.user)
        res = self.client.post('/api/v1/coupons/validate/', {'code': 'SAVE10'}, format='json', **headers)
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res.data['error']['code'], 'EMPTY_CART')

    def test_valid_coupon_returns_discount_without_consuming(self):
        self.add_to_cart(self.user, self.product, 2)
        headers = self.auth(self.user)
        res = self.client.post('/api/v1/coupons/validate/', {'code': 'save10'}, format='json', **headers)
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(res.data['code'], 'SAVE10')
        self.assertEqual(res.data['discount_amount'], '200.00')
        self.assertEqual(res.data['subtotal'], '2000.00')
        self.coupon.refresh_from_db()
        self.assertEqual(self.coupon.used_count, 0)

    def test_invalid_and_expired_coupons_rejected(self):
        self.add_to_cart(self.user, self.product, 1)
        headers = self.auth(self.user)
        res = self.client.post('/api/v1/coupons/validate/', {'code': 'NOPE'}, format='json', **headers)
        self.assertEqual(res.status_code, 400)
        Coupon.objects.filter(pk=self.coupon.pk).update(expires_at=timezone.now() - timedelta(days=1))
        res = self.client.post('/api/v1/coupons/validate/', {'code': 'SAVE10'}, format='json', **headers)
        self.assertEqual(res.status_code, 400)
        # Below min purchase.
        Coupon.objects.filter(pk=self.coupon.pk).update(expires_at=None, min_purchase=Decimal('9999.00'))
        res = self.client.post('/api/v1/coupons/validate/', {'code': 'SAVE10'}, format='json', **headers)
        self.assertEqual(res.status_code, 400)


class StorefrontPublicTests(BaseAPITestCase):
    def setUp(self):
        super().setUp()
        site = StorefrontSettings.load()
        site.business_name = 'Smart Hardware Nepal'
        site.hero = {'title': 'Power tools for pros'}
        site.pages = {'about': 'About us content'}
        site.notification_templates = {'order_placed': {'subject': 'internal'}}
        site.email_settings = {'host': 'smtp.internal'}
        site.save()
        now = timezone.now()
        Banner.objects.create(title='Live Banner', is_active=True, sort_order=2)
        Banner.objects.create(title='First Banner', is_active=True, sort_order=1)
        Banner.objects.create(title='Inactive', is_active=False)
        Banner.objects.create(title='Expired', is_active=True, expires_at=now - timedelta(days=1))
        Banner.objects.create(title='Future', is_active=True, starts_at=now + timedelta(days=1))

    def test_public_storefront_exposes_content_not_internals(self):
        res = self.client.get('/api/v1/storefront/')
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(res.data['business_name'], 'Smart Hardware Nepal')
        self.assertEqual(res.data['hero']['title'], 'Power tools for pros')
        self.assertEqual(res.data['pages']['about'], 'About us content')
        self.assertNotIn('notification_templates', res.data)
        self.assertNotIn('email_settings', res.data)
        titles = [b['title'] for b in res.data['banners']]
        self.assertEqual(titles, ['First Banner', 'Live Banner'])
        self.assertIn('payment_methods', res.data)
        self.assertIn('tax_rate', res.data)


class OrderQuoteAndInvoiceTests(BaseAPITestCase):
    def setUp(self):
        super().setUp()
        self.user = self.make_user(email='quote@gmail.com')
        self.other = self.make_user(email='otherquote@gmail.com')

    def test_quote_requires_auth_and_valid_city(self):
        self.assertEqual(self.client.post('/api/v1/orders/quote/', {'city': 'Kathmandu'}, format='json').status_code, 401)
        headers = self.auth(self.user)
        res = self.client.post('/api/v1/orders/quote/', {}, format='json', **headers)
        self.assertEqual(res.status_code, 400)
        res = self.client.post('/api/v1/orders/quote/', {'city': 'Kathmandu'}, format='json', **headers)
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res.data['error']['code'], 'EMPTY_CART')

    def test_quote_matches_order_totals_without_side_effects(self):
        Coupon.objects.create(
            code='QUOTE10', discount_type=Coupon.DiscountType.PERCENT, discount_value=Decimal('10.00'),
        )
        self.add_to_cart(self.user, self.product, 2)
        headers = self.auth(self.user)
        res = self.client.post(
            '/api/v1/orders/quote/', {'city': 'Kathmandu', 'coupon_code': 'QUOTE10'}, format='json', **headers,
        )
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(res.data['subtotal'], '2000.00')
        self.assertEqual(res.data['discount_amount'], '200.00')
        self.assertEqual(res.data['delivery_fee'], '120.00')
        # Tax (13%) is charged on discounted goods only, not on the delivery fee.
        self.assertEqual(res.data['tax'], '234.00')
        self.assertEqual(res.data['total'], '2154.00')
        self.assertEqual(res.data['coupon_code'], 'QUOTE10')
        self.assertEqual(res.data['shipping']['zone'], 'Kathmandu Valley')
        self.assertFalse(res.data['shipping']['is_free'])
        # No order created, stock untouched, coupon not consumed, cart intact.
        self.assertEqual(Order.objects.count(), 0)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, 10)
        self.assertEqual(Coupon.objects.get(code='QUOTE10').used_count, 0)
        self.assertEqual(self.client.get('/api/v1/cart/', **headers).data['item_count'], 2)
        # shipping_address.city accepted too.
        res = self.client.post(
            '/api/v1/orders/quote/', {'shipping_address': {'city': 'Kathmandu'}}, format='json', **headers,
        )
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data['total'], '2380.00')
        # Unknown city falls back to default zone (still 200).
        res = self.client.post('/api/v1/orders/quote/', {'city': 'Nowhereville'}, format='json', **headers)
        self.assertEqual(res.status_code, 200)

    def test_customer_invoice_html_escapes_and_is_owner_only(self):
        self.add_to_cart(self.user, self.product, 1)
        res = self.place_order(self.user, 'cod', full_name='<script>alert(1)</script> Aarav')
        self.assertEqual(res.status_code, 201, res.data)
        order_id = res.data['id']
        order_number = res.data['order_number']
        headers = self.auth(self.user)
        res = self.client.get(f'/api/v1/orders/{order_id}/invoice/', **headers)
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res['Content-Type'].startswith('text/html'))
        html = res.content.decode()
        self.assertIn(order_number, html)
        self.assertNotIn('<script>alert(1)</script>', html)
        self.assertIn('&lt;script&gt;alert(1)&lt;/script&gt;', html)
        # Another customer gets 404.
        res = self.client.get(f'/api/v1/orders/{order_id}/invoice/', **self.auth(self.other))
        self.assertEqual(res.status_code, 404)
        res = self.client.get(f'/api/v1/orders/{order_id}/invoice/')
        self.assertEqual(res.status_code, 401)
