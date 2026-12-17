from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.utils.text import slugify

from store.models import (
    Brand, Category, Product, ProductCardSettings, ShippingZone,
    StorefrontSettings, Supplier, Warehouse, default_card_config,
)
from store.permissions import Role

User = get_user_model()


class Command(BaseCommand):
    help = 'Seed the database with initial hardware store data'

    def handle(self, *args, **kwargs):
        self.stdout.write('Seeding database...')

        # Admin / owner
        if not User.objects.filter(email='admin@smarthardware.com.np').exists():
            User.objects.create_superuser(
                'admin', 'admin@smarthardware.com.np', 'admin123',
                phone='9841234567', role=Role.OWNER,
            )
            self.stdout.write('  Created admin user (admin@smarthardware.com.np / admin123)')

        # Demo customer (non-Google email allowed for a pre-seeded demo account only)
        if not User.objects.filter(email='demo@example.com').exists():
            User.objects.create_user(
                'demo', 'demo@example.com', 'demo1234',
                phone='9841234568', role=Role.CUSTOMER,
            )
            self.stdout.write('  Created demo user (demo@example.com / demo1234)')

        # Shipping zones
        zones = [
            {'name': 'Kathmandu Valley', 'description': 'Kathmandu, Lalitpur, Bhaktapur', 'base_fee': 100, 'per_kg_fee': 20, 'free_above': 5000},
            {'name': 'Outside Valley', 'description': 'Pokhara, Chitwan, Birgunj, etc.', 'base_fee': 250, 'per_kg_fee': 50, 'free_above': 10000},
            {'name': 'Remote Areas', 'description': 'Mountain and remote districts', 'base_fee': 500, 'per_kg_fee': 100, 'free_above': 20000},
        ]
        for z in zones:
            ShippingZone.objects.get_or_create(name=z['name'], defaults=z)
        self.stdout.write(f'  Created {len(zones)} shipping zones')

        # Default warehouse, storefront settings and default card preset
        Warehouse.objects.get_or_create(code='MAIN', defaults={'name': 'Main Warehouse', 'city': 'Kathmandu'})
        StorefrontSettings.load()
        ProductCardSettings.objects.get_or_create(
            product=None, is_default=True,
            defaults={'name': 'Default card', 'config': default_card_config()},
        )

        # Categories (parent referenced by name so seeding is order-independent)
        cat_data = [
            ('Electrical', None, 24),
            ('Switches', 'Electrical', 8), ('Wires', 'Electrical', 10), ('Lights', 'Electrical', 6),
            ('Plumbing', None, 18),
            ('Pipes', 'Plumbing', 8), ('Fittings', 'Plumbing', 10),
            ('Tools', None, 22),
            ('Power Tools', 'Tools', 12), ('Hand Tools', 'Tools', 10),
            ('Pumps', None, 8),
            ('Hardware', None, 15),
        ]
        cats = {}
        for name, parent_name, count in cat_data:
            cat, _ = Category.objects.get_or_create(
                name=name,
                defaults={
                    'parent': cats.get(parent_name),
                    'product_count': count,
                    'slug': slugify(name),
                },
            )
            cats[name] = cat
        self.stdout.write(f'  Created {len(cats)} categories')

        # Brands
        brands = {}
        for name in ['Bosch', 'Finolex', 'Havells', 'BrightLight', 'PumpTech', 'ToolMaster']:
            brand, _ = Brand.objects.get_or_create(
                name=name, defaults={'slug': slugify(name), 'is_active': True},
            )
            brands[name] = brand

        # Suppliers
        sup_data = [
            ('Bosch Nepal', 'Sales Team', 'sales@bosch.com.np', '01-4567890'),
            ('PVC Solutions', 'Bikash Shrestha', 'bikash@pvcsolutions.com.np', '01-4567891'),
            ('ElectroWire Co.', 'Nirmala Adhikari', 'nirmala@electrowire.com.np', '01-4567892'),
            ('BrightLight', 'Prakash Karki', 'prakash@brightlight.com.np', '01-4567893'),
            ('PumpTech', 'Sanjita Rai', 'sanjita@pumptech.com.np', '01-4567894'),
            ('ToolMaster', 'Rajesh Lama', 'rajesh@toolmaster.com.np', '01-4567895'),
        ]
        sups = {}
        for name, contact, email, phone in sup_data:
            sup, _ = Supplier.objects.get_or_create(
                name=name,
                defaults={'contact': contact, 'email': email, 'phone': phone},
            )
            sups[name] = sup
        self.stdout.write(f'  Created {len(sups)} suppliers')

        # Products: (sku, name, price, old_price, cost, weight, category, supplier, brand, stock,
        #            low_threshold, rating, reviews, image, specs, flags)
        prod_data = [
            ('BOS-500-DRL', 'Bosch 500W Cordless Drill', 8450, 9200, 7200, 2.5, 'Power Tools', 'Bosch Nepal', 'Bosch', 14, 5, 4.5, 23, 'https://placehold.co/400x400/F26A1B/FFFFFF?text=Bosch+Drill', {'Voltage': '18V', 'Chuck Size': '13mm', 'Speed': '2-speed', 'Weight': '1.5kg'}, {'is_featured': True, 'is_bestseller': True}),
            ('PVC-PIP-1IN', 'PVC Pipe 1 Inch (10ft)', 450, None, 320, 3.0, 'Pipes', 'PVC Solutions', 'Finolex', 120, 30, 4.2, 15, 'https://placehold.co/400x400/2563EB/FFFFFF?text=PVC+Pipe', {'Diameter': '1 inch', 'Length': '10 ft', 'Material': 'PVC', 'Pressure': 'PN10'}, {}),
            ('COP-WIR-2.5', 'Copper Wire 2.5mm (90m)', 3200, 3500, 2800, 1.5, 'Wires', 'ElectroWire Co.', 'Finolex', 8, 10, 4.7, 45, 'https://placehold.co/400x400/F59E0B/FFFFFF?text=Copper+Wire', {'Gauge': '2.5mm', 'Length': '90m', 'Material': 'Copper', 'Insulation': 'PVC'}, {'is_bestseller': True}),
            ('LED-BULB-12W', 'LED Bulb 12W Cool White', 350, 400, 220, 0.2, 'Lights', 'BrightLight', 'Havells', 200, 50, 4.3, 67, 'https://placehold.co/400x400/16A34A/FFFFFF?text=LED+Bulb', {'Wattage': '12W', 'Lumens': '1200lm', 'Color': 'Cool White', 'Base': 'B22'}, {'is_featured': True}),
            ('MCB-32A', 'MCB 32A Single Pole', 650, None, 480, 0.5, 'Switches', 'Bosch Nepal', 'Havells', 0, 15, 4.6, 34, 'https://placehold.co/400x400/1F2933/FFFFFF?text=MCB', {'Rating': '32A', 'Poles': '1P', 'Breaking Capacity': '10kA', 'Mount': 'DIN Rail'}, {}),
            ('PMP-1HP-SUB', '1HP Submersible Water Pump', 18500, 20000, 15500, 8.0, 'Pumps', 'PumpTech', 'PumpTech', 6, 3, 4.4, 12, 'https://placehold.co/400x400/2563EB/FFFFFF?text=Water+Pump', {'Power': '1HP', 'Head': '30m', 'Voltage': '220V', 'Type': 'Submersible'}, {'is_featured': True}),
            ('HMR-HAM-20LB', 'Hammer 20oz Fiberglass', 1200, None, 850, 0.8, 'Hand Tools', 'ToolMaster', 'ToolMaster', 35, 10, 4.1, 8, 'https://placehold.co/400x400/F26A1B/FFFFFF?text=Hammer', {'Weight': '20oz', 'Handle': 'Fiberglass', 'Type': 'Claw'}, {}),
            ('SCR-DRV-SET', 'Screwdriver Set 12-Piece', 1800, 2000, 1300, 0.6, 'Hand Tools', 'ToolMaster', 'ToolMaster', 22, 8, 4.0, 19, 'https://placehold.co/400x400/52606D/FFFFFF?text=Screwdriver+Set', {'Pieces': '12', 'Tips': 'Magnetic', 'Types': 'Phillips, Slipped, Torx'}, {}),
        ]
        for (sku, name, price, old, cost, weight, cat, sup, brand, stock, low,
             rating, reviews, image, specs, flags) in prod_data:
            Product.objects.get_or_create(
                sku=sku,
                defaults={
                    'name': name, 'price': price, 'old_price': old,
                    'cost_price': cost, 'weight_kg': weight,
                    'category': cats[cat], 'supplier': sups[sup], 'brand': brands[brand],
                    'stock_quantity': stock, 'low_stock_threshold': low,
                    'rating': rating, 'review_count': reviews,
                    'image': image, 'specifications': specs,
                    'short_description': f'Professional quality {name.lower()} for trade and domestic use.',
                    'description': f'Professional quality {name.lower()} for trade and domestic use.',
                    'is_active': True, **flags,
                },
            )
        self.stdout.write(f'  Created {len(prod_data)} products')

        self.stdout.write(self.style.SUCCESS('Database seeded successfully!'))
