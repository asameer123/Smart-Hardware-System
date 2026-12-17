from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.db.models import Avg, Count, Prefetch, Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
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

from .invoices import render_invoice_html
from .models import (
    Brand, Cart, Category, Notification, Order, Product, ProductReview,
    ShippingZone, StorefrontSettings, WishlistItem,
)
from .serializers import (
    BrandSerializer, CartSerializer, CategorySerializer, CouponValidateSerializer,
    LoginSerializer, NotificationSerializer, OrderCreateSerializer,
    OrderQuoteSerializer, OrderSerializer, ProductDetailSerializer,
    ProductListSerializer, ProductReviewInputSerializer, PublicReviewSerializer,
    PublicStorefrontSerializer, RegisterSerializer, ShippingCalculatorSerializer,
    ShippingZoneSerializer, UserProfileSerializer, UserProfileUpdateSerializer,
    WishlistItemSerializer,
)
from .services import cart as cart_service
from .services import orders as order_service
from .services.errors import ServiceError
from .services.pricing import money, resolve_coupon
from .shipping import calculate_shipping, ensure_default_zones


def _annotated_active_categories():
    return Category.objects.filter(is_active=True).annotate(
        active_product_count=Count('products', filter=Q(products__is_active=True)),
    )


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
        for key, lookup in (('min_price', 'price__gte'), ('max_price', 'price__lte'), ('min_rating', 'rating__gte')):
            raw = params.get(key)
            if raw:
                try:
                    qs = qs.filter(**{lookup: Decimal(raw)})
                except (InvalidOperation, ValueError):
                    pass
        category_id = params.get('category')
        if category_id:
            try:
                cid = int(category_id)
                qs = qs.filter(Q(category_id=cid) | Q(category__parent_id=cid))
            except (TypeError, ValueError):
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
        children = _annotated_active_categories()
        return (
            _annotated_active_categories()
            .filter(parent__isnull=True)
            .prefetch_related(
                Prefetch('children', queryset=children),
                Prefetch('children__children', queryset=children),
            )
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


class ProductReviewPublicView(APIView):
    """GET approved reviews for a product; POST creates/updates the caller's review."""
    throttle_scope = 'public'

    def get_permissions(self):
        if self.request.method == 'GET':
            return [AllowAny()]
        return [IsAuthenticated()]

    def get(self, request, product_id):
        product = get_object_or_404(Product, pk=product_id, is_active=True)
        qs = product.reviews.filter(is_approved=True).select_related('user').order_by('-created_at')
        data = PublicReviewSerializer(qs, many=True).data
        return Response({'count': len(data), 'results': data})

    @transaction.atomic
    def post(self, request, product_id):
        product = get_object_or_404(Product, pk=product_id, is_active=True)
        serializer = ProductReviewInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        review, created = ProductReview.objects.update_or_create(
            product=product, user=request.user,
            defaults={
                'rating': data['rating'],
                'title': data.get('title', ''),
                'comment': data.get('comment', ''),
                'is_approved': True,
            },
        )
        agg = product.reviews.filter(is_approved=True).aggregate(avg=Avg('rating'), count=Count('id'))
        product.rating = Decimal(str(round(float(agg['avg'] or 0), 1)))
        product.review_count = agg['count']
        product.save(update_fields=['rating', 'review_count', 'updated_at'])
        return Response(
            PublicReviewSerializer(review).data,
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


class WishlistViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    permission_classes = [IsAuthenticated]
    serializer_class = WishlistItemSerializer

    def get_queryset(self):
        return WishlistItem.objects.filter(user=self.request.user).select_related(
            'product__category', 'product__brand',
        )

    def create(self, request):
        product_id = request.data.get('product_id')
        try:
            product_id = int(product_id)
        except (TypeError, ValueError):
            raise ServiceError('INVALID_PRODUCT', 'product_id is required.')
        product = get_object_or_404(Product, pk=product_id, is_active=True)
        item, created = WishlistItem.objects.get_or_create(user=request.user, product=product)
        return Response(
            self.get_serializer(item).data,
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )

    @action(detail=False, methods=['delete'], url_path=r'item/(?P<product_id>[0-9]+)')
    def remove_item(self, request, product_id=None):
        deleted, _ = WishlistItem.objects.filter(user=request.user, product_id=product_id).delete()
        if not deleted:
            raise ServiceError('ITEM_NOT_FOUND', 'Product is not in your wishlist.', status_code=404)
        return Response(status=status.HTTP_204_NO_CONTENT)


class CouponValidateView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_scope = 'public'

    def post(self, request):
        serializer = CouponValidateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            cart = cart_service.recalculate(cart_service.get_cart(request.user))
            if cart.subtotal <= 0 or not cart.items:
                raise ServiceError('EMPTY_CART', 'Your cart is empty.')
            coupon, discount = resolve_coupon(serializer.validated_data['code'], cart.subtotal, request.user)
        return Response({
            'code': coupon.code,
            'valid': True,
            'description': coupon.description,
            'discount_type': coupon.discount_type,
            'discount_value': str(coupon.discount_value),
            'subtotal': str(money(cart.subtotal)),
            'discount_amount': str(discount),
            'message': f'Coupon applied — NPR {discount} off.',
        })


class StorefrontPublicView(APIView):
    permission_classes = [AllowAny]
    throttle_scope = 'public'

    def get(self, request):
        settings_obj = StorefrontSettings.load()
        return Response(PublicStorefrontSerializer(settings_obj, context={'request': request}).data)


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

    @action(detail=False, methods=['post'])
    def quote(self, request):
        """Price the current cart (delivery, coupon, tax) without creating an order."""
        serializer = OrderQuoteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        with transaction.atomic():
            quote = order_service.quote_order(
                request.user, data['city'], data.get('coupon_code') or None,
            )
        return Response({
            'subtotal': str(quote['subtotal']),
            'discount_amount': str(quote['discount_amount']),
            'delivery_fee': str(quote['delivery_fee']),
            'tax_rate': str(quote['tax_rate']),
            'tax': str(quote['tax']),
            'total': str(quote['total']),
            'coupon_code': quote['coupon_code'],
            'shipping': {
                'zone': quote['shipping']['zone'],
                'fee': str(quote['shipping']['fee']),
                'is_free': quote['shipping']['is_free'],
                'estimated_days': quote['shipping']['estimated_days'],
            },
        })

    @action(detail=True, methods=['post'])
    def cancel(self, request, pk=None):
        """Cancel the order and release/restore stock."""
        order = self.get_object()
        order = order_service.cancel_order(order, user=request.user)
        order = self.get_queryset().get(pk=order.pk)
        return Response(OrderSerializer(order, context=self.get_serializer_context()).data)

    @action(detail=True, methods=['get'])
    def invoice(self, request, pk=None):
        """Printable HTML invoice for the customer's own order."""
        order = self.get_object()
        return HttpResponse(render_invoice_html(order), content_type='text/html; charset=utf-8')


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
