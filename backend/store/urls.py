from django.urls import include, path
from rest_framework.routers import DefaultRouter

from . import views

router = DefaultRouter()
router.register('products', views.ProductViewSet, basename='product')
router.register('categories', views.CategoryViewSet, basename='category')
router.register('brands', views.BrandViewSet, basename='brand')
router.register('wishlist', views.WishlistViewSet, basename='wishlist')
router.register('addresses', views.AddressViewSet, basename='address')
router.register('cart', views.CartViewSet, basename='cart')
router.register('orders', views.OrderViewSet, basename='order')
router.register('notifications', views.NotificationViewSet, basename='notification')

urlpatterns = [
    path('auth/register/', views.RegisterView.as_view(), name='register'),
    path('auth/login/', views.LoginView.as_view(), name='login'),
    path('auth/refresh/', views.RefreshView.as_view(), name='refresh'),
    path('auth/logout/', views.LogoutView.as_view(), name='logout'),
    path('auth/me/', views.MeView.as_view(), name='me'),
    path('auth/password/change/', views.PasswordChangeView.as_view(), name='password-change'),
    path('auth/password/reset/', views.PasswordResetRequestView.as_view(), name='password-reset-request'),
    path('auth/password/reset/confirm/', views.PasswordResetConfirmView.as_view(), name='password-reset-confirm'),
    path('shipping/', include('store.shipping_urls')),
    path('products/<int:product_id>/reviews/', views.ProductReviewPublicView.as_view(), name='product-reviews'),
    path('coupons/validate/', views.CouponValidateView.as_view(), name='coupon-validate'),
    path('storefront/', views.StorefrontPublicView.as_view(), name='storefront-public'),
    path('payments/methods/', views.PaymentMethodsView.as_view(), name='payment-methods'),
    path('payments/initiate/', views.PaymentInitiateView.as_view(), name='payment-initiate'),
    path('payments/verify/', views.PaymentVerifyView.as_view(), name='payment-verify'),
    path('payments/callback/khalti/', views.PaymentKhaltiCallbackView.as_view(), name='payment-callback-khalti'),
    path('payments/callback/esewa/', views.PaymentEsewaCallbackView.as_view(), name='payment-callback-esewa'),
    path('payments/callback/test/', views.PaymentTestCallbackView.as_view(), name='payment-callback-test'),
    path('payments/webhook/test/', views.PaymentTestWebhookView.as_view(), name='payment-webhook-test'),
    path('payments/test/simulate/', views.PaymentTestSimulateView.as_view(), name='payment-test-simulate'),
    path('crm/', include('store.crm_urls')),
    path('', include(router.urls)),
]
