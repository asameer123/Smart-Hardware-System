from decimal import Decimal

from store.models import (
    AuditLog, Banner, CustomerActivity, CustomerAddress, CustomerNote,
    CustomerProfile, GoodsReceipt, NotificationTemplate, Order, OrderItem,
    OrderNote, OrderStatusHistory, Payment, PaymentAttempt, ProductCardSettings,
    ProductImage, ProductReview, ProductVariant, Promotion, PurchaseOrder,
    PurchaseOrderItem, Refund, ReturnRequest, StockTransfer, StockTransferItem,
    StockMovement, SupplierPayment, WishlistItem,
)
from store.services import inventory

from .base import BaseAPITestCase


class ModelSmokeTests(BaseAPITestCase):
    """Every new model can be created and related to its neighbours."""

    def test_catalog_and_customer_models(self):
        user = self.make_user(email='smoke@gmail.com')
        profile, _ = CustomerProfile.objects.get_or_create(user=user)
        self.assertEqual(str(profile), 'Profile: smoke@gmail.com')

        image = ProductImage.objects.create(
            product=self.product, image='products/front.jpg', alt_text='Front', is_primary=True,
        )
        variant = ProductVariant.objects.create(
            product=self.product, name='18V Kit', sku='BOS-1-18V',
            price=Decimal('1300.00'), stock_quantity=3, options={'voltage': '18V'},
        )
        self.assertIn('BOS-1', str(variant))

        review = ProductReview.objects.create(
            product=self.product, user=user, rating=5, title='Solid', comment='Works well',
        )
        wish = WishlistItem.objects.create(user=user, product=self.product)
        address = CustomerAddress.objects.create(
            user=user, full_name='Smoke Tester', phone='9812345678',
            address='Lazimpat', city='Kathmandu', is_default=True,
        )
        note = CustomerNote.objects.create(customer=user, body='Prefers morning delivery', created_by=user)
        activity = CustomerActivity.objects.create(
            customer=user, activity_type='login', description='Logged in', metadata={'source': 'web'},
        )
        self.assertEqual(self.product.images.count(), 1)
        self.assertEqual(self.product.variants.count(), 1)
        self.assertEqual(self.product.reviews.count(), 1)
        self.assertTrue(image.is_primary and review.is_approved is False and wish.pk)
        self.assertEqual(address.label, 'Home')
        self.assertEqual(note.body, 'Prefers morning delivery')
        self.assertEqual(activity.metadata['source'], 'web')

    def test_inventory_and_purchasing_models(self):
        warehouse = self.warehouse
        second = inventory.Warehouse.objects.create(name='Pokhara Store', code='PKR', city='Pokhara')
        transfer = StockTransfer.objects.create(
            from_warehouse=warehouse, to_warehouse=second, note='Rebalance stock',
            status=StockTransfer.Status.PENDING,
        )
        StockTransferItem.objects.create(transfer=transfer, product=self.product, quantity=4)

        po = PurchaseOrder.objects.create(
            supplier=self.supplier, order_number='PO-0001', status=PurchaseOrder.Status.ORDERED,
            subtotal=Decimal('7000.00'), total=Decimal('7000.00'),
        )
        po_item = PurchaseOrderItem.objects.create(
            purchase_order=po, product=self.product, quantity=10, unit_cost=Decimal('700.00'),
        )
        receipt = GoodsReceipt.objects.create(
            purchase_order=po, reference='GRN-1',
            items=[{'product_id': self.product.id, 'quantity': 10}],
        )
        payment = SupplierPayment.objects.create(
            supplier=self.supplier, purchase_order=po, amount=Decimal('7000.00'), method='bank',
        )
        movement = inventory.adjust_stock(
            self.product.id, 10, movement_type=StockMovement.Type.INCOMING, reference='PO-0001',
        )
        self.assertEqual(transfer.items.count(), 1)
        self.assertEqual(po_item.received_quantity, 0)
        self.assertEqual(receipt.items[0]['quantity'], 10)
        self.assertEqual(payment.amount, Decimal('7000.00'))
        self.assertEqual(movement.warehouse, warehouse)

    def test_marketing_cms_and_system_models(self):
        promotion = Promotion.objects.create(
            name='Dashain Sale', discount_type=Promotion.DiscountType.PERCENT,
            discount_value=Decimal('5.00'),
        )
        promotion.products.add(self.product)
        promotion.categories.add(self.category)
        banner = Banner.objects.create(title='Dashain Offer', placement=Banner.Placement.HERO)
        card = ProductCardSettings.objects.create(product=self.product, name='Custom card')
        template = NotificationTemplate.objects.create(
            key='order_confirmed', name='Order confirmed', subject='Confirmed',
            body='Hi {{name}}, your order {{order_number}} is confirmed.',
        )
        log = AuditLog.objects.create(
            user=self.make_user(email='auditor@gmail.com'), action='product.update',
            model_name='Product', object_id=str(self.product.id), changes={'price': ['1000.00', '900.00']},
            ip_address='127.0.0.1',
        )
        self.assertEqual(promotion.products.count(), 1)
        self.assertEqual(promotion.categories.count(), 1)
        self.assertEqual(banner.placement, 'hero')
        self.assertEqual(card.product, self.product)
        self.assertEqual(template.key, 'order_confirmed')
        self.assertIn('product.update', str(log))

    def test_order_payment_and_return_models(self):
        user = self.make_user(email='orders@gmail.com')
        order = Order.objects.create(
            user=user, shipping_name='Buyer', shipping_phone='9812345678',
            shipping_address='Lazimpat', shipping_city='Kathmandu',
            subtotal=Decimal('1000.00'), delivery_fee=Decimal('100.00'), payment_method='cod',
        )
        item = OrderItem.objects.create(
            order=order, product=self.product, product_name=self.product.name,
            product_sku=self.product.sku, unit_price=Decimal('1000.00'), quantity=1,
            line_total=Decimal('1000.00'),
        )
        OrderStatusHistory.objects.create(order=order, status='pending', changed_by=user, note='Placed')
        OrderNote.objects.create(order=order, author=user, body='Call before delivery')
        ret = ReturnRequest.objects.create(order=order, order_item=item, requested_by=user, reason='Wrong item')
        payment = Payment.objects.create(order=order, method=Payment.Method.COD, amount=order.total)
        attempt = PaymentAttempt.objects.create(
            payment=payment, provider='cod', status='created', amount=order.total,
            request_payload={'order': order.order_number}, response_payload={'ok': True},
        )
        refund = Refund.objects.create(payment=payment, amount=Decimal('50.00'), reason='Goodwill')

        self.assertEqual(order.total, Decimal('1230.00'))
        self.assertEqual(order.items.count(), 1)
        self.assertEqual(order.status_entries.count(), 1)
        self.assertEqual(order.notes.count(), 1)
        self.assertEqual(ret.status, ReturnRequest.Status.REQUESTED)
        self.assertEqual(payment.status, Payment.Status.PENDING)
        self.assertEqual(attempt.provider, 'cod')
        self.assertEqual(refund.status, Refund.Status.PENDING)
        self.assertIn(order.order_number, str(order))
        self.assertIn('cod/pending', str(payment))
        # Deleting the product must keep the order item snapshot (SET_NULL).
        self.product.is_active = False
        self.product.delete()
        item.refresh_from_db()
        self.assertIsNone(item.product_id)
        self.assertEqual(item.product_name, 'Bosch Drill')
