"""Shared server-side validators.

Mirrors the storefront rules in frontend/assets/js/utils.js:
- Email must be a Google account (gmail.com / googlemail.com, or Google Workspace
  subdomains of google.com / googlemail.com).
- Phone must be a Nepali mobile (97/98XXXXXXXX) or landline (0 + area code + number).
  +977 is accepted and normalised.
- Passwords go through Django's configured AUTH_PASSWORD_VALIDATORS.
"""
import re

from django.contrib.auth import password_validation
from django.core.exceptions import ValidationError

GOOGLE_DOMAINS = frozenset({'gmail.com', 'googlemail.com'})

# Local part: alnum plus . _ % + - ; no leading/trailing/doubled dots (RFC 5321 cap 64).
LOCAL_PART_RE = re.compile(r'^[A-Za-z0-9](?:[A-Za-z0-9._%+-]{0,62}[A-Za-z0-9_%+-])?$')
DOMAIN_LABEL_RE = re.compile(r'^[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?$')

NEPALI_MOBILE_RE = re.compile(r'^9[78]\d{8}$')
NEPALI_LANDLINE_RE = re.compile(r'^0\d{1,2}\d{5,7}$')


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
    """Strip formatting and normalise +977 / trunk-0 differences."""
    s = str(phone or '').strip()
    s = re.sub(r'[\s\-().]', '', s)
    if s.startswith('+'):
        s = s[1:]
    if s.startswith('977'):
        s = s[3:]
        # International landlines lose the leading 0; restore the trunk 0.
        if re.match(r'^[1-9]', s) and not re.match(r'^9[78]', s):
            s = '0' + s
    return s


def is_valid_nepali_phone(phone) -> bool:
    s = normalize_phone(phone)
    return bool(NEPALI_MOBILE_RE.match(s) or NEPALI_LANDLINE_RE.match(s))


def validate_nepali_phone(phone) -> str:
    """Validate and return the normalised number."""
    s = normalize_phone(phone)
    if not s:
        raise ValidationError('Phone number is required.')
    if NEPALI_MOBILE_RE.match(s) or NEPALI_LANDLINE_RE.match(s):
        return s
    if s.startswith('9'):
        if re.match(r'^9[78]', s):
            raise ValidationError('Nepali mobile numbers are 10 digits, e.g. 9812345678.')
        raise ValidationError('Nepali mobile numbers start with 97 or 98.')
    if s.startswith('0'):
        raise ValidationError('Enter a Nepali landline, e.g. 01-4412345 or 061-461234.')
    raise ValidationError('Enter a Nepali mobile (98XXXXXXXX) or landline (01-XXXXXXX) number.')


# --- Password ---------------------------------------------------------------

def validate_password_strength(password: str, user=None) -> None:
    """Run Django's configured password validators."""
    password_validation.validate_password(password, user=user)
