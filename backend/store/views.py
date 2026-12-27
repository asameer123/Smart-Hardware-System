import logging
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.contrib.auth.tokens import default_token_generator
from django.core.mail import send_mail
from django.db import transaction
from django.db.models import Avg, Count, Prefetch, Q
from django.http import HttpResponse, HttpResponseRedirect
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode
from django.views.decorators.csrf import csrf_exempt
from rest_framework import filters, mixins, serializers as drf_serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView
from django_filters.rest_framework import DjangoFilterBackend
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import (
    OpenApiParameter, OpenApiResponse, extend_schema, extend_schema_view,
)

from .invoices import render_invoice_html
from .models import (
    Brand, Cart, Category, CustomerAddress, Notification, Order, Payment, Product,
    ProductReview, ShippingZone, StorefrontSettings, User, WishlistItem,
)
from .serializers import (
    BrandSerializer, CartSerializer, CategorySerializer, CouponValidateSerializer,
    CustomerAddressSerializer, LoginSerializer, NotificationSerializer,
    OrderCreateSerializer, OrderQuoteSerializer, OrderSerializer,
    PasswordChangeSerializer, PasswordResetConfirmSerializer,
    PasswordResetRequestSerializer, PaymentInitiateSerializer,
    PaymentVerifySerializer, ProductDetailSerializer,
    ProductListSerializer, ProductReviewInputSerializer, PublicReviewSerializer,
    PublicStorefrontSerializer, RegisterSerializer, ShippingCalculatorSerializer,
    ShippingZoneSerializer, UserProfileSerializer, UserProfileUpdateSerializer,
    WishlistItemSerializer,
)
from .services import cart as cart_service
from .services import orders as order_service
from .services import payments as payments_service
from .services.errors import ServiceError
from .services.pricing import money, resolve_coupon
from .shipping import calculate_shipping, ensure_default_zones
from .validators import validate_password_strength
from django.core.exceptions import ValidationError as DjangoValidationError

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Schema-only request/response shapes for the OpenAPI document. They mirror
# the dicts returned by the custom APIViews below (never used at runtime).
# ---------------------------------------------------------------------------

class AuthSessionResponseSerializer(drf_serializers.Serializer):
    user = UserProfileSerializer()
    access = drf_serializers.CharField()
    refresh = drf_serializers.CharField()


class RefreshResponseSerializer(drf_serializers.Serializer):
    access = drf_serializers.CharField()
    refresh = drf_serializers.CharField(required=False)


class RefreshRequestSerializer(drf_serializers.Serializer):
    refresh = drf_serializers.CharField()


class DetailResponseSerializer(drf_serializers.Serializer):
    detail = drf_serializers.CharField()


class CartItemRequestSerializer(drf_serializers.Serializer):
    product_id = drf_serializers.IntegerField()
    quantity = drf_serializers.IntegerField(required=False, default=1, min_value=1)


class CartQuantitySerializer(drf_serializers.Serializer):
    quantity = drf_serializers.IntegerField(min_value=1)


class WishlistCreateRequestSerializer(drf_serializers.Serializer):
    product_id = drf_serializers.IntegerField()


class PaymentSimulateRequestSerializer(drf_serializers.Serializer):
    order_id = drf_serializers.IntegerField()
    state = drf_serializers.ChoiceField(
        choices=['success', 'failed', 'cancelled'], required=False, default='success',
    )


class PublicReviewListResponseSerializer(drf_serializers.Serializer):
    count = drf_serializers.IntegerField()
    results = PublicReviewSerializer(many=True)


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

    @extend_schema(
        request=RegisterSerializer,
        responses={201: AuthSessionResponseSerializer},
        summary='Register a customer account',
    )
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


@extend_schema_view(
    post=extend_schema(
        request=LoginSerializer,
        responses={200: AuthSessionResponseSerializer},
        summary='Log in and receive JWT access/refresh tokens',
    ),
)
class LoginView(TokenObtainPairView):
    serializer_class = LoginSerializer
    throttle_scope = 'auth'


@extend_schema_view(
    post=extend_schema(
        request=RefreshRequestSerializer,
        responses={200: RefreshResponseSerializer},
        summary='Rotate an access token using a refresh token',
    ),
)
class RefreshView(TokenRefreshView):
    throttle_scope = 'auth'


class LogoutView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_scope = 'auth'

    @extend_schema(request=RefreshRequestSerializer, responses={205: DetailResponseSerializer})
    def post(self, request):
        refresh = request.data.get('refresh')
        if not refresh:
            raise ServiceError('INVALID_TOKEN', 'Refresh token is required.')
        try:
            RefreshToken(refresh).blacklist()
        except TokenError:
            raise ServiceError('INVALID_TOKEN', 'Token is invalid or already expired.')
        return Response({'detail': 'Logged out.'}, status=status.HTTP_205_RESET_CONTENT)


@extend_schema_view(
    get=extend_schema(responses=UserProfileSerializer, summary='Current user profile'),
    patch=extend_schema(request=UserProfileUpdateSerializer, responses=UserProfileSerializer),
)
class MeView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(UserProfileSerializer(request.user).data)

    def patch(self, request):
        serializer = UserProfileUpdateSerializer(request.user, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        return Response(UserProfileSerializer(user).data)


class PasswordChangeView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_scope = 'auth'

    @extend_schema(request=PasswordChangeSerializer, responses={200: DetailResponseSerializer})
    def post(self, request):
        serializer = PasswordChangeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        user = request.user
        if not user.check_password(data['current_password']):
            raise ServiceError('INVALID_PASSWORD', 'Current password is incorrect.', status_code=400)
        if data['current_password'] == data['new_password']:
            raise ServiceError('INVALID_PASSWORD', 'New password must be different from your current password.', status_code=400)
        try:
            validate_password_strength(data['new_password'], user=user)
        except DjangoValidationError as exc:
            raise ServiceError('VALIDATION_ERROR', list(exc.messages)[0], status_code=400, fields={'new_password': list(exc.messages)})
        user.set_password(data['new_password'])
        user.save(update_fields=['password'])
        return Response({'detail': 'Password updated successfully.'})


class PasswordResetRequestView(APIView):
    permission_classes = [AllowAny]
    throttle_scope = 'auth'

    @extend_schema(request=PasswordResetRequestSerializer, responses={200: DetailResponseSerializer})
    def post(self, request):
        serializer = PasswordResetRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        email = serializer.validated_data['email'].strip().lower()
        user = User.objects.filter(email__iexact=email, is_active=True).first()
        if user is not None:
            uid = urlsafe_base64_encode(force_bytes(user.pk))
            token = default_token_generator.make_token(user)
            frontend = str(getattr(settings, 'FRONTEND_URL', '') or '').rstrip('/')
            reset_url = f'{frontend}/storefront/reset-password.html?uid={uid}&token={token}'
            message = (
                'We received a request to reset your Smart Hardware password.\n\n'
                f'Open this link to choose a new password:\n{reset_url}\n\n'
                'If you did not request this, you can ignore this email.'
            )
            try:
                send_mail(
                    'Reset your Smart Hardware password',
                    message,
                    getattr(settings, 'DEFAULT_FROM_EMAIL', 'no-reply@smarthardware.com.np'),
                    [user.email],
                    fail_silently=True,
                )
            except Exception:
                logger.exception('Failed to send password reset email')
        # Generic response so the endpoint cannot be used to enumerate accounts.
        return Response({
            'detail': 'If an account exists for that email, password reset instructions have been sent.',
        })


class PasswordResetConfirmView(APIView):
    permission_classes = [AllowAny]
    throttle_scope = 'auth'

    @extend_schema(request=PasswordResetConfirmSerializer, responses={200: DetailResponseSerializer})
    def post(self, request):
        serializer = PasswordResetConfirmSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            user_id = force_str(urlsafe_base64_decode(data['uid']))
            user = User.objects.get(pk=user_id, is_active=True)
        except (TypeError, ValueError, OverflowError, User.DoesNotExist):
            user = None
        if user is None or not default_token_generator.check_token(user, data['token']):
            raise ServiceError(
                'INVALID_TOKEN',
                'This password reset link is invalid or has expired. Request a new one.',
                status_code=400,
            )
        try:
            validate_password_strength(data['new_password'], user=user)
        except DjangoValidationError as exc:
            raise ServiceError('VALIDATION_ERROR', list(exc.messages)[0], status_code=400, fields={'new_password': list(exc.messages)})
        user.set_password(data['new_password'])
        user.save(update_fields=['password'])
        return Response({'detail': 'Password has been reset. You can now sign in.'})


class AddressViewSet(viewsets.ModelViewSet):
    """Customer-owned saved addresses (server-backed address book)."""

    permission_classes = [IsAuthenticated]
    serializer_class = CustomerAddressSerializer
    pagination_class = None
    MAX_ADDRESSES = 20

    def get_queryset(self):
        if getattr(self, 'swagger_fake_view', False):
            return CustomerAddress.objects.none()
        return CustomerAddress.objects.filter(user=self.request.user)

    @transaction.atomic
    def perform_create(self, serializer):
        user = self.request.user
        existing = CustomerAddress.objects.filter(user=user)
        if existing.count() >= self.MAX_ADDRESSES:
            raise ServiceError('ADDRESS_LIMIT', f'You can save at most {self.MAX_ADDRESSES} addresses.')
        make_default = bool(serializer.validated_data.get('is_default')) or not existing.exists()
        if make_default:
            existing.filter(is_default=True).update(is_default=False)
        serializer.save(user=user, is_default=make_default)

    @transaction.atomic
    def perform_update(self, serializer):
        instance = serializer.instance
        user = self.request.user
        new_default = serializer.validated_data.get('is_default', instance.is_default)
        if new_default:
            CustomerAddress.objects.filter(user=user, is_default=True).exclude(pk=instance.pk).update(is_default=False)
        saved = serializer.save()
        # Always keep one default address when the customer has any.
        if not saved.is_default and not CustomerAddress.objects.filter(user=user, is_default=True).exists():
            saved.is_default = True
            saved.save(update_fields=['is_default'])

    @transaction.atomic
    def perform_destroy(self, instance):
        user = instance.user
        was_default = instance.is_default
        instance.delete()
        if was_default:
            replacement = CustomerAddress.objects.filter(user=user).order_by('id').first()
            if replacement is not None:
                replacement.is_default = True
                replacement.save(update_fields=['is_default'])


# ---------------------------------------------------------------------------
# Catalog
# ---------------------------------------------------------------------------

class ProductViewSet(viewsets.ReadOnlyModelViewSet):
    permission_classes = [AllowAny]
    throttle_scope = 'public'
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    search_fields = ['name', 'sku', 'short_description', 'category__name', 'brand__name']
    filterset_fields = {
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
        qs = Product.objects.filter(is_active=True).select_related('category', 'brand', 'card_settings')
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
        brand_raw = params.get('brand')
        if brand_raw:
            brand_ids = []
            for part in str(brand_raw).split(','):
                try:
                    brand_ids.append(int(part.strip()))
                except (TypeError, ValueError):
                    continue
            if brand_ids:
                qs = qs.filter(brand_id__in=brand_ids)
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


@extend_schema_view(
    list=extend_schema(responses=ShippingZoneSerializer(many=True), summary='List shipping zones'),
    calculate=extend_schema(
        request=ShippingCalculatorSerializer,
        responses={200: OpenApiTypes.OBJECT},
        summary='Calculate the delivery fee for a city, subtotal and weight',
    ),
)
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

    @extend_schema(responses={200: PublicReviewListResponseSerializer})
    def get(self, request, product_id):
        product = get_object_or_404(Product, pk=product_id, is_active=True)
        qs = product.reviews.filter(is_approved=True).select_related('user').order_by('-created_at')
        data = PublicReviewSerializer(qs, many=True).data
        return Response({'count': len(data), 'results': data})

    @extend_schema(
        request=ProductReviewInputSerializer,
        responses={201: PublicReviewSerializer, 200: PublicReviewSerializer},
    )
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
        if getattr(self, 'swagger_fake_view', False):
            return WishlistItem.objects.none()
        return WishlistItem.objects.filter(user=self.request.user).select_related(
            'product__category', 'product__brand',
        )

    @extend_schema(
        request=WishlistCreateRequestSerializer,
        responses={201: WishlistItemSerializer, 200: WishlistItemSerializer},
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

    @extend_schema(request=None, responses={204: None})
    @action(detail=False, methods=['delete'], url_path=r'item/(?P<product_id>[0-9]+)')
    def remove_item(self, request, product_id=None):
        deleted, _ = WishlistItem.objects.filter(user=request.user, product_id=product_id).delete()
        if not deleted:
            raise ServiceError('ITEM_NOT_FOUND', 'Product is not in your wishlist.', status_code=404)
        return Response(status=status.HTTP_204_NO_CONTENT)


class CouponValidateView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_scope = 'public'

    @extend_schema(request=CouponValidateSerializer, responses={200: OpenApiTypes.OBJECT})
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

    @extend_schema(responses=PublicStorefrontSerializer, summary='Public storefront settings, banners, categories and CMS content')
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

    @extend_schema(responses=CartSerializer)
    def list(self, request):
        """Return the user's cart with live prices, creating it on first access."""
        cart = cart_service.get_cart(request.user)
        cart = cart_service.recalculate(cart)
        return self._serialize(cart, request)

    @extend_schema(request=CartItemRequestSerializer, responses={201: CartSerializer})
    @action(detail=False, methods=['post'], url_path='items')
    def add_item(self, request):
        product_id = request.data.get('product_id')
        quantity = request.data.get('quantity', 1)
        cart = cart_service.add_item(request.user, product_id, quantity)
        return self._serialize(cart, request, status.HTTP_201_CREATED)

    @extend_schema(methods=['PATCH'], request=CartQuantitySerializer, responses={200: CartSerializer})
    @extend_schema(methods=['DELETE'], request=None, responses={200: CartSerializer})
    @action(detail=False, methods=['patch', 'delete'], url_path=r'items/(?P<product_id>[0-9]+)')
    def item_detail(self, request, product_id=None):
        if request.method == 'DELETE':
            cart = cart_service.remove_item(request.user, product_id)
        else:
            if 'quantity' not in request.data:
                raise ServiceError('INVALID_QUANTITY', 'Quantity is required.')
            cart = cart_service.update_item(request.user, product_id, request.data.get('quantity'))
        return self._serialize(cart, request)

    @extend_schema(methods=['POST'], request=None, responses={200: CartSerializer})
    @extend_schema(methods=['DELETE'], request=None, responses={200: CartSerializer})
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
        if getattr(self, 'swagger_fake_view', False):
            return Order.objects.none()
        qs = (
            Order.objects.filter(user=self.request.user)
            .select_related('shipping_zone', 'coupon', 'payment')
            .prefetch_related(
                'items__product__category', 'items__product__brand', 'status_entries',
            )
        )
        status_filter = self.request.query_params.get('status')
        if status_filter:
            qs = qs.filter(status=status_filter)
        return qs

    @extend_schema(request=OrderCreateSerializer, responses={201: OrderSerializer})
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

    @extend_schema(request=OrderQuoteSerializer, responses={200: OpenApiTypes.OBJECT})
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

    @extend_schema(request=None, responses=OrderSerializer)
    @action(detail=True, methods=['post'])
    def cancel(self, request, pk=None):
        """Cancel the order and release/restore stock."""
        order = self.get_object()
        order = order_service.cancel_order(order, user=request.user)
        order = self.get_queryset().get(pk=order.pk)
        return Response(OrderSerializer(order, context=self.get_serializer_context()).data)

    @extend_schema(responses={(200, 'text/html'): OpenApiTypes.STR})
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
        if getattr(self, 'swagger_fake_view', False):
            return Notification.objects.none()
        return Notification.objects.filter(user=self.request.user)

    def _mark_all_read(self, request):
        marked = self.get_queryset().filter(is_read=False).update(is_read=True)
        return Response({'marked': marked, 'unread_count': 0})

    @extend_schema(request=None, responses=NotificationSerializer)
    @action(detail=True, methods=['patch', 'post'])
    def read(self, request, pk=None):
        notification = self.get_object()
        if not notification.is_read:
            notification.is_read = True
            notification.save(update_fields=['is_read'])
        return Response(self.get_serializer(notification).data)

    @extend_schema(request=None, responses={200: OpenApiTypes.OBJECT})
    @action(detail=False, methods=['post'], url_path='mark_all_read')
    def mark_all_read(self, request):
        return self._mark_all_read(request)

    @extend_schema(request=None, responses={200: OpenApiTypes.OBJECT})
    @action(detail=False, methods=['post'], url_path='mark-all-read')
    def mark_all_read_alias(self, request):
        return self._mark_all_read(request)


# ---------------------------------------------------------------------------
# Payments (Phase 3) — provider-independent initiation, verification, webhooks
# ---------------------------------------------------------------------------

def _request_payload_dict(request):
    payload = {key: value for key, value in request.query_params.items()}
    data = getattr(request, 'data', None)
    if isinstance(data, dict):
        for key, value in data.items():
            if isinstance(value, (str, int, float, bool)) or value is None:
                payload.setdefault(key, value)
    return payload


def _payment_callbacks(request):
    return {
        'khalti': request.build_absolute_uri(reverse('payment-callback-khalti')),
        'esewa': request.build_absolute_uri(reverse('payment-callback-esewa')),
        'test': request.build_absolute_uri(reverse('payment-callback-test')),
    }


def _wants_browser_redirect(request):
    """True for top-level browser navigation, false for API/XHR clients."""
    accept = request.META.get('HTTP_ACCEPT', '') or request.headers.get('Accept', '')
    return 'text/html' in str(accept).lower()


def _frontend_order_confirmation_url(order_id, outcome):
    base = str(getattr(settings, 'FRONTEND_URL', '') or '').rstrip('/')
    path = f'/storefront/order-confirmation.html?order_id={order_id}&payment={outcome}'
    return f'{base}{path}' if base else path


def _finalize_callback_attempt(request, attempt, payload):
    """Verify and finalize an attempt, redirecting browsers back to the storefront."""
    try:
        result = payments_service.verify_and_finalize_attempt(attempt, payload=payload)
    except ServiceError:
        if _wants_browser_redirect(request):
            order_id = attempt.payment.order_id
            return HttpResponseRedirect(_frontend_order_confirmation_url(order_id, 'error'))
        raise
    if _wants_browser_redirect(request):
        return HttpResponseRedirect(
            _frontend_order_confirmation_url(
                result.get('order_id') or attempt.payment.order_id,
                result.get('outcome') or 'pending',
            )
        )
    return Response(result)


class PaymentMethodsView(APIView):
    """Public list of payment methods with enable/availability flags (no secrets)."""
    permission_classes = [AllowAny]
    throttle_scope = 'payment'

    @extend_schema(responses={200: OpenApiTypes.OBJECT}, summary='Public payment methods and availability')
    def get(self, request):
        return Response(payments_service.payment_methods_info())


class PaymentInitiateView(APIView):
    """Start (or restart) a provider payment session for the caller's pending order."""
    permission_classes = [IsAuthenticated]
    throttle_scope = 'payment'

    @extend_schema(request=PaymentInitiateSerializer, responses={200: OpenApiTypes.OBJECT})
    def post(self, request):
        serializer = PaymentInitiateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        order = get_object_or_404(Order, pk=serializer.validated_data['order_id'], user=request.user)
        payment = Payment.objects.filter(order=order).first()
        if payment is None:
            raise ServiceError('PAYMENT_NOT_FOUND', 'This order has no payment record.', status_code=404)
        website_url = str(getattr(settings, 'SITE_URL', '') or '') or request.build_absolute_uri('/').rstrip('/')
        response_data, _attempt = payments_service.initiate_payment(
            payment, callbacks=_payment_callbacks(request), website_url=website_url,
        )
        return Response(response_data)


class PaymentVerifyView(APIView):
    """Verify the caller's own payment server-side (never trusts redirect params)."""
    permission_classes = [IsAuthenticated]
    throttle_scope = 'payment'

    @extend_schema(request=PaymentVerifySerializer, responses={200: OpenApiTypes.OBJECT})
    def post(self, request):
        serializer = PaymentVerifySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        order = get_object_or_404(Order, pk=serializer.validated_data['order_id'], user=request.user)
        payload = serializer.validated_data.get('payload') or {}
        result = payments_service.verify_order_payment(order, payload=payload)
        return Response(result)


@extend_schema_view(
    get=extend_schema(
        parameters=[OpenApiParameter('pidx', str, OpenApiParameter.QUERY)],
        responses={200: OpenApiTypes.OBJECT, 302: OpenApiResponse(description='Browser redirect to storefront confirmation')},
    ),
    post=extend_schema(
        parameters=[OpenApiParameter('pidx', str, OpenApiParameter.QUERY)],
        request=OpenApiTypes.OBJECT,
        responses={200: OpenApiTypes.OBJECT, 302: OpenApiResponse(description='Browser redirect to storefront confirmation')},
    ),
)
@method_decorator(csrf_exempt, name='dispatch')
class PaymentKhaltiCallbackView(APIView):
    """Khalti browser return URL. The query string is only used to find the
    attempt (pidx); success is decided by the server-side Khalti lookup."""
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_scope = 'payment'

    def _handle(self, request):
        payload = _request_payload_dict(request)
        pidx = str(payload.get('pidx') or '').strip()
        attempt = payments_service.canonical_attempt(provider='khalti', reference=pidx)
        if attempt is None:
            raise ServiceError('PAYMENT_NOT_FOUND', 'Unknown Khalti payment reference.', status_code=404)
        return _finalize_callback_attempt(request, attempt, payload)

    def get(self, request):
        return self._handle(request)

    def post(self, request):
        return self._handle(request)


@extend_schema_view(
    get=extend_schema(
        parameters=[OpenApiParameter('data', str, OpenApiParameter.QUERY)],
        responses={200: OpenApiTypes.OBJECT, 302: OpenApiResponse(description='Browser redirect to storefront confirmation')},
    ),
    post=extend_schema(
        parameters=[OpenApiParameter('data', str, OpenApiParameter.QUERY)],
        request=OpenApiTypes.OBJECT,
        responses={200: OpenApiTypes.OBJECT, 302: OpenApiResponse(description='Browser redirect to storefront confirmation')},
    ),
)
@method_decorator(csrf_exempt, name='dispatch')
class PaymentEsewaCallbackView(APIView):
    """eSewa success/failure return URL. Signature is checked and the final
    decision comes from the server-side eSewa status API."""
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_scope = 'payment'

    def _handle(self, request):
        data = request.query_params.get('data')
        if not data and isinstance(getattr(request, 'data', None), dict):
            data = request.data.get('data')
        data = str(data or '')
        if not data:
            raise ServiceError('INVALID_PAYLOAD', 'Missing eSewa callback data.', status_code=400)
        decoded = payments_service.decode_esewa_data(data)
        if decoded is None:
            raise ServiceError('INVALID_PAYLOAD', 'Malformed eSewa callback data.', status_code=400)
        transaction_uuid = str(decoded.get('transaction_uuid') or '').strip()
        attempt = payments_service.canonical_attempt(provider='esewa', reference=transaction_uuid)
        if attempt is None:
            raise ServiceError('PAYMENT_NOT_FOUND', 'Unknown eSewa transaction reference.', status_code=404)
        return _finalize_callback_attempt(request, attempt, {'data': data})

    def get(self, request):
        return self._handle(request)

    def post(self, request):
        return self._handle(request)


@extend_schema_view(
    get=extend_schema(
        parameters=[OpenApiParameter('reference', str, OpenApiParameter.QUERY)],
        responses={200: OpenApiTypes.OBJECT, 302: OpenApiResponse(description='Browser redirect to storefront confirmation')},
    ),
)
@method_decorator(csrf_exempt, name='dispatch')
class PaymentTestCallbackView(APIView):
    """Test-mode browser redirect URL. It only triggers verification against the
    simulated provider state (set by a signed webhook), so a bare redirect can
    never mark an order paid."""
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_scope = 'payment'

    def get(self, request):
        if not payments_service.test_mode_enabled():
            raise ServiceError('PAYMENT_PROVIDER_UNAVAILABLE', 'Test payment mode is disabled.', status_code=404)
        payload = _request_payload_dict(request)
        reference = str(payload.get('reference') or payload.get('ref') or '').strip()
        attempt = payments_service.canonical_attempt(provider='test', reference=reference)
        if attempt is None:
            raise ServiceError('PAYMENT_NOT_FOUND', 'Unknown test payment reference.', status_code=404)
        return _finalize_callback_attempt(request, attempt, payload)


class PaymentTestSimulateView(APIView):
    """Test-mode helper for local demos/tests: drives the signed test webhook
    path server-side for the caller's own test payment. Disabled unless
    PAYMENTS_TEST_MODE is on, and never trusted from a browser redirect."""

    permission_classes = [IsAuthenticated]
    throttle_scope = 'payment'

    @extend_schema(request=PaymentSimulateRequestSerializer, responses={200: OpenApiTypes.OBJECT})
    def post(self, request):
        if not payments_service.test_mode_enabled():
            raise ServiceError('PAYMENT_PROVIDER_UNAVAILABLE', 'Test payment mode is disabled.', status_code=404)
        states = {'success', 'failed', 'cancelled'}
        state = str(request.data.get('state') or 'success').strip().lower()
        if state not in states:
            raise ServiceError('INVALID_STATE', 'state must be success, failed or cancelled.')
        try:
            order_id = int(request.data.get('order_id'))
        except (TypeError, ValueError):
            raise ServiceError('VALIDATION_ERROR', 'order_id is required.', fields={'order_id': ['A valid integer is required.']})
        order = get_object_or_404(Order, pk=order_id, user=request.user)
        result = payments_service.simulate_test_payment(order, state=state)
        return Response(result)


@method_decorator(csrf_exempt, name='dispatch')
class PaymentTestWebhookView(APIView):
    """Signed test-mode webhook (HMAC-SHA256). CSRF-exempt and rate-limited."""
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_scope = 'payment'

    @extend_schema(
        parameters=[OpenApiParameter('X-Payment-Signature', str, OpenApiParameter.HEADER, required=True)],
        request=OpenApiTypes.OBJECT,
        responses={200: OpenApiTypes.OBJECT},
        summary='Signed test-mode payment webhook (requires PAYMENTS_TEST_MODE)',
    )
    def post(self, request):
        raw_body = request.body or b''
        signature = request.headers.get('X-Payment-Signature') or request.META.get('HTTP_X_PAYMENT_SIGNATURE', '')
        result = payments_service.handle_test_webhook(raw_body, signature)
        return Response(result)
