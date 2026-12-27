"""CRM API views (``/api/v1/crm/...``).

Every endpoint is role-protected via `IsCRMStaff` + `HasCRMRole` using each
view's ``allowed_roles`` (reads) and ``write_roles`` (mutations). The Owner role
and Django superusers always pass. All mutations write an `AuditLog` entry.
"""
import csv
import io
import uuid
from datetime import datetime, time, timedelta

from django.db import transaction
from django.db.models import (
    Count, DecimalField, ExpressionWrapper, F, IntegerField, Max, OuterRef, Prefetch,
    Q, Subquery, Sum, Value,
)
from django.db.models.functions import Coalesce
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.utils.text import slugify
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import filters, mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_view

from . import crm_serializers as cs
from .invoices import render_invoice_html
from .models import (
    AuditLog, Banner, Brand, Category, Coupon, CustomerActivity, CustomerNote,
    Expense, GoodsReceipt, NotificationTemplate, Order, OrderNote, Payment, Product,
    ProductCardSettings, ProductImage, ProductReview, ProductVariant, Promotion,
    PurchaseOrder, Refund, ReturnRequest, ShippingZone, StockMovement,
    StockReservation, StockTransfer, StorefrontSettings, Supplier, SupplierPayment,
    User, Warehouse,
)
from .permissions import HasCRMRole, IsCRMStaff, Role
from .serializers import ShippingZoneSerializer
from .services import inventory as inventory_service
from .services import orders as order_service
from .services import payments as payments_service
from .services import reports as reports_service
from .services.audit import log_action
from .services.errors import ServiceError
from .services.pricing import money
from .services.product_cards import default_card_config, resolve_card_config, validate_card_config
from .services.uploads import validate_image_upload

ALL_STAFF = Role.STAFF_ROLES
ACCOUNTING = (Role.OWNER, Role.STORE_ADMIN, Role.ACCOUNTANT)
PRODUCT_WRITE = (Role.OWNER, Role.STORE_ADMIN, Role.STORE_MANAGER, Role.PRODUCT_MANAGER)
INVENTORY_ROLES = (
    Role.OWNER, Role.STORE_ADMIN, Role.STORE_MANAGER, Role.INVENTORY_MANAGER,
    Role.PRODUCT_MANAGER,
)
INVENTORY_WRITE = (Role.OWNER, Role.STORE_ADMIN, Role.STORE_MANAGER, Role.INVENTORY_MANAGER)
PURCHASING_ROLES = (
    Role.OWNER, Role.STORE_ADMIN, Role.STORE_MANAGER, Role.INVENTORY_MANAGER, Role.ACCOUNTANT,
)
PURCHASING_WRITE = (Role.OWNER, Role.STORE_ADMIN, Role.STORE_MANAGER, Role.INVENTORY_MANAGER)
SALES_ROLES = (Role.OWNER, Role.STORE_ADMIN, Role.STORE_MANAGER, Role.SALES_MANAGER, Role.SUPPORT)
SALES_WRITE = SALES_ROLES
CUSTOMER_ROLES = (
    Role.OWNER, Role.STORE_ADMIN, Role.STORE_MANAGER, Role.SALES_MANAGER, Role.SUPPORT,
    Role.ACCOUNTANT,
)
CUSTOMER_WRITE = (
    Role.OWNER, Role.STORE_ADMIN, Role.STORE_MANAGER, Role.SALES_MANAGER, Role.SUPPORT,
)
MARKETING_ROLES = (Role.OWNER, Role.STORE_ADMIN, Role.STORE_MANAGER, Role.SALES_MANAGER)
MARKETING_WRITE = (Role.OWNER, Role.STORE_ADMIN, Role.STORE_MANAGER)
FINANCE_ROLES = (Role.OWNER, Role.STORE_ADMIN, Role.STORE_MANAGER, Role.ACCOUNTANT)
FINANCE_WRITE = (Role.OWNER, Role.STORE_ADMIN, Role.ACCOUNTANT)
CMS_ROLES = (Role.OWNER, Role.STORE_ADMIN, Role.STORE_MANAGER, Role.PRODUCT_MANAGER)
CMS_WRITE = (Role.OWNER, Role.STORE_ADMIN, Role.STORE_MANAGER)
SETTINGS_ROLES = (Role.OWNER, Role.STORE_ADMIN)
DASHBOARD_ROLES = (
    Role.OWNER, Role.STORE_ADMIN, Role.STORE_MANAGER, Role.SALES_MANAGER, Role.ACCOUNTANT,
)
INVENTORY_HEALTH_ROLES = DASHBOARD_ROLES + (Role.INVENTORY_MANAGER,)

MONEY_FIELD = DecimalField(max_digits=16, decimal_places=2)
ZERO = Value(0, output_field=IntegerField())


def _role_allowed(user, roles):
    if not getattr(user, 'is_authenticated', False):
        return False
    if user.is_superuser or getattr(user, 'role', None) == Role.OWNER:
        return True
    return getattr(user, 'role', None) in roles


def _require_role(request, roles):
    if not _role_allowed(request.user, roles):
        raise PermissionDenied('You do not have permission to perform this action.')


def _date_bound(raw, name):
    if not raw:
        return None
    parsed = parse_date(str(raw))
    if parsed is None:
        raise ServiceError('INVALID_DATE', f'Invalid {name}; expected YYYY-MM-DD.')
    return parsed


def _day_start(day):
    tz = timezone.get_current_timezone()
    return timezone.make_aware(datetime.combine(day, time.min), tz)


def _validate_uploaded_image(request, field='image'):
    if field in request.FILES:
        validate_image_upload(request.FILES[field])


def _csv_response(filename, header, rows):
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(header)
    for row in rows:
        writer.writerow(row)
    response = HttpResponse(buffer.getvalue(), content_type='text/csv; charset=utf-8')
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    return response


def _recompute_product_rating(product):
    ratings = list(product.reviews.filter(is_approved=True).values_list('rating', flat=True))
    avg = (sum(ratings) / len(ratings)) if ratings else 0.0
    product.rating = round(avg, 1)
    product.review_count = len(ratings)
    product.save(update_fields=['rating', 'review_count', 'updated_at'])


# ---------------------------------------------------------------------------
# Base mixin / viewset
# ---------------------------------------------------------------------------

class AuditMixin:
    audit_model = ''

    def _audit(self, request, action_name, obj=None, object_id='', changes=None):
        model_name = self.audit_model or (obj.__class__.__name__ if obj is not None else '')
        oid = object_id or (getattr(obj, 'pk', '') if obj is not None else '')
        log_action(request, action_name, model_name, oid, changes)

    def perform_create(self, serializer):
        instance = serializer.save()
        self._audit(serializer.context.get('request'), 'create', instance)
        return instance

    def perform_update(self, serializer):
        field_names = sorted(str(k) for k in serializer.validated_data.keys())
        instance = serializer.save()
        self._audit(
            serializer.context.get('request'), 'update', instance,
            changes={'fields': field_names},
        )
        return instance

    def perform_destroy(self, instance):
        object_id = str(instance.pk)
        model_name = instance.__class__.__name__
        super().perform_destroy(instance)
        log_action(self.request, 'delete', model_name, object_id)


class CRMBaseViewSet(AuditMixin, viewsets.ModelViewSet):
    permission_classes = [IsAuthenticated, IsCRMStaff, HasCRMRole]
    allowed_roles = ALL_STAFF
    write_roles = None
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    search_fields = []
    ordering_fields = ['id']
    ordering = None


class CRMReadOnlyViewSet(viewsets.ReadOnlyModelViewSet):
    permission_classes = [IsAuthenticated, IsCRMStaff, HasCRMRole]
    allowed_roles = ALL_STAFF
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    search_fields = []
    ordering_fields = ['id']
    ordering = None


# ---------------------------------------------------------------------------
# Staff & audit log
# ---------------------------------------------------------------------------

class StaffViewSet(CRMBaseViewSet):
    serializer_class = cs.StaffSerializer
    allowed_roles = SETTINGS_ROLES
    write_roles = SETTINGS_ROLES
    search_fields = ['first_name', 'last_name', 'email', 'username', 'phone']
    ordering_fields = ['date_joined', 'role', 'email', 'is_active']
    ordering = ['date_joined']

    def get_queryset(self):
        return User.objects.filter(role__in=Role.STAFF_ROLES).order_by('date_joined')

    def perform_create(self, serializer):
        actor = self.request.user
        if serializer.validated_data.get('role') == Role.OWNER and not (
            actor.is_superuser or actor.role == Role.OWNER
        ):
            raise PermissionDenied('Only the Owner can create another Owner account.')
        instance = serializer.save()
        self._audit(self.request, 'create', instance, changes={'role': instance.role})

    def perform_update(self, serializer):
        actor = self.request.user
        instance = serializer.instance
        if instance.role == Role.OWNER and not (actor.is_superuser or actor.role == Role.OWNER):
            raise PermissionDenied('Only the Owner can modify an Owner account.')
        if serializer.validated_data.get('role') == Role.OWNER and not (
            actor.is_superuser or actor.role == Role.OWNER
        ):
            raise PermissionDenied('Only the Owner can assign the Owner role.')
        if instance.pk == actor.pk:
            new_role = serializer.validated_data.get('role', instance.role)
            new_active = serializer.validated_data.get('is_active', instance.is_active)
            if new_role != instance.role or not new_active:
                raise ServiceError('CANNOT_MODIFY_SELF', 'You cannot change your own role or deactivate yourself.')
        field_names = sorted(str(k) for k in serializer.validated_data.keys())
        instance = serializer.save()
        self._audit(self.request, 'update', instance, changes={'fields': field_names})

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()
        actor = request.user
        if instance.pk == actor.pk:
            raise ServiceError('CANNOT_MODIFY_SELF', 'You cannot deactivate yourself.')
        if instance.role == Role.OWNER and not (actor.is_superuser or actor.role == Role.OWNER):
            raise PermissionDenied('Only the Owner can deactivate an Owner account.')
        instance.is_active = False
        instance.save(update_fields=['is_active'])
        self._audit(request, 'deactivate', instance)
        return Response(status=status.HTTP_204_NO_CONTENT)


class AuditLogViewSet(CRMReadOnlyViewSet):
    serializer_class = cs.AuditLogSerializer
    allowed_roles = SETTINGS_ROLES
    search_fields = ['model_name', 'object_id', 'user__email', 'action']
    ordering_fields = ['created_at', 'action', 'model_name']
    ordering = ['-created_at']

    def get_queryset(self):
        qs = AuditLog.objects.select_related('user')
        params = self.request.query_params
        if params.get('action'):
            qs = qs.filter(action=params['action'])
        if params.get('model_name'):
            qs = qs.filter(model_name__iexact=params['model_name'])
        if params.get('user'):
            try:
                qs = qs.filter(user_id=int(params['user']))
            except (TypeError, ValueError):
                pass
        return qs


# ---------------------------------------------------------------------------
# Products / variants / card config / CSV
# ---------------------------------------------------------------------------

class CRMProductViewSet(CRMBaseViewSet):
    serializer_class = cs.CRMProductSerializer
    allowed_roles = ALL_STAFF
    write_roles = PRODUCT_WRITE
    search_fields = ['name', 'sku', 'barcode', 'category__name', 'brand__name']
    ordering_fields = ['name', 'price', 'stock_quantity', 'created_at', 'updated_at', 'rating']
    ordering = ['-created_at']
    filterset_fields = {
        'category': ['exact'],
        'brand': ['exact'],
        'supplier': ['exact'],
        'is_active': ['exact'],
        'is_featured': ['exact'],
        'is_bestseller': ['exact'],
    }

    def get_queryset(self):
        qs = _inventory_base_queryset().prefetch_related('images', 'variants')
        stock_status = self.request.query_params.get('stock_status')
        if stock_status == 'in_stock':
            qs = qs.filter(stock_quantity__gt=F('low_stock_threshold'))
        elif stock_status == 'low_stock':
            qs = qs.filter(stock_quantity__gt=0, stock_quantity__lte=F('low_stock_threshold'))
        elif stock_status == 'out_of_stock':
            qs = qs.filter(stock_quantity=0)
        return qs

    def perform_create(self, serializer):
        initial_stock = serializer.validated_data.get('initial_stock', 0) or 0
        instance = serializer.save()
        self._audit(self.request, 'create', instance, changes={'initial_stock': initial_stock})
        return instance

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()
        instance.is_active = False
        instance.save(update_fields=['is_active', 'updated_at'])
        self._audit(request, 'archive', instance)
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=True, methods=['post'])
    def restore(self, request, pk=None):
        instance = self.get_object()
        instance.is_active = True
        instance.save(update_fields=['is_active', 'updated_at'])
        self._audit(request, 'restore', instance)
        return Response(self.get_serializer(instance).data)

    @action(detail=True, methods=['post'])
    def duplicate(self, request, pk=None):
        source = self.get_object()
        base_sku = f'{source.sku}-COPY'[:42]
        sku = base_sku
        suffix = 1
        while Product.objects.filter(sku=sku).exists():
            suffix += 1
            sku = f'{base_sku}-{suffix}'
        copy = Product.objects.create(
            sku=sku,
            barcode='',
            name=f'{source.name} (Copy)'[:300],
            slug=f'{source.slug}-copy-{uuid.uuid4().hex[:6]}'[:320],
            short_description=source.short_description,
            description=source.description,
            price=source.price,
            old_price=source.old_price,
            discount_price=source.discount_price,
            cost_price=source.cost_price,
            weight_kg=source.weight_kg,
            category=source.category,
            brand=source.brand,
            supplier=source.supplier,
            image=source.image or '',
            is_active=False,
            is_featured=False,
            is_bestseller=False,
            tax_class=source.tax_class,
            stock_quantity=0,
            low_stock_threshold=source.low_stock_threshold,
            reorder_quantity=source.reorder_quantity,
            specifications=source.specifications,
            card_override=source.card_override or {},
        )
        self._audit(request, 'duplicate', copy, changes={'source_id': source.id})
        return Response(self.get_serializer(copy).data, status=status.HTTP_201_CREATED)

    # --- Images -----------------------------------------------------------
    @action(detail=True, methods=['post'], url_path='images')
    def add_image(self, request, pk=None):
        product = self.get_object()
        validate_image_upload(request.FILES.get('image'))
        serializer = cs.ProductImageUploadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        if product.images.count() >= 10:
            raise ServiceError('IMAGE_LIMIT', 'A product can have at most 10 images.')
        data = serializer.validated_data
        with transaction.atomic():
            make_primary = data.get('is_primary') or not product.images.exists()
            if make_primary:
                product.images.update(is_primary=False)
            next_order = (product.images.aggregate(m=Max('sort_order'))['m'] or 0) + 1
            image = ProductImage.objects.create(
                product=product,
                image=data['image'],
                alt_text=data.get('alt_text', ''),
                is_primary=make_primary,
                sort_order=next_order,
            )
        self._audit(request, 'image_added', product, changes={'image_id': image.id})
        return Response(
            cs.CRMProductImageSerializer(image, context={'request': request}).data,
            status=status.HTTP_201_CREATED,
        )

    @action(detail=True, methods=['delete', 'patch'], url_path=r'images/(?P<image_id>[0-9]+)')
    def image_detail(self, request, pk=None, image_id=None):
        product = self.get_object()
        image = get_object_or_404(ProductImage, pk=image_id, product=product)
        if request.method == 'DELETE':
            was_primary = image.is_primary
            image.delete()
            if was_primary:
                replacement = product.images.order_by('sort_order', 'id').first()
                if replacement:
                    replacement.is_primary = True
                    replacement.save(update_fields=['is_primary'])
            self._audit(request, 'image_deleted', product, changes={'image_id': int(image_id)})
            return Response(status=status.HTTP_204_NO_CONTENT)
        with transaction.atomic():
            if 'alt_text' in request.data:
                image.alt_text = str(request.data.get('alt_text') or '')[:200]
            if 'sort_order' in request.data:
                try:
                    image.sort_order = int(request.data.get('sort_order'))
                except (TypeError, ValueError):
                    raise ServiceError('INVALID_SORT_ORDER', 'sort_order must be an integer.')
            if 'is_primary' in request.data:
                new_primary = bool(request.data.get('is_primary'))
                if new_primary:
                    product.images.exclude(pk=image.pk).update(is_primary=False)
                image.is_primary = new_primary
            image.save()
        self._audit(request, 'image_updated', product, changes={'image_id': image.id})
        return Response(cs.CRMProductImageSerializer(image, context={'request': request}).data)

    @action(detail=True, methods=['post'], url_path='images/reorder')
    def reorder_images(self, request, pk=None):
        product = self.get_object()
        image_ids = request.data.get('image_ids')
        if not isinstance(image_ids, list) or not image_ids:
            raise ServiceError('INVALID_ORDER', 'image_ids must be a non-empty list.')
        try:
            ordered_ids = [int(i) for i in image_ids]
        except (TypeError, ValueError):
            raise ServiceError('INVALID_ORDER', 'image_ids must be integers.')
        existing = set(product.images.values_list('id', flat=True))
        if set(ordered_ids) != existing or len(ordered_ids) != len(existing):
            raise ServiceError('INVALID_ORDER', 'image_ids must include every image of this product exactly once.')
        with transaction.atomic():
            for index, image_id in enumerate(ordered_ids):
                ProductImage.objects.filter(pk=image_id, product=product).update(sort_order=index)
            primary_id = request.data.get('primary_id')
            if primary_id is not None:
                try:
                    primary_id = int(primary_id)
                except (TypeError, ValueError):
                    raise ServiceError('INVALID_ORDER', 'primary_id must be an integer.')
                if primary_id not in existing:
                    raise ServiceError('INVALID_ORDER', 'primary_id does not belong to this product.')
                product.images.update(is_primary=False)
                product.images.filter(pk=primary_id).update(is_primary=True)
            elif not product.images.filter(is_primary=True).exists() and ordered_ids:
                product.images.filter(pk=ordered_ids[0]).update(is_primary=True)
        self._audit(request, 'images_reordered', product, changes={'image_ids': ordered_ids})
        images = product.images.order_by('sort_order', 'id')
        return Response(cs.CRMProductImageSerializer(images, many=True, context={'request': request}).data)

    # --- Per-product card config -----------------------------------------
    def _card_config_payload(self, product):
        preset = ProductCardSettings.objects.filter(product=product).first()
        return {
            'product_id': product.id,
            'card_override': product.card_override or {},
            'effective_config': resolve_card_config(product),
            'preset': cs.ProductCardSettingsSerializer(preset, context={'request': self.request}).data if preset else None,
            'defaults': default_card_config(),
        }

    @action(detail=True, methods=['get', 'patch'], url_path='card-config')
    def card_config(self, request, pk=None):
        product = self.get_object()
        if request.method == 'GET':
            return Response(self._card_config_payload(product))
        _require_role(request, PRODUCT_WRITE)
        serializer = cs.ProductCardConfigPatchSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        raw = serializer.validated_data['card_override']
        if raw in (None, {}):
            config = {}
        else:
            try:
                merged = validate_card_config(raw)
            except ServiceError as exc:
                raise ServiceError(exc.code, exc.message, fields=exc.fields, status_code=400)
            # Store only the keys the caller overrode; defaults stay implicit.
            config = {key: merged[key] for key in raw.keys() if key in merged}
        product.card_override = config
        product.save(update_fields=['card_override', 'updated_at'])
        self._audit(request, 'card_config_updated', product)
        return Response(self._card_config_payload(product))

    # --- CSV export / import ---------------------------------------------
    @action(detail=False, methods=['get'], url_path='export')
    def export_csv(self, request):
        _require_role(request, PRODUCT_WRITE)
        qs = self.filter_queryset(self.get_queryset()).select_related('category', 'brand', 'supplier')
        header = [
            'id', 'sku', 'barcode', 'name', 'category', 'brand', 'supplier',
            'price', 'cost_price', 'stock_quantity', 'low_stock_threshold',
            'is_active', 'is_featured', 'is_bestseller',
        ]
        rows = [
            [
                p.id, p.sku, p.barcode or '', p.name, p.category.name if p.category_id else '',
                p.brand.name if p.brand_id else '', p.supplier.name if p.supplier_id else '',
                p.price, p.cost_price, p.stock_quantity, p.low_stock_threshold,
                p.is_active, p.is_featured, p.is_bestseller,
            ]
            for p in qs
        ]
        return _csv_response('products.csv', header, rows)

    @action(detail=False, methods=['post'], url_path='import')
    def import_csv(self, request):
        _require_role(request, PRODUCT_WRITE)
        upload = request.FILES.get('file')
        if upload is None:
            raise ServiceError('FILE_REQUIRED', 'Upload a CSV file in the "file" field.')
        if upload.size > 2 * 1024 * 1024:
            raise ServiceError('FILE_TOO_LARGE', 'CSV file must be 2 MB or smaller.')
        try:
            text = upload.read().decode('utf-8-sig')
        except UnicodeDecodeError:
            raise ServiceError('INVALID_CSV', 'CSV file must be UTF-8 encoded.')
        reader = csv.DictReader(io.StringIO(text))
        if not reader.fieldnames:
            raise ServiceError('INVALID_CSV', 'CSV file has no header row.')
        headers = {(h or '').strip().lower() for h in reader.fieldnames}
        required = {'sku', 'name', 'price', 'cost_price', 'category'}
        missing = sorted(required - headers)
        if missing:
            raise ServiceError('INVALID_CSV', f'Missing required columns: {", ".join(missing)}.')

        created = updated = 0
        errors = []
        total_rows = 0

        def parse_bool(value, default=True):
            if value in (None, ''):
                return default
            return str(value).strip().lower() in ('1', 'true', 'yes', 'y')

        for row_no, raw_row in enumerate(reader, start=2):
            total_rows += 1
            row = {(k or '').strip().lower(): (v.strip() if isinstance(v, str) else v) for k, v in raw_row.items()}
            sku = row.get('sku') or ''
            try:
                if not sku:
                    raise ValueError('sku is required')
                name = row.get('name') or ''
                if not name:
                    raise ValueError('name is required')
                category_name = row.get('category') or ''
                if not category_name:
                    raise ValueError('category is required')
                price = row.get('price')
                cost_price = row.get('cost_price')
                if price in (None, ''):
                    raise ValueError('price is required')
                if cost_price in (None, ''):
                    raise ValueError('cost_price is required')
                from decimal import Decimal, InvalidOperation
                try:
                    price = Decimal(str(price))
                    cost_price = Decimal(str(cost_price))
                except (InvalidOperation, ValueError):
                    raise ValueError('price and cost_price must be numbers')
                if price <= 0:
                    raise ValueError('price must be greater than zero')
                if cost_price < 0:
                    raise ValueError('cost_price cannot be negative')

                target_stock = None
                if row.get('stock_quantity') not in (None, ''):
                    try:
                        target_stock = int(row['stock_quantity'])
                    except (TypeError, ValueError):
                        raise ValueError('stock_quantity must be an integer')
                    if target_stock < 0:
                        raise ValueError('stock_quantity cannot be negative')
                low_threshold = None
                if row.get('low_stock_threshold') not in (None, ''):
                    try:
                        low_threshold = int(row['low_stock_threshold'])
                    except (TypeError, ValueError):
                        raise ValueError('low_stock_threshold must be an integer')
                    if low_threshold < 0:
                        raise ValueError('low_stock_threshold cannot be negative')

                supplier = None
                supplier_name = row.get('supplier') or ''
                if supplier_name:
                    supplier = Supplier.objects.filter(name__iexact=supplier_name).first()
                    if supplier is None:
                        raise ValueError(f'unknown supplier "{supplier_name}"')

                with transaction.atomic():
                    category, _ = Category.objects.get_or_create(
                        name=category_name,
                        defaults={'slug': slugify(category_name)[:140] or f'category-{uuid.uuid4().hex[:6]}'},
                    )
                    brand = None
                    brand_name = row.get('brand') or ''
                    if brand_name:
                        brand = Brand.objects.filter(name__iexact=brand_name).first()
                        if brand is None:
                            base_slug = slugify(brand_name)[:140] or f'brand-{uuid.uuid4().hex[:6]}'
                            brand_slug = base_slug
                            if Brand.objects.filter(slug=brand_slug).exists():
                                brand_slug = f'{base_slug}-{uuid.uuid4().hex[:4]}'
                            brand = Brand.objects.create(name=brand_name, slug=brand_slug)
                    product = Product.objects.select_for_update().filter(sku=sku).first()
                    is_new = product is None
                    if is_new:
                        product = Product(sku=sku, slug=slugify(name)[:300] or f'product-{uuid.uuid4().hex[:6]}')
                    product.name = name[:300]
                    product.category = category
                    product.brand = brand
                    product.supplier = supplier
                    product.price = price
                    product.cost_price = cost_price
                    product.is_active = parse_bool(row.get('is_active'), default=True)
                    product.is_featured = parse_bool(row.get('is_featured'), default=False)
                    product.is_bestseller = parse_bool(row.get('is_bestseller'), default=False)
                    if low_threshold is not None:
                        product.low_stock_threshold = low_threshold
                    if row.get('barcode'):
                        product.barcode = row['barcode'][:80]
                    if row.get('short_description'):
                        product.short_description = row['short_description'][:500]
                    if is_new:
                        product.stock_quantity = 0
                    product.save()
                    if target_stock is not None:
                        delta = target_stock - (0 if is_new else product.stock_quantity)
                        if delta != 0:
                            inventory_service.adjust_stock(
                                product.id, delta, movement_type=StockMovement.Type.ADJUSTMENT,
                                user=request.user, reference='CSV_IMPORT',
                                note=f'CSV import row {row_no}',
                            )
                if is_new:
                    created += 1
                else:
                    updated += 1
            except Exception as exc:  # row-level error collection
                message = getattr(exc, 'message', None) or str(exc)
                errors.append({'row': row_no, 'sku': sku, 'error': message})

        log_action(
            request, 'import', 'Product', changes={
                'created': created, 'updated': updated, 'failed': len(errors),
            },
        )
        return Response({
            'created': created, 'updated': updated, 'failed': len(errors),
            'total_rows': total_rows, 'errors': errors,
        })


class ProductVariantViewSet(CRMBaseViewSet):
    serializer_class = cs.CRMProductVariantSerializer
    allowed_roles = ALL_STAFF
    write_roles = PRODUCT_WRITE
    search_fields = ['name', 'sku', 'product__name']
    ordering_fields = ['id', 'name', 'price']
    ordering = ['id']

    def get_queryset(self):
        qs = ProductVariant.objects.select_related('product')
        product_id = self.request.query_params.get('product')
        if product_id:
            try:
                qs = qs.filter(product_id=int(product_id))
            except (TypeError, ValueError):
                pass
        is_active = self.request.query_params.get('is_active')
        if is_active is not None:
            qs = qs.filter(is_active=str(is_active).lower() in ('1', 'true', 'yes'))
        return qs


# ---------------------------------------------------------------------------
# Categories / brands / suppliers
# ---------------------------------------------------------------------------

class CRMCategoryViewSet(CRMBaseViewSet):
    serializer_class = cs.CRMCategorySerializer
    allowed_roles = ALL_STAFF
    write_roles = PRODUCT_WRITE
    search_fields = ['name']
    ordering_fields = ['sort_order', 'name', 'id']
    ordering = ['sort_order', 'id']

    def get_queryset(self):
        qs = Category.objects.select_related('parent').annotate(
            active_product_count=Count('products', filter=Q(products__is_active=True), distinct=True),
            children_count_ann=Count('children', distinct=True),
        )
        params = self.request.query_params
        parent = params.get('parent')
        if parent == 'root':
            qs = qs.filter(parent__isnull=True)
        elif parent:
            try:
                qs = qs.filter(parent_id=int(parent))
            except (TypeError, ValueError):
                pass
        for field in ('is_active', 'is_featured'):
            value = params.get(field)
            if value is not None:
                qs = qs.filter(**{field: str(value).lower() in ('1', 'true', 'yes')})
        return qs

    def create(self, request, *args, **kwargs):
        _validate_uploaded_image(request, 'image')
        return super().create(request, *args, **kwargs)

    def update(self, request, *args, **kwargs):
        _validate_uploaded_image(request, 'image')
        return super().update(request, *args, **kwargs)

    def perform_destroy(self, instance):
        if instance.products.exists() or instance.children.exists():
            raise ServiceError(
                'CATEGORY_IN_USE',
                'Move or delete the products and sub-categories before deleting this category.',
            )
        super().perform_destroy(instance)


class CRMBrandViewSet(CRMBaseViewSet):
    serializer_class = cs.CRMBrandSerializer
    allowed_roles = ALL_STAFF
    write_roles = PRODUCT_WRITE
    search_fields = ['name']
    ordering_fields = ['name', 'id']
    ordering = ['name']

    def get_queryset(self):
        qs = Brand.objects.annotate(
            active_product_count=Count('products', filter=Q(products__is_active=True)),
        )
        is_active = self.request.query_params.get('is_active')
        if is_active is not None:
            qs = qs.filter(is_active=str(is_active).lower() in ('1', 'true', 'yes'))
        return qs

    def create(self, request, *args, **kwargs):
        _validate_uploaded_image(request, 'logo')
        return super().create(request, *args, **kwargs)

    def update(self, request, *args, **kwargs):
        _validate_uploaded_image(request, 'logo')
        return super().update(request, *args, **kwargs)

    def perform_destroy(self, instance):
        if instance.products.exists():
            raise ServiceError('BRAND_IN_USE', 'Move or delete the products before deleting this brand.')
        super().perform_destroy(instance)


class CRMSupplierViewSet(CRMBaseViewSet):
    serializer_class = cs.CRMSupplierSerializer
    allowed_roles = PURCHASING_ROLES
    write_roles = PURCHASING_WRITE
    search_fields = ['name', 'contact', 'email', 'phone']
    ordering_fields = ['name', 'created_at']
    ordering = ['name']

    def get_queryset(self):
        qs = Supplier.objects.annotate(po_count=Count('purchase_orders'))
        params = self.request.query_params
        if params.get('is_active') is not None:
            qs = qs.filter(is_active=str(params.get('is_active')).lower() in ('1', 'true', 'yes'))
        return qs

    def perform_destroy(self, instance):
        if instance.purchase_orders.exists() or instance.products.exists():
            instance.is_active = False
            instance.save(update_fields=['is_active'])
            self._audit(self.request, 'deactivate', instance)
            return
        super().perform_destroy(instance)

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()
        if instance.purchase_orders.exists() or instance.products.exists():
            instance.is_active = False
            instance.save(update_fields=['is_active'])
            self._audit(request, 'deactivate', instance)
            return Response(status=status.HTTP_204_NO_CONTENT)
        return super().destroy(request, *args, **kwargs)


# ---------------------------------------------------------------------------
# Inventory / stock movements / warehouses / transfers
# ---------------------------------------------------------------------------

def _inventory_base_queryset():
    now = timezone.now()
    reserved_sub = (
        StockReservation.objects.filter(
            product=OuterRef('pk'), status=StockReservation.Status.ACTIVE,
        )
        .filter(Q(expires_at__isnull=True) | Q(expires_at__gt=now))
        .values('product')
        .annotate(total=Sum('quantity'))
        .values('total')
    )
    return Product.objects.select_related('category', 'brand', 'supplier').annotate(
        reserved_qty=Coalesce(Subquery(reserved_sub, output_field=IntegerField()), ZERO),
    )


def _inventory_row(product):
    reserved = getattr(product, 'reserved_qty', None)
    if reserved is None:
        reserved = inventory_service.active_reserved_quantity(product)
    quantity = product.stock_quantity
    cost_value = (product.cost_price or 0) * quantity
    return {
        'product_id': product.id,
        'name': product.name,
        'sku': product.sku,
        'category': product.category.name if product.category_id else None,
        'quantity': quantity,
        'reserved': reserved,
        'available': max(0, quantity - reserved),
        'low_stock_threshold': product.low_stock_threshold,
        'reorder_quantity': product.reorder_quantity,
        'status': product.stock_status,
        'cost_price': str(product.cost_price),
        'price': str(product.selling_price),
        'stock_value': str(money(cost_value)),
        'updated_at': product.updated_at,
    }


@extend_schema_view(
    list=extend_schema(
        parameters=[
            OpenApiParameter('status', str, OpenApiParameter.QUERY, enum=['in_stock', 'low_stock', 'out_of_stock']),
            OpenApiParameter('search', str, OpenApiParameter.QUERY),
            OpenApiParameter('category', int, OpenApiParameter.QUERY),
            OpenApiParameter('ordering', str, OpenApiParameter.QUERY),
        ],
        responses={200: OpenApiTypes.OBJECT},
    ),
    retrieve=extend_schema(responses={200: OpenApiTypes.OBJECT}),
    low_stock=extend_schema(responses={200: OpenApiTypes.OBJECT}),
    valuation=extend_schema(responses={200: OpenApiTypes.OBJECT}),
    history=extend_schema(responses={200: OpenApiTypes.OBJECT}),
    adjust=extend_schema(request=cs.StockAdjustSerializer, responses={200: OpenApiTypes.OBJECT}),
)
class InventoryViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    permission_classes = [IsAuthenticated, IsCRMStaff, HasCRMRole]
    allowed_roles = INVENTORY_ROLES
    write_roles = INVENTORY_WRITE

    def get_queryset(self):
        inventory_service.expire_reservations()
        qs = _inventory_base_queryset()
        params = self.request.query_params
        stock_status = params.get('status')
        if stock_status == 'in_stock':
            qs = qs.filter(stock_quantity__gt=F('low_stock_threshold'))
        elif stock_status == 'low_stock':
            qs = qs.filter(stock_quantity__gt=0, stock_quantity__lte=F('low_stock_threshold'))
        elif stock_status == 'out_of_stock':
            qs = qs.filter(stock_quantity=0)
        if params.get('search'):
            search = params['search']
            qs = qs.filter(Q(name__icontains=search) | Q(sku__icontains=search))
        if params.get('category'):
            try:
                qs = qs.filter(category_id=int(params['category']))
            except (TypeError, ValueError):
                pass
        ordering = params.get('ordering')
        allowed_ordering = {
            'name': 'name', '-name': '-name', 'stock': 'stock_quantity',
            '-stock': '-stock_quantity', 'sku': 'sku', '-sku': '-sku',
        }
        qs = qs.order_by(allowed_ordering.get(ordering, 'name'))
        return qs

    def list(self, request, *args, **kwargs):
        qs = self.filter_queryset(self.get_queryset())
        page = self.paginate_queryset(qs)
        rows = [_inventory_row(p) for p in page]
        return self.get_paginated_response(rows)

    def retrieve(self, request, *args, **kwargs):
        product = self.get_object()
        return Response(_inventory_row(product))

    @action(detail=False, methods=['get'], url_path='low-stock')
    def low_stock(self, request):
        qs = (
            _inventory_base_queryset()
            .filter(stock_quantity__gt=0, stock_quantity__lte=F('low_stock_threshold'))
            .order_by('stock_quantity', 'name')
        )
        page = self.paginate_queryset(qs)
        return self.get_paginated_response([_inventory_row(p) for p in page])

    @action(detail=False, methods=['get'], url_path='valuation')
    def valuation(self, request):
        products = Product.objects.filter(is_active=True)
        row_expr_cost = ExpressionWrapper(F('stock_quantity') * F('cost_price'), output_field=MONEY_FIELD)
        row_expr_retail = ExpressionWrapper(F('stock_quantity') * F('price'), output_field=MONEY_FIELD)
        totals = products.aggregate(
            units=Coalesce(Sum('stock_quantity'), ZERO),
            cost_value=Coalesce(Sum(row_expr_cost), Value(0, output_field=MONEY_FIELD)),
            retail_value=Coalesce(Sum(row_expr_retail), Value(0, output_field=MONEY_FIELD)),
        )
        by_category = []
        for row in (
            products.values('category_id', 'category__name')
            .annotate(
                units=Coalesce(Sum('stock_quantity'), ZERO),
                cost_value=Coalesce(Sum(row_expr_cost), Value(0, output_field=MONEY_FIELD)),
                retail_value=Coalesce(Sum(row_expr_retail), Value(0, output_field=MONEY_FIELD)),
            )
            .order_by('-cost_value')
        ):
            by_category.append({
                'category_id': row['category_id'],
                'category': row['category__name'] or 'Uncategorised',
                'units': row['units'],
                'cost_value': str(money(row['cost_value'])),
                'retail_value': str(money(row['retail_value'])),
                'potential_margin': str(money(row['retail_value'] - row['cost_value'])),
            })
        return Response({
            'total_skus': products.count(),
            'units': totals['units'],
            'cost_value': str(money(totals['cost_value'])),
            'retail_value': str(money(totals['retail_value'])),
            'potential_margin': str(money(totals['retail_value'] - totals['cost_value'])),
            'by_category': by_category,
        })

    @action(detail=True, methods=['post'], url_path='adjust')
    def adjust(self, request, pk=None):
        product = self.get_object()
        serializer = cs.StockAdjustSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        movement = inventory_service.adjust_stock(
            product.id, data['change'], movement_type=data['reason'], user=request.user,
            reference=data.get('reference', ''), note=data.get('note', ''),
        )
        product.refresh_from_db()
        log_action(
            request, 'stock_adjust', 'Product', product.id, {
                'change': data['change'], 'reason': data['reason'],
                'reference': data.get('reference', ''),
            },
        )
        fresh = _inventory_base_queryset().get(pk=product.pk)
        return Response({
            'product': _inventory_row(fresh),
            'movement': cs.StockMovementSerializer(movement).data,
        })

    @action(detail=True, methods=['get'], url_path='history')
    def history(self, request, pk=None):
        product = self.get_object()
        qs = (
            StockMovement.objects.filter(product=product)
            .select_related('product', 'warehouse', 'performed_by')
            .order_by('-created_at', '-id')
        )
        page = self.paginate_queryset(qs)
        return self.get_paginated_response(cs.StockMovementSerializer(page, many=True).data)


class StockMovementViewSet(CRMReadOnlyViewSet):
    serializer_class = cs.StockMovementSerializer
    allowed_roles = (
        Role.OWNER, Role.STORE_ADMIN, Role.STORE_MANAGER, Role.INVENTORY_MANAGER, Role.ACCOUNTANT,
    )
    search_fields = ['product__name', 'product__sku', 'reference', 'note']
    ordering_fields = ['created_at', 'quantity']
    ordering = ['-created_at', '-id']

    def get_queryset(self):
        qs = StockMovement.objects.select_related('product', 'warehouse', 'performed_by')
        params = self.request.query_params
        if params.get('product'):
            try:
                qs = qs.filter(product_id=int(params['product']))
            except (TypeError, ValueError):
                pass
        if params.get('movement_type'):
            qs = qs.filter(movement_type=params['movement_type'])
        if params.get('warehouse'):
            try:
                qs = qs.filter(warehouse_id=int(params['warehouse']))
            except (TypeError, ValueError):
                pass
        date_from = _date_bound(params.get('from'), 'from')
        date_to = _date_bound(params.get('to'), 'to')
        if date_from:
            qs = qs.filter(created_at__gte=_day_start(date_from))
        if date_to:
            qs = qs.filter(created_at__lt=_day_start(date_to) + timedelta(days=1))
        return qs


class WarehouseViewSet(CRMBaseViewSet):
    serializer_class = cs.WarehouseSerializer
    allowed_roles = INVENTORY_ROLES
    write_roles = INVENTORY_WRITE
    search_fields = ['name', 'code', 'city']
    ordering_fields = ['name', 'code']
    ordering = ['name']

    def get_queryset(self):
        qs = Warehouse.objects.all()
        is_active = self.request.query_params.get('is_active')
        if is_active is not None:
            qs = qs.filter(is_active=str(is_active).lower() in ('1', 'true', 'yes'))
        return qs


class StockTransferViewSet(CRMBaseViewSet):
    serializer_class = cs.StockTransferSerializer
    allowed_roles = INVENTORY_ROLES
    write_roles = INVENTORY_WRITE
    ordering_fields = ['created_at', 'status']
    ordering = ['-created_at']

    def get_queryset(self):
        qs = StockTransfer.objects.select_related(
            'from_warehouse', 'to_warehouse', 'created_by',
        ).prefetch_related('items__product')
        status_value = self.request.query_params.get('status')
        if status_value:
            qs = qs.filter(status=status_value)
        return qs

    def perform_destroy(self, instance):
        if instance.status != 'pending':
            raise ServiceError('INVALID_STATUS', 'Only pending transfers can be deleted.')
        super().perform_destroy(instance)

    @action(detail=True, methods=['post'])
    def complete(self, request, pk=None):
        transfer = self.get_object()
        transfer = inventory_service.complete_transfer(transfer, user=request.user)
        self._audit(request, 'transfer_complete', transfer)
        fresh = self.get_queryset().get(pk=transfer.pk)
        return Response(self.get_serializer(fresh).data)

    @action(detail=True, methods=['post'])
    def cancel(self, request, pk=None):
        transfer = self.get_object()
        transfer = inventory_service.cancel_transfer(transfer)
        self._audit(request, 'transfer_cancel', transfer)
        fresh = self.get_queryset().get(pk=transfer.pk)
        return Response(self.get_serializer(fresh).data)


# ---------------------------------------------------------------------------
# Purchasing
# ---------------------------------------------------------------------------

class PurchaseOrderViewSet(CRMBaseViewSet):
    serializer_class = cs.PurchaseOrderSerializer
    allowed_roles = PURCHASING_ROLES
    write_roles = PURCHASING_WRITE
    search_fields = ['order_number', 'supplier__name', 'notes']
    ordering_fields = ['created_at', 'order_date', 'total', 'status']
    ordering = ['-created_at']

    def get_queryset(self):
        qs = PurchaseOrder.objects.select_related('supplier', 'created_by').prefetch_related(
            'items__product', 'receipts',
        )
        params = self.request.query_params
        if params.get('status'):
            qs = qs.filter(status=params['status'])
        if params.get('supplier'):
            try:
                qs = qs.filter(supplier_id=int(params['supplier']))
            except (TypeError, ValueError):
                pass
        return qs

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()
        if instance.status not in (PurchaseOrder.Status.DRAFT, PurchaseOrder.Status.CANCELLED):
            raise ServiceError('INVALID_STATUS', 'Only draft or cancelled purchase orders can be deleted.')
        return super().destroy(request, *args, **kwargs)

    @action(detail=True, methods=['post'])
    def cancel(self, request, pk=None):
        po = self.get_object()
        if po.status in (PurchaseOrder.Status.RECEIVED, PurchaseOrder.Status.CANCELLED):
            raise ServiceError('INVALID_STATUS', 'This purchase order cannot be cancelled.')
        po.status = PurchaseOrder.Status.CANCELLED
        po.save(update_fields=['status'])
        self._audit(request, 'cancel', po)
        return Response(self.get_serializer(self.get_queryset().get(pk=po.pk)).data)

    @action(detail=True, methods=['post'])
    def receive(self, request, pk=None):
        po = self.get_object()
        serializer = cs.ReceivePurchaseOrderSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        notes = data.get('notes', '')
        reference = data.get('reference', '')
        with transaction.atomic():
            po = PurchaseOrder.objects.select_for_update().get(pk=po.pk)
            if po.status in (PurchaseOrder.Status.RECEIVED, PurchaseOrder.Status.CANCELLED):
                raise ServiceError('INVALID_STATUS', 'This purchase order cannot receive more stock.')
            lines = list(po.items.select_related('product'))
            if not lines:
                raise ServiceError('EMPTY_ORDER', 'Purchase order has no items.')
            plan = []
            if data.get('items'):
                for entry in data['items']:
                    line = None
                    if entry.get('order_item_id'):
                        line = next((l for l in lines if l.id == entry['order_item_id']), None)
                    elif entry.get('product_id'):
                        line = next((l for l in lines if l.product_id == entry['product_id']), None)
                    if line is None:
                        raise ServiceError('INVALID_ITEM', 'Receipt item does not match any line on this purchase order.')
                    plan.append((line, entry['quantity']))
            else:
                for line in lines:
                    remaining = line.quantity - line.received_quantity
                    if remaining > 0:
                        plan.append((line, remaining))
            if not plan:
                raise ServiceError('NOTHING_TO_RECEIVE', 'All items on this purchase order have already been received.')
            receipt_items = []
            for line, quantity in plan:
                remaining = line.quantity - line.received_quantity
                if quantity > remaining:
                    raise ServiceError(
                        'INVALID_QUANTITY',
                        f'Cannot receive {quantity} of {line.product.name}; only {remaining} remaining.',
                    )
                inventory_service.adjust_stock(
                    line.product_id, quantity, movement_type=StockMovement.Type.INCOMING,
                    user=request.user, reference=f'PO:{po.order_number}',
                    note=notes or f'Goods receipt for {po.order_number}',
                )
                line.received_quantity += quantity
                line.save(update_fields=['received_quantity'])
                receipt_items.append({
                    'product_id': line.product_id,
                    'product_name': line.product.name,
                    'quantity': quantity,
                    'unit_cost': str(line.unit_cost),
                })
            receipt = GoodsReceipt.objects.create(
                purchase_order=po,
                reference=reference or f'GR-{uuid.uuid4().hex[:6].upper()}',
                received_by=request.user,
                notes=notes,
                items=receipt_items,
            )
            any_remaining = any(line.quantity - line.received_quantity > 0 for line in lines)
            any_received = any(line.received_quantity > 0 for line in lines)
            po.status = PurchaseOrder.Status.RECEIVED if not any_remaining else (
                PurchaseOrder.Status.PARTIAL if any_received else po.status
            )
            po.save(update_fields=['status'])
        self._audit(request, 'receive', po, changes={'receipt_id': receipt.id, 'items': receipt_items})
        fresh = self.get_queryset().get(pk=po.pk)
        return Response({
            'purchase_order': self.get_serializer(fresh).data,
            'receipt': cs.GoodsReceiptSerializer(receipt).data,
        })


class SupplierPaymentViewSet(CRMBaseViewSet):
    serializer_class = cs.SupplierPaymentSerializer
    allowed_roles = PURCHASING_ROLES
    write_roles = PURCHASING_WRITE + (Role.ACCOUNTANT,)
    search_fields = ['supplier__name', 'reference', 'note']
    ordering_fields = ['paid_at', 'amount']
    ordering = ['-paid_at']

    def get_queryset(self):
        qs = SupplierPayment.objects.select_related('supplier', 'purchase_order', 'created_by')
        params = self.request.query_params
        if params.get('supplier'):
            try:
                qs = qs.filter(supplier_id=int(params['supplier']))
            except (TypeError, ValueError):
                pass
        if params.get('method'):
            qs = qs.filter(method=params['method'])
        date_from = _date_bound(params.get('from'), 'from')
        date_to = _date_bound(params.get('to'), 'to')
        if date_from:
            qs = qs.filter(paid_at__date__gte=date_from)
        if date_to:
            qs = qs.filter(paid_at__date__lte=date_to)
        return qs

    def perform_create(self, serializer):
        instance = serializer.save(created_by=self.request.user)
        self._audit(self.request, 'create', instance)


# ---------------------------------------------------------------------------
# Orders / returns
# ---------------------------------------------------------------------------

class CRMOrderViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    permission_classes = [IsAuthenticated, IsCRMStaff, HasCRMRole]
    allowed_roles = SALES_ROLES
    write_roles = SALES_WRITE
    filter_backends = [filters.OrderingFilter]
    ordering_fields = ['created_at', 'total', 'status']
    ordering = ['-created_at']

    def get_serializer_class(self):
        if self.action == 'list':
            return cs.CRMOrderListSerializer
        return cs.CRMOrderDetailSerializer

    def get_queryset(self):
        qs = Order.objects.select_related(
            'user', 'payment', 'coupon', 'shipping_zone',
        ).prefetch_related(
            'items', 'status_entries__changed_by', 'notes__author', 'return_requests',
        ).annotate(item_count_annotated=Count('items', distinct=True))
        params = self.request.query_params
        if params.get('status'):
            qs = qs.filter(status=params['status'])
        if params.get('payment_status'):
            qs = qs.filter(payment_status=params['payment_status'])
        if params.get('payment_method'):
            qs = qs.filter(payment_method=params['payment_method'])
        if params.get('search'):
            search = params['search']
            qs = qs.filter(
                Q(order_number__icontains=search)
                | Q(user__email__icontains=search)
                | Q(user__first_name__icontains=search)
                | Q(user__last_name__icontains=search)
                | Q(shipping_phone__icontains=search)
                | Q(shipping_name__icontains=search)
            )
        date_from = _date_bound(params.get('from'), 'from')
        date_to = _date_bound(params.get('to'), 'to')
        if date_from:
            qs = qs.filter(created_at__gte=_day_start(date_from))
        if date_to:
            qs = qs.filter(created_at__lt=_day_start(date_to) + timedelta(days=1))
        return qs

    @action(detail=True, methods=['post', 'patch'], url_path='status')
    def set_status(self, request, pk=None):
        order = self.get_object()
        previous = order.status
        serializer = cs.OrderStatusUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        order = order_service.transition_order(
            order, data['status'], user=request.user, note=data.get('note', ''),
        )
        log_action(
            request, 'status_change', 'Order', order.id,
            {'from': previous, 'to': order.status, 'note': data.get('note', '')},
        )
        fresh = self.get_queryset().get(pk=order.pk)
        return Response(cs.CRMOrderDetailSerializer(fresh, context=self.get_serializer_context()).data)

    @action(detail=True, methods=['post'])
    def cancel(self, request, pk=None):
        order = self.get_object()
        previous = order.status
        serializer = cs.ActionNoteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        order = order_service.cancel_order(
            order, user=request.user, note=serializer.validated_data.get('note', ''),
        )
        log_action(
            request, 'cancel', 'Order', order.id,
            {'from': previous, 'to': order.status, 'note': serializer.validated_data.get('note', '')},
        )
        fresh = self.get_queryset().get(pk=order.pk)
        return Response(cs.CRMOrderDetailSerializer(fresh, context=self.get_serializer_context()).data)

    @action(detail=True, methods=['get', 'post'])
    def notes(self, request, pk=None):
        order = self.get_object()
        if request.method == 'GET':
            notes = OrderNote.objects.filter(order=order).select_related('author').order_by('-created_at', '-id')
            return Response(cs.OrderNoteSerializer(notes, many=True).data)
        serializer = cs.OrderNoteInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        note = order_service.add_order_note(order, request.user, serializer.validated_data['body'])
        self._audit_log_note(request, order, note)
        return Response(
            cs.OrderNoteSerializer(OrderNote.objects.select_related('author').get(pk=note.pk)).data,
            status=status.HTTP_201_CREATED,
        )

    def _audit_log_note(self, request, order, note):
        log_action(request, 'note_added', 'Order', order.id, {'note_id': note.id})

    @action(detail=True, methods=['get'])
    def invoice(self, request, pk=None):
        order = self.get_object()
        return HttpResponse(render_invoice_html(order), content_type='text/html; charset=utf-8')


class ReturnRequestViewSet(CRMBaseViewSet):
    serializer_class = cs.ReturnRequestSerializer
    allowed_roles = SALES_ROLES
    write_roles = SALES_WRITE
    ordering_fields = ['created_at', 'status']
    ordering = ['-created_at']

    def get_queryset(self):
        qs = ReturnRequest.objects.select_related('order__user', 'order_item', 'requested_by')
        params = self.request.query_params
        if params.get('status'):
            qs = qs.filter(status=params['status'])
        if params.get('order'):
            try:
                qs = qs.filter(order_id=int(params['order']))
            except (TypeError, ValueError):
                pass
        return qs

    def perform_create(self, serializer):
        instance = serializer.save(requested_by=self.request.user)
        self._audit(self.request, 'create', instance)

    def _transition(self, request, new_status, allowed_from, note=''):
        req = self.get_object()
        if req.status not in allowed_from:
            raise ServiceError(
                'INVALID_STATUS',
                f'Cannot move return request from {req.status} to {new_status}.',
            )
        req.status = new_status
        if note:
            req.resolution_note = note
        req.save(update_fields=['status', 'resolution_note', 'updated_at'])
        self._audit(request, f'return_{new_status}', req, changes={'from': list(allowed_from), 'to': new_status})
        return req

    @action(detail=True, methods=['post'])
    def approve(self, request, pk=None):
        serializer = cs.ActionNoteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        req = self._transition(
            request, ReturnRequest.Status.APPROVED,
            (ReturnRequest.Status.REQUESTED,), serializer.validated_data.get('note', ''),
        )
        return Response(self.get_serializer(req).data)

    @action(detail=True, methods=['post'])
    def reject(self, request, pk=None):
        serializer = cs.ActionNoteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        req = self._transition(
            request, ReturnRequest.Status.REJECTED,
            (ReturnRequest.Status.REQUESTED,), serializer.validated_data.get('note', ''),
        )
        return Response(self.get_serializer(req).data)

    @action(detail=True, methods=['post'])
    def receive(self, request, pk=None):
        serializer = cs.ActionNoteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        req = self.get_object()
        if req.status != ReturnRequest.Status.APPROVED:
            raise ServiceError('INVALID_STATUS', 'Only approved returns can be marked received.')
        with transaction.atomic():
            if req.order_item_id and req.order_item.product_id:
                inventory_service.adjust_stock(
                    req.order_item.product_id, req.order_item.quantity,
                    movement_type=StockMovement.Type.RETURN, user=request.user,
                    reference=f'RETURN:{req.pk}',
                    note=serializer.validated_data.get('note', '') or 'Returned item restocked',
                )
            req.status = ReturnRequest.Status.RECEIVED
            if serializer.validated_data.get('note'):
                req.resolution_note = serializer.validated_data['note']
            req.save(update_fields=['status', 'resolution_note', 'updated_at'])
        self._audit(request, 'return_received', req, changes={'restocked': bool(req.order_item_id)})
        return Response(self.get_serializer(req).data)

    @action(detail=True, methods=['post'])
    def refund(self, request, pk=None):
        serializer = cs.ActionNoteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        req = self.get_object()
        if req.status not in (ReturnRequest.Status.APPROVED, ReturnRequest.Status.RECEIVED):
            raise ServiceError('INVALID_STATUS', 'Return must be approved or received before refunding.')
        with transaction.atomic():
            payment = Payment.objects.select_for_update().filter(order=req.order).first()
            if payment is None:
                raise ServiceError('NO_PAYMENT', 'No payment record exists for this order.')
            amount = req.order_item.line_total if req.order_item_id else req.order.total
            already = payment.refunds.exclude(status=Refund.Status.FAILED).aggregate(
                value=Coalesce(Sum('amount'), Value(0, output_field=MONEY_FIELD)),
            )['value']
            refundable = payment.amount - already
            if amount <= 0 or amount > refundable:
                raise ServiceError(
                    'REFUND_EXCEEDS',
                    f'Refund amount NPR {money(amount)} exceeds refundable balance NPR {money(refundable)}.',
                )
            refund = Refund.objects.create(
                payment=payment, amount=amount,
                reason=f'Return #{req.pk}: {req.reason}'[:500] or f'Return #{req.pk}',
                status=Refund.Status.SUCCESS,
                provider_reference=serializer.validated_data.get('note', '')[:120],
                processed_by=request.user,
            )
            total_refunded = already + amount
            full = total_refunded >= payment.amount
            if full:
                payment.status = Payment.Status.REFUNDED
                payment.save(update_fields=['status', 'updated_at'])
            order = req.order
            if full:
                if order.status in (Order.Status.SHIPPED, Order.Status.DELIVERED):
                    order = order_service.transition_order(
                        order, Order.Status.RETURNED, user=request.user, note=f'Return #{req.pk} received',
                    )
                if order.status == Order.Status.RETURNED:
                    order = order_service.transition_order(
                        order, Order.Status.REFUNDED, user=request.user, note=f'Refund for return #{req.pk}',
                    )
                else:
                    order.payment_status = Order.PaymentStatus.REFUNDED
                    order.save(update_fields=['payment_status', 'updated_at'])
            else:
                order.payment_status = Order.PaymentStatus.PARTIALLY_REFUNDED
                order.save(update_fields=['payment_status', 'updated_at'])
            req.status = ReturnRequest.Status.REFUNDED
            if serializer.validated_data.get('note'):
                req.resolution_note = serializer.validated_data['note']
            req.save(update_fields=['status', 'resolution_note', 'updated_at'])
        self._audit(request, 'return_refunded', req, changes={'refund_id': refund.id, 'amount': str(amount)})
        return Response(self.get_serializer(req).data)


# ---------------------------------------------------------------------------
# Customers
# ---------------------------------------------------------------------------

class CRMCustomerViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.UpdateModelMixin, viewsets.GenericViewSet):
    permission_classes = [IsAuthenticated, IsCRMStaff, HasCRMRole]
    allowed_roles = CUSTOMER_ROLES
    write_roles = CUSTOMER_WRITE
    filter_backends = [filters.SearchFilter, filters.OrderingFilter]
    search_fields = ['email', 'username', 'first_name', 'last_name', 'phone']
    ordering_fields = ['date_joined', 'email', 'first_name']
    ordering = ['-date_joined']

    def get_serializer_class(self):
        if self.action == 'list':
            return cs.CRMCustomerListSerializer
        if self.action in ('update', 'partial_update'):
            return cs.CustomerUpdateSerializer
        return cs.CRMCustomerDetailSerializer

    def get_queryset(self):
        billable = ~Q(orders__status__in=[Order.Status.CANCELLED, Order.Status.REFUNDED])
        qs = User.objects.filter(role=Role.CUSTOMER).select_related('customer_profile').annotate(
            orders_count=Count('orders', filter=billable, distinct=True),
            total_spent=Coalesce(
                Sum('orders__total', filter=billable),
                Value(0, output_field=MONEY_FIELD),
            ),
            last_order_at=Max('orders__created_at'),
        )
        if self.action in ('retrieve', 'update', 'partial_update'):
            qs = qs.prefetch_related('addresses')
        params = self.request.query_params
        if params.get('segment'):
            qs = qs.filter(customer_profile__segment=params['segment'])
        if params.get('is_contractor') is not None:
            qs = qs.filter(is_contractor=str(params.get('is_contractor')).lower() in ('1', 'true', 'yes'))
        if params.get('city'):
            qs = qs.filter(city__icontains=params['city'])
        return qs

    def update(self, request, *args, **kwargs):
        partial = kwargs.pop('partial', False)
        instance = self.get_object()
        serializer = cs.CustomerUpdateSerializer(instance, data=request.data, partial=partial)
        serializer.is_valid(raise_exception=True)
        updated = serializer.save()
        log_action(request, 'update', 'User', updated.id, {'fields': sorted(request.data.keys())})
        fresh = self.get_queryset().get(pk=updated.pk)
        return Response(cs.CRMCustomerDetailSerializer(fresh, context=self.get_serializer_context()).data)

    @action(detail=True, methods=['get'])
    def orders(self, request, pk=None):
        customer = self.get_object()
        qs = Order.objects.filter(user=customer).select_related('user', 'payment').annotate(
            item_count_annotated=Count('items', distinct=True),
        ).order_by('-created_at')
        page = self.paginate_queryset(qs)
        return self.get_paginated_response(
            cs.CRMOrderListSerializer(page, many=True, context=self.get_serializer_context()).data,
        )

    @action(detail=True, methods=['get', 'post'])
    def notes(self, request, pk=None):
        customer = self.get_object()
        if request.method == 'GET':
            notes = CustomerNote.objects.filter(customer=customer).select_related('created_by').order_by('-created_at')
            return Response(cs.CustomerNoteSerializer(notes, many=True).data)
        serializer = cs.CustomerNoteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        note = CustomerNote.objects.create(
            customer=customer, created_by=request.user,
            body=serializer.validated_data['body'],
        )
        log_action(request, 'note_added', 'User', customer.id, {'note_id': note.id})
        return Response(
            cs.CustomerNoteSerializer(CustomerNote.objects.select_related('created_by').get(pk=note.pk)).data,
            status=status.HTTP_201_CREATED,
        )

    @action(detail=True, methods=['get', 'post'])
    def activity(self, request, pk=None):
        customer = self.get_object()
        if request.method == 'GET':
            qs = CustomerActivity.objects.filter(customer=customer).order_by('-created_at')
            return Response(cs.CustomerActivitySerializer(qs, many=True).data)
        serializer = cs.CustomerActivityInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        metadata = dict(data.get('metadata') or {})
        metadata['created_by_id'] = request.user.id
        activity = CustomerActivity.objects.create(
            customer=customer, activity_type=data.get('activity_type') or 'note',
            description=data['description'], metadata=metadata,
        )
        log_action(request, 'activity_added', 'User', customer.id, {'activity_id': activity.id})
        return Response(
            cs.CustomerActivitySerializer(activity).data, status=status.HTTP_201_CREATED,
        )

    @action(detail=False, methods=['get'], url_path='export')
    def export_csv(self, request):
        _require_role(request, CUSTOMER_ROLES)
        qs = self.filter_queryset(self.get_queryset())
        customer_list = cs.CRMCustomerListSerializer
        helper = customer_list()
        header = [
            'id', 'name', 'email', 'phone', 'city', 'is_contractor', 'segment',
            'orders_count', 'total_spent', 'last_order_at', 'date_joined',
        ]
        rows = []
        for customer in qs:
            rows.append([
                customer.id, helper.get_name(customer), customer.email, customer.phone or '',
                customer.city or '', customer.is_contractor, helper.get_segment(customer),
                helper.get_orders_count(customer), helper.get_total_spent(customer),
                helper.get_last_order_at(customer) or '', customer.date_joined,
            ])
        return _csv_response('customers.csv', header, rows)


# ---------------------------------------------------------------------------
# Marketing
# ---------------------------------------------------------------------------

class CouponViewSet(CRMBaseViewSet):
    serializer_class = cs.CouponSerializer
    allowed_roles = MARKETING_ROLES
    write_roles = MARKETING_WRITE
    search_fields = ['code', 'description']
    ordering_fields = ['created_at', 'code', 'used_count']
    ordering = ['-created_at']

    def get_queryset(self):
        qs = Coupon.objects.all()
        params = self.request.query_params
        if params.get('is_active') is not None:
            qs = qs.filter(is_active=str(params.get('is_active')).lower() in ('1', 'true', 'yes'))
        if params.get('discount_type'):
            qs = qs.filter(discount_type=params['discount_type'])
        return qs


class PromotionViewSet(CRMBaseViewSet):
    serializer_class = cs.PromotionSerializer
    allowed_roles = MARKETING_ROLES
    write_roles = MARKETING_WRITE
    search_fields = ['name', 'description']
    ordering_fields = ['priority', 'created_at', 'starts_at']
    ordering = ['-priority', '-created_at']

    def get_queryset(self):
        qs = Promotion.objects.prefetch_related('products', 'categories')
        params = self.request.query_params
        if params.get('is_active') is not None:
            qs = qs.filter(is_active=str(params.get('is_active')).lower() in ('1', 'true', 'yes'))
        return qs


class BannerViewSet(CRMBaseViewSet):
    serializer_class = cs.BannerSerializer
    allowed_roles = MARKETING_ROLES
    write_roles = MARKETING_WRITE
    search_fields = ['title', 'subtitle']
    ordering_fields = ['sort_order', 'id']
    ordering = ['sort_order', 'id']

    def get_queryset(self):
        qs = Banner.objects.all()
        params = self.request.query_params
        if params.get('placement'):
            qs = qs.filter(placement=params['placement'])
        if params.get('is_active') is not None:
            qs = qs.filter(is_active=str(params.get('is_active')).lower() in ('1', 'true', 'yes'))
        return qs

    def create(self, request, *args, **kwargs):
        _validate_uploaded_image(request, 'image')
        return super().create(request, *args, **kwargs)

    def update(self, request, *args, **kwargs):
        _validate_uploaded_image(request, 'image')
        return super().update(request, *args, **kwargs)


# ---------------------------------------------------------------------------
# Finance
# ---------------------------------------------------------------------------

class CRMPaymentViewSet(CRMReadOnlyViewSet):
    allowed_roles = FINANCE_ROLES
    write_roles = FINANCE_WRITE
    ordering_fields = ['created_at', 'amount', 'status']
    ordering = ['-created_at']
    search_fields = ['order__order_number', 'provider_reference', 'order__user__email']

    def get_serializer_class(self):
        if self.action == 'retrieve':
            return cs.CRMPaymentDetailSerializer
        return cs.CRMPaymentSerializer

    def get_queryset(self):
        qs = Payment.objects.select_related('order__user')
        if self.action == 'retrieve':
            qs = qs.prefetch_related('refunds__processed_by', 'attempts')
        params = self.request.query_params
        if params.get('status'):
            qs = qs.filter(status=params['status'])
        if params.get('method'):
            qs = qs.filter(method=params['method'])
        if params.get('search'):
            search = params['search']
            qs = qs.filter(
                Q(order__order_number__icontains=search)
                | Q(provider_reference__icontains=search)
                | Q(order__user__email__icontains=search)
            )
        date_from = _date_bound(params.get('from'), 'from')
        date_to = _date_bound(params.get('to'), 'to')
        if date_from:
            qs = qs.filter(created_at__gte=_day_start(date_from))
        if date_to:
            qs = qs.filter(created_at__lt=_day_start(date_to) + timedelta(days=1))
        return qs

    @action(detail=True, methods=['post'])
    def verify(self, request, pk=None):
        """Manually verify an offline bank-transfer or eSewa QR payment (finance write roles)."""
        serializer = cs.PaymentVerifyActionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        payment = self.get_object()
        result = payments_service.manual_verify_offline_payment(
            payment, user=request.user,
            provider_reference=serializer.validated_data.get('provider_reference', ''),
            note=serializer.validated_data.get('note', ''),
        )
        log_action(
            request, 'payment_verified', 'Payment', payment.pk,
            {'provider_reference': result.get('provider_reference', '')},
        )
        fresh = self.get_queryset().get(pk=payment.pk)
        data = self.get_serializer(fresh).data
        return Response({'payment': data, 'verification': result})

    @action(detail=True, methods=['post'], url_path='reconcile')
    def reconcile_one(self, request, pk=None):
        payment = self.get_object()
        result = payments_service.reconcile_payment(payment)
        log_action(
            request, 'payment_reconciled', 'Payment', payment.pk,
            {'outcome': result.get('outcome', ''), 'status': result.get('status', '')},
        )
        return Response(result)

    @action(detail=False, methods=['post'], url_path='reconcile')
    def reconcile_pending(self, request):
        serializer = cs.PaymentReconcileSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        payment_ids = serializer.validated_data.get('payment_ids') or None
        result = payments_service.reconcile_payments(payment_ids=payment_ids)
        log_action(
            request, 'payment_reconcile', 'Payment', '',
            {'checked': result['checked'], 'updated': result['updated'], 'errors': result['errors']},
        )
        return Response(result)


class RefundViewSet(CRMBaseViewSet):
    serializer_class = cs.CRMRefundSerializer
    allowed_roles = FINANCE_ROLES
    write_roles = FINANCE_WRITE
    ordering_fields = ['created_at', 'amount', 'status']
    ordering = ['-created_at']

    def get_queryset(self):
        qs = Refund.objects.select_related('payment__order', 'processed_by')
        params = self.request.query_params
        if params.get('status'):
            qs = qs.filter(status=params['status'])
        if params.get('payment'):
            try:
                qs = qs.filter(payment_id=int(params['payment']))
            except (TypeError, ValueError):
                pass
        return qs

    @action(detail=True, methods=['post'])
    def complete(self, request, pk=None):
        """Manually mark a pending refund as completed (offline / manual refunds)."""
        serializer = cs.RefundActionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        refund = self.get_object()
        provider_reference = serializer.validated_data.get('provider_reference', '') or ''
        refund = payments_service.complete_refund(
            refund, user=request.user, provider_reference=provider_reference,
        )
        payment = refund.payment
        total_refunded = payment.refunds.filter(status=Refund.Status.SUCCESS).aggregate(
            value=Coalesce(Sum('amount'), Value(0, output_field=MONEY_FIELD)),
        )['value']
        full = total_refunded >= payment.amount
        self._audit(request, 'refund_completed', refund, changes={'amount': str(refund.amount), 'full': full})
        return Response(self.get_serializer(self.get_queryset().get(pk=refund.pk)).data)

    @action(detail=True, methods=['post'])
    def execute(self, request, pk=None):
        """Execute a provider-supported refund (Khalti/test mode), then complete it."""
        refund = self.get_object()
        refund = payments_service.execute_refund(refund, user=request.user)
        self._audit(
            request, 'refund_executed', refund,
            changes={'amount': str(refund.amount), 'provider_reference': refund.provider_reference},
        )
        return Response(self.get_serializer(self.get_queryset().get(pk=refund.pk)).data)

    @action(detail=True, methods=['post'])
    def fail(self, request, pk=None):
        serializer = cs.RefundActionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        refund = self.get_object()
        if refund.status != Refund.Status.PENDING:
            raise ServiceError('INVALID_STATUS', 'Only pending refunds can be marked failed.')
        refund.status = Refund.Status.FAILED
        refund.processed_by = request.user
        if serializer.validated_data.get('provider_reference'):
            refund.provider_reference = serializer.validated_data['provider_reference']
        refund.save(update_fields=['status', 'processed_by', 'provider_reference', 'updated_at'])
        self._audit(request, 'refund_failed', refund)
        return Response(self.get_serializer(refund).data)


class ExpenseViewSet(CRMBaseViewSet):
    serializer_class = cs.ExpenseSerializer
    allowed_roles = FINANCE_ROLES
    write_roles = FINANCE_WRITE
    search_fields = ['description', 'category']
    ordering_fields = ['incurred_on', 'amount', 'created_at']
    ordering = ['-incurred_on', '-created_at']

    def get_queryset(self):
        qs = Expense.objects.select_related('created_by')
        params = self.request.query_params
        if params.get('category'):
            qs = qs.filter(category=params['category'])
        date_from = _date_bound(params.get('from'), 'from')
        date_to = _date_bound(params.get('to'), 'to')
        if date_from:
            qs = qs.filter(incurred_on__gte=date_from)
        if date_to:
            qs = qs.filter(incurred_on__lte=date_to)
        return qs

    def perform_create(self, serializer):
        instance = serializer.save(created_by=self.request.user)
        self._audit(self.request, 'create', instance)


# ---------------------------------------------------------------------------
# Settings / shipping zones / notification templates
# ---------------------------------------------------------------------------

class ShippingZoneViewSet(CRMBaseViewSet):
    serializer_class = cs.CRMShippingZoneSerializer
    allowed_roles = SETTINGS_ROLES
    write_roles = SETTINGS_ROLES
    ordering_fields = ['id', 'name', 'base_fee']
    ordering = ['id']

    def get_queryset(self):
        return ShippingZone.objects.all()


class NotificationTemplateViewSet(CRMBaseViewSet):
    serializer_class = cs.NotificationTemplateSerializer
    allowed_roles = SETTINGS_ROLES
    write_roles = SETTINGS_ROLES
    search_fields = ['key', 'name', 'subject']
    ordering_fields = ['key', 'name', 'updated_at']
    ordering = ['key']

    def get_queryset(self):
        qs = NotificationTemplate.objects.all()
        if self.request.query_params.get('channel'):
            qs = qs.filter(channel=self.request.query_params['channel'])
        return qs


# ---------------------------------------------------------------------------
# Product card designer / reviews
# ---------------------------------------------------------------------------

class ProductCardSettingsViewSet(CRMBaseViewSet):
    serializer_class = cs.ProductCardSettingsSerializer
    allowed_roles = ALL_STAFF
    write_roles = PRODUCT_WRITE
    search_fields = ['name']
    ordering_fields = ['id', 'name', 'created_at']
    ordering = ['-is_default', 'name', 'id']

    def get_queryset(self):
        qs = ProductCardSettings.objects.select_related('product', 'updated_by')
        params = self.request.query_params
        if params.get('product'):
            if params['product'] == 'global':
                qs = qs.filter(product__isnull=True)
            else:
                try:
                    qs = qs.filter(product_id=int(params['product']))
                except (TypeError, ValueError):
                    pass
        for field in ('is_default', 'is_published'):
            value = params.get(field)
            if value is not None:
                qs = qs.filter(**{field: str(value).lower() in ('1', 'true', 'yes')})
        return qs

    @action(detail=True, methods=['post'])
    def publish(self, request, pk=None):
        instance = self.get_object()
        instance.is_published = True
        instance.updated_by = request.user
        instance.save(update_fields=['is_published', 'updated_by', 'updated_at'])
        self._audit(request, 'publish', instance)
        return Response(self.get_serializer(instance).data)

    @action(detail=True, methods=['post'])
    def unpublish(self, request, pk=None):
        instance = self.get_object()
        instance.is_published = False
        instance.updated_by = request.user
        instance.save(update_fields=['is_published', 'updated_by', 'updated_at'])
        self._audit(request, 'unpublish', instance)
        return Response(self.get_serializer(instance).data)


class CRMProductReviewViewSet(CRMBaseViewSet):
    serializer_class = cs.CRMProductReviewSerializer
    allowed_roles = ALL_STAFF
    write_roles = PRODUCT_WRITE
    search_fields = ['product__name', 'title', 'comment', 'user__email']
    ordering_fields = ['created_at', 'rating']
    ordering = ['-created_at']

    def get_queryset(self):
        qs = ProductReview.objects.select_related('product', 'user')
        params = self.request.query_params
        if params.get('product'):
            try:
                qs = qs.filter(product_id=int(params['product']))
            except (TypeError, ValueError):
                pass
        if params.get('is_approved') is not None:
            qs = qs.filter(is_approved=str(params.get('is_approved')).lower() in ('1', 'true', 'yes'))
        return qs

    @action(detail=True, methods=['post'])
    def approve(self, request, pk=None):
        review = self.get_object()
        review.is_approved = True
        review.save(update_fields=['is_approved'])
        _recompute_product_rating(review.product)
        self._audit(request, 'approve', review)
        return Response(self.get_serializer(review).data)

    @action(detail=True, methods=['post'])
    def reject(self, request, pk=None):
        review = self.get_object()
        review.is_approved = False
        review.save(update_fields=['is_approved'])
        _recompute_product_rating(review.product)
        self._audit(request, 'reject', review)
        return Response(self.get_serializer(review).data)

    def perform_destroy(self, instance):
        product = instance.product
        super().perform_destroy(instance)
        _recompute_product_rating(product)


# ---------------------------------------------------------------------------
# CMS & site settings
# ---------------------------------------------------------------------------

@extend_schema_view(
    get=extend_schema(responses=cs.CMSSerializer),
    patch=extend_schema(request=cs.CMSSerializer, responses=cs.CMSSerializer),
    put=extend_schema(request=cs.CMSSerializer, responses=cs.CMSSerializer),
)
class CMSView(APIView):
    permission_classes = [IsAuthenticated, IsCRMStaff, HasCRMRole]
    allowed_roles = CMS_ROLES
    write_roles = CMS_WRITE

    @extend_schema(
        parameters=[OpenApiParameter('category_order', [int], OpenApiParameter.QUERY, required=False)],
        responses=cs.CMSSerializer,
    )
    def get(self, request):
        site = StorefrontSettings.load()
        return Response(cs.CMSSerializer(site).data)

    def patch(self, request):
        site = StorefrontSettings.load()
        category_ids = None
        if 'category_order' in request.data:
            raw_order = request.data.get('category_order')
            if not isinstance(raw_order, list):
                raise ServiceError('INVALID_ORDER', 'category_order must be a list of category ids.')
            try:
                category_ids = [int(value) for value in raw_order]
            except (TypeError, ValueError):
                raise ServiceError('INVALID_ORDER', 'category_order must contain integer ids.')
        serializer = cs.CMSSerializer(site, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            serializer.save()
            if category_ids is not None:
                for index, category_id in enumerate(category_ids):
                    Category.objects.filter(pk=category_id, parent__isnull=True).update(sort_order=index)
        log_action(request, 'update', 'StorefrontSettings', site.pk, {'fields': sorted(request.data.keys())})
        site.refresh_from_db()
        return Response(cs.CMSSerializer(site).data)

    def put(self, request):
        return self.patch(request)


@extend_schema_view(
    get=extend_schema(responses=cs.StorefrontSettingsSerializer),
    patch=extend_schema(request=cs.StorefrontSettingsSerializer, responses=cs.StorefrontSettingsSerializer),
    put=extend_schema(request=cs.StorefrontSettingsSerializer, responses=cs.StorefrontSettingsSerializer),
)
class SiteSettingsView(APIView):
    permission_classes = [IsAuthenticated, IsCRMStaff, HasCRMRole]
    allowed_roles = SETTINGS_ROLES
    write_roles = SETTINGS_ROLES

    def get(self, request):
        site = StorefrontSettings.load()
        return Response(cs.StorefrontSettingsSerializer(site, context={'request': request}).data)

    def patch(self, request):
        site = StorefrontSettings.load()
        serializer = cs.StorefrontSettingsSerializer(site, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        log_action(request, 'update', 'StorefrontSettings', site.pk, {'fields': sorted(request.data.keys())})
        return Response(cs.StorefrontSettingsSerializer(site, context={'request': request}).data)

    def put(self, request):
        return self.patch(request)


# ---------------------------------------------------------------------------
# Analytics / dashboard / finance summary
# ---------------------------------------------------------------------------

class DashboardView(APIView):
    permission_classes = [IsAuthenticated, IsCRMStaff, HasCRMRole]
    allowed_roles = DASHBOARD_ROLES

    @extend_schema(responses={200: OpenApiTypes.OBJECT}, summary='Dashboard KPIs, charts, alerts and recent orders')
    def get(self, request):
        return Response(reports_service.dashboard_summary())


class AnalyticsSummaryView(APIView):
    permission_classes = [IsAuthenticated, IsCRMStaff, HasCRMRole]
    allowed_roles = DASHBOARD_ROLES

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request):
        data = reports_service.dashboard_summary()
        return Response({'summary': data['summary'], 'alerts': data['alerts']})


class SalesAnalyticsView(APIView):
    permission_classes = [IsAuthenticated, IsCRMStaff, HasCRMRole]
    allowed_roles = DASHBOARD_ROLES

    @extend_schema(
        parameters=[
            OpenApiParameter('from', str, OpenApiParameter.QUERY, description='YYYY-MM-DD'),
            OpenApiParameter('to', str, OpenApiParameter.QUERY, description='YYYY-MM-DD'),
            OpenApiParameter('interval', str, OpenApiParameter.QUERY, enum=['daily', 'weekly', 'monthly']),
        ],
        responses={200: OpenApiTypes.OBJECT},
    )
    def get(self, request):
        params = request.query_params
        results = reports_service.sales_series(
            from_date=params.get('from') or None,
            to_date=params.get('to') or None,
            interval=params.get('interval') or 'daily',
        )
        return Response({
            'from': params.get('from') or None,
            'to': params.get('to') or None,
            'interval': params.get('interval') or 'daily',
            'results': results,
        })


class TopProductsView(APIView):
    permission_classes = [IsAuthenticated, IsCRMStaff, HasCRMRole]
    allowed_roles = DASHBOARD_ROLES

    @extend_schema(
        parameters=[
            OpenApiParameter('limit', int, OpenApiParameter.QUERY),
            OpenApiParameter('from', str, OpenApiParameter.QUERY, description='YYYY-MM-DD'),
            OpenApiParameter('to', str, OpenApiParameter.QUERY, description='YYYY-MM-DD'),
        ],
        responses={200: OpenApiTypes.OBJECT},
    )
    def get(self, request):
        params = request.query_params
        try:
            limit = int(params.get('limit') or 5)
        except (TypeError, ValueError):
            raise ServiceError('INVALID_LIMIT', 'limit must be an integer.')
        limit = max(1, min(limit, 50))
        results = reports_service.top_products(
            limit=limit, from_date=params.get('from') or None, to_date=params.get('to') or None,
        )
        return Response({'results': results})


class InventoryHealthView(APIView):
    permission_classes = [IsAuthenticated, IsCRMStaff, HasCRMRole]
    allowed_roles = INVENTORY_HEALTH_ROLES

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request):
        return Response(reports_service.inventory_health())


class FinanceSummaryView(APIView):
    permission_classes = [IsAuthenticated, IsCRMStaff, HasCRMRole]
    allowed_roles = FINANCE_ROLES

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request):
        return Response(reports_service.finance_summary())
