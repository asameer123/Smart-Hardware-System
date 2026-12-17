"""
Smart Hardware — Shipping Engine
Calculates delivery fees based on zone, weight, and order value.
"""
from decimal import Decimal
from .models import ShippingZone


# Default shipping zones for Nepal
DEFAULT_ZONES = [
    {'name': 'Kathmandu Valley', 'description': 'Kathmandu, Lalitpur, Bhaktapur', 'base_fee': 100, 'per_kg_fee': 20, 'free_above': 5000},
    {'name': 'Outside Valley', 'description': 'Pokhara, Chitwan, Birgunj, etc.', 'base_fee': 250, 'per_kg_fee': 50, 'free_above': 10000},
    {'name': 'Remote Areas', 'description': 'Mountain and remote districts', 'base_fee': 500, 'per_kg_fee': 100, 'free_above': 20000},
]


def get_zone_for_city(city):
    """Determine shipping zone based on city name."""
    city_lower = city.lower()
    if any(k in city_lower for k in ['kathmandu', 'lalitpur', 'bhaktapur', 'kirtipur', 'madhyapur']):
        return 'Kathmandu Valley'
    elif any(k in city_lower for k in ['pokhara', 'chitwan', 'birgunj', 'butwal', 'nepalgunj', 'biratnagar', 'dharan', 'janakpur']):
        return 'Outside Valley'
    else:
        return 'Remote Areas'


def calculate_shipping(city, subtotal, total_weight_kg=Decimal('1.0')):
    """
    Calculate shipping fee for an order.

    Returns dict with:
        - zone: ShippingZone object
        - fee: calculated delivery fee
        - is_free: whether free shipping applies
        - estimated_days: estimated delivery days
    """
    zone_name = get_zone_for_city(city)

    try:
        zone = ShippingZone.objects.get(name=zone_name)
    except ShippingZone.DoesNotExist:
        # Fallback: create default zones if they don't exist
        ensure_default_zones()
        zone = ShippingZone.objects.get(name=zone_name)

    # Free shipping check
    if zone.free_above and subtotal >= zone.free_above:
        return {
            'zone': zone,
            'fee': Decimal('0.00'),
            'is_free': True,
            'estimated_days': 1 if zone.name == 'Kathmandu Valley' else 3,
        }

    # Weight-based calculation
    weight_fee = max(Decimal('0'), (total_weight_kg - Decimal('1.0')) * zone.per_kg_fee)
    fee = zone.base_fee + weight_fee

    # Estimated delivery days
    days_map = {
        'Kathmandu Valley': 1,
        'Outside Valley': 3,
        'Remote Areas': 7,
    }

    return {
        'zone': zone,
        'fee': fee.quantize(Decimal('0.01')),
        'is_free': False,
        'estimated_days': days_map.get(zone.name, 5),
    }


def ensure_default_zones():
    """Create default shipping zones if they don't exist."""
    for zone_data in DEFAULT_ZONES:
        ShippingZone.objects.get_or_create(
            name=zone_data['name'],
            defaults={
                'description': zone_data['description'],
                'base_fee': zone_data['base_fee'],
                'per_kg_fee': zone_data['per_kg_fee'],
                'free_above': zone_data['free_above'],
            }
        )
