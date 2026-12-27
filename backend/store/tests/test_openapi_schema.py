from django.contrib.auth import get_user_model
from django.test import TestCase
from drf_spectacular.generators import SchemaGenerator
from rest_framework.test import APITestCase

from store.permissions import Role

User = get_user_model()

# Operations that intentionally take no request body.
BODYLESS_WRITES = {
    ('/api/v1/cart/clear/', 'post'),
    ('/api/v1/orders/{id}/cancel/', 'post'),
    ('/api/v1/notifications/mark_all_read/', 'post'),
    ('/api/v1/notifications/mark-all-read/', 'post'),
    ('/api/v1/notifications/{id}/read/', 'patch'),
    ('/api/v1/notifications/{id}/read/', 'post'),
}


class OpenAPISchemaTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.schema = SchemaGenerator().get_schema(request=None, public=True)
        cls.paths = cls.schema['paths']

    def test_schema_covers_storefront_crm_and_payment_endpoints(self):
        self.assertTrue(self.schema['openapi'].startswith('3.'))
        for path in [
            '/api/v1/auth/register/',
            '/api/v1/auth/login/',
            '/api/v1/products/',
            '/api/v1/cart/items/',
            '/api/v1/orders/',
            '/api/v1/payments/initiate/',
            '/api/v1/payments/webhook/test/',
            '/api/v1/crm/dashboard/',
            '/api/v1/crm/orders/{id}/',
            '/api/v1/crm/inventory/{id}/adjust/',
            '/api/v1/crm/products/{id}/card-config/',
        ]:
            self.assertIn(path, self.paths, path)
        self.assertGreaterEqual(len(self.paths), 140)

    def test_operations_have_typed_request_and_response_bodies(self):
        missing_bodies = []
        for path, item in self.paths.items():
            for method, operation in item.items():
                if method not in ('get', 'post', 'put', 'patch', 'delete'):
                    continue
                if method in ('post', 'put', 'patch') and 'requestBody' not in operation:
                    if (path, method) not in BODYLESS_WRITES:
                        missing_bodies.append((path, method))
                for code in ('200', '201'):
                    response = operation.get('responses', {}).get(code)
                    if response is not None and 'content' not in response:
                        missing_bodies.append((path, method, code))
        self.assertEqual(missing_bodies, [])

    def test_register_contract_and_jwt_security_scheme(self):
        register = self.paths['/api/v1/auth/register/']['post']
        body_ref = register['requestBody']['content']['application/json']['schema']['$ref']
        self.assertIn('Register', body_ref)
        self.assertIn('201', register['responses'])
        self.assertIn('jwtAuth', self.schema['components']['securitySchemes'])


class SchemaEndpointPermissionTests(APITestCase):
    def test_anonymous_and_customers_cannot_read_schema(self):
        self.assertIn(self.client.get('/api/schema/').status_code, (401, 403))

        customer = User.objects.create_user(
            username='schema-customer', email='schema.customer@gmail.com',
            password='StrongPass!234', phone='9812345678', role=Role.CUSTOMER,
        )
        self.client.force_authenticate(customer)
        self.assertEqual(self.client.get('/api/schema/').status_code, 403)

    def test_staff_can_read_yaml_schema(self):
        admin = User.objects.create_superuser(
            'schema-admin', 'schema-admin@smarthardware.com.np', 'StrongPass!234',
            role=Role.OWNER,
        )
        self.client.force_authenticate(admin)
        res = self.client.get('/api/schema/')
        self.assertEqual(res.status_code, 200)
        self.assertIn('openapi: 3.', res.content.decode('utf-8'))
