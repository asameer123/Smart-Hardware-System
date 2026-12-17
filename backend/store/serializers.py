from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from rest_framework import serializers
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer

from django.db.models import Q
from django.utils import timezone

from .models import (
    Banner, Brand, Cart, Category, CustomerActivity, CustomerAddress, CustomerProfile,
    Notification, Order, OrderItem, OrderNote, OrderStatusHistory, Payment, Product,
    ProductImage, ProductReview, ProductVariant, ShippingZone, StorefrontSettings,
    WishlistItem,
)
from .services.pricing import money
from .services.product_cards import resolve_card_config
from .validators import (
    validate_google_email, validate_nepali_phone, validate_password_strength,
)

User = get_user_model()


def file_url(serializer, obj, field_name):
    field = getattr(obj, field_name, None)
    if not field:
        return ''
    try:
        url = field.url
    except ValueError:
        return ''
    request = serializer.context.get('request')
    return request.build_absolute_uri(url) if request else url


# ---------------------------------------------------------------------------
# Auth / users
# ---------------------------------------------------------------------------

class RegisterSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=150, required=False, allow_blank=True)
    email = serializers.EmailField()
    phone = serializers.CharField(max_length=20)
    password = serializers.CharField(write_only=True, trim_whitespace=False)
    confirm_password = serializers.CharField(write_only=True, trim_whitespace=False)

    def validate_name(self, value):
        return str(value or '').strip()

    def validate_email(self, value):
        value = str(value or '').strip().lower()
        try:
            validate_google_email(value)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(list(exc.messages))
        if User.objects.filter(email__iexact=value).exists():
            raise serializers.ValidationError('An account with this email already exists.')
        return value

    def validate_phone(self, value):
        try:
            return validate_nepali_phone(value)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(list(exc.messages))

    def validate(self, data):
        password = data.get('password') or ''
        if password != data.get('confirm_password'):
            raise serializers.ValidationError({'confirm_password': ['Passwords do not match.']})
        name = data.get('name') or ''
        probe = User(username=(name or data.get('email', '')), email=data.get('email', ''))
        try:
            validate_password_strength(password, user=probe)
        except DjangoValidationError as exc:
            raise serializers.ValidationError({'password': list(exc.messages)})
        return data

    @staticmethod
    def _unique_username(base):
        base = (base or 'user').strip().lower()
        base = ''.join(ch for ch in base if ch.isalnum() or ch in '._-') or 'user'
        base = base[:120]
        candidate = base
        suffix = 1
        while User.objects.filter(username=candidate).exists():
            suffix += 1
            candidate = f'{base}{suffix}'
        return candidate

    @transaction.atomic
    def create(self, validated_data):
        email = validated_data['email']
        name = validated_data.get('name', '')
        base = name or email.split('@')[0]
        username = self._unique_username(base)
        parts = name.split(' ', 1)
        user = User.objects.create_user(
            username=username,
            email=email,
            password=validated_data['password'],
            phone=validated_data['phone'],
            first_name=parts[0][:150] if name else '',
            last_name=parts[1][:150] if len(parts) > 1 else '',
        )
        CustomerProfile.objects.get_or_create(user=user)
        CustomerActivity.objects.create(
            customer=user, activity_type='registered', description='Customer account created',
        )
        return user


class UserProfileSerializer(serializers.ModelSerializer):
    name = serializers.SerializerMethodField()
    is_crm_staff = serializers.BooleanField(read_only=True)
    is_superuser = serializers.BooleanField(read_only=True)

    class Meta:
        model = User
        fields = [
            'id', 'name', 'username', 'email', 'phone', 'address', 'city',
            'is_contractor', 'role', 'is_crm_staff', 'is_superuser', 'date_joined',
        ]
        read_only_fields = fields

    def get_name(self, obj):
        return obj.get_full_name().strip() or obj.username


class UserProfileUpdateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=150, required=False)
    phone = serializers.CharField(max_length=20, required=False, allow_blank=True)
    address = serializers.CharField(max_length=500, required=False, allow_blank=True)
    city = serializers.CharField(max_length=100, required=False, allow_blank=True)

    def validate_phone(self, value):
        if not str(value or '').strip():
            return ''
        try:
            return validate_nepali_phone(value)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(list(exc.messages))

    def update(self, instance, validated_data):
        if 'name' in validated_data:
            name = validated_data['name'].strip()
            parts = name.split(' ', 1)
            instance.first_name = parts[0][:150]
            instance.last_name = parts[1][:150] if len(parts) > 1 else ''
        for field in ('phone', 'address', 'city'):
            if field in validated_data:
                setattr(instance, field, validated_data[field])
        instance.save()
        return instance


class LoginSerializer(TokenObtainPairSerializer):
    """Adds the user profile to the token response."""

    def validate(self, attrs):
        data = super().validate(attrs)
        data['user'] = UserProfileSerializer(self.user).data
        return data


class PasswordChangeSerializer(serializers.Serializer):
    current_password = serializers.CharField(write_only=True, trim_whitespace=False)
    new_password = serializers.CharField(write_only=True, trim_whitespace=False)
    confirm_password = serializers.CharField(write_only=True, trim_whitespace=False)

    def validate(self, attrs):
        if attrs['new_password'] != attrs['confirm_password']:
            raise serializers.ValidationError({'confirm_password': ['Passwords do not match.']})
        return attrs


class PasswordResetRequestSerializer(serializers.Serializer):
    email = serializers.EmailField()


class PasswordResetConfirmSerializer(serializers.Serializer):
    uid = serializers.CharField(max_length=200)
    token = serializers.CharField(max_length=200)
    new_password = serializers.CharField(write_only=True, trim_whitespace=False)
    confirm_password = serializers.CharField(write_only=True, trim_whitespace=False)

    def validate(self, attrs):
        if attrs['new_password'] != attrs['confirm_password']:
            raise serializers.ValidationError({'confirm_password': ['Passwords do not match.']})
        return attrs


class CustomerAddressSerializer(serializers.ModelSerializer):
    class Meta:
        model = CustomerAddress
        fields = [
            'id', 'label', 'full_name', 'phone', 'address', 'city',
            'landmark', 'is_default', 'created_at',
        ]
        read_only_fields = ['id', 'created_at']

    def validate_phone(self, value):
        try:
            return validate_nepali_phone(value)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(list(exc.messages))

    def validate_label(self, value):
        value = str(value or '').strip()
        return value or 'Home'


# ---------------------------------------------------------------------------
# Catalog (public — never exposes cost_price or supplier contacts)
# ---------------------------------------------------------------------------

class CategorySerializer(serializers.ModelSerializer):
    image = serializers.SerializerMethodField()
    children = serializers.SerializerMethodField()
    product_count = serializers.SerializerMethodField()

    class Meta:
        model = Category
        fields = [
            'id', 'name', 'slug', 'parent', 'image', 'description',
            'product_count', 'sort_order', 'is_featured', 'children',
        ]

    def get_image(self, obj):
        return file_url(self, obj, 'image')

    def get_product_count(self, obj):
        if hasattr(obj, 'active_product_count'):
            return obj.active_product_count
        return obj.products.filter(is_active=True).count()

    def get_children(self, obj):
        return CategorySerializer(obj.children.all(), many=True, context=self.context).data


class BrandSerializer(serializers.ModelSerializer):
    logo = serializers.SerializerMethodField()

    class Meta:
        model = Brand
        fields = ['id', 'name', 'slug', 'logo', 'description', 'website', 'is_active']

    def get_logo(self, obj):
        return file_url(self, obj, 'logo')


class ProductImageSerializer(serializers.ModelSerializer):
    image = serializers.SerializerMethodField()

    class Meta:
        model = ProductImage
        fields = ['id', 'image', 'alt_text', 'sort_order', 'is_primary']

    def get_image(self, obj):
        return file_url(self, obj, 'image')


class ProductVariantSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProductVariant
        fields = ['id', 'name', 'sku', 'price', 'stock_quantity', 'options', 'is_active']


class ProductListSerializer(serializers.ModelSerializer):
    category = CategorySerializer(read_only=True)
    brand = BrandSerializer(read_only=True)
    selling_price = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    discount_percent = serializers.IntegerField(read_only=True, allow_null=True)
    stock_status = serializers.CharField(read_only=True)
    card_config = serializers.SerializerMethodField()

    class Meta:
        model = Product
        fields = [
            'id', 'sku', 'name', 'slug', 'short_description',
            'price', 'old_price', 'discount_price', 'selling_price', 'discount_percent',
            'category', 'brand', 'image', 'is_active', 'is_featured', 'is_bestseller',
            'stock_quantity', 'stock_status', 'rating', 'review_count', 'created_at',
            'card_config',
        ]

    def get_card_config(self, obj):
        cache = self.context.setdefault('_card_config_cache', {})
        key = obj.pk if obj.pk is not None else id(obj)
        if key not in cache:
            cache[key] = resolve_card_config(obj)
        return cache[key]


class PublicReviewSerializer(serializers.ModelSerializer):
    user_name = serializers.SerializerMethodField()

    class Meta:
        model = ProductReview
        fields = ['id', 'user_name', 'rating', 'title', 'comment', 'created_at']
        read_only_fields = fields

    def get_user_name(self, obj):
        name = obj.user.get_full_name().strip() or obj.user.username
        parts = name.split()
        if not parts:
            return 'Customer'
        if len(parts) == 1:
            return parts[0]
        return f'{parts[0]} {parts[-1][0]}.'


class ProductReviewInputSerializer(serializers.Serializer):
    rating = serializers.IntegerField(min_value=1, max_value=5)
    title = serializers.CharField(max_length=150, required=False, allow_blank=True)
    comment = serializers.CharField(max_length=2000, required=False, allow_blank=True)


class ProductDetailSerializer(ProductListSerializer):
    images = ProductImageSerializer(many=True, read_only=True)
    variants = ProductVariantSerializer(many=True, read_only=True)
    card_config = serializers.SerializerMethodField()
    related_products = serializers.SerializerMethodField()
    available_stock = serializers.SerializerMethodField()
    reviews = serializers.SerializerMethodField()

    class Meta(ProductListSerializer.Meta):
        fields = ProductListSerializer.Meta.fields + [
            'description', 'specifications', 'images', 'variants',
            'card_config', 'related_products', 'available_stock', 'reviews',
        ]

    def get_card_config(self, obj):
        from .services.product_cards import resolve_card_config
        return resolve_card_config(obj)

    def get_related_products(self, obj):
        related = obj.related_products.filter(is_active=True)[:4]
        return ProductListSerializer(related, many=True, context=self.context).data

    def get_available_stock(self, obj):
        from .services.inventory import available_stock
        return available_stock(obj)

    def get_reviews(self, obj):
        reviews = obj.reviews.filter(is_approved=True).select_related('user')[:20]
        return PublicReviewSerializer(reviews, many=True).data


class WishlistItemSerializer(serializers.ModelSerializer):
    product = ProductListSerializer(read_only=True)

    class Meta:
        model = WishlistItem
        fields = ['id', 'product', 'created_at']


class CouponValidateSerializer(serializers.Serializer):
    code = serializers.CharField(max_length=40)


class OrderQuoteSerializer(serializers.Serializer):
    city = serializers.CharField(max_length=100, required=False, allow_blank=True)
    shipping_address = serializers.DictField(required=False)
    coupon_code = serializers.CharField(max_length=40, required=False, allow_blank=True, allow_null=True)

    def validate(self, attrs):
        city = str(attrs.get('city') or '').strip()
        if not city:
            shipping = attrs.get('shipping_address') or {}
            city = str(shipping.get('city') or '').strip()
        if not city:
            raise serializers.ValidationError({'city': ['Shipping city is required.']})
        attrs['city'] = city
        return attrs


class PublicStorefrontSerializer(serializers.ModelSerializer):
    banners = serializers.SerializerMethodField()

    class Meta:
        model = StorefrontSettings
        fields = [
            'business_name', 'logo_url', 'brand_primary_color', 'brand_secondary_color',
            'currency', 'contact_email', 'contact_phone', 'address', 'social_links',
            'hero', 'navigation', 'footer', 'homepage_sections', 'pages',
            'tax_rate', 'free_shipping_threshold', 'payment_methods', 'banners',
        ]

    def get_banners(self, obj):
        now = timezone.now()
        qs = (
            Banner.objects.filter(is_active=True)
            .filter(Q(starts_at__isnull=True) | Q(starts_at__lte=now))
            .filter(Q(expires_at__isnull=True) | Q(expires_at__gte=now))
            .order_by('sort_order', 'id')
        )
        result = []
        for banner in qs:
            image = ''
            if banner.image:
                try:
                    image = banner.image.url
                except ValueError:
                    image = ''
                request = self.context.get('request')
                if image and request:
                    image = request.build_absolute_uri(image)
            result.append({
                'id': banner.id,
                'title': banner.title,
                'subtitle': banner.subtitle,
                'image': image,
                'link_url': banner.link_url,
                'cta_text': banner.cta_text,
                'placement': banner.placement,
                'sort_order': banner.sort_order,
            })
        return result


# ---------------------------------------------------------------------------
# Cart
# ---------------------------------------------------------------------------

class CartSerializer(serializers.ModelSerializer):
    items = serializers.SerializerMethodField()

    class Meta:
        model = Cart
        fields = ['id', 'items', 'subtotal', 'item_count', 'updated_at']

    def get_items(self, cart):
        raw = cart.items if isinstance(cart.items, list) else []
        ids = [i.get('product_id') for i in raw if isinstance(i, dict) and i.get('product_id')]
        products = Product.objects.select_related('category', 'brand').in_bulk(ids)
        result = []
        for item in raw:
            if not isinstance(item, dict):
                continue
            product = products.get(item.get('product_id'))
            if not product:
                continue
            quantity = int(item.get('quantity', 0))
            result.append({
                'product_id': product.id,
                'quantity': quantity,
                'unit_price': str(money(product.selling_price)),
                'line_total': str(money(product.selling_price * quantity)),
                'product': ProductListSerializer(product, context=self.context).data,
            })
        return result


# ---------------------------------------------------------------------------
# Orders / payments
# ---------------------------------------------------------------------------

class PaymentSerializer(serializers.ModelSerializer):
    class Meta:
        model = Payment
        fields = ['id', 'method', 'status', 'amount', 'currency', 'provider_reference', 'paid_at']


class OrderItemSerializer(serializers.ModelSerializer):
    product = ProductListSerializer(read_only=True)

    class Meta:
        model = OrderItem
        fields = [
            'id', 'product', 'product_id', 'product_name', 'product_sku',
            'unit_price', 'quantity', 'line_total',
        ]


class OrderStatusHistorySerializer(serializers.ModelSerializer):
    timestamp = serializers.DateTimeField(source='created_at', read_only=True)

    class Meta:
        model = OrderStatusHistory
        fields = ['status', 'timestamp', 'note']


class OrderSerializer(serializers.ModelSerializer):
    items = OrderItemSerializer(many=True, read_only=True)
    payment = PaymentSerializer(read_only=True)
    shipping_zone_name = serializers.SerializerMethodField()
    status_history = OrderStatusHistorySerializer(source='status_entries', many=True, read_only=True)
    coupon_code = serializers.SerializerMethodField()

    class Meta:
        model = Order
        fields = [
            'id', 'order_number', 'status', 'payment_status', 'items',
            'subtotal', 'discount_amount', 'delivery_fee', 'tax_rate', 'tax', 'total',
            'coupon_code', 'payment_method', 'payment', 'shipping_name', 'shipping_phone',
            'shipping_address', 'shipping_city', 'shipping_landmark', 'shipping_notes',
            'shipping_zone_name', 'status_history', 'created_at', 'updated_at',
        ]
        read_only_fields = fields

    def get_shipping_zone_name(self, obj):
        return obj.shipping_zone.name if obj.shipping_zone_id else None

    def get_coupon_code(self, obj):
        return obj.coupon.code if obj.coupon_id else None


class OrderShippingSerializer(serializers.Serializer):
    full_name = serializers.CharField(max_length=200)
    phone = serializers.CharField(max_length=20)
    address = serializers.CharField(max_length=500)
    city = serializers.CharField(max_length=100)
    landmark = serializers.CharField(max_length=200, required=False, allow_blank=True)
    notes = serializers.CharField(max_length=500, required=False, allow_blank=True)

    def validate_phone(self, value):
        try:
            return validate_nepali_phone(value)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(list(exc.messages))


class OrderCreateSerializer(serializers.Serializer):
    shipping_address = OrderShippingSerializer()
    payment_method = serializers.ChoiceField(choices=Order.PaymentMethod.choices, default=Order.PaymentMethod.COD)
    coupon_code = serializers.CharField(max_length=40, required=False, allow_blank=True, allow_null=True)

    def validate(self, attrs):
        shipping = attrs.get('shipping_address') or {}
        if not str(shipping.get('city') or '').strip():
            raise serializers.ValidationError({'shipping_address': {'city': ['This field may not be blank.']}})
        return attrs


class PaymentInitiateSerializer(serializers.Serializer):
    order_id = serializers.IntegerField()


class PaymentVerifySerializer(serializers.Serializer):
    order_id = serializers.IntegerField()
    payload = serializers.DictField(required=False, default=dict)


class OrderNoteSerializer(serializers.ModelSerializer):
    author_name = serializers.SerializerMethodField()

    class Meta:
        model = OrderNote
        fields = ['id', 'body', 'author_name', 'created_at']

    def get_author_name(self, obj):
        return obj.author.get_full_name().strip() or obj.author.username if obj.author_id else None


# ---------------------------------------------------------------------------
# Notifications / shipping
# ---------------------------------------------------------------------------

class NotificationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Notification
        fields = ['id', 'type', 'message', 'is_read', 'created_at']


class ShippingZoneSerializer(serializers.ModelSerializer):
    class Meta:
        model = ShippingZone
        fields = ['id', 'name', 'description', 'base_fee', 'per_kg_fee', 'free_above']


class ShippingCalculatorSerializer(serializers.Serializer):
    city = serializers.CharField(max_length=100)
    subtotal = serializers.DecimalField(max_digits=12, decimal_places=2)
    total_weight_kg = serializers.DecimalField(max_digits=6, decimal_places=2, default=Decimal('1.0'))
