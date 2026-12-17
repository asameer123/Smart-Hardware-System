from decimal import Decimal
from types import SimpleNamespace

from django.contrib.auth.models import AnonymousUser
from django.test import TestCase

from smart_hardware.settings import database_from_url
from store.models import Order, ProductCardSettings, StorefrontSettings, default_card_config
from store.permissions import HasCRMRole, IsCRMStaff, IsOwnerOrReadOnly, Role
from store.services.errors import ServiceError
from store.services.product_cards import resolve_card_config, validate_card_config

from .base import BaseAPITestCase


class ProductModelTests(BaseAPITestCase):
    def test_selling_price_and_discount_percent(self):
        self.assertEqual(self.product.selling_price, Decimal('1000.00'))
        self.assertEqual(self.product.discount_percent, 17)
        self.product.discount_price = Decimal('800.00')
        self.assertEqual(self.product.selling_price, Decimal('800.00'))
        # A discount_price above the base price is ignored.
        self.product.discount_price = Decimal('1500.00')
        self.assertEqual(self.product.selling_price, Decimal('1000.00'))

    def test_discount_percent_none_without_old_price(self):
        self.product.old_price = None
        self.assertIsNone(self.product.discount_percent)
        self.product.old_price = Decimal('900.00')
        self.assertIsNone(self.product.discount_percent)

    def test_stock_status_thresholds(self):
        self.product.stock_quantity = 10
        self.assertEqual(self.product.stock_status, 'in_stock')
        self.product.stock_quantity = 2  # == low_stock_threshold
        self.assertEqual(self.product.stock_status, 'low_stock')
        self.product.stock_quantity = 0
        self.assertEqual(self.product.stock_status, 'out_of_stock')

    def test_user_role_defaults_and_staff_flag(self):
        from django.contrib.auth import get_user_model
        User = get_user_model()
        plain = User.objects.create_user(username='p', email='p@gmail.com', password='StrongPass!234')
        self.assertEqual(plain.role, Role.CUSTOMER)
        self.assertFalse(plain.is_crm_staff)
        staff = User.objects.create_user(
            username='s', email='s@gmail.com', password='StrongPass!234', role=Role.INVENTORY_MANAGER,
        )
        self.assertTrue(staff.is_crm_staff)

    def test_role_choices_cover_all_required_roles(self):
        values = {value for value, _ in Role.CHOICES}
        self.assertEqual(values, {
            'customer', 'owner', 'store_admin', 'store_manager', 'product_manager',
            'inventory_manager', 'sales_manager', 'accountant', 'support',
        })

    def test_order_calculate_totals_on_save(self):
        user = self.make_user()
        order = Order.objects.create(
            user=user, shipping_name='A', shipping_phone='9812345678',
            shipping_address='Kathmandu', shipping_city='Kathmandu',
            subtotal=Decimal('1000.00'), discount_amount=Decimal('100.00'),
            delivery_fee=Decimal('100.00'), tax_rate=Decimal('0.13'),
        )
        self.assertEqual(order.tax, Decimal('117.00'))
        self.assertEqual(order.total, Decimal('1117.00'))


class PermissionClassTests(TestCase):
    def request(self, user):
        return SimpleNamespace(user=user)

    def test_is_crm_staff(self):
        perm = IsCRMStaff()
        customer = SimpleNamespace(is_authenticated=True, is_active=True, is_superuser=False, role=Role.CUSTOMER)
        self.assertFalse(perm.has_permission(self.request(customer), None))
        self.assertFalse(perm.has_permission(self.request(AnonymousUser()), None))
        inactive = SimpleNamespace(is_authenticated=True, is_active=False, is_superuser=False, role=Role.OWNER)
        self.assertFalse(perm.has_permission(self.request(inactive), None))
        for role in Role.STAFF_ROLES:
            staff = SimpleNamespace(is_authenticated=True, is_active=True, is_superuser=False, role=role)
            self.assertTrue(perm.has_permission(self.request(staff), None), role)
        superuser = SimpleNamespace(is_authenticated=True, is_active=True, is_superuser=True, role=Role.CUSTOMER)
        self.assertTrue(perm.has_permission(self.request(superuser), None))

    def test_has_crm_role(self):
        perm = HasCRMRole()
        view = SimpleNamespace(allowed_roles=[Role.SALES_MANAGER, Role.STORE_ADMIN])

        def allowed(role, superuser=False, is_active=True):
            user = SimpleNamespace(is_authenticated=True, is_active=is_active, is_superuser=superuser, role=role)
            return perm.has_permission(self.request(user), view)

        self.assertTrue(allowed(Role.SALES_MANAGER))
        self.assertTrue(allowed(Role.STORE_ADMIN))
        self.assertFalse(allowed(Role.SUPPORT))
        self.assertFalse(allowed(Role.CUSTOMER))
        self.assertTrue(allowed(Role.CUSTOMER, superuser=True))
        self.assertTrue(allowed(Role.OWNER))
        self.assertFalse(allowed(Role.SALES_MANAGER, is_active=False))
        self.assertFalse(perm.has_permission(self.request(AnonymousUser()), view))
        self.assertFalse(perm.has_permission(self.request(AnonymousUser()), SimpleNamespace()))

    def test_is_owner_or_read_only(self):
        perm = IsOwnerOrReadOnly()
        obj = SimpleNamespace(user_id=7)
        owner = SimpleNamespace(is_authenticated=True, id=7, is_superuser=False, role=Role.CUSTOMER)
        other = SimpleNamespace(is_authenticated=True, id=8, is_superuser=False, role=Role.CUSTOMER)
        staff = SimpleNamespace(is_authenticated=True, id=9, is_superuser=False, role=Role.SUPPORT)
        self.assertTrue(perm.has_object_permission(SimpleNamespace(method='GET', user=other), None, obj))
        self.assertTrue(perm.has_object_permission(SimpleNamespace(method='PATCH', user=owner), None, obj))
        self.assertFalse(perm.has_object_permission(SimpleNamespace(method='PATCH', user=other), None, obj))
        self.assertTrue(perm.has_object_permission(SimpleNamespace(method='PATCH', user=staff), None, obj))
        self.assertFalse(perm.has_object_permission(SimpleNamespace(method='PATCH', user=AnonymousUser()), None, obj))


class ProductCardConfigTests(BaseAPITestCase):
    def test_default_config_is_valid(self):
        config = validate_card_config(None)
        self.assertEqual(config, default_card_config())
        self.assertEqual(validate_card_config({}), default_card_config())

    def test_partial_override_is_merged(self):
        config = validate_card_config({'border_radius': 8, 'show_sku': False, 'button_style': 'outline'})
        self.assertEqual(config['border_radius'], 8)
        self.assertFalse(config['show_sku'])
        self.assertEqual(config['button_style'], 'outline')
        self.assertEqual(config['show_price'], True)

    def test_invalid_configs_are_rejected(self):
        cases = [
            'not-a-dict',
            {'unknown_key': 1},
            {'show_price': 'yes'},
            {'border_radius': True},
            {'border_radius': 100},
            {'image_ratio': '7:3'},
            {'background_color': 'red'},
            {'background_color': '#FFF'},
            {'add_to_cart_text': 'x' * 41},
        ]
        for bad in cases:
            with self.assertRaises(ServiceError, msg=str(bad)) as ctx:
                validate_card_config(bad)
            self.assertEqual(ctx.exception.code, 'INVALID_CARD_CONFIG')

    def test_resolution_order_default_preset_override_then_product_settings(self):
        ProductCardSettings.objects.create(
            product=None, is_default=True, config={'border_radius': 4, 'show_sku': False},
        )
        self.assertEqual(resolve_card_config()['border_radius'], 4)
        self.assertFalse(resolve_card_config()['show_sku'])

        self.product.card_override = {'show_sku': True, 'border_radius': 8, 'bogus': 1}
        self.product.save()
        resolved = resolve_card_config(self.product)
        self.assertTrue(resolved['show_sku'])
        self.assertEqual(resolved['border_radius'], 8)
        self.assertNotIn('bogus', resolved)

        card = ProductCardSettings.objects.create(
            product=self.product, config={'border_radius': 12}, is_published=True,
        )
        self.assertEqual(resolve_card_config(self.product)['border_radius'], 12)
        card.is_published = False
        card.save()
        self.assertEqual(resolve_card_config(self.product)['border_radius'], 8)

    def test_storefront_settings_is_singleton(self):
        first = StorefrontSettings.load()
        second = StorefrontSettings.load()
        self.assertEqual(first.pk, 1)
        self.assertEqual(second.pk, first.pk)
        self.assertEqual(StorefrontSettings.objects.count(), 1)
        self.assertEqual(first.currency, 'NPR')


class DatabaseUrlTests(TestCase):
    def test_sqlite_urls(self):
        default = database_from_url('')
        self.assertEqual(default['ENGINE'], 'django.db.backends.sqlite3')
        self.assertTrue(default['NAME'].endswith('db.sqlite3'))
        self.assertEqual(database_from_url('sqlite:///:memory:'), {
            'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:',
        })
        self.assertTrue(database_from_url('sqlite:///db.sqlite3')['NAME'].endswith('backend/db.sqlite3'))

    def test_postgres_url_with_encoded_credentials(self):
        config = database_from_url('postgres://store%40app:p%40ss%3Aword@db.example.com:5432/smart_hardware')
        self.assertEqual(config['ENGINE'], 'django.db.backends.postgresql')
        self.assertEqual(config['NAME'], 'smart_hardware')
        self.assertEqual(config['USER'], 'store@app')
        self.assertEqual(config['PASSWORD'], 'p@ss:word')
        self.assertEqual(config['HOST'], 'db.example.com')
        self.assertEqual(config['PORT'], '5432')

    def test_unsupported_scheme_raises(self):
        with self.assertRaises(ValueError):
            database_from_url('mysql://root:pass@localhost/store')
