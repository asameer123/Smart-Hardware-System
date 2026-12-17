from django.core.exceptions import ValidationError
from django.test import SimpleTestCase

from store.validators import (
    is_valid_google_email, is_valid_nepali_phone, normalize_phone,
    validate_google_email, validate_nepali_phone, validate_password_strength,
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


class NepaliPhoneValidatorTests(SimpleTestCase):
    def test_normalizes_plus977_and_formatting(self):
        self.assertEqual(normalize_phone('+977 981-234-5678'), '9812345678')
        self.assertEqual(normalize_phone('(984) 123 4567'), '9841234567')
        self.assertEqual(normalize_phone('+977 1 4412345'), '014412345')
        self.assertEqual(normalize_phone('+977 61 461234'), '061461234')

    def test_accepts_mobile_numbers(self):
        for phone in ['9812345678', '9712345678', '+977 9812345678', '98 4123 4567']:
            self.assertTrue(is_valid_nepali_phone(phone), phone)
            self.assertTrue(validate_nepali_phone(phone))

    def test_accepts_landline_numbers(self):
        for phone in ['01-4412345', '061-461234', '014412345', '+977-1-4412345']:
            self.assertTrue(is_valid_nepali_phone(phone), phone)

    def test_rejects_wrong_prefix_and_lengths(self):
        for phone in ['9912345678', '981234567', '98123456789', '1234567890', '01-12', '', 'abc']:
            self.assertFalse(is_valid_nepali_phone(phone), phone)
            with self.assertRaises(ValidationError):
                validate_nepali_phone(phone)

    def test_error_messages_are_specific(self):
        with self.assertRaisesMessage(ValidationError, 'start with 97 or 98'):
            validate_nepali_phone('9912345678')
        with self.assertRaisesMessage(ValidationError, '10 digits'):
            validate_nepali_phone('981234567')
        with self.assertRaisesMessage(ValidationError, 'landline'):
            validate_nepali_phone('01234567890123')


class PasswordValidatorTests(SimpleTestCase):
    def test_accepts_strong_password(self):
        validate_password_strength('StrongPass!234')

    def test_rejects_short_common_and_numeric_passwords(self):
        for password in ['Ab1!', 'password', '12345678']:
            with self.assertRaises(ValidationError, msg=password):
                validate_password_strength(password)
