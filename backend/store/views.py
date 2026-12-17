from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.utils import timezone
from rest_framework import filters, mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView
from django_filters.rest_framework import DjangoFilterBackend

from .models import Brand, Cart, Category, Notification, Order, Product, ShippingZone
from .serializers import (
    BrandSerializer, CartSerializer, CategorySerializer, LoginSerializer,
    NotificationSerializer, OrderCreateSerializer, OrderSerializer,
    ProductDetailSerializer, ProductListSerializer, RegisterSerializer,
    ShippingCalculatorSerializer, ShippingZoneSerializer, UserProfileSerializer,
    UserProfileUpdateSerializer,
)
from .services import cart as cart_service
from .services import orders as order_service
from .services.errors import ServiceError
from .shipping import calculate_shipping, ensure_default_zones


# ---------------------------------------------------------------------------
# Auth
# ---------------------------------------------------------------------------

class RegisterView(APIView):
    permission_classes = [AllowAny]
    throttle_scope = 'auth'

    def post(self, request):
        serializer = RegisterSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        refresh = RefreshToken.for_user(user)
        return Response({
            'user': UserProfileSerializer(user).data,
            'access': str(refresh.access_token),
            'refresh': str(refresh),
        }, status=status.HTTP_201_CREATED)


class LoginView(TokenObtainPairView):
    serializer_class = LoginSerializer
    throttle_scope = 'auth'


class RefreshView(TokenRefreshView):
    throttle_scope = 'auth'


class LogoutView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_scope = 'auth'

    def post(self, request):
        refresh = request.data.get('refresh')
        if not refresh:
            raise ServiceError('INVALID_TOKEN', 'Refresh token is required.')
        try:
            RefreshToken(refresh).blacklist()
        except TokenError:
            raise ServiceError('INVALID_TOKEN', 'Token is invalid or already expired.')
        return Response({'detail': 'Logged out.'}, status=status.HTTP_205_RESET_CONTENT)


class MeView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(UserProfileSerializer(request.user).data)

    def patch(self, request):
        serializer = UserProfileUpdateSerializer(request.user, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        return Response(UserProfileSerializer(user).data)


# ---------------------------------------------------------------------------
# Catalog
# ---------------------------------------------------------------------------

class ProductViewSet(viewsets.ReadOnlyModelViewSet):
    permission_classes = [AllowAny]
    throttle_scope = 'public'
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    search_fields = ['name', 'sku', 'short_description', 'category__name', 'brand__name']
    filterset_fields = {
        'category': ['exact'],
        'brand': ['exact'],
        'is_featured': ['exact'],
        'is_bestseller': ['exact'],
    }
    ordering_fields = ['price', 'rating', 'review_count', 'created_at', 'name']
    ordering = ['-created_at']

    def get_serializer_class(self):
        if self.action == 'retrieve':
            return ProductDetailSerializer
        return ProductListSerializer

    def get_queryset(self):
        qs = Product.objects.filter(is_active=True).select_related('category', 'brand')
        if self.action == 'retrieve':
            qs = qs.prefetch_related('images', 'variants', 'related_products__category', 'related_products__brand')
        params = self.request.query_params
        for key, lookup in (('min_price', 'price__gte'), ('max_price', 'price__lte')):
            raw = params.get(key)
            if raw:
                try:
                    qs = qs.filter(**{lookup: Decimal(raw)})
                except (InvalidOperation, ValueError):
                    pass
        if str(params.get('in_stock', '')).lower() in ('1', 'true', 'yes'):
            qs = qs.filter(stock_quantity__gt=0)
        return qs


class CategoryViewSet(viewsets.ReadOnlyModelViewSet):
    permission_classes = [AllowAny]
    throttle_scope = 'public'
    serializer_class = CategorySerializer
    pagination_class = None

    def get_queryset(self):
        return (
            Category.objects.filter(is_active=True, parent__isnull=True)
            .prefetch_related('children')
        )


class BrandViewSet(viewsets.ReadOnlyModelViewSet):
    permission_classes = [AllowAny]
    throttle_scope = 'public'
    serializer_class = BrandSerializer
    pagination_class = None

    def get_queryset(self):
        return Brand.objects.filter(is_active=True)


class ShippingViewSet(viewsets.ViewSet):
    permission_classes = [AllowAny]
    throttle_scope = 'public'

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


# ---------------------------------------------------------------------------
# Cart
# ---------------------------------------------------------------------------

class CartViewSet(viewsets.ViewSet):
    permission_classes = [IsAuthenticated]

    def _serialize(self, cart, request, status_code=status.HTTP_200_OK):
        return Response(
            CartSerializer(cart, context={'request': request}).data,
            status=status_code,
        )

    def list(self, request):
        """Return the user's cart with live prices, creating it on first access."""
        cart = cart_service.get_cart(request.user)
        cart = cart_service.recalculate(cart)
        return self._serialize(cart, request)

    @action(detail=False, methods=['post'], url_path='items')
    def add_item(self, request):
        product_id = request.data.get('product_id')
        quantity = request.data.get('quantity', 1)
        cart = cart_service.add_item(request.user, product_id, quantity)
        return self._serialize(cart, request, status.HTTP_201_CREATED)

    @action(detail=False, methods=['patch', 'delete'], url_path=r'items/(?P<product_id>[0-9]+)')
    def item_detail(self, request, product_id=None):
        if request.method == 'DELETE':
            cart = cart_service.remove_item(request.user, product_id)
        else:
            if 'quantity' not in request.data:
                raise ServiceError('INVALID_QUANTITY', 'Quantity is required.')
            cart = cart_service.update_item(request.user, product_id, request.data.get('quantity'))
        return self._serialize(cart, request)

    @action(detail=False, methods=['post', 'delete'], url_path='clear')
    def clear(self, request):
        cart = cart_service.clear_cart(request.user)
        return self._serialize(cart, request)


# ---------------------------------------------------------------------------
# Orders
# ---------------------------------------------------------------------------

class OrderViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    permission_classes = [IsAuthenticated]
    serializer_class = OrderSerializer

    def get_queryset(self):
        return (
            Order.objects.filter(user=self.request.user)
            .select_related('shipping_zone', 'coupon', 'payment')
            .prefetch_related(
                'items__product__category', 'items__product__brand', 'status_entries',
            )
        )

    def create(self, request):
        """Create an order from the cart using server-side pricing and stock."""
        serializer = OrderCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        order = order_service.create_order(
            request.user,
            data['shipping_address'],
            data.get('payment_method', Order.PaymentMethod.COD),
            data.get('coupon_code') or None,
        )
        order = self.get_queryset().get(pk=order.pk)
        return Response(
            OrderSerializer(order, context=self.get_serializer_context()).data,
            status=status.HTTP_201_CREATED,
        )

    @action(detail=True, methods=['post'])
    def cancel(self, request, pk=None):
        """Cancel the order and release/restore stock."""
        order = self.get_object()
        order = order_service.cancel_order(order, user=request.user)
        order = self.get_queryset().get(pk=order.pk)
        return Response(OrderSerializer(order, context=self.get_serializer_context()).data)


# ---------------------------------------------------------------------------
# Notifications
# ---------------------------------------------------------------------------

class NotificationViewSet(viewsets.ReadOnlyModelViewSet):
    permission_classes = [IsAuthenticated]
    serializer_class = NotificationSerializer

    def get_queryset(self):
        return Notification.objects.filter(user=self.request.user)

    def _mark_all_read(self, request):
        marked = self.get_queryset().filter(is_read=False).update(is_read=True)
        return Response({'marked': marked, 'unread_count': 0})

    @action(detail=True, methods=['patch', 'post'])
    def read(self, request, pk=None):
        notification = self.get_object()
        if not notification.is_read:
            notification.is_read = True
            notification.save(update_fields=['is_read'])
        return Response(self.get_serializer(notification).data)

    @action(detail=False, methods=['post'], url_path='mark_all_read')
    def mark_all_read(self, request):
        return self._mark_all_read(request)

    @action(detail=False, methods=['post'], url_path='mark-all-read')
    def mark_all_read_alias(self, request):
        return self._mark_all_read(request)
