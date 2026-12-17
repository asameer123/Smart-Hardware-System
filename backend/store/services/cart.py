"""Cart service. Prices and stock are always resolved from the database."""
from decimal import Decimal

from django.db import transaction

from ..models import Cart, Product
from .errors import ServiceError
from .inventory import available_stock, expire_reservations
from .pricing import money

MAX_LINE_QUANTITY = 99


def get_cart(user) -> Cart:
    cart, _ = Cart.objects.get_or_create(user=user)
    return cart


def _locked_cart(user) -> Cart:
    cart, _ = Cart.objects.get_or_create(user=user)
    return Cart.objects.select_for_update().get(pk=cart.pk)


def _clean_items(cart):
    """Drop malformed entries and entries whose product no longer exists/is active."""
    items = []
    for raw in cart.items or []:
        if not isinstance(raw, dict):
            continue
        try:
            product_id = int(raw.get('product_id'))
            quantity = int(raw.get('quantity', 0))
        except (TypeError, ValueError):
            continue
        if product_id > 0 and quantity > 0:
            items.append({'product_id': product_id, 'quantity': quantity})
    return items


def recalculate(cart: Cart) -> Cart:
    """Recompute subtotal/item_count from current product selling prices."""
    items = _clean_items(cart)
    product_ids = [item['product_id'] for item in items]
    products = Product.objects.in_bulk(product_ids)
    valid_items = []
    subtotal = Decimal('0')
    count = 0
    for item in items:
        product = products.get(item['product_id'])
        if not product or not product.is_active:
            continue
        valid_items.append(item)
        subtotal += product.selling_price * item['quantity']
        count += item['quantity']
    cart.items = valid_items
    cart.subtotal = money(subtotal)
    cart.item_count = count
    cart.save(update_fields=['items', 'subtotal', 'item_count', 'updated_at'])
    return cart


def _parse_integer(quantity) -> int:
    """Strictly parse a whole number: no booleans, no fractional floats, no '1.5'."""
    if isinstance(quantity, bool):
        raise ServiceError('INVALID_QUANTITY', 'Quantity must be a whole number.')
    if isinstance(quantity, float):
        if not quantity.is_integer():
            raise ServiceError('INVALID_QUANTITY', 'Quantity must be a whole number.')
        return int(quantity)
    if isinstance(quantity, str):
        stripped = quantity.strip()
        if not stripped.isdigit():
            raise ServiceError('INVALID_QUANTITY', 'Quantity must be a whole number.')
        return int(stripped)
    try:
        return int(quantity)
    except (TypeError, ValueError):
        raise ServiceError('INVALID_QUANTITY', 'Quantity must be a whole number.')


def _parse_quantity(quantity) -> int:
    value = _parse_integer(quantity)
    if value < 1:
        raise ServiceError('INVALID_QUANTITY', 'Quantity must be at least 1.')
    return value


def add_item(user, product_id, quantity=1) -> Cart:
    quantity = _parse_quantity(quantity)
    expire_reservations()
    with transaction.atomic():
        cart = _locked_cart(user)
        try:
            product = Product.objects.get(pk=product_id, is_active=True)
        except (Product.DoesNotExist, ValueError, TypeError):
            raise ServiceError('PRODUCT_NOT_FOUND', 'Product not found.', status_code=404)

        items = _clean_items(cart)
        existing = next((i for i in items if i['product_id'] == product.id), None)
        new_quantity = (existing['quantity'] if existing else 0) + quantity
        if new_quantity > MAX_LINE_QUANTITY:
            raise ServiceError('INVALID_QUANTITY', f'You can order at most {MAX_LINE_QUANTITY} units of one item.')

        available = available_stock(product)
        if available < new_quantity:
            message = f'Insufficient stock for {product.name}. Available: {available}.'
            raise ServiceError('INSUFFICIENT_STOCK', message)

        if existing:
            existing['quantity'] = new_quantity
        else:
            items.append({'product_id': product.id, 'quantity': new_quantity})

        cart.items = items
        return recalculate(cart)


def update_item(user, product_id, quantity) -> Cart:
    try:
        product_id = int(product_id)
    except (TypeError, ValueError):
        raise ServiceError('ITEM_NOT_FOUND', 'Item not in cart.', status_code=404)
    quantity = _parse_integer(quantity)
    expire_reservations()
    with transaction.atomic():
        cart = _locked_cart(user)
        items = _clean_items(cart)
        existing = next((i for i in items if i['product_id'] == product_id), None)
        if not existing:
            raise ServiceError('ITEM_NOT_FOUND', 'Item not in cart.', status_code=404)

        if quantity < 1:
            items = [i for i in items if i['product_id'] != product_id]
        else:
            if quantity > MAX_LINE_QUANTITY:
                raise ServiceError('INVALID_QUANTITY', f'You can order at most {MAX_LINE_QUANTITY} units of one item.')
            try:
                product = Product.objects.get(pk=product_id, is_active=True)
            except Product.DoesNotExist:
                raise ServiceError('PRODUCT_NOT_FOUND', 'Product not found.', status_code=404)
            available = available_stock(product)
            if available < quantity:
                raise ServiceError(
                    'INSUFFICIENT_STOCK',
                    f'Insufficient stock for {product.name}. Available: {available}.',
                )
            existing['quantity'] = quantity

        cart.items = items
        return recalculate(cart)


def remove_item(user, product_id) -> Cart:
    try:
        product_id = int(product_id)
    except (TypeError, ValueError):
        raise ServiceError('ITEM_NOT_FOUND', 'Item not in cart.', status_code=404)
    with transaction.atomic():
        cart = _locked_cart(user)
        items = _clean_items(cart)
        if not any(i['product_id'] == product_id for i in items):
            raise ServiceError('ITEM_NOT_FOUND', 'Item not in cart.', status_code=404)
        cart.items = [i for i in items if i['product_id'] != product_id]
        return recalculate(cart)


def clear_cart(user) -> Cart:
    with transaction.atomic():
        cart = _locked_cart(user)
        cart.items = []
        cart.subtotal = Decimal('0.00')
        cart.item_count = 0
        cart.save(update_fields=['items', 'subtotal', 'item_count', 'updated_at'])
        return cart
