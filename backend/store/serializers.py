from rest_framework import serializers
from django.contrib.auth import get_user_model
from django.core.validators import RegexValidator
import re
from .models import Category, Supplier, Product, Order, OrderItem, Cart, Notification, ShippingZone

User = get_user_model()


class CategorySerializer(serializers.ModelSerializer):
    children = serializers.SerializerMethodField()

    class Meta:
        model = Category
        fields = ['id', 'name', 'parent', 'product_count', 'children']

    def get_children(self, obj):
        return CategorySerializer(obj.children.all(), many=True).data


class SupplierSerializer(serializers.ModelSerializer):
    class Meta:
        model = Supplier
        fields = ['id', 'name', 'contact', 'email', 'phone']


class ProductListSerializer(serializers.ModelSerializer):
    category = CategorySerializer(read_only=True)
    supplier = SupplierSerializer(read_only=True)

    class Meta:
        model = Product
        fields = [
            'id', 'sku', 'name', 'price', 'old_price', 'cost_price',
            'category', 'supplier', 'image', 'is_active',
            'stock_quantity', 'low_stock_threshold', 'stock_status',
            'rating', 'review_count'
        ]


class ProductDetailSerializer(serializers.ModelSerializer):
    category = CategorySerializer(read_only=True)
    supplier = SupplierSerializer(read_only=True)
    related_products = serializers.PrimaryKeyRelatedField(many=True, read_only=True)

    class Meta:
        model = Product
        fields = [
            'id', 'sku', 'name', 'description', 'price', 'old_price',
            'category', 'supplier', 'image', 'is_active',
            'stock_quantity', 'low_stock_threshold', 'stock_status',
            'rating', 'review_count', 'specifications', 'related_products'
        ]


class RegisterSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, min_length=8)
    confirm_password = serializers.CharField(write_only=True)
    phone = serializers.CharField(max_length=20)

    class Meta:
        model = User
        fields = ['username', 'email', 'phone', 'password', 'confirm_password']

    def validate_phone(self, value):
        # Permissive: any 7-15 digit number. A leading +977 country code and
        # spaces/dashes/brackets are ignored. No 98 prefix requirement.
        digits = re.sub(r'[\s\-().]', '', str(value))
        digits = re.sub(r'^\+?977', '', digits)
        if not re.fullmatch(r'\d{7,15}', digits):
            raise serializers.ValidationError('Enter a valid phone number (7-15 digits)')
        return value

    def validate(self, data):
        if data['password'] != data['confirm_password']:
            raise serializers.ValidationError({'password': 'Passwords do not match'})
        if len(data['password']) < 8:
            raise serializers.ValidationError({'password': 'Password must be at least 8 characters'})
        return data

    def create(self, validated_data):
        validated_data.pop('confirm_password')
        user = User.objects.create_user(**validated_data)
        return user


class UserProfileSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ['id', 'username', 'email', 'phone', 'address', 'city', 'is_contractor']


class OrderItemSerializer(serializers.ModelSerializer):
    product = ProductListSerializer(read_only=True)
    product_id = serializers.PrimaryKeyRelatedField(queryset=Product.objects.all(), source='product', write_only=True)

    class Meta:
        model = OrderItem
        fields = ['id', 'product', 'product_id', 'quantity', 'line_total']


class OrderSerializer(serializers.ModelSerializer):
    items = OrderItemSerializer(many=True, read_only=True)
    shipping_zone_name = serializers.CharField(source='shipping_zone.name', read_only=True)

    class Meta:
        model = Order
        fields = [
            'id', 'order_number', 'status', 'items',
            'subtotal', 'delivery_fee', 'tax', 'total',
            'payment_method', 'shipping_name', 'shipping_phone',
            'shipping_address', 'shipping_city', 'shipping_landmark',
            'shipping_notes', 'shipping_zone_name', 'status_history',
            'created_at', 'updated_at'
        ]
        read_only_fields = ['order_number', 'subtotal', 'delivery_fee', 'tax', 'total', 'status', 'status_history']


class CartSerializer(serializers.ModelSerializer):
    class Meta:
        model = Cart
        fields = ['id', 'items', 'subtotal', 'item_count']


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
    total_weight_kg = serializers.DecimalField(max_digits=6, decimal_places=2, default=1.0)
