from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.cache import cache
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import RefreshToken

from store.models import Brand, Category, Product, StorefrontSettings, Supplier
from store.permissions import Role
from store.services import cart as cart_service
from store.services.inventory import get_default_warehouse
from store.shipping import ensure_default_zones

User = get_user_model()


class BaseAPITestCase(APITestCase):
    def setUp(self):
        cache.clear()
        ensure_default_zones()
        StorefrontSettings.load()
        self.warehouse = get_default_warehouse()
        self.category = Category.objects.create(name='Electrical', slug='electrical')
        self.brand = Brand.objects.create(name='Bosch', slug='bosch')
        self.supplier = Supplier.objects.create(
            name='Bosch Nepal', contact='Sales Team',
            email='sales@bosch.com.np', phone='01-4567890',
        )
        self.product = Product.objects.create(
            sku='BOS-1', name='Bosch Drill', price=Decimal('1000.00'),
            old_price=Decimal('1200.00'), cost_price=Decimal('700.00'),
            weight_kg=Decimal('1.00'), category=self.category, brand=self.brand,
            supplier=self.supplier, stock_quantity=10, low_stock_threshold=2,
            short_description='A corded drill',
        )
        self._user_counter = 0

    def make_user(self, email='customer@gmail.com', role=Role.CUSTOMER,
                  password='StrongPass!234', **kwargs):
        self._user_counter += 1
        username = kwargs.pop('username', f'user{self._user_counter}')
        return User.objects.create_user(
            username=username, email=email, password=password, role=role, **kwargs,
        )

    def auth(self, user):
        token = RefreshToken.for_user(user)
        return {'HTTP_AUTHORIZATION': f'Bearer {token.access_token}'}

    def shipping(self, **overrides):
        data = {
            'full_name': 'Aarav Sharma', 'phone': '9812345678',
            'address': 'Lazimpat', 'city': 'Kathmandu',
        }
        data.update(overrides)
        return data

    def add_to_cart(self, user, product=None, quantity=1):
        return cart_service.add_item(user, (product or self.product).id, quantity)

    def order_payload(self, method='cod', coupon_code=None, **shipping_overrides):
        payload = {'shipping_address': self.shipping(**shipping_overrides), 'payment_method': method}
        if coupon_code is not None:
            payload['coupon_code'] = coupon_code
        return payload

    def place_order(self, user, method='cod', coupon_code=None, **shipping_overrides):
        return self.client.post(
            '/api/v1/orders/', self.order_payload(method, coupon_code, **shipping_overrides),
            format='json', **self.auth(user),
        )
