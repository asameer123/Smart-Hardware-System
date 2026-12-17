"""Order lifecycle service.

- Prices, delivery, discounts and tax are recomputed server-side.
- Order items store a historical snapshot (name, sku, unit price).
- Stock is reserved on placement and committed on confirmation/COD.
- Status changes follow an explicit state machine and are audited.
"""
from datetime import timedelta
from decimal import Decimal

from django.db import transaction
from django.db.models import F
from django.utils import timezone

from ..models import (
    Coupon, Notification, Order, OrderItem, OrderNote, OrderStatusHistory,
    Payment, Product, StockReservation,
)
from ..shipping import calculate_shipping
from .cart import clear_cart, get_cart
from .errors import ServiceError
from .inventory import (
    commit_order_reservations, expire_reservations, get_default_warehouse,
    release_order_reservations,
)
from .pricing import calculate_totals, money, resolve_coupon

ORDER_PAYMENT_METHODS = {
    Order.PaymentMethod.COD: Payment.Method.COD,
    Order.PaymentMethod.BANK: Payment.Method.BANK,
    Order.PaymentMethod.EWALLET: Payment.Method.ESEWA,
    Order.PaymentMethod.KHALTI: Payment.Method.KHALTI,
    Order.PaymentMethod.ESEWA: Payment.Method.ESEWA,
}

ALLOWED_TRANSITIONS = {
    Order.Status.PENDING: {Order.Status.CONFIRMED, Order.Status.CANCELLED},
    Order.Status.CONFIRMED: {Order.Status.PACKED, Order.Status.CANCELLED},
    Order.Status.PACKED: {Order.Status.SHIPPED, Order.Status.CANCELLED},
    Order.Status.SHIPPED: {Order.Status.DELIVERED, Order.Status.RETURNED},
    Order.Status.DELIVERED: {Order.Status.RETURNED},
    Order.Status.RETURNED: {Order.Status.REFUNDED},
    Order.Status.CANCELLED: set(),
    Order.Status.REFUNDED: set(),
}


def add_status_history(order, status, user=None, note=''):
    return OrderStatusHistory.objects.create(
        order=order,
        status=status,
        note=note[:255],
        changed_by=user if getattr(user, 'is_authenticated', False) else None,
    )


def _notify(user, notification_type, message):
    Notification.objects.create(user=user, type=notification_type, message=message)


@transaction.atomic
def create_order(user, shipping_address, payment_method=Order.PaymentMethod.COD, coupon_code=None):
    """Create an order from the user's cart.

    Raises ServiceError for empty cart, bad payment method, coupon errors or
    insufficient stock. Returns the created Order.
    """
    if not isinstance(shipping_address, dict):
        raise ServiceError('INVALID_SHIPPING', 'Shipping address is required.')

    payment_method = str(payment_method or Order.PaymentMethod.COD).strip().lower()
    if payment_method not in ORDER_PAYMENT_METHODS:
        raise ServiceError('INVALID_PAYMENT_METHOD', 'Unsupported payment method.')

    # Respect the payment-method toggles managed in CRM settings.
    from . import payments as payments_service
    if not payments_service.is_method_enabled(payment_method):
        raise ServiceError('PAYMENT_METHOD_DISABLED', 'This payment method is currently unavailable.')

    cart = get_cart(user)
    items = cart.items or []
    if not items:
        raise ServiceError('EMPTY_CART', 'Your cart is empty.')

    expire_reservations()
    order_items = []
    subtotal = Decimal('0')
    total_weight = Decimal('0')

    for raw in items:
        try:
            product_id = int(raw.get('product_id'))
            quantity = int(raw.get('quantity', 0))
        except (AttributeError, TypeError, ValueError):
            raise ServiceError('INVALID_CART', 'Your cart contains an invalid item.')
        if quantity < 1:
            raise ServiceError('INVALID_CART', 'Your cart contains an invalid quantity.')

        try:
            product = Product.objects.select_for_update().get(pk=product_id)
        except Product.DoesNotExist:
            raise ServiceError('PRODUCT_NOT_FOUND', 'A product in your cart is no longer available.')
        if not product.is_active:
            raise ServiceError('PRODUCT_UNAVAILABLE', f'{product.name} is no longer available.')

        reserved = StockReservation.objects.filter(
            product=product, status=StockReservation.Status.ACTIVE,
        ).values_list('quantity', flat=True)
        available = product.stock_quantity - sum(reserved)
        if available < quantity:
            raise ServiceError(
                'INSUFFICIENT_STOCK',
                f'Insufficient stock for {product.name}. Available: {max(0, available)}.',
            )

        unit_price = product.selling_price
        line_total = money(unit_price * quantity)
        subtotal += line_total
        total_weight += product.weight_kg * quantity
        order_items.append({
            'product': product,
            'product_name': product.name,
            'product_sku': product.sku,
            'unit_price': unit_price,
            'unit_cost': product.cost_price,
            'quantity': quantity,
            'line_total': line_total,
        })

    city = str(shipping_address.get('city') or '').strip()
    if not city:
        raise ServiceError('INVALID_SHIPPING', 'Shipping city is required.', fields={'city': ['This field is required.']})
    full_name = str(shipping_address.get('full_name') or '').strip()
    phone = str(shipping_address.get('phone') or '').strip()
    address = str(shipping_address.get('address') or '').strip()
    if not full_name or not phone or not address:
        raise ServiceError(
            'INVALID_SHIPPING',
            'Full name, phone and address are required.',
            fields={
                k: ['This field is required.']
                for k, v in (('full_name', full_name), ('phone', phone), ('address', address)) if not v
            },
        )

    shipping_result = calculate_shipping(city, subtotal, total_weight)

    coupon = None
    discount = Decimal('0.00')
    if coupon_code:
        coupon, discount = resolve_coupon(coupon_code, subtotal, user)

    totals = calculate_totals(
        subtotal=subtotal,
        discount_amount=discount,
        delivery_fee=shipping_result['fee'],
    )

    order = Order.objects.create(
        user=user,
        status=Order.Status.PENDING,
        payment_status=Order.PaymentStatus.PENDING,
        subtotal=totals['subtotal'],
        discount_amount=totals['discount_amount'],
        delivery_fee=totals['delivery_fee'],
        tax_rate=totals['tax_rate'],
        coupon=coupon,
        payment_method=payment_method,
        shipping_name=full_name,
        shipping_phone=phone,
        shipping_address=address,
        shipping_city=city,
        shipping_landmark=str(shipping_address.get('landmark') or '').strip(),
        shipping_notes=str(shipping_address.get('notes') or '').strip(),
        shipping_zone=shipping_result['zone'],
    )
    # Order.save() computed tax/total; re-save is not needed.

    for item in order_items:
        OrderItem.objects.create(order=order, **item)
        StockReservation.objects.create(
            product=item['product'],
            warehouse=get_default_warehouse(),
            order=order,
            quantity=item['quantity'],
            expires_at=timezone.now() + timedelta(minutes=30),
        )

    add_status_history(order, Order.Status.PENDING, user, 'Order placed')

    Payment.objects.create(
        order=order,
        method=ORDER_PAYMENT_METHODS[payment_method],
        status=Payment.Status.PENDING,
        amount=order.total,
    )

    if coupon is not None:
        Coupon.objects.filter(pk=coupon.pk).update(used_count=F('used_count') + 1)

    # Cash on Delivery orders are confirmed immediately and stock is committed.
    if payment_method == Order.PaymentMethod.COD:
        commit_order_reservations(order)
        order.status = Order.Status.CONFIRMED
        order.save(update_fields=['status', 'updated_at'])
        add_status_history(order, Order.Status.CONFIRMED, user, 'Cash on Delivery order confirmed')

    clear_cart(user)
    _notify(
        user, Notification.Type.NEW_ORDER,
        f'Order #{order.order_number} placed successfully. Total: NPR {order.total}',
    )
    return order


@transaction.atomic
def quote_order(user, city, coupon_code=None):
    """Price the current cart without creating an order or reserving stock."""
    city = str(city or '').strip()
    if not city:
        raise ServiceError('INVALID_SHIPPING', 'Shipping city is required.')

    cart = get_cart(user)
    items = cart.items or []
    if not items:
        raise ServiceError('EMPTY_CART', 'Your cart is empty.')

    product_ids = []
    for raw in items:
        try:
            product_ids.append(int(raw.get('product_id')))
        except (AttributeError, TypeError, ValueError):
            raise ServiceError('INVALID_CART', 'Your cart contains an invalid item.')
    products = Product.objects.in_bulk(product_ids)

    subtotal = Decimal('0')
    total_weight = Decimal('0')
    for raw in items:
        product = products.get(int(raw.get('product_id')))
        if not product or not product.is_active:
            raise ServiceError('PRODUCT_UNAVAILABLE', 'A product in your cart is no longer available.')
        quantity = int(raw.get('quantity', 0))
        if quantity < 1:
            raise ServiceError('INVALID_CART', 'Your cart contains an invalid quantity.')
        subtotal += money(product.selling_price * quantity)
        total_weight += product.weight_kg * quantity

    shipping_result = calculate_shipping(city, subtotal, total_weight)
    coupon = None
    discount = Decimal('0.00')
    if coupon_code:
        coupon, discount = resolve_coupon(coupon_code, subtotal, user)

    totals = calculate_totals(
        subtotal=subtotal, discount_amount=discount, delivery_fee=shipping_result['fee'],
    )
    return {
        'subtotal': totals['subtotal'],
        'discount_amount': totals['discount_amount'],
        'delivery_fee': totals['delivery_fee'],
        'tax_rate': totals['tax_rate'],
        'tax': totals['tax'],
        'total': totals['total'],
        'coupon_code': coupon.code if coupon else None,
        'shipping': {
            'zone': shipping_result['zone'].name,
            'fee': money(shipping_result['fee']),
            'is_free': shipping_result['is_free'],
            'estimated_days': shipping_result['estimated_days'],
        },
    }


@transaction.atomic
def transition_order(order, new_status, user=None, note=''):
    """Move an order through the allowed state machine."""
    order = Order.objects.select_for_update().get(pk=order.pk)
    new_status = str(new_status or '').strip().lower()
    allowed = ALLOWED_TRANSITIONS.get(order.status, set())
    if new_status not in allowed:
        raise ServiceError(
            'INVALID_STATUS',
            f'Cannot change order status from {order.status} to {new_status or "unknown"}.',
        )

    if new_status == Order.Status.CONFIRMED:
        commit_order_reservations(order)
    elif new_status == Order.Status.CANCELLED:
        release_order_reservations(order)
        Payment.objects.filter(
            order=order, status__in=[Payment.Status.PENDING, Payment.Status.INITIATED],
        ).update(status=Payment.Status.CANCELLED, updated_at=timezone.now())
        if order.coupon_id:
            Coupon.objects.filter(pk=order.coupon_id, used_count__gt=0).update(used_count=F('used_count') - 1)
        if order.payment_status == Order.PaymentStatus.PENDING:
            order.payment_status = Order.PaymentStatus.CANCELLED
    elif new_status == Order.Status.DELIVERED and order.payment_method == Order.PaymentMethod.COD:
        order.payment_status = Order.PaymentStatus.PAID
        Payment.objects.filter(order=order, method=Payment.Method.COD).update(
            status=Payment.Status.SUCCESS, paid_at=timezone.now(), updated_at=timezone.now(),
        )
    elif new_status == Order.Status.REFUNDED:
        order.payment_status = Order.PaymentStatus.REFUNDED

    order.status = new_status
    order.save(update_fields=['status', 'payment_status', 'updated_at'])
    add_status_history(order, new_status, user, note)
    _notify(order.user, Notification.Type.STATUS_CHANGE, f'Order #{order.order_number} is now {new_status}.')
    return order


def cancel_order(order, user=None, note=''):
    return transition_order(order, Order.Status.CANCELLED, user=user, note=note or 'Order cancelled')


def add_order_note(order, author, body):
    body = str(body or '').strip()
    if not body:
        raise ServiceError('INVALID_NOTE', 'Note cannot be empty.')
    return OrderNote.objects.create(order=order, author=author, body=body)
