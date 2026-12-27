from rest_framework.settings import api_settings

from store.models import CustomerActivity, CustomerProfile, User
from store.permissions import Role

from .base import BaseAPITestCase

STRONG = 'StrongPass!234'


class RegisterTests(BaseAPITestCase):
    def payload(self, **overrides):
        data = {
            'name': 'Aarav Sharma', 'email': 'aarav@gmail.com', 'phone': '9812345678',
            'password': STRONG, 'confirm_password': STRONG,
        }
        data.update(overrides)
        return data

    def test_register_accepts_frontend_contract(self):
        res = self.client.post('/api/v1/auth/register/', self.payload(), format='json')
        self.assertEqual(res.status_code, 201, res.data)
        self.assertIn('access', res.data)
        self.assertIn('refresh', res.data)
        self.assertEqual(res.data['user']['email'], 'aarav@gmail.com')
        self.assertEqual(res.data['user']['name'], 'Aarav Sharma')
        self.assertEqual(res.data['user']['role'], Role.CUSTOMER)
        user = User.objects.get(email='aarav@gmail.com')
        self.assertEqual(user.phone, '9812345678')
        self.assertTrue(CustomerProfile.objects.filter(user=user).exists())
        self.assertTrue(CustomerActivity.objects.filter(customer=user, activity_type='registered').exists())

    def test_register_normalizes_phone_and_email_case(self):
        res = self.client.post('/api/v1/auth/register/', self.payload(
            email='Aarav.Sharma@Gmail.com', phone='+977 981-234-5678',
        ), format='json')
        self.assertEqual(res.status_code, 201, res.data)
        user = User.objects.get()
        self.assertEqual(user.email, 'aarav.sharma@gmail.com')
        self.assertEqual(user.phone, '+9779812345678')

    def test_register_accepts_numbers_without_98_prefix(self):
        for index, phone in enumerate(['5551234567', '01-4412345', '+1 (415) 555-2671', '9912345678']):
            res = self.client.post('/api/v1/auth/register/', self.payload(
                email=f'number{index}@gmail.com', phone=phone,
            ), format='json')
            self.assertEqual(res.status_code, 201, (phone, res.data))

    def test_register_rejects_non_google_email(self):
        res = self.client.post('/api/v1/auth/register/', self.payload(email='aarav@yahoo.com'), format='json')
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res.data['error']['code'], 'VALIDATION_ERROR')
        self.assertIn('email', res.data['error']['fields'])
        self.assertFalse(User.objects.exists())

    def test_register_rejects_invalid_phone(self):
        for phone in ['12345', '123456', '1234567890123456', 'abc1234567']:
            res = self.client.post('/api/v1/auth/register/', self.payload(phone=phone), format='json')
            self.assertEqual(res.status_code, 400, phone)
            self.assertIn('phone', res.data['error']['fields'])

    def test_register_rejects_password_mismatch(self):
        res = self.client.post('/api/v1/auth/register/', self.payload(confirm_password='OtherPass!234'), format='json')
        self.assertEqual(res.status_code, 400)
        self.assertIn('confirm_password', res.data['error']['fields'])

    def test_register_rejects_weak_password(self):
        res = self.client.post('/api/v1/auth/register/', self.payload(
            password='12345678', confirm_password='12345678',
        ), format='json')
        self.assertEqual(res.status_code, 400)
        self.assertIn('password', res.data['error']['fields'])

    def test_register_rejects_duplicate_email_case_insensitive(self):
        self.client.post('/api/v1/auth/register/', self.payload(), format='json')
        res = self.client.post('/api/v1/auth/register/', self.payload(email='AARAV@gmail.com'), format='json')
        self.assertEqual(res.status_code, 400)
        self.assertIn('email', res.data['error']['fields'])
        self.assertEqual(User.objects.count(), 1)

    def test_register_derives_name_from_email_when_omitted(self):
        data = self.payload(email='unique.person@gmail.com')
        data.pop('name')
        res = self.client.post('/api/v1/auth/register/', data, format='json')
        self.assertEqual(res.status_code, 201, res.data)
        self.assertEqual(res.data['user']['name'], 'unique.person')


class LoginAndSessionTests(BaseAPITestCase):
    def setUp(self):
        super().setUp()
        self.user = self.make_user(email='login@gmail.com', password=STRONG)

    def login(self, email='login@gmail.com', password=STRONG):
        return self.client.post('/api/v1/auth/login/', {'email': email, 'password': password}, format='json')

    def test_login_returns_tokens_and_user_role(self):
        res = self.login()
        self.assertEqual(res.status_code, 200, res.data)
        self.assertIn('access', res.data)
        self.assertIn('refresh', res.data)
        self.assertEqual(res.data['user']['email'], 'login@gmail.com')
        self.assertEqual(res.data['user']['role'], Role.CUSTOMER)

    def test_login_wrong_password_uses_error_envelope(self):
        res = self.login(password='WrongPass!234')
        self.assertEqual(res.status_code, 401)
        self.assertEqual(res.data['error']['code'], 'UNAUTHENTICATED')
        self.assertIn('message', res.data['error'])

    def test_me_requires_authentication_not_500(self):
        res = self.client.get('/api/v1/auth/me/')
        self.assertEqual(res.status_code, 401)
        self.assertEqual(res.data['error']['code'], 'UNAUTHENTICATED')

    def test_me_returns_profile(self):
        res = self.client.get('/api/v1/auth/me/', **self.auth(self.user))
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data['email'], 'login@gmail.com')
        self.assertEqual(res.data['name'], 'user1')
        self.assertFalse(res.data['is_crm_staff'])

    def test_me_patch_validates_phone_and_updates_profile(self):
        bad = self.client.patch('/api/v1/auth/me/', {'phone': '12345'}, format='json', **self.auth(self.user))
        self.assertEqual(bad.status_code, 400)
        self.assertIn('phone', bad.data['error']['fields'])

        good = self.client.patch(
            '/api/v1/auth/me/',
            {'name': 'Aarav Sharma', 'phone': '+977 9841234567', 'city': 'Lalitpur'},
            format='json', **self.auth(self.user),
        )
        self.assertEqual(good.status_code, 200, good.data)
        self.assertEqual(good.data['name'], 'Aarav Sharma')
        self.assertEqual(good.data['phone'], '+9779841234567')
        self.assertEqual(good.data['city'], 'Lalitpur')

    def test_refresh_rotates_and_blacklists_old_token(self):
        tokens = self.login().data
        res = self.client.post('/api/v1/auth/refresh/', {'refresh': tokens['refresh']}, format='json')
        self.assertEqual(res.status_code, 200, res.data)
        self.assertIn('access', res.data)
        self.assertIn('refresh', res.data)
        self.assertNotEqual(res.data['refresh'], tokens['refresh'])

        reused = self.client.post('/api/v1/auth/refresh/', {'refresh': tokens['refresh']}, format='json')
        self.assertEqual(reused.status_code, 401)
        refreshed = self.client.post('/api/v1/auth/refresh/', {'refresh': res.data['refresh']}, format='json')
        self.assertEqual(refreshed.status_code, 200)

    def test_invalid_refresh_token_rejected(self):
        res = self.client.post('/api/v1/auth/refresh/', {'refresh': 'not-a-token'}, format='json')
        self.assertEqual(res.status_code, 401)
        self.assertEqual(res.data['error']['code'], 'UNAUTHENTICATED')

    def test_logout_blacklists_refresh_token(self):
        tokens = self.login().data
        res = self.client.post('/api/v1/auth/logout/', {'refresh': tokens['refresh']}, format='json',
                               **self.auth(self.user))
        self.assertEqual(res.status_code, 205, res.data)
        reused = self.client.post('/api/v1/auth/refresh/', {'refresh': tokens['refresh']}, format='json')
        self.assertEqual(reused.status_code, 401)

    def test_logout_requires_auth_and_refresh_token(self):
        no_auth = self.client.post('/api/v1/auth/logout/', {'refresh': 'x'}, format='json')
        self.assertEqual(no_auth.status_code, 401)
        no_token = self.client.post('/api/v1/auth/logout/', {}, format='json', **self.auth(self.user))
        self.assertEqual(no_token.status_code, 400)
        self.assertEqual(no_token.data['error']['code'], 'INVALID_TOKEN')

    def test_auth_throttle_configuration_present(self):
        self.assertIn('auth', api_settings.DEFAULT_THROTTLE_RATES)
        self.assertEqual(api_settings.DEFAULT_THROTTLE_RATES['auth'], '60/min')

    def test_login_is_throttled_when_rate_exceeded(self):
        from unittest.mock import patch

        from rest_framework.throttling import ScopedRateThrottle

        with patch.dict(ScopedRateThrottle.THROTTLE_RATES, {'auth': '3/min'}):
            statuses = [self.login(password='WrongPass!234').status_code for _ in range(3)]
            self.assertEqual(statuses, [401, 401, 401])
            blocked = self.login(password='WrongPass!234')
            self.assertEqual(blocked.status_code, 429)
            self.assertEqual(blocked.data['error']['code'], 'THROTTLED')
            self.assertIn('Too many requests', blocked.data['error']['message'])
