import re
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone
from django.utils.text import slugify
from rest_framework import serializers
from drf_spectacular.utils import extend_schema_serializer

from .models import (
    AuditLog, Banner, Brand, Category, Coupon, CustomerActivity, CustomerAddress,
    CustomerNote, CustomerProfile, Expense, GoodsReceipt, NotificationTemplate,
    Order, OrderItem, OrderNote, OrderStatusHistory, Payment, PaymentAttempt,
    Product, ProductCardSettings, ProductImage, ProductReview, ProductVariant,
    Promotion, PurchaseOrder, PurchaseOrderItem, Refund, ReturnRequest,
    ShippingZone, StockMovement, StockTransfer, StockTransferItem,
    StorefrontSettings, Supplier, SupplierPayment, User, Warehouse,
    default_card_config,
)
from .permissions import Role
from .serializers import PaymentSerializer, file_url
from .services import inventory as inventory_service
from .services.errors import ServiceError
from .services.product_cards import resolve_card_config, validate_card_config
from .validators import validate_phone_number, validate_password_strength

HEX_COLOR_RE = re.compile(r'^#[0-9A-Fa-f]{6}$')
STAFF_ROLE_CHOICES = [(role, role.replace('_', ' ').title()) for role in Role.STAFF_ROLES]
COST_VISIBLE_ROLES = {
    Role.OWNER, Role.STORE_ADMIN, Role.STORE_MANAGER, Role.PRODUCT_MANAGER,
    Role.INVENTORY_MANAGER, Role.ACCOUNTANT,
}


def _nice_phone(value):
    if value in (None, ''):
        return ''
    try:
        return validate_phone_number(value)
    except DjangoValidationError as exc:
        raise serializers.ValidationError(list(exc.messages))


def _profile(user):
    try:
        return user.customer_profile
    except CustomerProfile.DoesNotExist:
        return None


# ---------------------------------------------------------------------------
# Staff & audit
# ---------------------------------------------------------------------------

class StaffSerializer(serializers.ModelSerializer):
    name = serializers.SerializerMethodField()
    password = serializers.CharField(write_only=True, required=False, trim_whitespace=False)
    role = serializers.ChoiceField(choices=STAFF_ROLE_CHOICES)
    phone = serializers.CharField(max_length=20, required=False, allow_blank=True)
    email = serializers.EmailField()

    class Meta:
        model = User
        fields = [
            'id', 'name', 'first_name', 'last_name', 'username', 'email', 'phone',
            'role', 'is_active', 'date_joined', 'password',
        ]
        read_only_fields = ['id', 'name', 'username', 'date_joined']

    def get_name(self, obj):
        return obj.get_full_name().strip() or obj.username

    def validate_phone(self, value):
        return _nice_phone(value)

    def validate_email(self, value):
        email = str(value or '').strip().lower()
        qs = User.objects.filter(email__iexact=email)
        if self.instance is not None:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError('A user with this email already exists.')
        return email

    def validate(self, attrs):
        password = attrs.get('password')
        if self.instance is None and not password:
            raise serializers.ValidationError({'password': ['Password is required for new staff accounts.']})
        if password:
            probe = User(username=attrs.get('email', ''), email=attrs.get('email', ''))
            try:
                validate_password_strength(password, user=probe)
            except DjangoValidationError as exc:
                raise serializers.ValidationError({'password': list(exc.messages)})
        return attrs

    def _unique_username(self, email):
        base = slugify((email or 'staff').split('@')[0].replace('.', '-'))[:120] or 'staff'
        candidate = base
        suffix = 1
        while User.objects.filter(username=candidate).exists():
            suffix += 1
            candidate = f'{base}{suffix}'
        return candidate

    @transaction.atomic
    def create(self, validated_data):
        password = validated_data.pop('password')
        email = validated_data['email']
        validated_data['email'] = email
        user = User(username=self._unique_username(email), **validated_data)
        user.set_password(password)
        user.save()
        return user

    @transaction.atomic
    def update(self, instance, validated_data):
        password = validated_data.pop('password', None)
        for key, value in validated_data.items():
            setattr(instance, key, value)
        if password:
            instance.set_password(password)
        instance.save()
        return instance


class AuditLogSerializer(serializers.ModelSerializer):
    user_name = serializers.SerializerMethodField()

    class Meta:
        model = AuditLog
        fields = [
            'id', 'user', 'user_name', 'action', 'model_name', 'object_id',
            'changes', 'ip_address', 'created_at',
        ]

    def get_user_name(self, obj):
        if not obj.user_id:
            return None
        return obj.user.get_full_name().strip() or obj.user.username


# ---------------------------------------------------------------------------
# Products / variants / images
# ---------------------------------------------------------------------------

class CRMProductImageSerializer(serializers.ModelSerializer):
    image = serializers.SerializerMethodField()

    class Meta:
        model = ProductImage
        fields = ['id', 'image', 'alt_text', 'sort_order', 'is_primary', 'created_at']

    def get_image(self, obj):
        return file_url(self, obj, 'image')


class ProductImageUploadSerializer(serializers.Serializer):
    image = serializers.ImageField()
    alt_text = serializers.CharField(max_length=200, required=False, allow_blank=True)
    is_primary = serializers.BooleanField(required=False, default=False)


class CRMProductVariantSerializer(serializers.ModelSerializer):
    product_name = serializers.CharField(source='product.name', read_only=True)

    class Meta:
        model = ProductVariant
        fields = [
            'id', 'product', 'product_name', 'name', 'sku', 'price',
            'stock_quantity', 'options', 'is_active',
        ]

    def validate_price(self, value):
        if value is None or value <= 0:
            raise serializers.ValidationError('Price must be greater than zero.')
        return value


class CRMProductSerializer(serializers.ModelSerializer):
    category = serializers.PrimaryKeyRelatedField(queryset=Category.objects.all())
    brand = serializers.PrimaryKeyRelatedField(queryset=Brand.objects.all(), required=False, allow_null=True)
    supplier = serializers.PrimaryKeyRelatedField(queryset=Supplier.objects.all(), required=False, allow_null=True)
    category_name = serializers.CharField(source='category.name', read_only=True)
    brand_name = serializers.CharField(source='brand.name', read_only=True, default=None)
    supplier_name = serializers.CharField(source='supplier.name', read_only=True, default=None)
    selling_price = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    discount_percent = serializers.IntegerField(read_only=True, allow_null=True)
    stock_status = serializers.CharField(read_only=True)
    available_stock = serializers.SerializerMethodField()
    images = CRMProductImageSerializer(many=True, read_only=True)
    variants = CRMProductVariantSerializer(many=True, read_only=True)
    initial_stock = serializers.IntegerField(write_only=True, required=False, min_value=0, default=0)

    class Meta:
        model = Product
        fields = [
            'id', 'sku', 'barcode', 'name', 'slug', 'short_description', 'description',
            'price', 'old_price', 'discount_price', 'selling_price', 'discount_percent',
            'cost_price', 'weight_kg', 'category', 'category_name', 'brand', 'brand_name',
            'supplier', 'supplier_name', 'image', 'images', 'is_active', 'is_featured',
            'is_bestseller', 'tax_class', 'stock_quantity', 'low_stock_threshold',
            'reorder_quantity', 'stock_status', 'available_stock', 'rating', 'review_count',
            'specifications', 'card_override', 'variants', 'initial_stock', 'created_at',
            'updated_at',
        ]
        read_only_fields = [
            'id', 'slug', 'selling_price', 'discount_percent', 'stock_status',
            'available_stock', 'images', 'variants', 'rating', 'review_count',
            'created_at', 'updated_at', 'stock_quantity',
        ]

    def get_available_stock(self, obj):
        reserved = getattr(obj, 'reserved_qty', None)
        if reserved is not None:
            return max(0, obj.stock_quantity - reserved)
        return inventory_service.available_stock(obj)

    def validate_price(self, value):
        if value is None or value <= 0:
            raise serializers.ValidationError('Price must be greater than zero.')
        return value

    def validate_cost_price(self, value):
        if value is None or value < 0:
            raise serializers.ValidationError('Cost price cannot be negative.')
        return value

    def validate_old_price(self, value):
        if value is not None and value < 0:
            raise serializers.ValidationError('Old price cannot be negative.')
        return value

    def validate_discount_price(self, value):
        if value is not None and value < 0:
            raise serializers.ValidationError('Discount price cannot be negative.')
        return value

    def validate_stock_quantity(self, value):
        raise serializers.ValidationError('Use the inventory adjustment endpoint to change stock.')

    def validate_card_override(self, value):
        if value in (None, {}):
            return {}
        try:
            return validate_card_config(value)
        except ServiceError as exc:
            raise serializers.ValidationError(exc.message)

    def validate(self, attrs):
        price = attrs.get('price', getattr(self.instance, 'price', None))
        discount = attrs.get('discount_price', getattr(self.instance, 'discount_price', None))
        if discount is not None and price is not None and discount >= price:
            raise serializers.ValidationError({'discount_price': ['Discount price must be lower than the regular price.']})
        return attrs

    def _prepare(self, validated_data):
        name = validated_data.get('name', getattr(self.instance, 'name', ''))
        if not validated_data.get('slug') and not getattr(self.instance, 'slug', ''):
            validated_data['slug'] = slugify(name)[:300]
        return validated_data

    @transaction.atomic
    def create(self, validated_data):
        initial_stock = validated_data.pop('initial_stock', 0) or 0
        validated_data = self._prepare(validated_data)
        product = super().create(validated_data)
        if initial_stock > 0:
            request = self.context.get('request')
            user = getattr(request, 'user', None)
            inventory_service.adjust_stock(
                product.id, initial_stock,
                movement_type=StockMovement.Type.INCOMING, user=user,
                reference='INITIAL', note='Initial stock on product creation',
            )
            product.refresh_from_db()
        return product

    @transaction.atomic
    def update(self, instance, validated_data):
        initial_stock = validated_data.pop('initial_stock', 0) or 0
        if initial_stock:
            raise serializers.ValidationError({'initial_stock': ['Use the inventory adjustment endpoint on existing products.']})
        validated_data = self._prepare(validated_data)
        return super().update(instance, validated_data)

    def to_representation(self, instance):
        data = super().to_representation(instance)
        request = self.context.get('request')
        user = getattr(request, 'user', None)
        role = getattr(user, 'role', None)
        if not (getattr(user, 'is_superuser', False) or role in COST_VISIBLE_ROLES):
            data.pop('cost_price', None)
        return data


# ---------------------------------------------------------------------------
# Categories / brands / suppliers
# ---------------------------------------------------------------------------

class CRMCategorySerializer(serializers.ModelSerializer):
    image = serializers.ImageField(required=False, allow_null=True)
    is_active = serializers.BooleanField(required=False, default=True)
    product_count = serializers.SerializerMethodField()
    children_count = serializers.SerializerMethodField()

    class Meta:
        model = Category
        fields = [
            'id', 'name', 'slug', 'parent', 'image', 'description', 'product_count',
            'children_count', 'sort_order', 'is_featured', 'is_active',
        ]
        read_only_fields = ['product_count', 'children_count']

    def get_product_count(self, obj):
        if hasattr(obj, 'active_product_count'):
            return obj.active_product_count
        return obj.products.filter(is_active=True).count()

    def get_children_count(self, obj):
        if hasattr(obj, 'children_count_ann'):
            return obj.children_count_ann
        return obj.children.count()

    def validate_slug(self, value):
        return value or ''

    def validate(self, attrs):
        parent = attrs.get('parent', getattr(self.instance, 'parent', None))
        if self.instance is not None:
            if parent is not None and parent.pk == self.instance.pk:
                raise serializers.ValidationError({'parent': ['A category cannot be its own parent.']})
            walker = parent
            seen = set()
            while walker is not None and walker.pk not in seen:
                if walker.pk == self.instance.pk:
                    raise serializers.ValidationError({'parent': ['Cannot create a category cycle.']})
                seen.add(walker.pk)
                walker = walker.parent
        name = attrs.get('name', getattr(self.instance, 'name', ''))
        if not attrs.get('slug') and not getattr(self.instance, 'slug', ''):
            attrs['slug'] = slugify(name)[:140]
        return attrs


class CRMBrandSerializer(serializers.ModelSerializer):
    logo = serializers.ImageField(required=False, allow_null=True)
    slug = serializers.SlugField(required=False, allow_blank=True)
    is_active = serializers.BooleanField(required=False, default=True)
    product_count = serializers.SerializerMethodField()

    class Meta:
        model = Brand
        fields = [
            'id', 'name', 'slug', 'logo', 'description', 'website',
            'is_active', 'product_count', 'created_at',
        ]
        read_only_fields = ['product_count', 'created_at']

    def get_product_count(self, obj):
        if hasattr(obj, 'active_product_count'):
            return obj.active_product_count
        return obj.products.filter(is_active=True).count()

    def validate(self, attrs):
        name = attrs.get('name', getattr(self.instance, 'name', ''))
        if not attrs.get('slug') and not getattr(self.instance, 'slug', ''):
            attrs['slug'] = slugify(name)[:140]
        return attrs


class CRMSupplierSerializer(serializers.ModelSerializer):
    purchase_orders_count = serializers.SerializerMethodField()

    class Meta:
        model = Supplier
        fields = [
            'id', 'name', 'contact', 'email', 'phone', 'address', 'notes',
            'payment_terms', 'is_active', 'purchase_orders_count', 'created_at',
        ]

    def get_purchase_orders_count(self, obj):
        if hasattr(obj, 'po_count'):
            return obj.po_count
        return obj.purchase_orders.count()


# ---------------------------------------------------------------------------
# Inventory / purchasing
# ---------------------------------------------------------------------------

class StockAdjustSerializer(serializers.Serializer):
    change = serializers.IntegerField()
    reason = serializers.ChoiceField(
        choices=[
            StockMovement.Type.INCOMING, StockMovement.Type.OUTGOING,
            StockMovement.Type.ADJUSTMENT, StockMovement.Type.DAMAGED,
            StockMovement.Type.RETURN,
        ],
        default=StockMovement.Type.ADJUSTMENT,
    )
    note = serializers.CharField(max_length=500, required=False, allow_blank=True)
    reference = serializers.CharField(max_length=100, required=False, allow_blank=True)

    def validate_change(self, value):
        if value == 0:
            raise serializers.ValidationError('Stock change cannot be zero.')
        return value


class WarehouseSerializer(serializers.ModelSerializer):
    class Meta:
        model = Warehouse
        fields = ['id', 'name', 'code', 'address', 'city', 'is_active']


class StockMovementSerializer(serializers.ModelSerializer):
    product_name = serializers.CharField(source='product.name', read_only=True)
    product_sku = serializers.CharField(source='product.sku', read_only=True)
    warehouse_name = serializers.CharField(source='warehouse.name', read_only=True)
    performed_by_name = serializers.SerializerMethodField()

    class Meta:
        model = StockMovement
        fields = [
            'id', 'product', 'product_name', 'product_sku', 'warehouse',
            'warehouse_name', 'movement_type', 'quantity', 'reference', 'note',
            'performed_by_name', 'created_at',
        ]

    def get_performed_by_name(self, obj):
        if not obj.performed_by_id:
            return None
        return obj.performed_by.get_full_name().strip() or obj.performed_by.username


class StockTransferItemInputSerializer(serializers.Serializer):
    product = serializers.PrimaryKeyRelatedField(queryset=Product.objects.all())
    quantity = serializers.IntegerField(min_value=1)


class StockTransferItemSerializer(serializers.ModelSerializer):
    product_name = serializers.CharField(source='product.name', read_only=True)
    product_sku = serializers.CharField(source='product.sku', read_only=True)

    class Meta:
        model = StockTransferItem
        fields = ['id', 'product', 'product_name', 'product_sku', 'quantity']


class StockTransferSerializer(serializers.ModelSerializer):
    from_warehouse_name = serializers.CharField(source='from_warehouse.name', read_only=True)
    to_warehouse_name = serializers.CharField(source='to_warehouse.name', read_only=True)
    created_by_name = serializers.SerializerMethodField()
    items = StockTransferItemSerializer(many=True, read_only=True)
    items_input = StockTransferItemInputSerializer(many=True, write_only=True, required=False)

    class Meta:
        model = StockTransfer
        fields = [
            'id', 'from_warehouse', 'from_warehouse_name', 'to_warehouse',
            'to_warehouse_name', 'status', 'note', 'items', 'items_input',
            'created_by_name', 'created_at', 'updated_at',
        ]
        read_only_fields = ['id', 'status', 'created_by_name', 'created_at', 'updated_at']

    def get_created_by_name(self, obj):
        if not obj.created_by_id:
            return None
        return obj.created_by.get_full_name().strip() or obj.created_by.username

    def validate(self, attrs):
        source = attrs.get('from_warehouse', getattr(self.instance, 'from_warehouse', None))
        target = attrs.get('to_warehouse', getattr(self.instance, 'to_warehouse', None))
        if source and target and source.pk == target.pk:
            raise serializers.ValidationError('Source and destination warehouses must differ.')
        items = attrs.get('items_input')
        if self.instance is None and not items:
            raise serializers.ValidationError({'items_input': ['At least one item is required.']})
        return attrs

    @transaction.atomic
    def create(self, validated_data):
        items = validated_data.pop('items_input', [])
        request = self.context.get('request')
        user = getattr(request, 'user', None) if request else None
        transfer = StockTransfer.objects.create(
            created_by=user if getattr(user, 'is_authenticated', False) else None,
            status=StockTransfer.Status.PENDING,
            **validated_data,
        )
        StockTransferItem.objects.bulk_create([
            StockTransferItem(transfer=transfer, product=item['product'], quantity=item['quantity'])
            for item in items
        ])
        return transfer

    @transaction.atomic
    def update(self, instance, validated_data):
        if instance.status != StockTransfer.Status.PENDING:
            raise serializers.ValidationError('Only pending transfers can be edited.')
        items = validated_data.pop('items_input', None)
        for key, value in validated_data.items():
            setattr(instance, key, value)
        instance.save()
        if items is not None:
            instance.items.all().delete()
            StockTransferItem.objects.bulk_create([
                StockTransferItem(transfer=instance, product=item['product'], quantity=item['quantity'])
                for item in items
            ])
        return instance


class PurchaseOrderItemInputSerializer(serializers.Serializer):
    product = serializers.PrimaryKeyRelatedField(queryset=Product.objects.all())
    quantity = serializers.IntegerField(min_value=1)
    unit_cost = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal('0.01'))


class PurchaseOrderItemSerializer(serializers.ModelSerializer):
    product_name = serializers.CharField(source='product.name', read_only=True)
    product_sku = serializers.CharField(source='product.sku', read_only=True)
    line_total = serializers.SerializerMethodField()

    class Meta:
        model = PurchaseOrderItem
        fields = [
            'id', 'product', 'product_name', 'product_sku', 'quantity',
            'unit_cost', 'received_quantity', 'line_total',
        ]

    def get_line_total(self, obj):
        return str((obj.unit_cost * obj.quantity).quantize(Decimal('0.01')))


class PurchaseOrderSerializer(serializers.ModelSerializer):
    supplier_name = serializers.CharField(source='supplier.name', read_only=True)
    created_by_name = serializers.SerializerMethodField()
    items = PurchaseOrderItemSerializer(many=True, read_only=True)
    items_input = PurchaseOrderItemInputSerializer(many=True, write_only=True, required=False)

    class Meta:
        model = PurchaseOrder
        fields = [
            'id', 'order_number', 'supplier', 'supplier_name', 'status',
            'order_date', 'expected_date', 'notes', 'items', 'items_input',
            'subtotal', 'total', 'created_by_name', 'created_at',
        ]
        read_only_fields = ['id', 'order_number', 'subtotal', 'total', 'created_by_name', 'created_at']

    def get_created_by_name(self, obj):
        if not obj.created_by_id:
            return None
        return obj.created_by.get_full_name().strip() or obj.created_by.username

    def validate(self, attrs):
        order_date = attrs.get('order_date', getattr(self.instance, 'order_date', None))
        expected = attrs.get('expected_date', getattr(self.instance, 'expected_date', None))
        if order_date and expected and expected < order_date:
            raise serializers.ValidationError({'expected_date': ['Expected date cannot be before the order date.']})
        if self.instance is None and not attrs.get('items_input'):
            raise serializers.ValidationError({'items_input': ['At least one item is required.']})
        if self.instance is not None and self.instance.status in (
            PurchaseOrder.Status.RECEIVED, PurchaseOrder.Status.CANCELLED,
        ):
            raise serializers.ValidationError('Received or cancelled purchase orders cannot be edited.')
        return attrs

    def _generate_number(self):
        import uuid
        while True:
            candidate = f'PO-{uuid.uuid4().hex[:6].upper()}'
            if not PurchaseOrder.objects.filter(order_number=candidate).exists():
                return candidate

    def _totals(self, items):
        subtotal = sum(
            (Decimal(item['quantity']) * Decimal(item['unit_cost']) for item in items),
            Decimal('0.00'),
        ).quantize(Decimal('0.01'))
        return subtotal, subtotal

    @transaction.atomic
    def create(self, validated_data):
        items = validated_data.pop('items_input', [])
        request = self.context.get('request')
        user = getattr(request, 'user', None) if request else None
        if not validated_data.get('order_number'):
            validated_data['order_number'] = self._generate_number()
        subtotal, total = self._totals(items)
        validated_data['subtotal'] = subtotal
        validated_data['total'] = total
        po = PurchaseOrder.objects.create(
            created_by=user if getattr(user, 'is_authenticated', False) else None,
            **validated_data,
        )
        PurchaseOrderItem.objects.bulk_create([
            PurchaseOrderItem(
                purchase_order=po, product=item['product'], quantity=item['quantity'],
                unit_cost=item['unit_cost'],
            )
            for item in items
        ])
        return po

    @transaction.atomic
    def update(self, instance, validated_data):
        items = validated_data.pop('items_input', None)
        for key, value in validated_data.items():
            setattr(instance, key, value)
        if items is not None:
            instance.items.all().delete()
            PurchaseOrderItem.objects.bulk_create([
                PurchaseOrderItem(
                    purchase_order=instance, product=item['product'],
                    quantity=item['quantity'], unit_cost=item['unit_cost'],
                )
                for item in items
            ])
            subtotal, total = self._totals(items)
            instance.subtotal, instance.total = subtotal, total
        instance.save()
        return instance


class ReceiveItemSerializer(serializers.Serializer):
    order_item_id = serializers.IntegerField(required=False)
    product_id = serializers.IntegerField(required=False)
    quantity = serializers.IntegerField(min_value=1)


class ReceivePurchaseOrderSerializer(serializers.Serializer):
    items = ReceiveItemSerializer(many=True, required=False)
    reference = serializers.CharField(max_length=100, required=False, allow_blank=True)
    notes = serializers.CharField(max_length=500, required=False, allow_blank=True)


class ActionNoteSerializer(serializers.Serializer):
    note = serializers.CharField(max_length=500, required=False, allow_blank=True)


class GoodsReceiptSerializer(serializers.ModelSerializer):
    received_by_name = serializers.SerializerMethodField()

    class Meta:
        model = GoodsReceipt
        fields = ['id', 'purchase_order', 'reference', 'received_by_name', 'notes', 'items', 'received_at']

    def get_received_by_name(self, obj):
        if not obj.received_by_id:
            return None
        return obj.received_by.get_full_name().strip() or obj.received_by.username


class SupplierPaymentSerializer(serializers.ModelSerializer):
    supplier_name = serializers.CharField(source='supplier.name', read_only=True)
    purchase_order_number = serializers.CharField(source='purchase_order.order_number', read_only=True, default=None)
    created_by_name = serializers.SerializerMethodField()

    class Meta:
        model = SupplierPayment
        fields = [
            'id', 'supplier', 'supplier_name', 'purchase_order', 'purchase_order_number',
            'amount', 'method', 'reference', 'note', 'created_by_name', 'paid_at',
        ]
        read_only_fields = ['id', 'created_by_name', 'paid_at']

    def get_created_by_name(self, obj):
        if not obj.created_by_id:
            return None
        return obj.created_by.get_full_name().strip() or obj.created_by.username

    def validate_amount(self, value):
        if value is None or value <= 0:
            raise serializers.ValidationError('Amount must be greater than zero.')
        return value

    def validate(self, attrs):
        supplier = attrs.get('supplier', getattr(self.instance, 'supplier', None))
        po = attrs.get('purchase_order', getattr(self.instance, 'purchase_order', None))
        if supplier and po and po.supplier_id != supplier.id:
            raise serializers.ValidationError({'purchase_order': ['Purchase order belongs to a different supplier.']})
        return attrs


# ---------------------------------------------------------------------------
# Orders / returns
# ---------------------------------------------------------------------------

class OrderNoteSerializer(serializers.ModelSerializer):
    author_name = serializers.SerializerMethodField()

    class Meta:
        model = OrderNote
        fields = ['id', 'body', 'author_name', 'created_at']

    def get_author_name(self, obj):
        if not obj.author_id:
            return None
        return obj.author.get_full_name().strip() or obj.author.username


class CRMOrderItemSerializer(serializers.ModelSerializer):
    class Meta:
        model = OrderItem
        fields = [
            'id', 'product', 'product_name', 'product_sku', 'unit_price',
            'unit_cost', 'quantity', 'line_total',
        ]


class CRMOrderListSerializer(serializers.ModelSerializer):
    customer_id = serializers.IntegerField(source='user_id', read_only=True)
    customer_name = serializers.SerializerMethodField()
    customer_email = serializers.EmailField(source='user.email', read_only=True)
    item_count = serializers.SerializerMethodField()

    class Meta:
        model = Order
        fields = [
            'id', 'order_number', 'customer_id', 'customer_name', 'customer_email',
            'status', 'payment_status', 'payment_method', 'total', 'item_count',
            'created_at', 'updated_at',
        ]

    def get_customer_name(self, obj):
        return obj.user.get_full_name().strip() or obj.user.username

    def get_item_count(self, obj):
        if hasattr(obj, 'item_count_annotated'):
            return obj.item_count_annotated
        return obj.items.count()


class CRMOrderDetailSerializer(CRMOrderListSerializer):
    items = CRMOrderItemSerializer(many=True, read_only=True)
    payment = PaymentSerializer(read_only=True)
    status_history = serializers.SerializerMethodField()
    notes = OrderNoteSerializer(many=True, read_only=True)
    coupon_code = serializers.SerializerMethodField()
    shipping_zone_name = serializers.SerializerMethodField()
    return_requests = serializers.SerializerMethodField()

    class Meta(CRMOrderListSerializer.Meta):
        fields = CRMOrderListSerializer.Meta.fields + [
            'items', 'payment', 'status_history', 'notes', 'shipping_name',
            'shipping_phone', 'shipping_address', 'shipping_city', 'shipping_landmark',
            'shipping_notes', 'shipping_zone_name', 'subtotal', 'discount_amount',
            'delivery_fee', 'tax_rate', 'tax', 'coupon_code', 'return_requests',
        ]

    def get_status_history(self, obj):
        return [
            {
                'status': entry.status,
                'timestamp': entry.created_at,
                'note': entry.note,
                'changed_by': (entry.changed_by.get_full_name().strip() or entry.changed_by.username)
                if entry.changed_by_id else None,
            }
            for entry in obj.status_entries.all()
        ]

    def get_coupon_code(self, obj):
        return obj.coupon.code if obj.coupon_id else None

    def get_shipping_zone_name(self, obj):
        return obj.shipping_zone.name if obj.shipping_zone_id else None

    def get_return_requests(self, obj):
        return [
            {
                'id': req.id, 'status': req.status, 'reason': req.reason,
                'order_item': req.order_item_id, 'created_at': req.created_at,
            }
            for req in obj.return_requests.all()
        ]


class OrderStatusUpdateSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=Order.Status.choices)
    note = serializers.CharField(max_length=255, required=False, allow_blank=True)


class OrderNoteInputSerializer(serializers.Serializer):
    body = serializers.CharField(max_length=2000)


class ReturnRequestSerializer(serializers.ModelSerializer):
    order_number = serializers.CharField(source='order.order_number', read_only=True)
    order_item_name = serializers.CharField(source='order_item.product_name', read_only=True, default=None)
    requested_by_name = serializers.SerializerMethodField()

    class Meta:
        model = ReturnRequest
        fields = [
            'id', 'order', 'order_number', 'order_item', 'order_item_name',
            'requested_by_name', 'reason', 'status', 'resolution_note',
            'created_at', 'updated_at',
        ]
        read_only_fields = ['id', 'requested_by_name', 'status', 'created_at', 'updated_at']

    def get_requested_by_name(self, obj):
        if not obj.requested_by_id:
            return None
        return obj.requested_by.get_full_name().strip() or obj.requested_by.username

    def validate(self, attrs):
        order = attrs.get('order', getattr(self.instance, 'order', None))
        item = attrs.get('order_item', getattr(self.instance, 'order_item', None))
        if item is not None and order is not None and item.order_id != order.id:
            raise serializers.ValidationError({'order_item': ['Item does not belong to this order.']})
        return attrs


# ---------------------------------------------------------------------------
# Customers
# ---------------------------------------------------------------------------

@extend_schema_serializer(component_name='CRMCustomerAddress')
class CustomerAddressSerializer(serializers.ModelSerializer):
    class Meta:
        model = CustomerAddress
        fields = [
            'id', 'label', 'full_name', 'phone', 'address', 'city',
            'landmark', 'is_default', 'created_at',
        ]


class CRMCustomerListSerializer(serializers.ModelSerializer):
    name = serializers.SerializerMethodField()
    segment = serializers.SerializerMethodField()
    discount_percent = serializers.SerializerMethodField()
    orders_count = serializers.SerializerMethodField()
    total_spent = serializers.SerializerMethodField()
    last_order_at = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = [
            'id', 'name', 'email', 'phone', 'city', 'is_contractor', 'is_active',
            'segment', 'discount_percent', 'orders_count', 'total_spent',
            'last_order_at', 'date_joined',
        ]

    def get_name(self, obj):
        return obj.get_full_name().strip() or obj.username

    def get_segment(self, obj):
        profile = _profile(obj)
        return profile.segment if profile else CustomerProfile.Segment.NEW

    def get_discount_percent(self, obj):
        profile = _profile(obj)
        return str(profile.discount_percent) if profile else '0.00'

    def get_orders_count(self, obj):
        if hasattr(obj, 'orders_count'):
            return obj.orders_count
        return obj.orders.exclude(status__in=[Order.Status.CANCELLED, Order.Status.REFUNDED]).count()

    def get_total_spent(self, obj):
        if hasattr(obj, 'total_spent'):
            return str((obj.total_spent or Decimal('0.00')).quantize(Decimal('0.01')))
        total = obj.orders.exclude(
            status__in=[Order.Status.CANCELLED, Order.Status.REFUNDED],
        ).aggregate(value=Sum('total'))['value'] or Decimal('0.00')
        return str(total.quantize(Decimal('0.01')))

    def get_last_order_at(self, obj):
        if hasattr(obj, 'last_order_at'):
            return obj.last_order_at
        last = obj.orders.order_by('-created_at').values_list('created_at', flat=True).first()
        return last


class CRMCustomerDetailSerializer(CRMCustomerListSerializer):
    address = serializers.CharField(read_only=True)
    profile_notes = serializers.SerializerMethodField()
    addresses = CustomerAddressSerializer(many=True, read_only=True)

    class Meta(CRMCustomerListSerializer.Meta):
        fields = CRMCustomerListSerializer.Meta.fields + ['address', 'profile_notes', 'addresses']

    def get_profile_notes(self, obj):
        profile = _profile(obj)
        return profile.notes if profile else ''


class CustomerUpdateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=150, required=False, allow_blank=True)
    phone = serializers.CharField(max_length=20, required=False, allow_blank=True)
    city = serializers.CharField(max_length=100, required=False, allow_blank=True)
    address = serializers.CharField(max_length=500, required=False, allow_blank=True)
    is_contractor = serializers.BooleanField(required=False)
    segment = serializers.ChoiceField(choices=CustomerProfile.Segment.choices, required=False)
    discount_percent = serializers.DecimalField(
        max_digits=5, decimal_places=2, min_value=Decimal('0'), max_value=Decimal('100'), required=False,
    )
    notes = serializers.CharField(max_length=2000, required=False, allow_blank=True)

    def validate_phone(self, value):
        return _nice_phone(value)

    @transaction.atomic
    def update(self, instance, validated_data):
        if 'name' in validated_data:
            parts = validated_data['name'].strip().split(' ', 1)
            instance.first_name = parts[0][:150] if parts and parts[0] else ''
            instance.last_name = parts[1][:150] if len(parts) > 1 else ''
        for field in ('phone', 'city', 'address', 'is_contractor'):
            if field in validated_data:
                setattr(instance, field, validated_data[field])
        instance.save()
        profile, _ = CustomerProfile.objects.get_or_create(user=instance)
        for field in ('segment', 'discount_percent', 'notes'):
            if field in validated_data:
                setattr(profile, field, validated_data[field])
        profile.save()
        return instance


class CustomerNoteSerializer(serializers.ModelSerializer):
    created_by_name = serializers.SerializerMethodField()

    class Meta:
        model = CustomerNote
        fields = ['id', 'body', 'created_by_name', 'created_at']
        read_only_fields = ['id', 'created_by_name', 'created_at']

    def get_created_by_name(self, obj):
        if not obj.created_by_id:
            return None
        return obj.created_by.get_full_name().strip() or obj.created_by.username


class CustomerActivitySerializer(serializers.ModelSerializer):
    created_by_name = serializers.SerializerMethodField()

    class Meta:
        model = CustomerActivity
        fields = ['id', 'activity_type', 'description', 'metadata', 'created_by_name', 'created_at']
        read_only_fields = ['id', 'created_by_name', 'created_at']

    def get_created_by_name(self, obj):
        user_id = (obj.metadata or {}).get('created_by_id')
        if not user_id:
            return None
        user = User.objects.filter(pk=user_id).first()
        if not user:
            return None
        return user.get_full_name().strip() or user.username


class CustomerActivityInputSerializer(serializers.Serializer):
    activity_type = serializers.CharField(max_length=40, default='note')
    description = serializers.CharField(max_length=2000)
    metadata = serializers.DictField(required=False)


# ---------------------------------------------------------------------------
# Marketing
# ---------------------------------------------------------------------------

class CouponSerializer(serializers.ModelSerializer):
    class Meta:
        model = Coupon
        fields = [
            'id', 'code', 'description', 'discount_type', 'discount_value',
            'min_purchase', 'max_discount', 'usage_limit', 'used_count',
            'per_user_limit', 'starts_at', 'expires_at', 'is_active', 'created_at',
        ]
        read_only_fields = ['id', 'used_count', 'created_at']

    def validate_code(self, value):
        code = str(value or '').strip().upper()
        if not code:
            raise serializers.ValidationError('Coupon code is required.')
        qs = Coupon.objects.filter(code__iexact=code)
        if self.instance is not None:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError('A coupon with this code already exists.')
        return code

    def validate_discount_value(self, value):
        if value is None or value <= 0:
            raise serializers.ValidationError('Discount value must be greater than zero.')
        return value

    def validate(self, attrs):
        discount_type = attrs.get('discount_type', getattr(self.instance, 'discount_type', Coupon.DiscountType.PERCENT))
        value = attrs.get('discount_value', getattr(self.instance, 'discount_value', None))
        if discount_type == Coupon.DiscountType.PERCENT and value is not None and value > 100:
            raise serializers.ValidationError({'discount_value': ['Percentage discount cannot exceed 100.']})
        starts = attrs.get('starts_at', getattr(self.instance, 'starts_at', None))
        expires = attrs.get('expires_at', getattr(self.instance, 'expires_at', None))
        if starts and expires and expires <= starts:
            raise serializers.ValidationError({'expires_at': ['Expiry must be after the start time.']})
        return attrs


class PromotionSerializer(serializers.ModelSerializer):
    products = serializers.PrimaryKeyRelatedField(queryset=Product.objects.all(), many=True, required=False)
    categories = serializers.PrimaryKeyRelatedField(queryset=Category.objects.all(), many=True, required=False)

    class Meta:
        model = Promotion
        fields = [
            'id', 'name', 'description', 'discount_type', 'discount_value',
            'products', 'categories', 'starts_at', 'ends_at', 'is_active',
            'priority', 'created_at',
        ]
        read_only_fields = ['id', 'created_at']

    def validate_discount_value(self, value):
        if value is None or value <= 0:
            raise serializers.ValidationError('Discount value must be greater than zero.')
        return value

    def validate(self, attrs):
        discount_type = attrs.get('discount_type', getattr(self.instance, 'discount_type', Promotion.DiscountType.PERCENT))
        value = attrs.get('discount_value', getattr(self.instance, 'discount_value', None))
        if discount_type == Promotion.DiscountType.PERCENT and value is not None and value > 100:
            raise serializers.ValidationError({'discount_value': ['Percentage discount cannot exceed 100.']})
        starts = attrs.get('starts_at', getattr(self.instance, 'starts_at', None))
        ends = attrs.get('ends_at', getattr(self.instance, 'ends_at', None))
        if starts and ends and ends <= starts:
            raise serializers.ValidationError({'ends_at': ['End time must be after the start time.']})
        return attrs


class BannerSerializer(serializers.ModelSerializer):
    image = serializers.ImageField(required=False, allow_null=True)
    # Multipart form posts omit unchecked booleans; keep the model default (True)
    # unless the client explicitly sends a value.
    is_active = serializers.BooleanField(required=False, default=True)
    image_url = serializers.SerializerMethodField()

    class Meta:
        model = Banner
        fields = [
            'id', 'title', 'subtitle', 'image', 'image_url', 'link_url', 'cta_text',
            'placement', 'sort_order', 'is_active', 'starts_at', 'expires_at',
        ]

    def get_image_url(self, obj):
        return file_url(self, obj, 'image')

    def validate(self, attrs):
        starts = attrs.get('starts_at', getattr(self.instance, 'starts_at', None))
        expires = attrs.get('expires_at', getattr(self.instance, 'expires_at', None))
        if starts and expires and expires <= starts:
            raise serializers.ValidationError({'expires_at': ['Expiry must be after the start time.']})
        return attrs


# ---------------------------------------------------------------------------
# Payments / refunds / expenses
# ---------------------------------------------------------------------------

class CRMPaymentAttemptSerializer(serializers.ModelSerializer):
    class Meta:
        model = PaymentAttempt
        fields = ['id', 'provider', 'status', 'reference', 'amount', 'request_payload', 'response_payload', 'created_at']


class CRMRefundSerializer(serializers.ModelSerializer):
    order_id = serializers.IntegerField(source='payment.order_id', read_only=True)
    order_number = serializers.CharField(source='payment.order.order_number', read_only=True)
    processed_by_name = serializers.SerializerMethodField()

    class Meta:
        model = Refund
        fields = [
            'id', 'payment', 'order_id', 'order_number', 'amount', 'reason', 'status',
            'provider_reference', 'processed_by_name', 'created_at', 'updated_at',
        ]
        read_only_fields = ['id', 'status', 'processed_by_name', 'created_at', 'updated_at']

    def get_processed_by_name(self, obj):
        if not obj.processed_by_id:
            return None
        return obj.processed_by.get_full_name().strip() or obj.processed_by.username

    def validate_amount(self, value):
        if value is None or value <= 0:
            raise serializers.ValidationError('Refund amount must be greater than zero.')
        return value

    def validate(self, attrs):
        payment = attrs.get('payment', getattr(self.instance, 'payment', None))
        amount = attrs.get('amount', getattr(self.instance, 'amount', None))
        if payment and amount is not None:
            refunded = payment.refunds.exclude(status=Refund.Status.FAILED)
            if self.instance is not None:
                refunded = refunded.exclude(pk=self.instance.pk)
            already = refunded.aggregate(value=Sum('amount'))['value'] or Decimal('0.00')
            if amount > payment.amount - already:
                raise serializers.ValidationError({
                    'amount': [f'Refund exceeds the refundable balance of NPR {payment.amount - already}.'],
                })
        return attrs


class CRMPaymentSerializer(serializers.ModelSerializer):
    order_number = serializers.CharField(source='order.order_number', read_only=True)
    customer_name = serializers.SerializerMethodField()
    customer_email = serializers.EmailField(source='order.user.email', read_only=True)
    manual_verifiable = serializers.SerializerMethodField()

    class Meta:
        model = Payment
        fields = [
            'id', 'order', 'order_number', 'customer_name', 'customer_email', 'method',
            'status', 'amount', 'currency', 'provider_reference', 'paid_at',
            'created_at', 'updated_at', 'manual_verifiable',
        ]

    def get_customer_name(self, obj):
        user = obj.order.user
        return user.get_full_name().strip() or user.username

    def get_manual_verifiable(self, obj):
        from .services import payments as payments_service
        return payments_service.manual_verifiable_payment(obj)


class CRMPaymentDetailSerializer(CRMPaymentSerializer):
    attempts = CRMPaymentAttemptSerializer(many=True, read_only=True)
    refunds = CRMRefundSerializer(many=True, read_only=True)

    class Meta(CRMPaymentSerializer.Meta):
        fields = CRMPaymentSerializer.Meta.fields + ['attempts', 'refunds']


class PaymentVerifyActionSerializer(serializers.Serializer):
    provider_reference = serializers.CharField(max_length=120, required=False, allow_blank=True, default='')
    note = serializers.CharField(max_length=200, required=False, allow_blank=True, default='')


class PaymentReconcileSerializer(serializers.Serializer):
    payment_ids = serializers.ListField(
        child=serializers.IntegerField(), required=False, allow_empty=True, max_length=100,
    )


class RefundActionSerializer(serializers.Serializer):
    provider_reference = serializers.CharField(max_length=120, required=False, allow_blank=True)


class ExpenseSerializer(serializers.ModelSerializer):
    created_by_name = serializers.SerializerMethodField()

    class Meta:
        model = Expense
        fields = ['id', 'category', 'description', 'amount', 'incurred_on', 'created_by_name', 'created_at']
        read_only_fields = ['id', 'created_by_name', 'created_at']

    def get_created_by_name(self, obj):
        if not obj.created_by_id:
            return None
        return obj.created_by.get_full_name().strip() or obj.created_by.username

    def validate_amount(self, value):
        if value is None or value <= 0:
            raise serializers.ValidationError('Amount must be greater than zero.')
        return value


class CRMShippingZoneSerializer(serializers.ModelSerializer):
    class Meta:
        model = ShippingZone
        fields = ['id', 'name', 'description', 'base_fee', 'per_kg_fee', 'free_above']


class NotificationTemplateSerializer(serializers.ModelSerializer):
    class Meta:
        model = NotificationTemplate
        fields = ['id', 'key', 'name', 'channel', 'subject', 'body', 'is_active', 'updated_at']
        read_only_fields = ['id', 'updated_at']


# ---------------------------------------------------------------------------
# Storefront settings / CMS
# ---------------------------------------------------------------------------

def _validate_hex(value, field):
    if not HEX_COLOR_RE.match(value or ''):
        raise serializers.ValidationError(f'{field} must be a 6-digit hex color like #F26A1B.')
    return value


class StorefrontSettingsSerializer(serializers.ModelSerializer):
    payment_credentials = serializers.SerializerMethodField()
    shipping_zones = serializers.SerializerMethodField()

    class Meta:
        model = StorefrontSettings
        fields = [
            'business_name', 'logo_url', 'brand_primary_color', 'brand_secondary_color',
            'currency', 'contact_email', 'contact_phone', 'address', 'social_links',
            'hero', 'navigation', 'footer', 'homepage_sections', 'pages', 'tax_rate',
            'free_shipping_threshold', 'payment_methods', 'notification_templates',
            'email_settings', 'updated_at', 'payment_credentials', 'shipping_zones',
        ]
        read_only_fields = ['updated_at', 'payment_credentials', 'shipping_zones']

    def get_payment_credentials(self, obj):
        import os

        from .services import payments as payments_service
        return {
            'khalti_configured': payments_service.khalti_config()['configured'],
            'esewa_configured': payments_service.esewa_config()['gateway_configured'],
            'esewa_qr_configured': payments_service.esewa_qr_details()['available'],
            'bank_configured': bool(payments_service.bank_details().get('account_number')),
            'email_configured': bool(os.getenv('EMAIL_HOST')),
        }

    def get_shipping_zones(self, obj):
        return CRMShippingZoneSerializer(ShippingZone.objects.all(), many=True).data

    def validate_brand_primary_color(self, value):
        return _validate_hex(value, 'brand_primary_color')

    def validate_brand_secondary_color(self, value):
        return _validate_hex(value, 'brand_secondary_color')

    def validate_tax_rate(self, value):
        if value is None or value < 0 or value > Decimal('1'):
            raise serializers.ValidationError('Tax rate must be between 0 and 1 (e.g. 0.13 for 13%).')
        return value

    def validate_free_shipping_threshold(self, value):
        if value is None or value < 0:
            raise serializers.ValidationError('Threshold cannot be negative.')
        return value

    def _validate_type(self, attrs, field, expected):
        if field in attrs and not isinstance(attrs[field], expected):
            raise serializers.ValidationError({field: [f'Expected a {expected.__name__}.']})
        return attrs

    def validate(self, attrs):
        self._validate_type(attrs, 'social_links', dict)
        self._validate_type(attrs, 'hero', dict)
        self._validate_type(attrs, 'navigation', list)
        self._validate_type(attrs, 'footer', dict)
        self._validate_type(attrs, 'homepage_sections', list)
        self._validate_type(attrs, 'pages', dict)
        self._validate_type(attrs, 'payment_methods', dict)
        self._validate_type(attrs, 'notification_templates', dict)
        self._validate_type(attrs, 'email_settings', dict)
        return attrs


class CMSSerializer(serializers.ModelSerializer):
    category_order = serializers.SerializerMethodField()

    class Meta:
        model = StorefrontSettings
        fields = [
            'business_name', 'logo_url', 'brand_primary_color', 'brand_secondary_color',
            'contact_email', 'contact_phone', 'address', 'social_links', 'hero',
            'navigation', 'footer', 'homepage_sections', 'pages', 'category_order',
            'updated_at',
        ]
        read_only_fields = ['updated_at', 'category_order']

    def get_category_order(self, obj):
        return list(
            Category.objects.filter(is_active=True, parent__isnull=True)
            .order_by('sort_order', 'id').values_list('id', flat=True),
        )

    def validate_brand_primary_color(self, value):
        return _validate_hex(value, 'brand_primary_color')

    def validate_brand_secondary_color(self, value):
        return _validate_hex(value, 'brand_secondary_color')

    def validate(self, attrs):
        for field, expected in (
            ('social_links', dict), ('hero', dict), ('navigation', list),
            ('footer', dict), ('homepage_sections', list), ('pages', dict),
        ):
            if field in attrs and not isinstance(attrs[field], expected):
                raise serializers.ValidationError({field: [f'Expected a {expected.__name__}.']})
        return attrs


# ---------------------------------------------------------------------------
# Product card designer
# ---------------------------------------------------------------------------

class ProductCardSettingsSerializer(serializers.ModelSerializer):
    product_name = serializers.CharField(source='product.name', read_only=True, default=None)
    updated_by_name = serializers.SerializerMethodField()
    effective_config = serializers.SerializerMethodField()

    class Meta:
        model = ProductCardSettings
        fields = [
            'id', 'name', 'product', 'product_name', 'is_default', 'is_published',
            'config', 'effective_config', 'updated_by_name', 'created_at', 'updated_at',
        ]
        read_only_fields = ['id', 'updated_by_name', 'created_at', 'updated_at', 'effective_config']

    def get_updated_by_name(self, obj):
        if not obj.updated_by_id:
            return None
        return obj.updated_by.get_full_name().strip() or obj.updated_by.username

    def get_effective_config(self, obj):
        merged = default_card_config()
        if isinstance(obj.config, dict):
            merged.update({k: v for k, v in obj.config.items() if k in merged})
        return merged

    def validate_config(self, value):
        try:
            return validate_card_config(value)
        except ServiceError as exc:
            raise serializers.ValidationError(exc.message)

    def validate(self, attrs):
        product = attrs.get('product', getattr(self.instance, 'product', None))
        is_default = attrs.get('is_default', getattr(self.instance, 'is_default', False))
        if product is not None and is_default:
            raise serializers.ValidationError({'is_default': ['Only global presets (no product) can be the default.']})
        if product is not None:
            qs = ProductCardSettings.objects.filter(product=product)
            if self.instance is not None:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise serializers.ValidationError({'product': ['This product already has a card override.']})
        if not attrs.get('config') and self.instance is None:
            attrs['config'] = default_card_config()
        return attrs

    def _set_updated_by(self, instance):
        request = self.context.get('request')
        user = getattr(request, 'user', None) if request else None
        if getattr(user, 'is_authenticated', False):
            instance.updated_by = user
        return instance

    @transaction.atomic
    def create(self, validated_data):
        if validated_data.get('is_default'):
            ProductCardSettings.objects.filter(product__isnull=True, is_default=True).update(is_default=False)
        if validated_data.get('product') is not None:
            validated_data['is_default'] = False
        instance = super().create(validated_data)
        self._set_updated_by(instance)
        instance.save(update_fields=['updated_by'])
        return instance

    @transaction.atomic
    def update(self, instance, validated_data):
        if validated_data.get('is_default'):
            ProductCardSettings.objects.filter(
                product__isnull=True, is_default=True,
            ).exclude(pk=instance.pk).update(is_default=False)
        if validated_data.get('product') is not None:
            validated_data['is_default'] = False
        instance = super().update(instance, validated_data)
        self._set_updated_by(instance)
        instance.save(update_fields=['updated_by'])
        return instance


class ProductCardConfigPatchSerializer(serializers.Serializer):
    card_override = serializers.JSONField()


class CRMProductReviewSerializer(serializers.ModelSerializer):
    product_name = serializers.CharField(source='product.name', read_only=True)
    user_name = serializers.SerializerMethodField()

    class Meta:
        model = ProductReview
        fields = [
            'id', 'product', 'product_name', 'user', 'user_name', 'rating',
            'title', 'comment', 'is_approved', 'created_at',
        ]
        read_only_fields = ['id', 'product', 'user', 'user_name', 'rating', 'title', 'comment', 'created_at']

    def get_user_name(self, obj):
        return obj.user.get_full_name().strip() or obj.user.username
