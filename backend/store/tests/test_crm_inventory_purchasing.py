from decimal import Decimal

from django.db import connection
from django.test.utils import CaptureQueriesContext

from store.models import (
    AuditLog, GoodsReceipt, Product, PurchaseOrder, StockMovement, StockTransfer,
    SupplierPayment, Warehouse,
)
from store.permissions import Role
from store.services import inventory as inventory_service

from .base_crm import CRMBaseTestCase

INVENTORY_URL = '/api/v1/crm/inventory/'


class CRMInventoryTests(CRMBaseTestCase):
    def inventory_row(self, product):
        res = self.client.get(f'{INVENTORY_URL}{product.id}/', **self.owner_headers)
        self.assertEqual(res.status_code, 200, res.data)
        return res.data

    def test_inventory_list_shows_reserved_and_available(self):
        inventory_service.reserve_stock(self.product, 3)
        res = self.client.get(INVENTORY_URL, **self.owner_headers)
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(res.data['count'], 1)
        row = res.data['results'][0]
        self.assertEqual(row['product_id'], self.product.id)
        self.assertEqual(row['quantity'], 10)
        self.assertEqual(row['reserved'], 3)
        self.assertEqual(row['available'], 7)
        self.assertEqual(row['status'], 'in_stock')
        self.assertEqual(row['stock_value'], '7000.00')
        self.assertEqual(row['price'], '1000.00')
        self.assertEqual(row['cost_price'], '700.00')
        # Detail matches.
        detail = self.inventory_row(self.product)
        self.assertEqual(detail['reserved'], 3)
        self.assertEqual(detail['available'], 7)

    def test_inventory_filters_low_stock_valuation_and_export_roles(self):
        low = self.new_product(sku='INV-LOW', name='Low Item', stock=1, low_stock_threshold=3, price='400.00', cost_price='250.00')
        out = self.new_product(sku='INV-OUT', name='Out Item', stock=0, price='900.00', cost_price='600.00')
        inactive = self.new_product(sku='INV-INACT', name='Inactive', stock=50, is_active=False)
        res = self.client.get(INVENTORY_URL, {'status': 'low_stock'}, **self.owner_headers)
        self.assertEqual([r['product_id'] for r in res.data['results']], [low.id])
        res = self.client.get(INVENTORY_URL, {'status': 'out_of_stock'}, **self.owner_headers)
        self.assertEqual([r['product_id'] for r in res.data['results']], [out.id])
        res = self.client.get(INVENTORY_URL, {'status': 'in_stock'}, **self.owner_headers)
        self.assertEqual({r['product_id'] for r in res.data['results']}, {self.product.id, inactive.id})
        res = self.client.get(INVENTORY_URL, {'search': 'low item'}, **self.owner_headers)
        self.assertEqual([r['product_id'] for r in res.data['results']], [low.id])
        res = self.client.get(INVENTORY_URL, {'page_size': 1}, **self.owner_headers)
        self.assertEqual(res.data['count'], 4)
        self.assertEqual(len(res.data['results']), 1)
        res = self.client.get(f'{INVENTORY_URL}low-stock/', **self.owner_headers)
        self.assertEqual([r['product_id'] for r in res.data['results']], [low.id])

        res = self.client.get(f'{INVENTORY_URL}valuation/', **self.staff_headers[Role.INVENTORY_MANAGER])
        self.assertEqual(res.status_code, 200, res.data)
        # Active: self.product (10*700 / 10*1000), low (1*250 / 1*400), out (0). Inactive excluded.
        self.assertEqual(res.data['total_skus'], 3)
        self.assertEqual(res.data['units'], 11)
        self.assertEqual(res.data['cost_value'], '7250.00')
        self.assertEqual(res.data['retail_value'], '10400.00')
        self.assertEqual(res.data['potential_margin'], '3150.00')
        self.assertEqual(res.data['by_category'][0]['category'], 'Electrical')
        self.assertEqual(res.data['by_category'][0]['units'], 11)

    def test_adjust_stock_and_history(self):
        res = self.client.post(
            f'{INVENTORY_URL}{self.product.id}/adjust/',
            {'change': 5, 'reason': 'incoming', 'reference': 'GR-1', 'note': 'Restock'},
            format='json', **self.staff_headers[Role.INVENTORY_MANAGER],
        )
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(res.data['product']['quantity'], 15)
        self.assertEqual(res.data['product']['available'], 15)
        self.assertEqual(res.data['movement']['movement_type'], 'incoming')
        self.assertEqual(res.data['movement']['quantity'], 5)
        self.assertEqual(res.data['movement']['reference'], 'GR-1')
        self.assertTrue(AuditLog.objects.filter(model_name='Product', action='stock_adjust', object_id=str(self.product.id)).exists())

        res = self.client.post(
            f'{INVENTORY_URL}{self.product.id}/adjust/',
            {'change': -2, 'reason': 'damaged', 'note': 'Broken in transit'},
            format='json', **self.owner_headers,
        )
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(res.data['product']['quantity'], 13)
        # Below zero rejected.
        res = self.client.post(
            f'{INVENTORY_URL}{self.product.id}/adjust/', {'change': -100, 'reason': 'outgoing'},
            format='json', **self.owner_headers,
        )
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res.data['error']['code'], 'INSUFFICIENT_STOCK')
        # Zero change rejected.
        res = self.client.post(
            f'{INVENTORY_URL}{self.product.id}/adjust/', {'change': 0}, format='json', **self.owner_headers,
        )
        self.assertEqual(res.status_code, 400)
        # Bad reason rejected.
        res = self.client.post(
            f'{INVENTORY_URL}{self.product.id}/adjust/', {'change': 2, 'reason': 'teleport'},
            format='json', **self.owner_headers,
        )
        self.assertEqual(res.status_code, 400)
        self.assertEqual(self.inventory_row(self.product)['quantity'], 13)

        res = self.client.get(f'{INVENTORY_URL}{self.product.id}/history/', **self.owner_headers)
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data['count'], 2)
        self.assertEqual(res.data['results'][0]['movement_type'], 'damaged')

        # Stock movement listing filters.
        res = self.client.get('/api/v1/crm/stock-movements/', {'product': self.product.id, 'movement_type': 'incoming'}, **self.staff_headers[Role.ACCOUNTANT])
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data['count'], 1)
        self.assertEqual(res.data['results'][0]['warehouse_name'], 'Main Warehouse')
        # Support cannot read ledger or inventory.
        self.assertEqual(self.client.get('/api/v1/crm/stock-movements/', **self.staff_headers[Role.SUPPORT]).status_code, 403)

    def test_inventory_list_query_count_stable(self):
        for i in range(1, 5):
            self.new_product(sku=f'INVQ-{i}', name=f'Inv Query {i}', stock=5)
        with CaptureQueriesContext(connection) as ctx_small:
            res = self.client.get(INVENTORY_URL, **self.owner_headers)
        self.assertEqual(res.status_code, 200)
        for i in range(5, 10):
            self.new_product(sku=f'INVQ-{i}', name=f'Inv Query {i}', stock=5)
        with CaptureQueriesContext(connection) as ctx_large:
            res = self.client.get(INVENTORY_URL, **self.owner_headers)
        self.assertEqual(res.status_code, 200)
        # expire_reservations UPDATE + user/token lookup + count + select = fixed count.
        self.assertEqual(len(ctx_large), len(ctx_small))

    def test_warehouse_crud(self):
        url = '/api/v1/crm/warehouses/'
        res = self.client.post(url, {'name': 'Pokhara Branch', 'code': 'PKR', 'city': 'Pokhara'}, format='json', **self.staff_headers[Role.INVENTORY_MANAGER])
        self.assertEqual(res.status_code, 201, res.data)
        wh_id = res.data['id']
        res = self.client.patch(f'{url}{wh_id}/', {'address': 'Lakeside'}, format='json', **self.staff_headers[Role.INVENTORY_MANAGER])
        self.assertEqual(res.status_code, 200)
        res = self.client.get(url, {'search': 'Pokhara'}, **self.owner_headers)
        self.assertEqual(res.data['count'], 1)
        self.assertEqual(self.client.delete(f'{url}{wh_id}/', **self.staff_headers[Role.INVENTORY_MANAGER]).status_code, 204)
        self.assertFalse(Warehouse.objects.filter(pk=wh_id).exists())
        self.assertEqual(self.client.post(url, {'name': 'X', 'code': 'X'}, format='json', **self.staff_headers[Role.SUPPORT]).status_code, 403)

    def test_stock_transfer_lifecycle(self):
        second = self.second_warehouse()
        url = '/api/v1/crm/stock-transfers/'
        payload = {
            'from_warehouse': self.warehouse.id, 'to_warehouse': second.id,
            'note': 'Rebalance stock',
            'items_input': [{'product': self.product.id, 'quantity': 4}],
        }
        # Validation: same warehouse.
        res = self.client.post(
            url, {**payload, 'to_warehouse': self.warehouse.id}, format='json',
            **self.staff_headers[Role.INVENTORY_MANAGER],
        )
        self.assertEqual(res.status_code, 400)
        res = self.client.post(url, {**payload, 'items_input': []}, format='json', **self.staff_headers[Role.INVENTORY_MANAGER])
        self.assertEqual(res.status_code, 400)
        res = self.client.post(url, payload, format='json', **self.staff_headers[Role.INVENTORY_MANAGER])
        self.assertEqual(res.status_code, 201, res.data)
        transfer_id = res.data['id']
        self.assertEqual(res.data['status'], 'pending')
        self.assertEqual(res.data['from_warehouse_name'], 'Main Warehouse')
        self.assertEqual(len(res.data['items']), 1)
        self.assertEqual(res.data['items'][0]['product_name'], 'Bosch Drill')
        # Edit pending: replace items.
        res = self.client.patch(
            f'{url}{transfer_id}/', {'items_input': [{'product': self.product.id, 'quantity': 6}]},
            format='json', **self.staff_headers[Role.INVENTORY_MANAGER],
        )
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(res.data['items'][0]['quantity'], 6)
        # Complete.
        res = self.client.post(f'{url}{transfer_id}/complete/', **self.staff_headers[Role.INVENTORY_MANAGER])
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(res.data['status'], 'completed')
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, 10)  # global stock unchanged
        movements = StockMovement.objects.filter(reference=f'TRANSFER:{transfer_id}', product=self.product)
        self.assertEqual(movements.count(), 2)
        out_mv = movements.get(movement_type=StockMovement.Type.TRANSFER_OUT)
        in_mv = movements.get(movement_type=StockMovement.Type.TRANSFER_IN)
        self.assertEqual((out_mv.warehouse_id, out_mv.quantity), (self.warehouse.id, -6))
        self.assertEqual((in_mv.warehouse_id, in_mv.quantity), (second.id, 6))
        # Double complete rejected; cannot delete or cancel completed.
        res = self.client.post(f'{url}{transfer_id}/complete/', **self.staff_headers[Role.INVENTORY_MANAGER])
        self.assertEqual(res.status_code, 400)
        self.assertEqual(self.client.delete(f'{url}{transfer_id}/', **self.staff_headers[Role.INVENTORY_MANAGER]).status_code, 400)
        self.assertEqual(self.client.post(f'{url}{transfer_id}/cancel/', **self.staff_headers[Role.INVENTORY_MANAGER]).status_code, 400)
        # New transfer: cancel then delete.
        res = self.client.post(url, payload, format='json', **self.staff_headers[Role.INVENTORY_MANAGER])
        t2 = res.data['id']
        res = self.client.post(f'{url}{t2}/cancel/', **self.staff_headers[Role.INVENTORY_MANAGER])
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data['status'], 'cancelled')
        self.assertEqual(self.client.patch(f'{url}{t2}/', {'note': 'x'}, format='json', **self.staff_headers[Role.INVENTORY_MANAGER]).status_code, 400)
        self.assertEqual(self.client.delete(f'{url}{t2}/', **self.staff_headers[Role.INVENTORY_MANAGER]).status_code, 400)
        res = self.client.post(url, payload, format='json', **self.staff_headers[Role.INVENTORY_MANAGER])
        t3 = res.data['id']
        self.assertEqual(self.client.delete(f'{url}{t3}/', **self.staff_headers[Role.INVENTORY_MANAGER]).status_code, 204)
        self.assertFalse(StockTransfer.objects.filter(pk=t3).exists())
        # Permissions: support denied, product manager read-only.
        self.assertEqual(self.client.get(url, **self.staff_headers[Role.SUPPORT]).status_code, 403)
        self.assertEqual(self.client.get(url, **self.staff_headers[Role.PRODUCT_MANAGER]).status_code, 200)
        self.assertEqual(self.client.post(url, payload, format='json', **self.staff_headers[Role.PRODUCT_MANAGER]).status_code, 403)


class CRMSupplierPurchasingTests(CRMBaseTestCase):
    def test_supplier_crud_and_search(self):
        url = '/api/v1/crm/suppliers/'
        res = self.client.post(
            url,
            {
                'name': 'Makita Nepal', 'contact': 'Ramesh', 'email': 'sales@makita.com.np',
                'phone': '01-4444444', 'address': 'Teku, Kathmandu', 'payment_terms': 'Net 30',
            },
            format='json', **self.staff_headers[Role.INVENTORY_MANAGER],
        )
        self.assertEqual(res.status_code, 201, res.data)
        supplier_id = res.data['id']
        res = self.client.get(url, {'search': 'Makita'}, **self.staff_headers[Role.ACCOUNTANT])
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data['count'], 1)
        self.assertEqual(res.data['results'][0]['purchase_orders_count'], 0)
        res = self.client.patch(f'{url}{supplier_id}/', {'phone': '01-5555555'}, format='json', **self.owner_headers)
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(res.data['phone'], '01-5555555')
        res = self.client.delete(f'{url}{supplier_id}/', **self.owner_headers)
        self.assertEqual(res.status_code, 204)
        # Supplier in use is deactivated, not deleted.
        res = self.client.delete(f'{url}{self.supplier.id}/', **self.owner_headers)
        self.assertEqual(res.status_code, 204)
        self.supplier.refresh_from_db()
        self.assertFalse(self.supplier.is_active)
        # Support denied.
        self.assertEqual(self.client.get(url, **self.staff_headers[Role.SUPPORT]).status_code, 403)

    def test_purchase_order_create_update_receive_flow(self):
        product2 = self.new_product(sku='PO-P2', name='PO Product Two', stock=2, cost_price='100.00')
        url = '/api/v1/crm/purchase-orders/'
        headers = self.staff_headers[Role.INVENTORY_MANAGER]
        payload = {
            'supplier': self.supplier.id, 'status': 'ordered', 'order_date': '2026-12-01',
            'expected_date': '2026-12-10', 'notes': 'December restock',
            'items_input': [
                {'product': self.product.id, 'quantity': 10, 'unit_cost': '600.00'},
                {'product': product2.id, 'quantity': 5, 'unit_cost': '200.00'},
            ],
        }
        # Validation errors.
        res = self.client.post(url, {**payload, 'expected_date': '2026-11-01'}, format='json', **headers)
        self.assertEqual(res.status_code, 400)
        res = self.client.post(url, {**payload, 'items_input': []}, format='json', **headers)
        self.assertEqual(res.status_code, 400)
        res = self.client.post(url, payload, format='json', **headers)
        self.assertEqual(res.status_code, 201, res.data)
        po_id = res.data['id']
        self.assertTrue(res.data['order_number'].startswith('PO-'))
        self.assertEqual(res.data['subtotal'], '7000.00')
        self.assertEqual(res.data['total'], '7000.00')
        self.assertEqual(len(res.data['items']), 2)
        self.assertEqual(res.data['items'][0]['line_total'], '6000.00')
        # Update: replace items, totals recalculated.
        res = self.client.patch(
            f'{url}{po_id}/', {'items_input': [{'product': self.product.id, 'quantity': 10, 'unit_cost': '610.00'}]},
            format='json', **headers,
        )
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(res.data['total'], '6100.00')
        self.assertEqual(len(res.data['items']), 1)
        # Partial receive: 4 of 10.
        res = self.client.post(
            f'{url}{po_id}/receive/', {'items': [{'product_id': self.product.id, 'quantity': 4}], 'reference': 'GR-77', 'notes': 'First lot'},
            format='json', **headers,
        )
        self.assertEqual(res.status_code, 200, res.data)
        po_data = res.data['purchase_order']
        self.assertEqual(po_data['status'], 'partial')
        self.assertEqual(po_data['items'][0]['received_quantity'], 4)
        receipt = res.data['receipt']
        self.assertEqual(receipt['reference'], 'GR-77')
        self.assertEqual(receipt['items'][0]['quantity'], 4)
        self.assertTrue(GoodsReceipt.objects.filter(purchase_order_id=po_id, reference='GR-77').exists())
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, 14)
        mv = StockMovement.objects.filter(product=self.product, reference=f'PO:{po_data["order_number"]}')
        self.assertEqual(mv.count(), 1)
        self.assertEqual(mv.first().movement_type, StockMovement.Type.INCOMING)
        self.assertEqual(mv.first().quantity, 4)
        # Over-receive rejected (remaining is 6).
        res = self.client.post(
            f'{url}{po_id}/receive/', {'items': [{'product_id': self.product.id, 'quantity': 7}]},
            format='json', **headers,
        )
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res.data['error']['code'], 'INVALID_QUANTITY')
        # Unknown item rejected.
        res = self.client.post(
            f'{url}{po_id}/receive/', {'items': [{'product_id': product2.id, 'quantity': 1}]},
            format='json', **headers,
        )
        self.assertEqual(res.status_code, 400)
        # Receive the rest by default.
        res = self.client.post(f'{url}{po_id}/receive/', {}, format='json', **headers)
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(res.data['purchase_order']['status'], 'received')
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, 20)
        # Further receive / cancel / delete / edit blocked.
        self.assertEqual(self.client.post(f'{url}{po_id}/receive/', {}, format='json', **headers).status_code, 400)
        self.assertEqual(self.client.post(f'{url}{po_id}/cancel/', **headers).status_code, 400)
        self.assertEqual(self.client.delete(f'{url}{po_id}/', **headers).status_code, 400)
        self.assertEqual(self.client.patch(f'{url}{po_id}/', {'notes': 'late edit'}, format='json', **headers).status_code, 400)
        self.assertTrue(AuditLog.objects.filter(model_name='PurchaseOrder', action='receive', object_id=str(po_id)).exists())
        # List & filters.
        res = self.client.get(url, {'status': 'received', 'search': po_data['order_number']}, **self.staff_headers[Role.ACCOUNTANT])
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data['count'], 1)

    def test_purchase_order_cancel_and_draft_delete(self):
        headers = self.staff_headers[Role.INVENTORY_MANAGER]
        url = '/api/v1/crm/purchase-orders/'
        payload = {
            'supplier': self.supplier.id,
            'items_input': [{'product': self.product.id, 'quantity': 2, 'unit_cost': '500.00'}],
        }
        res = self.client.post(url, payload, format='json', **headers)
        self.assertEqual(res.status_code, 201, res.data)
        draft_id = res.data['id']
        self.assertEqual(res.data['status'], 'draft')
        self.assertEqual(self.client.delete(f'{url}{draft_id}/', **headers).status_code, 204)
        res = self.client.post(url, payload, format='json', **headers)
        po_id = res.data['id']
        res = self.client.post(f'{url}{po_id}/cancel/', **headers)
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data['status'], 'cancelled')
        self.assertEqual(self.client.delete(f'{url}{po_id}/', **headers).status_code, 204)
        # Receive with too-large quantity.
        res = self.client.post(url, payload, format='json', **headers)
        po2 = res.data['id']
        res = self.client.post(
            f'{url}{po2}/receive/', {'items': [{'quantity': 5}]}, format='json', **headers,
        )
        self.assertEqual(res.status_code, 400)
        # Support cannot write, accountant read-only.
        self.assertEqual(self.client.post(url, payload, format='json', **self.staff_headers[Role.ACCOUNTANT]).status_code, 403)
        self.assertEqual(self.client.get(url, **self.staff_headers[Role.ACCOUNTANT]).status_code, 200)

    def test_supplier_payments(self):
        url = '/api/v1/crm/supplier-payments/'
        headers = self.staff_headers[Role.INVENTORY_MANAGER]
        po_res = self.client.post(
            '/api/v1/crm/purchase-orders/',
            {
                'supplier': self.supplier.id,
                'items_input': [{'product': self.product.id, 'quantity': 2, 'unit_cost': '500.00'}],
            },
            format='json', **headers,
        )
        po_id = po_res.data['id']
        other_supplier = self.new_supplier('Other Supplier')
        payload = {'supplier': self.supplier.id, 'purchase_order': po_id, 'amount': '500.00', 'method': 'bank', 'reference': 'TXN-1'}
        # Mismatched supplier/PO.
        res = self.client.post(url, {**payload, 'supplier': other_supplier.id}, format='json', **headers)
        self.assertEqual(res.status_code, 400)
        # Invalid amount.
        res = self.client.post(url, {**payload, 'amount': '0'}, format='json', **headers)
        self.assertEqual(res.status_code, 400)
        # Inventory manager can create.
        res = self.client.post(url, payload, format='json', **headers)
        self.assertEqual(res.status_code, 201, res.data)
        self.assertEqual(res.data['supplier_name'], 'Bosch Nepal')
        self.assertEqual(res.data['purchase_order_number'], po_res.data['order_number'])
        payment_id = res.data['id']
        # Accountant can create too.
        res = self.client.post(url, {**payload, 'purchase_order': None, 'reference': 'TXN-2'}, format='json', **self.staff_headers[Role.ACCOUNTANT])
        self.assertEqual(res.status_code, 201, res.data)
        # List, filters.
        res = self.client.get(url, {'supplier': self.supplier.id}, **self.staff_headers[Role.ACCOUNTANT])
        self.assertEqual(res.data['count'], 2)
        self.assertEqual(res.data['results'][0]['reference'], 'TXN-2')
        # Sales/Support cannot access.
        self.assertEqual(self.client.get(url, **self.staff_headers[Role.SALES_MANAGER]).status_code, 403)
        self.assertEqual(self.client.get(url, **self.staff_headers[Role.SUPPORT]).status_code, 403)
        # Audit log created.
        self.assertTrue(AuditLog.objects.filter(model_name='SupplierPayment', action='create', object_id=str(payment_id)).exists())

    def new_supplier(self, name):
        from store.models import Supplier
        return Supplier.objects.create(name=name)
