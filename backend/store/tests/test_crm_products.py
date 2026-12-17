import io
import json

from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test.utils import CaptureQueriesContext

from store.models import (
    Brand, Category, Product, ProductImage, ProductVariant, StockMovement,
)
from store.permissions import Role

from .base_crm import CRMBaseTestCase, make_png

PRODUCTS_URL = '/api/v1/crm/products/'


class CRMProductCRUDTests(CRMBaseTestCase):
    def payload(self, **overrides):
        data = {
            'sku': 'CRM-100', 'name': 'CRM Cordless Drill', 'short_description': 'Compact',
            'description': 'Full description', 'price': '2500.00', 'old_price': '3000.00',
            'cost_price': '1800.00', 'category': self.category.id, 'brand': self.brand.id,
            'supplier': self.supplier.id, 'initial_stock': 7, 'low_stock_threshold': 5,
            'is_featured': True,
        }
        data.update(overrides)
        return data

    def test_create_product_with_initial_stock_ledger(self):
        res = self.client.post(PRODUCTS_URL, self.payload(), format='json', **self.owner_headers)
        self.assertEqual(res.status_code, 201, res.data)
        data = res.data
        self.assertEqual(data['sku'], 'CRM-100')
        self.assertEqual(data['slug'], 'crm-cordless-drill')
        self.assertEqual(data['stock_quantity'], 7)
        self.assertEqual(data['selling_price'], '2500.00')
        self.assertEqual(data['discount_percent'], 17)
        self.assertEqual(data['stock_status'], 'in_stock')
        self.assertEqual(data['category_name'], 'Electrical')
        self.assertEqual(data['cost_price'], '1800.00')
        movement = StockMovement.objects.get(product_id=data['id'])
        self.assertEqual(movement.quantity, 7)
        self.assertEqual(movement.movement_type, StockMovement.Type.INCOMING)
        self.assertEqual(movement.reference, 'INITIAL')

    def test_create_validation(self):
        base = self.payload(sku='VALID-1')
        res = self.client.post(PRODUCTS_URL, {**base, 'price': '0'}, format='json', **self.owner_headers)
        self.assertEqual(res.status_code, 400)
        self.assertIn('price', res.data['error']['fields'])
        res = self.client.post(PRODUCTS_URL, {**base, 'discount_price': '2500.00'}, format='json', **self.owner_headers)
        self.assertEqual(res.status_code, 400)
        res = self.client.post(PRODUCTS_URL, {**base, 'cost_price': '-1'}, format='json', **self.owner_headers)
        self.assertEqual(res.status_code, 400)
        res = self.client.post(PRODUCTS_URL, {**base, 'sku': 'BOS-1'}, format='json', **self.owner_headers)
        self.assertEqual(res.status_code, 400)
        res = self.client.post(PRODUCTS_URL, {**base, 'card_override': {'bogus_key': 1}}, format='json', **self.owner_headers)
        self.assertEqual(res.status_code, 400)
        res = self.client.post(PRODUCTS_URL, {**base, 'category': 999999}, format='json', **self.owner_headers)
        self.assertEqual(res.status_code, 400)

    def test_update_product_does_not_allow_direct_stock_change(self):
        res = self.client.patch(
            f'{PRODUCTS_URL}{self.product.id}/',
            {'name': 'Renamed Drill', 'price': '1100.00', 'stock_quantity': 999, 'initial_stock': 0},
            format='json', **self.owner_headers,
        )
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(res.data['name'], 'Renamed Drill')
        self.assertEqual(res.data['price'], '1100.00')
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, 10)
        # initial_stock on update rejected.
        res = self.client.patch(
            f'{PRODUCTS_URL}{self.product.id}/', {'initial_stock': 5}, format='json', **self.owner_headers,
        )
        self.assertEqual(res.status_code, 400)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, 10)

    def test_archive_restore_and_duplicate(self):
        res = self.client.delete(f'{PRODUCTS_URL}{self.product.id}/', **self.owner_headers)
        self.assertEqual(res.status_code, 204)
        self.product.refresh_from_db()
        self.assertFalse(self.product.is_active)
        self.assertTrue(Product.objects.filter(pk=self.product.id).exists())
        # Still visible to staff detail, hidden from public catalog.
        self.assertEqual(self.client.get(f'{PRODUCTS_URL}{self.product.id}/', **self.owner_headers).status_code, 200)
        self.assertEqual(self.client.get(f'/api/v1/products/{self.product.id}/').status_code, 404)
        # Restore.
        res = self.client.post(f'{PRODUCTS_URL}{self.product.id}/restore/', **self.owner_headers)
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.data['is_active'])
        # Duplicate.
        self.product.image = 'https://cdn.example.com/drill.jpg'
        self.product.save(update_fields=['image'])
        res = self.client.post(f'{PRODUCTS_URL}{self.product.id}/duplicate/', **self.owner_headers)
        self.assertEqual(res.status_code, 201, res.data)
        copy = res.data
        self.assertEqual(copy['sku'], 'BOS-1-COPY')
        self.assertEqual(copy['name'], 'Bosch Drill (Copy)')
        self.assertFalse(copy['is_active'])
        self.assertEqual(copy['stock_quantity'], 0)
        self.assertEqual(copy['image'], 'https://cdn.example.com/drill.jpg')
        res = self.client.post(f'{PRODUCTS_URL}{self.product.id}/duplicate/', **self.owner_headers)
        self.assertEqual(res.data['sku'], 'BOS-1-COPY-2')
        self.assertEqual(Product.objects.filter(sku__startswith='BOS-1-COPY').count(), 2)

    def test_list_filters_search_stock_status_and_ordering(self):
        low = self.new_product(sku='LOW-1', name='Low Stock Saw', stock=1, low_stock_threshold=2)
        out = self.new_product(sku='OUT-1', name='Out Of Stock Blade', stock=0)
        featured = self.new_product(sku='FEAT-1', name='Featured Sander', stock=20, is_featured=True)
        inactive = self.new_product(sku='INACT-1', name='Archived Item', stock=5, is_active=False)
        res = self.client.get(PRODUCTS_URL, {'stock_status': 'low_stock'}, **self.owner_headers)
        self.assertEqual([r['sku'] for r in res.data['results']], [low.sku])
        res = self.client.get(PRODUCTS_URL, {'stock_status': 'out_of_stock'}, **self.owner_headers)
        self.assertEqual([r['sku'] for r in res.data['results']], [out.sku])
        res = self.client.get(PRODUCTS_URL, {'stock_status': 'in_stock'}, **self.owner_headers)
        self.assertEqual({r['sku'] for r in res.data['results']}, {'BOS-1', 'FEAT-1', 'INACT-1'})
        res = self.client.get(PRODUCTS_URL, {'is_featured': 'true'}, **self.owner_headers)
        self.assertEqual([r['sku'] for r in res.data['results']], [featured.sku])
        res = self.client.get(PRODUCTS_URL, {'is_active': 'false'}, **self.owner_headers)
        self.assertEqual([r['sku'] for r in res.data['results']], [inactive.sku])
        res = self.client.get(PRODUCTS_URL, {'search': 'Saw'}, **self.owner_headers)
        self.assertEqual([r['sku'] for r in res.data['results']], ['LOW-1'])
        res = self.client.get(PRODUCTS_URL, {'category': self.category.id}, **self.owner_headers)
        self.assertEqual(res.data['count'], 5)
        res = self.client.get(PRODUCTS_URL, {'ordering': 'price'}, **self.owner_headers)
        prices = [r['price'] for r in res.data['results']]
        self.assertEqual(prices, sorted(prices, key=float))
        self.assertEqual(prices[-1], '1000.00')  # Bosch Drill is the most expensive

    def test_products_list_query_count_does_not_grow_with_rows(self):
        self.new_product(sku='Q-1', name='Query One')
        self.new_product(sku='Q-2', name='Query Two')
        headers = self.owner_headers
        with CaptureQueriesContext(connection) as ctx_small:
            res = self.client.get(PRODUCTS_URL, **headers)
        self.assertEqual(res.status_code, 200)
        for i in range(3, 9):
            self.new_product(sku=f'Q-{i}', name=f'Query {i}')
            ProductImage.objects.create(product=Product.objects.get(sku=f'Q-{i}'))
        count_small = len(ctx_small)
        with CaptureQueriesContext(connection) as ctx_large:
            res = self.client.get(PRODUCTS_URL, **headers)
        self.assertEqual(res.status_code, 200)
        self.assertEqual(len(ctx_large), count_small)


class ProductImageAndVariantTests(CRMBaseTestCase):
    def test_image_upload_primary_reorder_patch_and_delete(self):
        url = f'{PRODUCTS_URL}{self.product.id}/images/'
        headers = self.owner_headers
        res = self.client.post(url, {'image': make_png('one.png'), 'alt_text': 'Front view'}, format='multipart', **headers)
        self.assertEqual(res.status_code, 201, res.data)
        first = res.data
        self.assertTrue(first['is_primary'])
        self.assertEqual(first['alt_text'], 'Front view')
        self.assertTrue(first['image'])
        res = self.client.post(url, {'image': make_png('two.png', color=(0, 0, 0)), 'alt_text': 'Side'}, format='multipart', **headers)
        self.assertEqual(res.status_code, 201, res.data)
        second = res.data
        self.assertFalse(second['is_primary'])
        self.assertEqual(ProductImage.objects.filter(product=self.product).count(), 2)
        # Reorder & set primary.
        res = self.client.post(
            f'{url}reorder/', {'image_ids': [second['id'], first['id']], 'primary_id': second['id']},
            format='json', **headers,
        )
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual([i['id'] for i in res.data], [second['id'], first['id']])
        self.assertTrue(res.data[0]['is_primary'])
        self.assertFalse(res.data[1]['is_primary'])
        # Reorder validation.
        res = self.client.post(f'{url}reorder/', {'image_ids': [first['id']]}, format='json', **headers)
        self.assertEqual(res.status_code, 400)
        res = self.client.post(f'{url}reorder/', {'image_ids': 'nope'}, format='json', **headers)
        self.assertEqual(res.status_code, 400)
        # Patch alt text / is_primary.
        res = self.client.patch(f'{url}{first["id"]}/', {'alt_text': 'Updated', 'is_primary': True}, format='json', **headers)
        self.assertEqual(res.status_code, 200, res.data)
        self.assertTrue(res.data['is_primary'])
        self.assertEqual(res.data['alt_text'], 'Updated')
        ProductImage.objects.get(pk=second['id'])
        self.assertFalse(ProductImage.objects.get(pk=second['id']).is_primary)
        # Delete primary promotes another image.
        res = self.client.delete(f'{url}{first["id"]}/', **headers)
        self.assertEqual(res.status_code, 204)
        remaining = ProductImage.objects.get(pk=second['id'])
        self.assertTrue(remaining.is_primary)
        # Missing image.
        res = self.client.delete(f'{url}999999/', **headers)
        self.assertEqual(res.status_code, 404)
        # Product detail includes images.
        res = self.client.get(f'{PRODUCTS_URL}{self.product.id}/', **headers)
        self.assertEqual(len(res.data['images']), 1)

    def test_invalid_image_upload_rejected(self):
        url = f'{PRODUCTS_URL}{self.product.id}/images/'
        fake = SimpleUploadedFile('fake.png', b'this is not an image', content_type='image/png')
        res = self.client.post(url, {'image': fake}, format='multipart', **self.owner_headers)
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res.data['error']['code'], 'INVALID_IMAGE')
        pdf = SimpleUploadedFile('doc.pdf', b'%PDF-1.4', content_type='application/pdf')
        res = self.client.post(url, {'image': pdf}, format='multipart', **self.owner_headers)
        self.assertEqual(res.status_code, 400)
        res = self.client.post(url, {'alt_text': 'no file'}, format='multipart', **self.owner_headers)
        self.assertEqual(res.status_code, 400)
        self.assertFalse(ProductImage.objects.exists())

    def test_image_upload_requires_write_role(self):
        url = f'{PRODUCTS_URL}{self.product.id}/images/'
        res = self.client.post(url, {'image': make_png()}, format='multipart', **self.staff_headers[Role.SUPPORT])
        self.assertEqual(res.status_code, 403)

    def test_variants_crud(self):
        url = '/api/v1/crm/product-variants/'
        payload = {
            'product': self.product.id, 'name': '18V 2Ah Kit', 'sku': 'BOS-1-18V',
            'price': '1200.00', 'stock_quantity': 4, 'options': {'voltage': '18V'},
        }
        res = self.client.post(url, payload, format='json', **self.staff_headers[Role.PRODUCT_MANAGER])
        self.assertEqual(res.status_code, 201, res.data)
        variant_id = res.data['id']
        self.assertEqual(res.data['product_name'], 'Bosch Drill')
        # Duplicate sku rejected.
        res = self.client.post(url, payload, format='json', **self.staff_headers[Role.PRODUCT_MANAGER])
        self.assertEqual(res.status_code, 400)
        # Invalid price.
        res = self.client.post(url, {**payload, 'sku': 'BOS-1-BAD', 'price': '0'}, format='json', **self.staff_headers[Role.PRODUCT_MANAGER])
        self.assertEqual(res.status_code, 400)
        res = self.client.get(url, {'product': self.product.id}, **self.staff_headers[Role.SUPPORT])
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data['count'], 1)
        res = self.client.patch(f'{url}{variant_id}/', {'price': '1300.00', 'stock_quantity': 6}, format='json', **self.staff_headers[Role.PRODUCT_MANAGER])
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(res.data['price'], '1300.00')
        res = self.client.delete(f'{url}{variant_id}/', **self.staff_headers[Role.PRODUCT_MANAGER])
        self.assertEqual(res.status_code, 204)
        self.assertEqual(ProductVariant.objects.count(), 0)


class ProductCSVTests(CRMBaseTestCase):
    def test_csv_export(self):
        res = self.client.get(f'{PRODUCTS_URL}export/', **self.owner_headers)
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res['Content-Type'].startswith('text/csv'))
        self.assertIn('products.csv', res['Content-Disposition'])
        text = res.content.decode()
        lines = text.strip().splitlines()
        self.assertIn('sku', lines[0])
        self.assertIn('cost_price', lines[0])
        self.assertIn('BOS-1', text)
        self.assertIn('Bosch Drill', text)
        # Support cannot export (contains cost data + write role required).
        res = self.client.get(f'{PRODUCTS_URL}export/', **self.staff_headers[Role.SUPPORT])
        self.assertEqual(res.status_code, 403)

    def test_csv_import_creates_updates_and_reports_row_errors(self):
        self.product.stock_quantity = 3
        self.product.save(update_fields=['stock_quantity'])
        csv_text = (
            'sku,name,category,brand,supplier,price,cost_price,stock_quantity,low_stock_threshold,is_active\n'
            'IMP-1,Import Hammer,Manual Tools,Stanley,Bosch Nepal,800.00,500.00,12,3,true\n'
            'BOS-1,Bosch Drill Updated,Electrical,Bosch,Bosch Nepal,1050.00,700.00,10,2,true\n'
            'IMP-BAD,Bad Price,Electrical,,,abc,10,1,1,true\n'
            'IMP-NOSUP,No Supplier,Electrical,,Unknown Supplier,100,50,1,1,true\n'
            ',Missing SKU,Electrical,,,100,50,1,1,true\n'
        )
        upload = SimpleUploadedFile('products.csv', csv_text.encode('utf-8'), content_type='text/csv')
        res = self.client.post(f'{PRODUCTS_URL}import/', {'file': upload}, format='multipart', **self.staff_headers[Role.PRODUCT_MANAGER])
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(res.data['total_rows'], 5)
        self.assertEqual(res.data['created'], 1)
        self.assertEqual(res.data['updated'], 1)
        self.assertEqual(res.data['failed'], 3)
        self.assertEqual({e['row'] for e in res.data['errors']}, {4, 5, 6})
        hammer = Product.objects.get(sku='IMP-1')
        self.assertEqual(hammer.name, 'Import Hammer')
        self.assertEqual(hammer.stock_quantity, 12)
        self.assertEqual(hammer.category.name, 'Manual Tools')
        self.assertEqual(hammer.brand.name, 'Stanley')
        self.assertEqual(hammer.supplier, self.supplier)
        self.assertEqual(StockMovement.objects.filter(product=hammer, reference='CSV_IMPORT', quantity=12).count(), 1)
        self.product.refresh_from_db()
        self.assertEqual(self.product.name, 'Bosch Drill Updated')
        self.assertEqual(str(self.product.price), '1050.00')
        self.assertEqual(self.product.stock_quantity, 10)
        movement = StockMovement.objects.get(product=self.product, reference='CSV_IMPORT')
        self.assertEqual(movement.quantity, 7)
        self.assertFalse(Product.objects.filter(sku='IMP-BAD').exists())
        self.assertFalse(Product.objects.filter(sku='IMP-NOSUP').exists())

    def test_csv_import_validation_and_permissions(self):
        res = self.client.post(f'{PRODUCTS_URL}import/', {}, format='multipart', **self.owner_headers)
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res.data['error']['code'], 'FILE_REQUIRED')
        bad = SimpleUploadedFile('bad.csv', b'sku,name\nA,B\n', content_type='text/csv')
        res = self.client.post(f'{PRODUCTS_URL}import/', {'file': bad}, format='multipart', **self.owner_headers)
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res.data['error']['code'], 'INVALID_CSV')
        not_csv = SimpleUploadedFile('x.bin', b'\xff\xfe\x00', content_type='text/csv')
        res = self.client.post(f'{PRODUCTS_URL}import/', {'file': not_csv}, format='multipart', **self.owner_headers)
        self.assertEqual(res.status_code, 400)
        good = SimpleUploadedFile(
            'ok.csv',
            b'sku,name,category,price,cost_price\nOK-1,Okay,Electrical,100,50\n',
            content_type='text/csv',
        )
        res = self.client.post(f'{PRODUCTS_URL}import/', {'file': good}, format='multipart', **self.staff_headers[Role.SUPPORT])
        self.assertEqual(res.status_code, 403)


class CRMCategoryBrandTests(CRMBaseTestCase):
    def test_category_crud_tree_and_counts(self):
        url = '/api/v1/crm/categories/'
        res = self.client.post(url, {'name': 'Power Tools'}, format='json', **self.staff_headers[Role.PRODUCT_MANAGER])
        self.assertEqual(res.status_code, 201, res.data)
        self.assertEqual(res.data['slug'], 'power-tools')
        parent_id = res.data['id']
        res = self.client.post(url, {'name': 'Cordless Drills', 'parent': parent_id}, format='json', **self.staff_headers[Role.PRODUCT_MANAGER])
        self.assertEqual(res.status_code, 201, res.data)
        child_id = res.data['id']
        res = self.client.get(url, {'parent': 'root'}, **self.owner_headers)
        self.assertIn(parent_id, [c['id'] for c in res.data['results']])
        self.assertNotIn(child_id, [c['id'] for c in res.data['results']])
        res = self.client.get(f'{url}{parent_id}/', **self.owner_headers)
        self.assertEqual(res.data['children_count'], 1)
        self.assertEqual(res.data['product_count'], 0)
        # Real product count (active only).
        p = self.new_product(sku='CAT-P1', name='Cordless', category=Product.objects.get(pk=self.product.id).category)
        child = Category.objects.get(pk=child_id)
        p.category = child
        p.save()
        inactive = self.new_product(sku='CAT-P2', name='Inactive', category=child, is_active=False)
        res = self.client.get(f'{url}{child_id}/', **self.owner_headers)
        self.assertEqual(res.data['product_count'], 1)
        # Self-parent and cycles rejected.
        res = self.client.patch(f'{url}{parent_id}/', {'parent': parent_id}, format='json', **self.owner_headers)
        self.assertEqual(res.status_code, 400)
        res = self.client.patch(f'{url}{parent_id}/', {'parent': child_id}, format='json', **self.owner_headers)
        self.assertEqual(res.status_code, 400)
        # Delete blocked when products/children exist.
        res = self.client.delete(f'{url}{parent_id}/', **self.owner_headers)
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res.data['error']['code'], 'CATEGORY_IN_USE')
        res = self.client.delete(f'{url}{child_id}/', **self.owner_headers)
        self.assertEqual(res.status_code, 400)
        # Empty category can be deleted.
        res = self.client.post(url, {'name': 'Empty'}, format='json', **self.owner_headers)
        res = self.client.delete(f'{url}{res.data["id"]}/', **self.owner_headers)
        self.assertEqual(res.status_code, 204)
        # Support cannot create.
        res = self.client.post(url, {'name': 'Nope'}, format='json', **self.staff_headers[Role.SUPPORT])
        self.assertEqual(res.status_code, 403)

    def test_category_image_upload_validated(self):
        upload = SimpleUploadedFile('cat.png', b'bad', content_type='image/png')
        res = self.client.post(
            '/api/v1/crm/categories/', {'name': 'Upload Cat', 'image': upload},
            format='multipart', **self.owner_headers,
        )
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res.data['error']['code'], 'INVALID_IMAGE')
        res = self.client.post(
            '/api/v1/crm/categories/', {'name': 'Good Cat', 'image': make_png()},
            format='multipart', **self.owner_headers,
        )
        self.assertEqual(res.status_code, 201, res.data)
        self.assertIn('/media/', res.data['image'])

    def test_brand_crud_counts_and_delete_guard(self):
        url = '/api/v1/crm/brands/'
        res = self.client.post(url, {'name': 'Makita', 'website': 'https://makita.example'}, format='json', **self.staff_headers[Role.PRODUCT_MANAGER])
        self.assertEqual(res.status_code, 201, res.data)
        self.assertEqual(res.data['slug'], 'makita')
        brand_id = res.data['id']
        self.assertEqual(res.data['product_count'], 0)
        res = self.client.get(f'{url}{self.brand.id}/', **self.owner_headers)
        self.assertEqual(res.data['product_count'], 1)
        res = self.client.patch(f'{url}{brand_id}/', {'description': 'Japanese tools'}, format='json', **self.owner_headers)
        self.assertEqual(res.status_code, 200, res.data)
        # Brand in use cannot be deleted.
        res = self.client.delete(f'{url}{self.brand.id}/', **self.owner_headers)
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res.data['error']['code'], 'BRAND_IN_USE')
        res = self.client.delete(f'{url}{brand_id}/', **self.owner_headers)
        self.assertEqual(res.status_code, 204)
        self.assertFalse(Brand.objects.filter(pk=brand_id).exists())
        # Support can list, cannot write.
        self.assertEqual(self.client.get(url, **self.staff_headers[Role.SUPPORT]).status_code, 200)
        self.assertEqual(self.client.post(url, {'name': 'X'}, format='json', **self.staff_headers[Role.SUPPORT]).status_code, 403)
        self.assertTrue(self.client.get(f'{url}{self.brand.id}/', **self.owner_headers).data['logo'] in ('', None))
