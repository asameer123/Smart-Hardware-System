from datetime import timedelta
from decimal import Decimal

from django.utils import timezone

from store.models import Order, StockMovement, StockReservation
from store.services import inventory
from store.services.errors import ServiceError

from .base import BaseAPITestCase


class InventoryServiceTests(BaseAPITestCase):
    def make_order(self, user):
        return Order.objects.create(
            user=user, shipping_name='A', shipping_phone='9812345678',
            shipping_address='Kathmandu', shipping_city='Kathmandu',
        )

    def test_reservation_reduces_available_not_physical_stock(self):
        reservation = inventory.reserve_stock(self.product, 4)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, 10)
        self.assertEqual(inventory.active_reserved_quantity(self.product), 4)
        self.assertEqual(inventory.available_stock(self.product), 6)
        self.assertEqual(reservation.status, StockReservation.Status.ACTIVE)
        self.assertEqual(reservation.warehouse, self.warehouse)

    def test_cannot_reserve_more_than_available(self):
        inventory.reserve_stock(self.product, 6)
        with self.assertRaisesMessage(ServiceError, 'Insufficient stock'):
            inventory.reserve_stock(self.product, 5)
        self.assertEqual(inventory.active_reserved_quantity(self.product), 6)

    def test_reserve_rejects_invalid_quantity(self):
        with self.assertRaises(ServiceError):
            inventory.reserve_stock(self.product, 0)

    def test_commit_decrements_physical_stock_and_writes_ledger(self):
        user = self.make_user()
        order = self.make_order(user)
        reservation = inventory.reserve_stock(self.product, 4, order=order)
        inventory.commit_reservation(reservation)

        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, 6)
        self.assertEqual(inventory.active_reserved_quantity(self.product), 0)
        reservation.refresh_from_db()
        self.assertEqual(reservation.status, StockReservation.Status.COMMITTED)
        movement = StockMovement.objects.get(product=self.product)
        self.assertEqual(movement.movement_type, StockMovement.Type.OUTGOING)
        self.assertEqual(movement.quantity, -4)
        self.assertEqual(movement.reference, f'ORDER:{order.order_number}')

    def test_commit_is_idempotent(self):
        reservation = inventory.reserve_stock(self.product, 3)
        inventory.commit_reservation(reservation)
        inventory.commit_reservation(reservation)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, 7)
        self.assertEqual(StockMovement.objects.filter(product=self.product).count(), 1)

    def test_release_active_reservation_keeps_stock(self):
        reservation = inventory.reserve_stock(self.product, 4)
        inventory.release_reservation(reservation)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, 10)
        self.assertEqual(inventory.available_stock(self.product), 10)
        reservation.refresh_from_db()
        self.assertEqual(reservation.status, StockReservation.Status.RELEASED)

    def test_release_committed_reservation_restores_stock(self):
        user = self.make_user()
        order = self.make_order(user)
        reservation = inventory.reserve_stock(self.product, 4, order=order)
        inventory.commit_reservation(reservation)
        inventory.release_reservation(reservation)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, 10)
        movement = StockMovement.objects.filter(
            product=self.product, movement_type=StockMovement.Type.RETURN,
        ).get()
        self.assertEqual(movement.quantity, 4)

    def test_expired_reservations_free_availability(self):
        reservation = inventory.reserve_stock(self.product, 10)
        self.assertEqual(inventory.available_stock(self.product), 0)
        StockReservation.objects.filter(pk=reservation.pk).update(
            expires_at=timezone.now() - timedelta(minutes=1),
        )
        self.assertEqual(inventory.available_stock(self.product), 10)
        reservation.refresh_from_db()
        self.assertEqual(reservation.status, StockReservation.Status.EXPIRED)

    def test_order_reservation_helpers(self):
        user = self.make_user()
        order = self.make_order(user)
        inventory.reserve_stock(self.product, 2, order=order)
        inventory.reserve_stock(self.product, 3, order=order)
        inventory.commit_order_reservations(order)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, 5)
        self.assertEqual(
            order.reservations.filter(status=StockReservation.Status.COMMITTED).count(), 2,
        )
        inventory.release_order_reservations(order)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, 10)

    def test_adjust_stock_records_signed_movements(self):
        user = self.make_user()
        incoming = inventory.adjust_stock(
            self.product.id, 5, movement_type=StockMovement.Type.INCOMING, user=user, note='Delivery',
        )
        self.assertEqual(incoming.quantity, 5)
        self.assertEqual(incoming.performed_by, user)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, 15)

        outgoing = inventory.adjust_stock(self.product.id, -3, note='Damaged')
        self.assertEqual(outgoing.quantity, -3)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, 12)

    def test_adjust_stock_rejects_negative_result_and_zero(self):
        with self.assertRaisesMessage(ServiceError, 'cannot go below zero'):
            inventory.adjust_stock(self.product.id, -11)
        with self.assertRaisesMessage(ServiceError, 'cannot be zero'):
            inventory.adjust_stock(self.product.id, 0)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, 10)

    def test_default_warehouse_is_reused(self):
        self.assertEqual(inventory.get_default_warehouse().pk, self.warehouse.pk)
        self.assertEqual(inventory.get_default_warehouse().code, 'MAIN')
