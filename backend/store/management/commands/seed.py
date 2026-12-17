from django.core.management.base import BaseCommand
from store.models import Category, Supplier, Product, ShippingZone
from django.contrib.auth import get_user_model

User = get_user_model()


class Command(BaseCommand):
    help = 'Seed the database with initial hardware store data'

    def handle(self, *args, **kwargs):
        self.stdout.write('Seeding database...')

        # Create admin user
        if not User.objects.filter(username='admin').exists():
            User.objects.create_superuser('admin', 'admin@smarthardware.com.np', 'admin123', phone='9841234567')
            self.stdout.write('  Created admin user (admin / admin123)')

        # Create demo customer
        if not User.objects.filter(username='demo').exists():
            User.objects.create_user('demo', 'demo@example.com', 'demo1234', phone='9841234568')
            self.stdout.write('  Created demo user (demo / demo1234)')

        # Create shipping zones
        zones = [
            {'name': 'Kathmandu Valley', 'description': 'Kathmandu, Lalitpur, Bhaktapur', 'base_fee': 100, 'per_kg_fee': 20, 'free_above': 5000},
            {'name': 'Outside Valley', 'description': 'Pokhara, Chitwan, Birgunj, etc.', 'base_fee': 250, 'per_kg_fee': 50, 'free_above': 10000},
            {'name': 'Remote Areas', 'description': 'Mountain and remote districts', 'base_fee': 500, 'per_kg_fee': 100, 'free_above': 20000},
        ]
        for z in zones:
            ShippingZone.objects.get_or_create(name=z['name'], defaults=z)
        self.stdout.write(f'  Created {len(zones)} shipping zones')

        # Categories
        cats = {}
        cat_data = [
            ('Electrical', None, 24),
            ('Switches', 1, 8), ('Wires', 1, 10), ('Lights', 1, 6),
            ('Plumbing', None, 18),
            ('Pipes', 5, 8), ('Fittings', 5, 10),
            ('Tools', None, 22),
            ('Power Tools', 8, 12), ('Hand Tools', 8, 10),
            ('Pumps', None, 8),
            ('Hardware', None, 15),
        ]
        for name, parent_id, count in cat_data:
            cat, _ = Category.objects.get_or_create(
                name=name,
                defaults={'parent_id': parent_id, 'product_count': count}
            )
            cats[name] = cat
        self.stdout.write(f'  Created {len(cats)} categories')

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
                defaults={'contact': contact, 'email': email, 'phone': phone}
            )
            sups[name] = sup
        self.stdout.write(f'  Created {len(sups)} suppliers')

        # Products
        prod_data = [
            ('BOS-500-DRL', 'Bosch 500W Cordless Drill', 8450, 9200, 7200, 2.5, 'Power Tools', 'Bosch Nepal', 14, 5, 4.5, 23, 'https://placehold.co/400x400/F26A1B/FFFFFF?text=Bosch+Drill', {'Voltage': '18V', 'Chuck Size': '13mm', 'Speed': '2-speed', 'Weight': '1.5kg'}),
            ('PVC-PIP-1IN', 'PVC Pipe 1 Inch (10ft)', 450, None, 320, 3.0, 'Pipes', 'PVC Solutions', 120, 30, 4.2, 15, 'https://placehold.co/400x400/2563EB/FFFFFF?text=PVC+Pipe', {'Diameter': '1 inch', 'Length': '10 ft', 'Material': 'PVC', 'Pressure': 'PN10'}),
            ('COP-WIR-2.5', 'Copper Wire 2.5mm (90m)', 3200, 3500, 2800, 1.5, 'Wires', 'ElectroWire Co.', 8, 10, 4.7, 45, 'https://placehold.co/400x400/F59E0B/FFFFFF?text=Copper+Wire', {'Gauge': '2.5mm', 'Length': '90m', 'Material': 'Copper', 'Insulation': 'PVC'}),
            ('LED-BULB-12W', 'LED Bulb 12W Cool White', 350, 400, 220, 0.2, 'Lights', 'BrightLight', 200, 50, 4.3, 67, 'https://placehold.co/400x400/16A34A/FFFFFF?text=LED+Bulb', {'Wattage': '12W', 'Lumens': '1200lm', 'Color': 'Cool White', 'Base': 'B22'}),
            ('MCB-32A', 'MCB 32A Single Pole', 650, None, 480, 0.5, 'Switches', 'Bosch Nepal', 0, 15, 4.6, 34, 'https://placehold.co/400x400/1F2933/FFFFFF?text=MCB', {'Rating': '32A', 'Poles': '1P', 'Breaking Capacity': '10kA', 'Mount': 'DIN Rail'}),
            ('PMP-1HP-SUB', '1HP Submersible Water Pump', 18500, 20000, 15500, 8.0, 'Pumps', 'PumpTech', 6, 3, 4.4, 12, 'https://placehold.co/400x400/2563EB/FFFFFF?text=Water+Pump', {'Power': '1HP', 'Head': '30m', 'Voltage': '220V', 'Type': 'Submersible'}),
            ('HMR-HAM-20LB', 'Hammer 20oz Fiberglass', 1200, None, 850, 0.8, 'Hand Tools', 'ToolMaster', 35, 10, 4.1, 8, 'https://placehold.co/400x400/F26A1B/FFFFFF?text=Hammer', {'Weight': '20oz', 'Handle': 'Fiberglass', 'Type': 'Claw'}),
            ('SCR-DRV-SET', 'Screwdriver Set 12-Piece', 1800, 2000, 1300, 0.6, 'Hand Tools', 'ToolMaster', 22, 8, 4.0, 19, 'https://placehold.co/400x400/52606D/FFFFFF?text=Screwdriver+Set', {'Pieces': '12', 'Tips': 'Magnetic', 'Types': 'Phillips, Slipped, Torx'}),
        ]
        for sku, name, price, old, cost, weight, cat, sup, stock, low, rating, reviews, image, specs in prod_data:
            Product.objects.get_or_create(
                sku=sku,
                defaults={
                    'name': name, 'price': price, 'old_price': old,
                    'cost_price': cost, 'weight_kg': weight,
                    'category': cats[cat], 'supplier': sups[sup],
                    'stock_quantity': stock, 'low_stock_threshold': low,
                    'rating': rating, 'review_count': reviews,
                    'image': image, 'specifications': specs,
                    'is_active': True,
                    'description': f'Professional quality {name.lower()} for trade and domestic use.'
                }
            )
        self.stdout.write(f'  Created {len(prod_data)} products')

        self.stdout.write(self.style.SUCCESS('Database seeded successfully!'))
