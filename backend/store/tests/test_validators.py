from django.core.exceptions import ValidationError
from django.test import SimpleTestCase

from store.validators import (
    is_valid_google_email, is_valid_phone, normalize_phone,
    validate_google_email, validate_password_strength, validate_phone_number,
)


class GoogleEmailValidatorTests(SimpleTestCase):
    def test_accepts_gmail_and_googlemail(self):
        for email in ['aarav@gmail.com', 'A.B+tag@googlemail.com', 'first.last@gmail.com']:
            self.assertTrue(is_valid_google_email(email), email)
            validate_google_email(email)

    def test_accepts_google_workspace_domains(self):
        for email in ['teacher@school.edu.google.com', 'staff@company.googlemail.com']:
            self.assertTrue(is_valid_google_email(email), email)

    def test_rejects_non_google_domains(self):
        for email in ['aarav@yahoo.com', 'demo@example.com', 'a@mail.com', 'user@notgoogle.com']:
            self.assertFalse(is_valid_google_email(email), email)
            with self.assertRaises(ValidationError):
                validate_google_email(email)

    def test_rejects_malformed_addresses(self):
        for email in ['', 'plain', 'a@@gmail.com', '..a@gmail.com', 'a..b@gmail.com',
                      'a@gmail', '@gmail.com', 'a b@gmail.com', 'a@.gmail.com']:
            self.assertFalse(is_valid_google_email(email), email)
            with self.assertRaises(ValidationError):
                validate_google_email(email)

    def test_rejects_lookalike_suffix(self):
        # "google.com.evil.example" must not pass the workspace suffix rule.
        self.assertFalse(is_valid_google_email('a@google.com.evil.example'))
        self.assertFalse(is_valid_google_email('a@gmail.com.evil.example'))


class PhoneValidatorTests(SimpleTestCase):
    def test_normalizes_formatting_and_keeps_country_code(self):
        self.assertEqual(normalize_phone('+977 981-234-5678'), '+9779812345678')
        self.assertEqual(normalize_phone('(984) 123 4567'), '9841234567')
        self.assertEqual(normalize_phone('+1 (415) 555-2671'), '+14155552671')
        self.assertEqual(normalize_phone(' 01-4412345 '), '014412345')
        self.assertEqual(normalize_phone('+977.61.461234'), '+97761461234')

    def test_accepts_any_number_regardless_of_prefix(self):
        for phone in [
            '9812345678', '9712345678', '+977 9812345678', '98 4123 4567',
            '01-4412345', '061-461234', '+977-1-4412345',
            '5551234567', '+1 (415) 555-2671', '+44 20 7946 0958',
            '1234567', '+123456789012345', '0101234567', '9912345678',
            '700123456', '1234567890',
        ]:
            self.assertTrue(is_valid_phone(phone), phone)
            self.assertTrue(validate_phone_number(phone))

    def test_returns_normalised_value(self):
        self.assertEqual(validate_phone_number(' +977 980-111-2222 '), '+9779801112222')
        self.assertEqual(validate_phone_number('(555) 123-4567'), '5551234567')

    def test_rejects_wrong_lengths_and_junk(self):
        for phone in ['', '   ', '12345', '123456', '1234567890123456', 'abc', 'abc1234567',
                      '9812345678x', '+', '+ 1234567abc', '++123456789', 'phone:9812345678']:
            self.assertFalse(is_valid_phone(phone), phone)
            with self.assertRaises(ValidationError):
                validate_phone_number(phone)

    def test_error_messages(self):
        with self.assertRaisesMessage(ValidationError, 'Phone number is required'):
            validate_phone_number('')
        with self.assertRaisesMessage(ValidationError, '7-15 digits'):
            validate_phone_number('12345')
        with self.assertRaisesMessage(ValidationError, '7-15 digits'):
            validate_phone_number('1234567890123456')


class PasswordValidatorTests(SimpleTestCase):
    def test_accepts_strong_password(self):
        validate_password_strength('StrongPass!234')

    def test_rejects_short_common_and_numeric_passwords(self):
        for password in ['Ab1!', 'password', '12345678']:
            with self.assertRaises(ValidationError, msg=password):
                validate_password_strength(password)
