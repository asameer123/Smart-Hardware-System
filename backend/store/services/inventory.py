"""Inventory service.

Semantics:
- Product.stock_quantity = physical on-hand stock.
- Available stock = stock_quantity - active (non-expired) reservations.
- Placing an order reserves stock; confirming/paying commits the reservation and
  decrements physical stock (writing a StockMovement ledger entry).
- Failed/expired/cancelled orders release reservations without touching stock.
- Adjustments/restocks always go through adjust_stock() so every change is logged.
"""
from datetime import timedelta

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from ..models import Product, StockMovement, StockReservation, Warehouse
from .errors import ServiceError


def get_default_warehouse() -> Warehouse:
    warehouse, _ = Warehouse.objects.get_or_create(
        code='MAIN',
        defaults={'name': 'Main Warehouse', 'city': 'Kathmandu'},
    )
    return warehouse


def expire_reservations(now=None) -> int:
    """Mark overdue active reservations as expired. Call periodically / before reads."""
    now = now or timezone.now()
    return StockReservation.objects.filter(
        status=StockReservation.Status.ACTIVE,
        expires_at__isnull=False,
        expires_at__lte=now,
    ).update(status=StockReservation.Status.EXPIRED, updated_at=now)


def active_reserved_quantity(product) -> int:
    expire_reservations()
    total = StockReservation.objects.filter(
        product=product,
        status=StockReservation.Status.ACTIVE,
    ).aggregate(total=Sum('quantity'))['total']
    return total or 0


def available_stock(product) -> int:
    return max(0, product.stock_quantity - active_reserved_quantity(product))


def reserve_stock(product, quantity, order=None, ttl_minutes=30, warehouse=None) -> StockReservation:
    """Reserve ``quantity`` units for an order. Locks the product row."""
    if quantity < 1:
        raise ServiceError('INVALID_QUANTITY', 'Quantity must be at least 1.')
    expire_reservations()
    with transaction.atomic():
        locked = Product.objects.select_for_update().get(pk=product.pk)
        reserved = StockReservation.objects.filter(
            product=locked, status=StockReservation.Status.ACTIVE,
        ).aggregate(total=Sum('quantity'))['total'] or 0
        available = locked.stock_quantity - reserved
        if available < quantity:
            raise ServiceError(
                'INSUFFICIENT_STOCK',
                f'Insufficient stock for {locked.name}. Available: {max(0, available)}.',
            )
        return StockReservation.objects.create(
            product=locked,
            warehouse=warehouse or get_default_warehouse(),
            order=order,
            quantity=quantity,
            expires_at=timezone.now() + timedelta(minutes=ttl_minutes) if ttl_minutes else None,
        )


def commit_reservation(reservation: StockReservation) -> None:
    """Turn an active reservation into a physical stock decrement."""
    with transaction.atomic():
        reservation = StockReservation.objects.select_for_update().get(pk=reservation.pk)
        if reservation.status != StockReservation.Status.ACTIVE:
            return
        product = Product.objects.select_for_update().get(pk=reservation.product_id)
        if product.stock_quantity < reservation.quantity:
            raise ServiceError(
                'INSUFFICIENT_STOCK',
                f'Insufficient stock for {product.name}.',
            )
        product.stock_quantity -= reservation.quantity
        product.save(update_fields=['stock_quantity', 'updated_at'])
        StockMovement.objects.create(
            product=product,
            warehouse=reservation.warehouse or get_default_warehouse(),
            movement_type=StockMovement.Type.OUTGOING,
            quantity=-reservation.quantity,
            reference=f'ORDER:{reservation.order.order_number}' if reservation.order_id else '',
        )
        reservation.status = StockReservation.Status.COMMITTED
        reservation.save(update_fields=['status', 'updated_at'])


def commit_order_reservations(order) -> None:
    for reservation in order.reservations.filter(status=StockReservation.Status.ACTIVE):
        commit_reservation(reservation)


def release_reservation(reservation: StockReservation) -> None:
    """Release an active reservation; restore stock for a committed one."""
    with transaction.atomic():
        reservation = StockReservation.objects.select_for_update().get(pk=reservation.pk)
        if reservation.status == StockReservation.Status.ACTIVE:
            reservation.status = StockReservation.Status.RELEASED
            reservation.save(update_fields=['status', 'updated_at'])
        elif reservation.status == StockReservation.Status.COMMITTED:
            product = Product.objects.select_for_update().get(pk=reservation.product_id)
            product.stock_quantity += reservation.quantity
            product.save(update_fields=['stock_quantity', 'updated_at'])
            StockMovement.objects.create(
                product=product,
                warehouse=reservation.warehouse or get_default_warehouse(),
                movement_type=StockMovement.Type.RETURN,
                quantity=reservation.quantity,
                reference=f'ORDER:{reservation.order.order_number}' if reservation.order_id else '',
                note='Stock restored after order cancellation',
            )
            reservation.status = StockReservation.Status.RELEASED
            reservation.save(update_fields=['status', 'updated_at'])


def release_order_reservations(order) -> None:
    for reservation in order.reservations.filter(
        status__in=[StockReservation.Status.ACTIVE, StockReservation.Status.COMMITTED]
    ):
        release_reservation(reservation)


def complete_transfer(transfer, user=None):
    """Move stock between warehouses in the ledger.

    Product.stock_quantity is the global on-hand quantity; a completed transfer
    writes a paired ``transfer_out`` / ``transfer_in`` movement per item.
    """
    from ..models import StockTransfer, StockTransferItem

    with transaction.atomic():
        transfer = StockTransfer.objects.select_for_update().get(pk=transfer.pk)
        if transfer.status != StockTransfer.Status.PENDING:
            raise ServiceError('INVALID_STATUS', 'Only pending transfers can be completed.')
        if transfer.from_warehouse_id == transfer.to_warehouse_id:
            raise ServiceError('INVALID_TRANSFER', 'Source and destination warehouses must differ.')
        items = list(StockTransferItem.objects.filter(transfer=transfer))
        if not items:
            raise ServiceError('INVALID_TRANSFER', 'Transfer has no items.')
        for item in items:
            if item.quantity < 1:
                raise ServiceError('INVALID_QUANTITY', 'Transfer quantity must be at least 1.')
            StockMovement.objects.create(
                product=item.product, warehouse=transfer.from_warehouse,
                movement_type=StockMovement.Type.TRANSFER_OUT, quantity=-item.quantity,
                reference=f'TRANSFER:{transfer.pk}', note=transfer.note,
                performed_by=user if getattr(user, 'is_authenticated', False) else None,
            )
            StockMovement.objects.create(
                product=item.product, warehouse=transfer.to_warehouse,
                movement_type=StockMovement.Type.TRANSFER_IN, quantity=item.quantity,
                reference=f'TRANSFER:{transfer.pk}', note=transfer.note,
                performed_by=user if getattr(user, 'is_authenticated', False) else None,
            )
        transfer.status = StockTransfer.Status.COMPLETED
        transfer.save(update_fields=['status', 'updated_at'])
        return transfer


def cancel_transfer(transfer):
    from ..models import StockTransfer
    with transaction.atomic():
        transfer = StockTransfer.objects.select_for_update().get(pk=transfer.pk)
        if transfer.status != StockTransfer.Status.PENDING:
            raise ServiceError('INVALID_STATUS', 'Only pending transfers can be cancelled.')
        transfer.status = StockTransfer.Status.CANCELLED
        transfer.save(update_fields=['status', 'updated_at'])
        return transfer


def adjust_stock(product_id, delta, movement_type=StockMovement.Type.ADJUSTMENT, user=None,
                 note='', reference='', warehouse=None) -> StockMovement:
    """Apply a signed stock change and write the ledger entry atomically."""
    if delta == 0:
        raise ServiceError('INVALID_QUANTITY', 'Stock change cannot be zero.')
    with transaction.atomic():
        product = Product.objects.select_for_update().get(pk=product_id)
        new_quantity = product.stock_quantity + int(delta)
        if new_quantity < 0:
            raise ServiceError(
                'INSUFFICIENT_STOCK',
                f'Stock for {product.name} cannot go below zero.',
            )
        product.stock_quantity = new_quantity
        product.save(update_fields=['stock_quantity', 'updated_at'])
        return StockMovement.objects.create(
            product=product,
            warehouse=warehouse or get_default_warehouse(),
            movement_type=movement_type,
            quantity=int(delta),
            reference=reference,
            note=note,
            performed_by=user if getattr(user, 'is_authenticated', False) else None,
        )
