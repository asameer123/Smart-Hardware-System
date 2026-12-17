from decimal import Decimal

from store.models import Category, Product, ProductCardSettings, ProductImage, ProductVariant

from .base import BaseAPITestCase


class PublicCatalogTests(BaseAPITestCase):
    def test_product_list_is_public_and_paginated(self):
        res = self.client.get('/api/v1/products/')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data['count'], 1)
        self.assertEqual(res.data['results'][0]['name'], 'Bosch Drill')

    def test_product_list_never_leaks_cost_or_supplier(self):
        res = self.client.get('/api/v1/products/')
        item = res.data['results'][0]
        self.assertNotIn('cost_price', item)
        self.assertNotIn('supplier', item)
        self.assertNotIn('700.00', str(res.data))
        self.assertNotIn('sales@bosch.com.np', str(res.data))
        self.assertEqual(item['selling_price'], '1000.00')
        self.assertEqual(item['discount_percent'], 17)

    def test_product_detail_includes_images_variants_card_config_without_cost(self):
        ProductImage.objects.create(product=self.product, image='products/a.jpg', alt_text='Front', is_primary=True)
        ProductVariant.objects.create(product=self.product, name='18V', sku='BOS-1-18V', price=Decimal('1100.00'))
        ProductCardSettings.objects.create(product=None, is_default=True, config={'border_radius': 4})
        res = self.client.get(f'/api/v1/products/{self.product.id}/')
        self.assertEqual(res.status_code, 200)
        data = res.data
        self.assertEqual(len(data['images']), 1)
        self.assertEqual(data['images'][0]['alt_text'], 'Front')
        self.assertEqual(len(data['variants']), 1)
        self.assertEqual(data['variants'][0]['sku'], 'BOS-1-18V')
        self.assertEqual(data['card_config']['border_radius'], 4)
        self.assertEqual(data['available_stock'], 10)
        self.assertIn('specifications', data)
        self.assertNotIn('cost_price', data)
        self.assertNotIn('supplier', data)
        self.assertNotIn('700.00', str(data))

    def test_inactive_products_are_hidden(self):
        hidden = Product.objects.create(
            sku='HID-1', name='Hidden Product', price=Decimal('100.00'), cost_price=Decimal('50.00'),
            category=self.category, stock_quantity=5, is_active=False,
        )
        res = self.client.get('/api/v1/products/')
        self.assertEqual(res.data['count'], 1)
        detail = self.client.get(f'/api/v1/products/{hidden.id}/')
        self.assertEqual(detail.status_code, 404)

    def test_catalog_filters_and_ordering(self):
        other_cat = Category.objects.create(name='Tools', slug='tools')
        cheap = Product.objects.create(
            sku='CHP-1', name='Cheap Hammer', price=Decimal('300.00'), cost_price=Decimal('100.00'),
            category=other_cat, stock_quantity=0, is_featured=True,
        )
        by_search = self.client.get('/api/v1/products/', {'search': 'drill'})
        self.assertEqual([p['id'] for p in by_search.data['results']], [self.product.id])

        by_category = self.client.get('/api/v1/products/', {'category': other_cat.id})
        self.assertEqual([p['id'] for p in by_category.data['results']], [cheap.id])

        by_brand = self.client.get('/api/v1/products/', {'brand': self.brand.id})
        self.assertEqual([p['id'] for p in by_brand.data['results']], [self.product.id])

        by_price = self.client.get('/api/v1/products/', {'min_price': '500', 'max_price': '1500'})
        self.assertEqual([p['id'] for p in by_price.data['results']], [self.product.id])

        in_stock = self.client.get('/api/v1/products/', {'in_stock': 'true'})
        self.assertEqual([p['id'] for p in in_stock.data['results']], [self.product.id])

        featured = self.client.get('/api/v1/products/', {'is_featured': 'true'})
        self.assertEqual([p['id'] for p in featured.data['results']], [cheap.id])

        ordered = self.client.get('/api/v1/products/', {'ordering': 'price'})
        self.assertEqual([p['id'] for p in ordered.data['results']], [cheap.id, self.product.id])

    def test_categories_return_tree_without_pagination(self):
        child = Category.objects.create(name='Switches', slug='switches', parent=self.category)
        Category.objects.create(name='Archived', slug='archived', is_active=False)
        res = self.client.get('/api/v1/categories/')
        self.assertEqual(res.status_code, 200)
        self.assertIsInstance(res.data, list)
        self.assertEqual(len(res.data), 1)
        self.assertEqual(res.data[0]['name'], 'Electrical')
        self.assertEqual([c['id'] for c in res.data[0]['children']], [child.id])

    def test_brands_are_public(self):
        res = self.client.get('/api/v1/brands/')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(len(res.data), 1)
        self.assertEqual(res.data[0]['name'], 'Bosch')

    def test_shipping_zones_and_calculator(self):
        zones = self.client.get('/api/v1/shipping/')
        self.assertEqual(zones.status_code, 200)
        self.assertEqual(len(zones.data), 3)

        valley = self.client.post('/api/v1/shipping/calculate/', {
            'city': 'Kathmandu', 'subtotal': '1000.00', 'total_weight_kg': '2.00',
        }, format='json')
        self.assertEqual(valley.status_code, 200)
        self.assertEqual(valley.data['zone'], 'Kathmandu Valley')
        self.assertEqual(valley.data['fee'], '120.00')
        self.assertFalse(valley.data['is_free'])

        free = self.client.post('/api/v1/shipping/calculate/', {
            'city': 'Kathmandu', 'subtotal': '6000.00', 'total_weight_kg': '2.00',
        }, format='json')
        self.assertTrue(free.data['is_free'])
        self.assertEqual(free.data['fee'], '0.00')

        remote = self.client.post('/api/v1/shipping/calculate/', {
            'city': 'Jumla', 'subtotal': '1000.00', 'total_weight_kg': '3.00',
        }, format='json')
        self.assertEqual(remote.data['zone'], 'Remote Areas')
        self.assertEqual(remote.data['fee'], '700.00')

    def test_not_found_and_method_errors_use_envelope(self):
        missing = self.client.get('/api/v1/products/999999/')
        self.assertEqual(missing.status_code, 404)
        self.assertEqual(missing.data['error']['code'], 'NOT_FOUND')

        method = self.client.patch(f'/api/v1/products/{self.product.id}/', {}, format='json')
        self.assertEqual(method.status_code, 405)
        self.assertEqual(method.data['error']['code'], 'METHOD_NOT_ALLOWED')
