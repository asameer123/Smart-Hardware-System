"""Shared server-side validators.

Mirrors the storefront rules in frontend/assets/js/utils.js:
- Email must be a Google account (gmail.com / googlemail.com, or Google Workspace
  subdomains of google.com / googlemail.com).
- Phone must be 7-15 digits, optionally preceded by + (country code). Any
  prefix/number is accepted; spaces, dashes, dots, slashes and brackets are
  ignored and formatting is stripped before storing.
- Passwords go through Django's configured AUTH_PASSWORD_VALIDATORS.
"""
import re

from django.contrib.auth import password_validation
from django.core.exceptions import ValidationError

GOOGLE_DOMAINS = frozenset({'gmail.com', 'googlemail.com'})

# Local part: alnum plus . _ % + - ; no leading/trailing/doubled dots (RFC 5321 cap 64).
LOCAL_PART_RE = re.compile(r'^[A-Za-z0-9](?:[A-Za-z0-9._%+-]{0,62}[A-Za-z0-9_%+-])?$')
DOMAIN_LABEL_RE = re.compile(r'^[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?$')

PHONE_RE = re.compile(r'^\+?\d{7,15}$')
PHONE_FORMAT_RE = re.compile(r'[\s\-().\[\]/]')


# --- Email ------------------------------------------------------------------

def is_google_domain(domain: str) -> bool:
    d = str(domain or '').strip().lower()
    if not d:
        return False
    if d in GOOGLE_DOMAINS:
        return True
    return bool(re.search(r'\.google(mail)?\.com$', d))


def _valid_domain_labels(domain: str) -> bool:
    labels = domain.split('.')
    return all(1 <= len(label) <= 63 and DOMAIN_LABEL_RE.match(label) for label in labels)


def is_valid_google_email(email: str) -> bool:
    value = str(email or '').strip()
    if not value or len(value) > 254 or value.count('@') != 1:
        return False
    local, domain = value.split('@', 1)
    if not local or '..' in local or not LOCAL_PART_RE.match(local):
        return False
    if not domain or '..' in domain or '.' not in domain or not _valid_domain_labels(domain):
        return False
    return is_google_domain(domain)


def validate_google_email(value: str) -> None:
    value = str(value or '').strip()
    if not value:
        raise ValidationError('Email is required.')
    if len(value) > 254:
        raise ValidationError('Email is too long.')
    if value.count('@') != 1:
        raise ValidationError('Enter a single valid email address.')
    local, domain = value.split('@', 1)
    if not local or local.startswith('.') or local.endswith('.') or '..' in local or not LOCAL_PART_RE.match(local):
        raise ValidationError('Enter a valid email address.')
    if not domain or '.' not in domain or '..' in domain or not _valid_domain_labels(domain):
        raise ValidationError('Enter a valid email address.')
    if not is_google_domain(domain):
        raise ValidationError('Use a Google account (@gmail.com).')


# --- Phone ------------------------------------------------------------------

def normalize_phone(phone) -> str:
    """Strip common formatting while keeping an optional leading +."""
    return PHONE_FORMAT_RE.sub('', str(phone or '').strip())


def is_valid_phone(phone) -> bool:
    return bool(PHONE_RE.match(normalize_phone(phone)))


def validate_phone_number(phone) -> str:
    """Accept any 7-15 digit number with an optional leading + and return it normalised."""
    s = normalize_phone(phone)
    if not s:
        raise ValidationError('Phone number is required.')
    if not PHONE_RE.match(s):
        raise ValidationError('Enter a valid phone number (7-15 digits, optional + country code).')
    return s


# --- Password ---------------------------------------------------------------

def validate_password_strength(password: str, user=None) -> None:
    """Run Django's configured password validators."""
    password_validation.validate_password(password, user=user)
