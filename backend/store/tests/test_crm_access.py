from store.models import AuditLog, Product, User
from store.permissions import Role

from .base_crm import CRMBaseTestCase

ALL = Role.STAFF_ROLES
DASHBOARD = (Role.OWNER, Role.STORE_ADMIN, Role.STORE_MANAGER, Role.SALES_MANAGER, Role.ACCOUNTANT)
INVENTORY_ROLES = (
    Role.OWNER, Role.STORE_ADMIN, Role.STORE_MANAGER, Role.INVENTORY_MANAGER, Role.PRODUCT_MANAGER,
)
LEDGER_ROLES = (
    Role.OWNER, Role.STORE_ADMIN, Role.STORE_MANAGER, Role.INVENTORY_MANAGER, Role.ACCOUNTANT,
)
PURCHASING_ROLES = (
    Role.OWNER, Role.STORE_ADMIN, Role.STORE_MANAGER, Role.INVENTORY_MANAGER, Role.ACCOUNTANT,
)
SALES_ROLES = (Role.OWNER, Role.STORE_ADMIN, Role.STORE_MANAGER, Role.SALES_MANAGER, Role.SUPPORT)
CUSTOMER_ROLES = (
    Role.OWNER, Role.STORE_ADMIN, Role.STORE_MANAGER, Role.SALES_MANAGER, Role.SUPPORT,
    Role.ACCOUNTANT,
)
MARKETING_ROLES = (Role.OWNER, Role.STORE_ADMIN, Role.STORE_MANAGER, Role.SALES_MANAGER)
FINANCE_ROLES = (Role.OWNER, Role.STORE_ADMIN, Role.STORE_MANAGER, Role.ACCOUNTANT)
CMS_ROLES = (Role.OWNER, Role.STORE_ADMIN, Role.STORE_MANAGER, Role.PRODUCT_MANAGER)
SETTINGS = (Role.OWNER, Role.STORE_ADMIN)

READ_MATRIX = [
    ('/api/v1/crm/dashboard/', DASHBOARD),
    ('/api/v1/crm/analytics/summary/', DASHBOARD),
    ('/api/v1/crm/analytics/sales/', DASHBOARD),
    ('/api/v1/crm/analytics/top-products/', DASHBOARD),
    ('/api/v1/crm/analytics/inventory-health/', DASHBOARD + (Role.INVENTORY_MANAGER,)),
    ('/api/v1/crm/products/', ALL),
    ('/api/v1/crm/product-variants/', ALL),
    ('/api/v1/crm/categories/', ALL),
    ('/api/v1/crm/brands/', ALL),
    ('/api/v1/crm/inventory/', INVENTORY_ROLES),
    ('/api/v1/crm/inventory/low-stock/', INVENTORY_ROLES),
    ('/api/v1/crm/inventory/valuation/', INVENTORY_ROLES),
    ('/api/v1/crm/stock-movements/', LEDGER_ROLES),
    ('/api/v1/crm/warehouses/', INVENTORY_ROLES),
    ('/api/v1/crm/stock-transfers/', INVENTORY_ROLES),
    ('/api/v1/crm/suppliers/', PURCHASING_ROLES),
    ('/api/v1/crm/purchase-orders/', PURCHASING_ROLES),
    ('/api/v1/crm/supplier-payments/', PURCHASING_ROLES),
    ('/api/v1/crm/orders/', SALES_ROLES),
    ('/api/v1/crm/returns/', SALES_ROLES),
    ('/api/v1/crm/customers/', CUSTOMER_ROLES),
    ('/api/v1/crm/coupons/', MARKETING_ROLES),
    ('/api/v1/crm/promotions/', MARKETING_ROLES),
    ('/api/v1/crm/banners/', MARKETING_ROLES),
    ('/api/v1/crm/payments/', FINANCE_ROLES),
    ('/api/v1/crm/refunds/', FINANCE_ROLES),
    ('/api/v1/crm/expenses/', FINANCE_ROLES),
    ('/api/v1/crm/finance/summary/', FINANCE_ROLES),
    ('/api/v1/crm/shipping-zones/', SETTINGS),
    ('/api/v1/crm/notification-templates/', SETTINGS),
    ('/api/v1/crm/staff/', SETTINGS),
    ('/api/v1/crm/audit-logs/', SETTINGS),
    ('/api/v1/crm/cms/', CMS_ROLES),
    ('/api/v1/crm/settings/', SETTINGS),
    ('/api/v1/crm/card-settings/', ALL),
    ('/api/v1/crm/reviews/', ALL),
]


class CRMAccessMatrixTests(CRMBaseTestCase):
    def test_anonymous_gets_401(self):
        for url in ('/api/v1/crm/dashboard/', '/api/v1/crm/products/', '/api/v1/crm/orders/', '/api/v1/crm/cms/'):
            self.assertEqual(self.client.get(url).status_code, 401, url)

    def test_customer_and_inactive_staff_get_403(self):
        customer_headers = self.auth(self.customer)
        for url, _ in READ_MATRIX:
            self.assertEqual(self.client.get(url, **customer_headers).status_code, 403, url)
        inactive = self.staff[Role.SALES_MANAGER]
        inactive.is_active = False
        inactive.save(update_fields=['is_active'])
        res = self.client.get('/api/v1/crm/orders/', **self.staff_headers[Role.SALES_MANAGER])
        # SimpleJWT rejects tokens of deactivated users (401) before role checks.
        self.assertIn(res.status_code, (401, 403))

    def test_full_role_read_matrix(self):
        # Owner (and superusers) can read everything.
        for url, _roles in READ_MATRIX:
            res = self.client.get(url, **self.owner_headers)
            self.assertEqual(res.status_code, 200, f'owner GET {url} -> {res.status_code} {getattr(res, "data", None)}')
        # Every staff role: 200 when allowed, 403 otherwise.
        for role, headers in self.staff_headers.items():
            for url, roles in READ_MATRIX:
                res = self.client.get(url, **headers)
                expected = 200 if role in roles else 403
                self.assertEqual(res.status_code, expected, f'{role} GET {url} expected {expected} got {res.status_code}')

    def test_write_role_boundaries(self):
        payload = {
            'sku': 'NEW-ACCESS-1', 'name': 'Access Test Drill', 'price': '900.00',
            'cost_price': '600.00', 'category': self.category.id,
        }
        # Support & sales manager can read products but not create.
        for role in (Role.SUPPORT, Role.SALES_MANAGER, Role.INVENTORY_MANAGER, Role.ACCOUNTANT):
            res = self.client.post('/api/v1/crm/products/', payload, format='json', **self.staff_headers[role])
            self.assertEqual(res.status_code, 403, role)
        # Product manager can create.
        res = self.client.post('/api/v1/crm/products/', payload, format='json', **self.staff_headers[Role.PRODUCT_MANAGER])
        self.assertEqual(res.status_code, 201, res.data)
        product_id = res.data['id']
        # Support cannot see cost_price; product manager & accountant can.
        res = self.client.get(f'/api/v1/crm/products/{product_id}/', **self.staff_headers[Role.SUPPORT])
        self.assertEqual(res.status_code, 200)
        self.assertNotIn('cost_price', res.data)
        res = self.client.get(f'/api/v1/crm/products/{product_id}/', **self.staff_headers[Role.PRODUCT_MANAGER])
        self.assertEqual(res.data['cost_price'], '600.00')
        res = self.client.get(f'/api/v1/crm/products/{product_id}/', **self.staff_headers[Role.ACCOUNTANT])
        self.assertEqual(res.data['cost_price'], '600.00')

        # Inventory: product manager can read, not adjust; inventory manager can adjust.
        self.assertEqual(
            self.client.get('/api/v1/crm/inventory/', **self.staff_headers[Role.PRODUCT_MANAGER]).status_code, 200,
        )
        adjust = {'change': 5, 'reason': 'incoming'}
        self.assertEqual(
            self.client.post(f'/api/v1/crm/inventory/{self.product.id}/adjust/', adjust, format='json', **self.staff_headers[Role.PRODUCT_MANAGER]).status_code,
            403,
        )
        res = self.client.post(
            f'/api/v1/crm/inventory/{self.product.id}/adjust/', adjust, format='json', **self.staff_headers[Role.INVENTORY_MANAGER],
        )
        self.assertEqual(res.status_code, 200, res.data)
        # Support cannot read inventory.
        self.assertEqual(self.client.get('/api/v1/crm/inventory/', **self.staff_headers[Role.SUPPORT]).status_code, 403)

        # Marketing: sales manager reads, cannot mutate.
        self.assertEqual(self.client.get('/api/v1/crm/coupons/', **self.staff_headers[Role.SALES_MANAGER]).status_code, 200)
        res = self.client.post('/api/v1/crm/coupons/', {'code': 'X1', 'discount_type': 'percent', 'discount_value': '5.00'}, format='json', **self.staff_headers[Role.SALES_MANAGER])
        self.assertEqual(res.status_code, 403)
        res = self.client.post('/api/v1/crm/coupons/', {'code': 'X1', 'discount_type': 'percent', 'discount_value': '5.00'}, format='json', **self.staff_headers[Role.STORE_MANAGER])
        self.assertEqual(res.status_code, 201, res.data)

        # Finance: accountant writes refunds/expenses; store manager cannot.
        expense = {'category': 'rent', 'description': 'Shop rent', 'amount': '15000.00'}
        self.assertEqual(self.client.post('/api/v1/crm/expenses/', expense, format='json', **self.staff_headers[Role.STORE_MANAGER]).status_code, 403)
        res = self.client.post('/api/v1/crm/expenses/', expense, format='json', **self.staff_headers[Role.ACCOUNTANT])
        self.assertEqual(res.status_code, 201, res.data)

        # CMS: product manager reads, cannot patch; store manager can patch.
        self.assertEqual(self.client.get('/api/v1/crm/cms/', **self.staff_headers[Role.PRODUCT_MANAGER]).status_code, 200)
        self.assertEqual(
            self.client.patch('/api/v1/crm/cms/', {'business_name': 'Hacked'}, format='json', **self.staff_headers[Role.PRODUCT_MANAGER]).status_code,
            403,
        )
        res = self.client.patch('/api/v1/crm/cms/', {'business_name': 'Smart Hardware'}, format='json', **self.staff_headers[Role.STORE_MANAGER])
        self.assertEqual(res.status_code, 200, res.data)

        # Settings: only owner/store_admin.
        self.assertEqual(self.client.get('/api/v1/crm/settings/', **self.staff_headers[Role.STORE_MANAGER]).status_code, 403)
        self.assertEqual(self.client.patch('/api/v1/crm/settings/', {'tax_rate': '0.10'}, format='json', **self.staff_headers[Role.STORE_ADMIN]).status_code, 200)
        # Audit log captured product creation.
        self.assertTrue(AuditLog.objects.filter(model_name='Product', action='create', object_id=str(product_id)).exists())


class StaffManagementTests(CRMBaseTestCase):
    def test_owner_creates_staff_and_audit_is_written(self):
        payload = {
            'first_name': 'Sita', 'last_name': 'Rai', 'email': 'sita.rai@smarthardware.com.np',
            'role': Role.SUPPORT, 'password': 'StrongPass!234', 'phone': '9812345678',
        }
        res = self.client.post('/api/v1/crm/staff/', payload, format='json', **self.owner_headers)
        self.assertEqual(res.status_code, 201, res.data)
        self.assertEqual(res.data['role'], Role.SUPPORT)
        self.assertNotIn('password', res.data)
        created = User.objects.get(email='sita.rai@smarthardware.com.np')
        self.assertTrue(created.check_password('StrongPass!234'))
        self.assertFalse(created.is_staff)
        self.assertTrue(AuditLog.objects.filter(model_name='User', action='create', object_id=str(created.id)).exists())
        # New staff can log in and read allowed CRM module.
        login = self.client.post('/api/v1/auth/login/', {'email': 'sita.rai@smarthardware.com.np', 'password': 'StrongPass!234'}, format='json')
        self.assertEqual(login.status_code, 200, login.data)
        self.assertEqual(login.data['user']['role'], Role.SUPPORT)

    def test_staff_creation_validation(self):
        base = {
            'first_name': 'Weak', 'email': 'weak.staff@smarthardware.com.np', 'role': Role.SUPPORT,
            'password': '123',
        }
        res = self.client.post('/api/v1/crm/staff/', base, format='json', **self.owner_headers)
        self.assertEqual(res.status_code, 400)
        base['password'] = 'StrongPass!234'
        res = self.client.post('/api/v1/crm/staff/', base, format='json', **self.owner_headers)
        self.assertEqual(res.status_code, 201, res.data)
        # Duplicate email.
        res = self.client.post('/api/v1/crm/staff/', base, format='json', **self.owner_headers)
        self.assertEqual(res.status_code, 400)
        # Customer role rejected.
        res = self.client.post(
            '/api/v1/crm/staff/',
            {**base, 'email': 'x@smarthardware.com.np', 'role': Role.CUSTOMER}, format='json', **self.owner_headers,
        )
        self.assertEqual(res.status_code, 400)
        # Invalid phone.
        res = self.client.post(
            '/api/v1/crm/staff/',
            {**base, 'email': 'y@smarthardware.com.np', 'phone': '12345'}, format='json', **self.owner_headers,
        )
        self.assertEqual(res.status_code, 400)

    def test_store_admin_cannot_create_or_modify_owner(self):
        admin_headers = self.staff_headers[Role.STORE_ADMIN]
        res = self.client.post(
            '/api/v1/crm/staff/',
            {
                'first_name': 'Rival', 'email': 'rival.owner@smarthardware.com.np',
                'role': Role.OWNER, 'password': 'StrongPass!234',
            },
            format='json', **admin_headers,
        )
        self.assertEqual(res.status_code, 403)
        res = self.client.patch(
            f'/api/v1/crm/staff/{self.owner.id}/', {'first_name': 'Changed'}, format='json', **admin_headers,
        )
        self.assertEqual(res.status_code, 403)
        # Owner can create another owner.
        res = self.client.post(
            '/api/v1/crm/staff/',
            {
                'first_name': 'Second', 'email': 'second.owner@smarthardware.com.np',
                'role': Role.OWNER, 'password': 'StrongPass!234',
            },
            format='json', **self.owner_headers,
        )
        self.assertEqual(res.status_code, 201, res.data)

    def test_self_modification_and_deactivation_guards(self):
        admin = self.staff[Role.STORE_ADMIN]
        admin_headers = self.staff_headers[Role.STORE_ADMIN]
        res = self.client.patch(f'/api/v1/crm/staff/{admin.id}/', {'is_active': False}, format='json', **admin_headers)
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res.data['error']['code'], 'CANNOT_MODIFY_SELF')
        res = self.client.patch(f'/api/v1/crm/staff/{admin.id}/', {'role': Role.SUPPORT}, format='json', **admin_headers)
        self.assertEqual(res.status_code, 400)
        res = self.client.delete(f'/api/v1/crm/staff/{admin.id}/', **admin_headers)
        self.assertEqual(res.status_code, 400)
        # Can update own name/phone.
        res = self.client.patch(
            f'/api/v1/crm/staff/{admin.id}/', {'first_name': 'Manager', 'phone': '9800000000'},
            format='json', **admin_headers,
        )
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(res.data['first_name'], 'Manager')

    def test_delete_deactivates_staff_instead_of_deleting(self):
        target = self.staff[Role.SUPPORT]
        res = self.client.delete(f'/api/v1/crm/staff/{target.id}/', **self.owner_headers)
        self.assertEqual(res.status_code, 204)
        target.refresh_from_db()
        self.assertFalse(target.is_active)
        self.assertTrue(User.objects.filter(pk=target.id).exists())
        # Deactivated staff can no longer access CRM (token is rejected).
        res = self.client.get('/api/v1/crm/orders/', **self.staff_headers[Role.SUPPORT])
        self.assertIn(res.status_code, (401, 403))

    def test_customer_endpoint_list_excludes_customers(self):
        res = self.client.get('/api/v1/crm/staff/', **self.owner_headers)
        self.assertEqual(res.status_code, 200)
        emails = {row['email'] for row in res.data['results']}
        self.assertNotIn(self.customer.email, emails)
        self.assertIn(self.owner.email, emails)

    def test_audit_log_listing_filters(self):
        self.client.post(
            '/api/v1/crm/products/',
            {'sku': 'AUD-1', 'name': 'Audited', 'price': '100.00', 'cost_price': '50.00', 'category': self.category.id},
            format='json', **self.owner_headers,
        )
        res = self.client.get('/api/v1/crm/audit-logs/', {'model_name': 'Product', 'action': 'create'}, **self.owner_headers)
        self.assertEqual(res.status_code, 200)
        self.assertGreaterEqual(res.data['count'], 1)
        self.assertEqual(res.data['results'][0]['model_name'], 'Product')
        self.assertTrue(res.data['results'][0]['user_name'])
        self.assertEqual(self.client.get('/api/v1/crm/audit-logs/', **self.staff_headers[Role.ACCOUNTANT]).status_code, 403)
