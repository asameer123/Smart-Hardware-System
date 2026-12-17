from decimal import Decimal

from store.models import Cart, Product

from .base import BaseAPITestCase

CART_URL = '/api/v1/cart/'


class CartApiTests(BaseAPITestCase):
    def setUp(self):
        super().setUp()
        self.user = self.make_user()

    def post_item(self, product_id, quantity=1, **extra):
        return self.client.post(
            f'{CART_URL}items/', {'product_id': product_id, 'quantity': quantity, **extra},
            format='json', **self.auth(self.user),
        )

    def test_cart_requires_authentication(self):
        res = self.client.get(CART_URL)
        self.assertEqual(res.status_code, 401)
        self.assertEqual(res.data['error']['code'], 'UNAUTHENTICATED')

    def test_get_cart_creates_empty_cart(self):
        res = self.client.get(CART_URL, **self.auth(self.user))
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data['items'], [])
        self.assertEqual(res.data['subtotal'], '0.00')
        self.assertEqual(res.data['item_count'], 0)
        self.assertTrue(Cart.objects.filter(user=self.user).exists())

    def test_add_item_returns_enriched_cart_with_server_price(self):
        res = self.post_item(self.product.id, 2)
        self.assertEqual(res.status_code, 201, res.data)
        item = res.data['items'][0]
        self.assertEqual(item['product_id'], self.product.id)
        self.assertEqual(item['quantity'], 2)
        self.assertEqual(item['unit_price'], '1000.00')
        self.assertEqual(item['line_total'], '2000.00')
        self.assertEqual(item['product']['name'], 'Bosch Drill')
        self.assertEqual(res.data['subtotal'], '2000.00')
        self.assertEqual(res.data['item_count'], 2)

    def test_client_supplied_price_is_ignored(self):
        res = self.post_item(self.product.id, 1, price='1.00', unit_price='1.00')
        self.assertEqual(res.status_code, 201)
        self.assertEqual(res.data['subtotal'], '1000.00')
        self.assertEqual(res.data['items'][0]['unit_price'], '1000.00')

    def test_discount_price_is_used_when_lower(self):
        self.product.discount_price = Decimal('800.00')
        self.product.save()
        res = self.post_item(self.product.id, 2)
        self.assertEqual(res.data['items'][0]['unit_price'], '800.00')
        self.assertEqual(res.data['subtotal'], '1600.00')

    def test_adding_same_product_merges_quantities(self):
        self.post_item(self.product.id, 2)
        res = self.post_item(self.product.id, 3)
        self.assertEqual(res.status_code, 201)
        self.assertEqual(len(res.data['items']), 1)
        self.assertEqual(res.data['items'][0]['quantity'], 5)
        self.assertEqual(res.data['item_count'], 5)

    def test_cannot_exceed_available_stock(self):
        over = self.post_item(self.product.id, 11)
        self.assertEqual(over.status_code, 400)
        self.assertEqual(over.data['error']['code'], 'INSUFFICIENT_STOCK')

        self.post_item(self.product.id, 8)
        merge_over = self.post_item(self.product.id, 3)
        self.assertEqual(merge_over.status_code, 400)
        self.assertEqual(merge_over.data['error']['code'], 'INSUFFICIENT_STOCK')
        cart = Cart.objects.get(user=self.user)
        self.assertEqual(cart.item_count, 8)

    def test_invalid_product_and_quantity_fail_cleanly(self):
        missing = self.post_item(999999, 1)
        self.assertEqual(missing.status_code, 404)
        self.assertEqual(missing.data['error']['code'], 'PRODUCT_NOT_FOUND')

        inactive = Product.objects.create(
            sku='OFF-1', name='Inactive', price=Decimal('10.00'), cost_price=Decimal('5.00'),
            category=self.category, stock_quantity=5, is_active=False,
        )
        inactive_res = self.post_item(inactive.id, 1)
        self.assertEqual(inactive_res.status_code, 404)

        for qty in [0, -1, 'abc', 1.5]:
            bad = self.post_item(self.product.id, qty)
            self.assertEqual(bad.status_code, 400, qty)
            self.assertEqual(bad.data['error']['code'], 'INVALID_QUANTITY')

    def test_patch_item_updates_quantity(self):
        self.post_item(self.product.id, 1)
        res = self.client.patch(
            f'{CART_URL}items/{self.product.id}/', {'quantity': 4}, format='json', **self.auth(self.user),
        )
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(res.data['items'][0]['quantity'], 4)
        self.assertEqual(res.data['subtotal'], '4000.00')

    def test_patch_item_rejects_missing_invalid_or_excess_quantity(self):
        self.post_item(self.product.id, 1)
        missing = self.client.patch(f'{CART_URL}items/{self.product.id}/', {}, format='json', **self.auth(self.user))
        self.assertEqual(missing.status_code, 400)
        self.assertEqual(missing.data['error']['code'], 'INVALID_QUANTITY')

        garbage = self.client.patch(
            f'{CART_URL}items/{self.product.id}/', {'quantity': 'abc'}, format='json', **self.auth(self.user),
        )
        self.assertEqual(garbage.status_code, 400)
        self.assertEqual(Cart.objects.get(user=self.user).item_count, 1)

        excess = self.client.patch(
            f'{CART_URL}items/{self.product.id}/', {'quantity': 50}, format='json', **self.auth(self.user),
        )
        self.assertEqual(excess.status_code, 400)
        self.assertEqual(excess.data['error']['code'], 'INSUFFICIENT_STOCK')

    def test_patch_zero_removes_item_and_delete_removes_item(self):
        self.post_item(self.product.id, 2)
        zero = self.client.patch(
            f'{CART_URL}items/{self.product.id}/', {'quantity': 0}, format='json', **self.auth(self.user),
        )
        self.assertEqual(zero.status_code, 200)
        self.assertEqual(zero.data['items'], [])

        self.post_item(self.product.id, 2)
        deleted = self.client.delete(f'{CART_URL}items/{self.product.id}/', **self.auth(self.user))
        self.assertEqual(deleted.status_code, 200)
        self.assertEqual(deleted.data['items'], [])

    def test_unknown_cart_item_returns_404(self):
        patch = self.client.patch(
            f'{CART_URL}items/{self.product.id}/', {'quantity': 1}, format='json', **self.auth(self.user),
        )
        self.assertEqual(patch.status_code, 404)
        self.assertEqual(patch.data['error']['code'], 'ITEM_NOT_FOUND')

        delete = self.client.delete(f'{CART_URL}items/{self.product.id}/', **self.auth(self.user))
        self.assertEqual(delete.status_code, 404)

    def test_clear_cart(self):
        self.post_item(self.product.id, 2)
        res = self.client.post(f'{CART_URL}clear/', {}, format='json', **self.auth(self.user))
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data['items'], [])
        self.assertEqual(res.data['subtotal'], '0.00')
        self.assertEqual(res.data['item_count'], 0)

    def test_cart_is_scoped_to_user(self):
        other = self.make_user(email='other@gmail.com')
        self.post_item(self.product.id, 2)
        res = self.client.get(CART_URL, **self.auth(other))
        self.assertEqual(res.data['items'], [])
        self.assertEqual(res.data['item_count'], 0)
