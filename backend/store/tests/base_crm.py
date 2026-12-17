import io
import shutil
import tempfile

from django.test import override_settings
from PIL import Image

from store.permissions import Role
from store.models import Product, Warehouse

from .base import BaseAPITestCase


def make_png(name='pixel.png', size=(80, 80), color=(242, 106, 27)):
    buffer = io.BytesIO()
    Image.new('RGB', size, color).save(buffer, format='PNG')
    buffer.seek(0)
    from django.core.files.uploadedfile import SimpleUploadedFile
    return SimpleUploadedFile(name, buffer.read(), content_type='image/png')


class CRMBaseTestCase(BaseAPITestCase):
    def setUp(self):
        super().setUp()
        self.media_dir = tempfile.mkdtemp(prefix='sh_media_')
        self._media_override = override_settings(MEDIA_ROOT=self.media_dir)
        self._media_override.enable()
        self.owner = self.make_user(email='owner@smarthardware.com.np', role=Role.OWNER)
        self.staff = {}
        self.staff_headers = {}
        for role in Role.STAFF_ROLES:
            if role == Role.OWNER:
                continue
            email = f'{role}@smarthardware.com.np'
            user = self.make_user(email=email, role=role)
            self.staff[role] = user
            self.staff_headers[role] = self.auth(user)
        self.owner_headers = self.auth(self.owner)
        self.customer = self.make_user(email='shopper@gmail.com', role=Role.CUSTOMER)

    def tearDown(self):
        self._media_override.disable()
        shutil.rmtree(self.media_dir, ignore_errors=True)
        super().tearDown()

    def second_warehouse(self, code='KTM2', name='Branch Warehouse'):
        return Warehouse.objects.create(code=code, name=name, city='Pokhara')

    def new_product(self, sku='SKU-NEW', name='New Product', price='500.00', stock=5, category=None, **kwargs):
        return Product.objects.create(
            sku=sku, name=name, price=price, cost_price=kwargs.pop('cost_price', '300.00'),
            category=category or self.category, stock_quantity=stock,
            low_stock_threshold=kwargs.pop('low_stock_threshold', 2), **kwargs,
        )
