"""Server-authoritative pricing, discounts and tax.

The frontend never supplies prices or totals; everything is recomputed here
from database values and StorefrontSettings.
"""
from decimal import Decimal, ROUND_HALF_UP

from django.utils import timezone

from ..models import Coupon, Order, StorefrontSettings
from .errors import ServiceError

TWO_PLACES = Decimal('0.01')


def money(value) -> Decimal:
    return Decimal(value or 0).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def get_tax_rate() -> Decimal:
    return StorefrontSettings.load().tax_rate


def calculate_totals(*, subtotal, discount_amount=Decimal('0'), delivery_fee=Decimal('0'), tax_rate=None):
    """Return a consistent totals breakdown. Tax applies to the discounted subtotal."""
    subtotal = money(subtotal)
    discount_amount = min(money(discount_amount), subtotal)
    delivery_fee = money(delivery_fee)
    if tax_rate is None:
        tax_rate = get_tax_rate()
    tax_rate = Decimal(tax_rate)

    taxable = max(Decimal('0'), subtotal - discount_amount)
    tax = money(taxable * tax_rate)
    total = money(taxable + delivery_fee + tax)
    return {
        'subtotal': subtotal,
        'discount_amount': discount_amount,
        'delivery_fee': delivery_fee,
        'tax_rate': tax_rate,
        'tax': tax,
        'total': total,
    }


def coupon_discount_for(coupon: Coupon, subtotal, user=None) -> Decimal:
    """Validate a coupon against a subtotal and return the discount amount."""
    now = timezone.now()
    subtotal = money(subtotal)

    if not coupon.is_active:
        raise ServiceError('COUPON_INACTIVE', 'This coupon is not active.')
    if coupon.starts_at and now < coupon.starts_at:
        raise ServiceError('COUPON_NOT_STARTED', 'This coupon is not active yet.')
    if coupon.expires_at and now > coupon.expires_at:
        raise ServiceError('COUPON_EXPIRED', 'This coupon has expired.')
    if subtotal < coupon.min_purchase:
        raise ServiceError(
            'COUPON_MIN_PURCHASE',
            f'This coupon requires a minimum purchase of NPR {money(coupon.min_purchase)}.',
        )
    if coupon.usage_limit is not None and coupon.used_count >= coupon.usage_limit:
        raise ServiceError('COUPON_USAGE_LIMIT', 'This coupon has reached its usage limit.')
    if user is not None and coupon.per_user_limit is not None:
        used = Order.objects.filter(user=user, coupon=coupon).exclude(
            status=Order.Status.CANCELLED
        ).count()
        if used >= coupon.per_user_limit:
            raise ServiceError('COUPON_USER_LIMIT', 'You have already used this coupon.')

    if coupon.discount_type == Coupon.DiscountType.PERCENT:
        discount = subtotal * coupon.discount_value / Decimal('100')
        if coupon.max_discount is not None:
            discount = min(discount, coupon.max_discount)
    else:
        discount = coupon.discount_value

    return min(money(discount), subtotal)


def resolve_coupon(code, subtotal, user=None):
    """Look up a coupon by code and return (coupon, discount_amount)."""
    code = str(code or '').strip().upper()
    if not code:
        return None, Decimal('0.00')
    try:
        coupon = Coupon.objects.select_for_update().get(code__iexact=code)
    except Coupon.DoesNotExist:
        raise ServiceError('COUPON_NOT_FOUND', 'Invalid coupon code.')
    return coupon, coupon_discount_for(coupon, subtotal, user)
