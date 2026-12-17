"""Product card presentation config: schema validation + resolution.

Card config is pure data (whitelisted keys, typed values, validated enums).
It is never executable code and never trusted from the client without checks.
"""
import re
from copy import deepcopy

from ..models import ProductCardSettings, default_card_config
from .errors import ServiceError

HEX_COLOR_RE = re.compile(r'^#[0-9A-Fa-f]{6}$')

ENUMS = {
    'image_ratio': {'1:1', '4:3', '3:4', '16:9'},
    'image_fit': {'cover', 'contain'},
    'button_style': {'primary', 'secondary', 'outline', 'ghost'},
    'font_family': {'body', 'heading', 'mono'},
    'spacing': {'compact', 'comfortable', 'spacious'},
    'view': {'grid', 'list'},
}

COLOR_KEYS = {'background_color', 'text_color', 'border_color'}
TEXT_KEYS = {'add_to_cart_text', 'badge_text'}

INT_RANGES = {
    'border_radius': (0, 48),
}


def validate_card_config(config):
    """Return a merged, validated config or raise ServiceError."""
    if config is None:
        return default_card_config()
    if not isinstance(config, dict):
        raise ServiceError('INVALID_CARD_CONFIG', 'Card config must be an object.')

    defaults = default_card_config()
    unknown = sorted(set(config) - set(defaults))
    if unknown:
        raise ServiceError('INVALID_CARD_CONFIG', f'Unknown card config keys: {", ".join(unknown)}.')

    merged = {**deepcopy(defaults), **config}
    for key, value in merged.items():
        default_value = defaults[key]
        if isinstance(default_value, bool):
            if not isinstance(value, bool):
                raise ServiceError('INVALID_CARD_CONFIG', f'{key} must be true or false.')
        elif isinstance(default_value, int):
            if isinstance(value, bool) or not isinstance(value, int):
                raise ServiceError('INVALID_CARD_CONFIG', f'{key} must be an integer.')
            low, high = INT_RANGES[key]
            if not (low <= value <= high):
                raise ServiceError('INVALID_CARD_CONFIG', f'{key} must be between {low} and {high}.')
        elif isinstance(default_value, str):
            if not isinstance(value, str):
                raise ServiceError('INVALID_CARD_CONFIG', f'{key} must be a string.')
            if key in ENUMS and value not in ENUMS[key]:
                allowed = ', '.join(sorted(ENUMS[key]))
                raise ServiceError('INVALID_CARD_CONFIG', f'{key} must be one of: {allowed}.')
            if key in COLOR_KEYS and not HEX_COLOR_RE.match(value):
                raise ServiceError('INVALID_CARD_CONFIG', f'{key} must be a 6-digit hex color like #1B1C1A.')
            if key in TEXT_KEYS and len(value) > 40:
                raise ServiceError('INVALID_CARD_CONFIG', f'{key} must be at most 40 characters.')
    return merged


def resolve_card_config(product=None):
    """Resolution order: model default -> product override -> per-product card settings."""
    defaults = default_card_config()
    preset = ProductCardSettings.objects.filter(
        product__isnull=True, is_default=True, is_published=True,
    ).first()
    config = deepcopy(defaults)
    if preset and preset.config:
        config.update({k: v for k, v in preset.config.items() if k in defaults})
    if product is not None:
        if isinstance(product.card_override, dict):
            config.update({k: v for k, v in product.card_override.items() if k in defaults})
        card_settings = getattr(product, 'card_settings', None)
        if card_settings is not None and card_settings.is_published and isinstance(card_settings.config, dict):
            config.update({k: v for k, v in card_settings.config.items() if k in defaults})
    return config
