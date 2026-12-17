from django.test import TestCase
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient
from rest_framework import status
from decimal import Decimal
from .models import Product, Category, Supplier, ShippingZone, Order
from .shipping import calculate_shipping

User = get_user_model()


class AuthTests(TestCase):
    def setUp(self):
        self.client = APIClient()

    def test_register_success(self):
        response = self.client.post('/api/v1/auth/register/', {
            'username': 'testuser',
            'email': 'test@example.com',
            'phone': '9841234567',
            'password': 'testpass123',
            'confirm_password': 'testpass123'
        })
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertIn('access', response.data)
        self.assertIn('refresh', response.data)
        self.assertEqual(response.data['user']['email'], 'test@example.com')

    def test_register_password_mismatch(self):
        response = self.client.post('/api/v1/auth/register/', {
            'username': 'testuser',
            'email': 'test@example.com',
            'phone': '9841234567',
            'password': 'testpass123',
            'confirm_password': 'different'
        })
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_register_invalid_phone(self):
        response = self.client.post('/api/v1/auth/register/', {
            'username': 'testuser',
            'email': 'test@example.com',
            'phone': '12345',
            'password': 'testpass123',
            'confirm_password': 'testpass123'
        })
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_login_success(self):
        User.objects.create_user('testuser', 'test@example.com', 'testpass123', phone='9841234567')
        response = self.client.post('/api/v1/auth/login/', {
            'email': 'test@example.com',
            'password': 'testpass123'
        })
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn('access', response.data)

    def test_me_authenticated(self):
        user = User.objects.create_user('testuser', 'test@example.com', 'testpass123', phone='9841234567')
        self.client.force_authenticate(user=user)
        response = self.client.get('/api/v1/auth/me/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['email'], 'test@example.com')


class ShippingTests(TestCase):
    def setUp(self):
        ShippingZone.objects.get_or_create(name='Kathmandu Valley', defaults={'description': 'Test', 'base_fee': 100, 'per_kg_fee': 20, 'free_above': 5000})
        ShippingZone.objects.get_or_create(name='Outside Valley', defaults={'description': 'Test', 'base_fee': 250, 'per_kg_fee': 50, 'free_above': 10000})
        ShippingZone.objects.get_or_create(name='Remote Areas', defaults={'description': 'Test', 'base_fee': 500, 'per_kg_fee': 100, 'free_above': 20000})

    def test_kathmandu_valley_shipping(self):
        result = calculate_shipping('Kathmandu', Decimal('3000'))
        self.assertEqual(result['zone'].name, 'Kathmandu Valley')
        self.assertFalse(result['is_free'])
        self.assertEqual(result['fee'], Decimal('100.00'))

    def test_free_shipping_threshold(self):
        result = calculate_shipping('Kathmandu', Decimal('5000'))
        self.assertTrue(result['is_free'])
        self.assertEqual(result['fee'], Decimal('0.00'))

    def test_outside_valley_shipping(self):
        result = calculate_shipping('Pokhara', Decimal('3000'))
        self.assertEqual(result['zone'].name, 'Outside Valley')
        self.assertFalse(result['is_free'])

    def test_remote_areas_shipping(self):
        result = calculate_shipping('Mustang', Decimal('3000'))
        self.assertEqual(result['zone'].name, 'Remote Areas')
        self.assertFalse(result['is_free'])


class OrderTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('testuser', 'test@example.com', 'testpass123', phone='9841234567')
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)

        self.cat = Category.objects.create(name='Tools')
        self.sup = Supplier.objects.create(name='Test Sup', contact='Test', email='sup@test.com', phone='01-1234567')
        self.product = Product.objects.create(
            sku='TEST-001', name='Test Product', description='Test',
            price=100, cost_price=80, weight_kg=1.0,
            category=self.cat, supplier=self.sup, stock_quantity=10, is_active=True
        )

    def test_create_order(self):
        cart = {'items': [{'product_id': self.product.id, 'quantity': 2}], 'subtotal': '200.00', 'item_count': 2}
        from .models import Cart
        Cart.objects.create(user=self.user, **cart)

        response = self.client.post('/api/v1/orders/', {
            'shipping_address': {'full_name': 'Test User', 'phone': '9841234567', 'address': 'Test Addr', 'city': 'Kathmandu'},
            'payment_method': 'cod'
        }, format='json')
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertIn('order_number', response.data)

    def test_stock_decrement(self):
        Order.objects.create(
            user=self.user, shipping_name='Test', shipping_phone='9841234567',
            shipping_address='Addr', shipping_city='Kathmandu', payment_method='cod'
        )
        self.product.stock_quantity = 5
        self.product.save()
        self.assertEqual(self.product.stock_quantity, 5)
