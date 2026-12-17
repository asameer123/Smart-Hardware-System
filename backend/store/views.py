from rest_framework import viewsets, status, filters
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated, AllowAny
from rest_framework_simplejwt.tokens import RefreshToken
from django_filters.rest_framework import DjangoFilterBackend
from django.db import transaction
from django.utils import timezone
from decimal import Decimal

from .models import Category, Supplier, Product, Order, OrderItem, Cart, Notification, ShippingZone
from .serializers import (
    CategorySerializer, SupplierSerializer, ProductListSerializer,
    ProductDetailSerializer, RegisterSerializer, UserProfileSerializer,
    OrderSerializer, CartSerializer, NotificationSerializer,
    ShippingZoneSerializer, ShippingCalculatorSerializer
)
from .shipping import calculate_shipping, ensure_default_zones


class AuthViewSet(viewsets.ViewSet):
    permission_classes = [AllowAny]

    @action(detail=False, methods=['post'])
    def register(self, request):
        serializer = RegisterSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        refresh = RefreshToken.for_user(user)
        return Response({
            'user': {
                'id': user.id,
                'name': user.username,
                'email': user.email,
                'phone': user.phone,
                'role': 'customer'
            },
            'access': str(refresh.access_token),
            'refresh': str(refresh)
        }, status=status.HTTP_201_CREATED)

    @action(detail=False, methods=['get'])
    def me(self, request):
        serializer = UserProfileSerializer(request.user)
        return Response(serializer.data)


class ProductViewSet(viewsets.ReadOnlyModelViewSet):
    permission_classes = [AllowAny]
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    search_fields = ['name', 'sku', 'category__name', 'description']
    filterset_fields = ['category', 'is_active']
    ordering_fields = ['price', 'rating', 'created_at']

    def get_serializer_class(self):
        if self.action == 'retrieve':
            return ProductDetailSerializer
        return ProductListSerializer

    def get_queryset(self):
        return Product.objects.filter(is_active=True)


class CategoryViewSet(viewsets.ReadOnlyModelViewSet):
    permission_classes = [AllowAny]
    serializer_class = CategorySerializer

    def get_queryset(self):
        return Category.objects.all()


class ShippingViewSet(viewsets.ViewSet):
    permission_classes = [AllowAny]

    def list(self, request):
        """List all shipping zones."""
        ensure_default_zones()
        zones = ShippingZone.objects.all()
        serializer = ShippingZoneSerializer(zones, many=True)
        return Response(serializer.data)

    @action(detail=False, methods=['post'])
    def calculate(self, request):
        """Calculate shipping fee for given city, subtotal, and weight."""
        serializer = ShippingCalculatorSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        city = serializer.validated_data['city']
        subtotal = serializer.validated_data['subtotal']
        weight = serializer.validated_data.get('total_weight_kg', Decimal('1.0'))

        result = calculate_shipping(city, subtotal, weight)

        return Response({
            'zone': result['zone'].name,
            'fee': str(result['fee']),
            'is_free': result['is_free'],
            'estimated_days': result['estimated_days'],
            'free_above': str(result['zone'].free_above) if result['zone'].free_above else None,
        })


class CartViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAuthenticated]
    serializer_class = CartSerializer

    def get_queryset(self):
        return Cart.objects.filter(user=self.request.user)

    def get_object(self):
        cart, _ = Cart.objects.get_or_create(user=self.request.user)
        return cart

    def list(self, request, *args, **kwargs):
        """Return the user's cart, creating it on first access."""
        cart = self.get_object()
        return Response(self.get_serializer(cart).data)

    @action(detail=False, methods=['post'])
    def items(self, request):
        """Add a product to the cart. Creates the cart if needed."""
        cart = self.get_object()
        product_id = request.data.get('product_id')
        quantity = int(request.data.get('quantity', 1))

        if quantity < 1:
            return Response(
                {'error': {'code': 'INVALID_QUANTITY', 'message': 'Quantity must be at least 1'}},
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            product = Product.objects.get(pk=product_id, is_active=True)
        except Product.DoesNotExist:
            return Response(
                {'error': {'code': 'PRODUCT_NOT_FOUND', 'message': 'Product not found'}},
                status=status.HTTP_404_NOT_FOUND
            )

        if product.stock_quantity < quantity:
            return Response(
                {'error': {'code': 'INSUFFICIENT_STOCK', 'message': f'Only {product.stock_quantity} available'}},
                status=status.HTTP_400_BAD_REQUEST
            )

        items = list(cart.items)
        existing = next((i for i in items if i.get('product_id') == product.id), None)

        if existing:
            existing['quantity'] += quantity
        else:
            items.append({'product_id': product.id, 'quantity': quantity})

        self._recalculate(cart, items)
        return Response(self.get_serializer(cart).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=['patch', 'delete'])
    def item(self, request, pk=None):
        """Update quantity or remove a single cart item."""
        cart = self.get_object()
        product_id = int(pk)
        items = list(cart.items)
        existing = next((i for i in items if i.get('product_id') == product_id), None)

        if not existing:
            return Response(
                {'error': {'code': 'ITEM_NOT_FOUND', 'message': 'Item not in cart'}},
                status=status.HTTP_404_NOT_FOUND
            )

        if request.method == 'DELETE':
            items = [i for i in items if i.get('product_id') != product_id]
        else:
            quantity = int(request.data.get('quantity', 0))
            if quantity < 1:
                items = [i for i in items if i.get('product_id') != product_id]
            else:
                product = Product.objects.get(pk=product_id)
                if product.stock_quantity < quantity:
                    return Response(
                        {'error': {'code': 'INSUFFICIENT_STOCK', 'message': f'Only {product.stock_quantity} available'}},
                        status=status.HTTP_400_BAD_REQUEST
                    )
                existing['quantity'] = quantity

        self._recalculate(cart, items)
        return Response(self.get_serializer(cart).data)

    @action(detail=False, methods=['delete'])
    def clear(self, request):
        """Empty the cart."""
        cart = self.get_object()
        cart.items = []
        cart.subtotal = 0
        cart.item_count = 0
        cart.save()
        return Response(self.get_serializer(cart).data)

    @staticmethod
    def _recalculate(cart, items):
        """Recompute subtotal and item count from cart items."""
        subtotal = Decimal('0')
        count = 0

        for item in items:
            product = Product.objects.get(pk=item['product_id'])
            subtotal += product.price * item['quantity']
            count += item['quantity']

        cart.items = items
        cart.subtotal = subtotal
        cart.item_count = count
        cart.save()


class OrderViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAuthenticated]
    serializer_class = OrderSerializer

    def get_queryset(self):
        return Order.objects.filter(user=self.request.user)

    @transaction.atomic
    def create(self, request):
        """Create order from cart with shipping calculation and stock validation."""
        cart, _ = Cart.objects.get_or_create(user=request.user)

        if not cart.items:
            return Response(
                {'error': {'code': 'EMPTY_CART', 'message': 'Your cart is empty'}},
                status=status.HTTP_400_BAD_REQUEST
            )

        # Validate stock and calculate totals
        subtotal = Decimal('0')
        total_weight = Decimal('0')
        order_items = []

        for item in cart.items:
            try:
                product = Product.objects.select_for_update().get(pk=item['product_id'])
            except Product.DoesNotExist:
                return Response(
                    {'error': {'code': 'PRODUCT_NOT_FOUND', 'message': f'Product {item["product_id"]} not found'}},
                    status=status.HTTP_400_BAD_REQUEST
                )

            if product.stock_quantity < item['quantity']:
                return Response(
                    {'error': {'code': 'INSUFFICIENT_STOCK', 'message': f'Insufficient stock for {product.name}. Available: {product.stock_quantity}'}},
                    status=status.HTTP_400_BAD_REQUEST
                )

            line_total = product.price * item['quantity']
            subtotal += line_total
            total_weight += product.weight_kg * item['quantity']
            order_items.append((product, item['quantity'], line_total))

        # Calculate shipping
        shipping_data = request.data.get('shipping_address', {})
        city = shipping_data.get('city', 'Kathmandu')
        shipping_result = calculate_shipping(city, subtotal, total_weight)

        # Create order
        order = Order.objects.create(
            user=request.user,
            shipping_name=shipping_data.get('full_name', ''),
            shipping_phone=shipping_data.get('phone', ''),
            shipping_address=shipping_data.get('address', ''),
            shipping_city=city,
            shipping_landmark=shipping_data.get('landmark', ''),
            shipping_notes=shipping_data.get('notes', ''),
            shipping_zone=shipping_result['zone'],
            payment_method=request.data.get('payment_method', 'cod'),
            subtotal=subtotal,
            delivery_fee=shipping_result['fee'],
            status_history=[{'status': 'pending', 'timestamp': timezone.now().isoformat()}]
        )

        # Create order items and decrement stock
        for product, quantity, line_total in order_items:
            OrderItem.objects.create(
                order=order,
                product=product,
                quantity=quantity,
                line_total=line_total
            )
            product.stock_quantity -= quantity
            product.save()

        # Clear cart
        cart.items = []
        cart.subtotal = 0
        cart.item_count = 0
        cart.save()

        # Create notification
        Notification.objects.create(
            user=request.user,
            type='new_order',
            message=f'Order #{order.order_number} placed successfully. Total: NPR {order.total}'
        )

        serializer = self.get_serializer(order)
        return Response(serializer.data, status=status.HTTP_201_CREATED)

    @transaction.atomic
    @action(detail=True, methods=['post'])
    def cancel(self, request, pk=None):
        """Cancel order and restore stock."""
        order = self.get_object()

        if order.status in ['delivered', 'cancelled']:
            return Response(
                {'error': {'code': 'INVALID_STATUS', 'message': f'Cannot cancel order with status: {order.status}'}},
                status=status.HTTP_400_BAD_REQUEST
            )

        # Restore stock
        for item in order.items.all():
            item.product.stock_quantity += item.quantity
            item.product.save()

        order.status = 'cancelled'
        order.status_history.append({'status': 'cancelled', 'timestamp': str(order.updated_at)})
        order.save()

        serializer = self.get_serializer(order)
        return Response(serializer.data)


class NotificationViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAuthenticated]
    serializer_class = NotificationSerializer

    def get_queryset(self):
        return Notification.objects.filter(user=self.request.user)

    @action(detail=False, methods=['post'])
    def mark_all_read(self, request):
        self.get_queryset().update(is_read=True)
        return Response({'marked': self.get_queryset().count()})
