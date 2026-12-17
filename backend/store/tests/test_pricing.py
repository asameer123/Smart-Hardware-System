from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.utils import timezone

from store.models import Coupon, Order, StorefrontSettings
from store.permissions import Role
from store.services.errors import ServiceError
from store.services.pricing import (
    calculate_totals, coupon_discount_for, get_tax_rate, money, resolve_coupon,
)

from .base import BaseAPITestCase


class TotalsCalculationTests(TestCase):
    def test_tax_applies_to_subtotal_plus_delivery(self):
        totals = calculate_totals(subtotal=Decimal('2000.00'), delivery_fee=Decimal('120.00'), tax_rate=Decimal('0.13'))
        self.assertEqual(totals['subtotal'], Decimal('2000.00'))
        self.assertEqual(totals['discount_amount'], Decimal('0.00'))
        self.assertEqual(totals['tax'], Decimal('260.00'))
        self.assertEqual(totals['total'], Decimal('2380.00'))

    def test_discount_reduces_taxable_amount(self):
        totals = calculate_totals(
            subtotal=Decimal('2000.00'), discount_amount=Decimal('200.00'),
            delivery_fee=Decimal('120.00'), tax_rate=Decimal('0.13'),
        )
        self.assertEqual(totals['tax'], Decimal('234.00'))
        self.assertEqual(totals['total'], Decimal('2154.00'))

    def test_discount_is_capped_at_subtotal(self):
        totals = calculate_totals(subtotal=Decimal('500.00'), discount_amount=Decimal('900.00'), tax_rate=Decimal('0.13'))
        self.assertEqual(totals['discount_amount'], Decimal('500.00'))
        self.assertEqual(totals['tax'], Decimal('0.00'))
        self.assertEqual(totals['total'], Decimal('0.00'))

    def test_rounding_half_up_to_paisa(self):
        self.assertEqual(money(Decimal('10.005')), Decimal('10.01'))
        totals = calculate_totals(subtotal=Decimal('999.99'), tax_rate=Decimal('0.13'))
        self.assertEqual(totals['tax'], Decimal('130.00'))
        self.assertEqual(totals['total'], Decimal('1129.99'))

    def test_tax_rate_comes_from_storefront_settings(self):
        settings_obj = StorefrontSettings.load()
        self.assertEqual(get_tax_rate(), Decimal('0.1300'))
        settings_obj.tax_rate = Decimal('0.10')
        settings_obj.save()
        self.assertEqual(get_tax_rate(), Decimal('0.10'))


class CouponTests(BaseAPITestCase):
    def make_coupon(self, **overrides):
        data = {
            'code': 'SAVE10', 'discount_type': Coupon.DiscountType.PERCENT,
            'discount_value': Decimal('10.00'),
        }
        data.update(overrides)
        return Coupon.objects.create(**data)

    def test_percent_coupon(self):
        coupon = self.make_coupon()
        self.assertEqual(coupon_discount_for(coupon, Decimal('1000.00')), Decimal('100.00'))

    def test_percent_coupon_respects_max_discount(self):
        coupon = self.make_coupon(max_discount=Decimal('150.00'))
        self.assertEqual(coupon_discount_for(coupon, Decimal('5000.00')), Decimal('150.00'))

    def test_fixed_coupon_cannot_exceed_subtotal(self):
        coupon = self.make_coupon(code='FLAT', discount_type=Coupon.DiscountType.FIXED, discount_value=Decimal('500.00'))
        self.assertEqual(coupon_discount_for(coupon, Decimal('300.00')), Decimal('300.00'))
        self.assertEqual(coupon_discount_for(coupon, Decimal('2000.00')), Decimal('500.00'))

    def test_resolve_coupon_is_case_insensitive_and_trimmed(self):
        self.make_coupon()
        coupon, discount = resolve_coupon('  save10 ', Decimal('1000.00'))
        self.assertEqual(coupon.code, 'SAVE10')
        self.assertEqual(discount, Decimal('100.00'))

    def test_unknown_coupon_raises(self):
        with self.assertRaisesMessage(ServiceError, 'Invalid coupon code'):
            resolve_coupon('NOPE', Decimal('1000.00'))

    def test_inactive_and_expired_and_future_coupons_rejected(self):
        inactive = self.make_coupon(code='OFF', is_active=False)
        with self.assertRaisesMessage(ServiceError, 'not active'):
            coupon_discount_for(inactive, Decimal('1000.00'))

        expired = self.make_coupon(code='OLD', expires_at=timezone.now() - timedelta(days=1))
        with self.assertRaisesMessage(ServiceError, 'expired'):
            coupon_discount_for(expired, Decimal('1000.00'))

        future = self.make_coupon(code='SOON', starts_at=timezone.now() + timedelta(days=1))
        with self.assertRaisesMessage(ServiceError, 'not active yet'):
            coupon_discount_for(future, Decimal('1000.00'))

    def test_min_purchase_usage_limit_and_per_user_limit(self):
        min_coupon = self.make_coupon(code='MIN', min_purchase=Decimal('1000.00'))
        with self.assertRaisesMessage(ServiceError, 'minimum purchase'):
            coupon_discount_for(min_coupon, Decimal('999.99'))

        capped = self.make_coupon(code='CAP', usage_limit=2, used_count=2)
        with self.assertRaisesMessage(ServiceError, 'usage limit'):
            coupon_discount_for(capped, Decimal('1000.00'))

        user = self.make_user(email='coupon.user@gmail.com')
        per_user = self.make_coupon(code='ONCE', per_user_limit=1)
        self.assertEqual(coupon_discount_for(per_user, Decimal('1000.00'), user), Decimal('100.00'))
        Order.objects.create(
            user=user, coupon=per_user, shipping_name='A', shipping_phone='9812345678',
            shipping_address='Kathmandu', shipping_city='Kathmandu', subtotal=Decimal('1000.00'),
        )
        with self.assertRaisesMessage(ServiceError, 'already used'):
            coupon_discount_for(per_user, Decimal('1000.00'), user)

    def test_cancelled_order_does_not_count_toward_per_user_limit(self):
        user = self.make_user(email='cancel.user@gmail.com')
        coupon = self.make_coupon(code='RETRY', per_user_limit=1)
        Order.objects.create(
            user=user, coupon=coupon, status=Order.Status.CANCELLED,
            shipping_name='A', shipping_phone='9812345678',
            shipping_address='Kathmandu', shipping_city='Kathmandu', subtotal=Decimal('1000.00'),
        )
        self.assertEqual(coupon_discount_for(coupon, Decimal('1000.00'), user), Decimal('100.00'))
