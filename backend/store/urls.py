from django.urls import include, path
from rest_framework.routers import DefaultRouter

from . import views

router = DefaultRouter()
router.register('products', views.ProductViewSet, basename='product')
router.register('categories', views.CategoryViewSet, basename='category')
router.register('brands', views.BrandViewSet, basename='brand')
router.register('wishlist', views.WishlistViewSet, basename='wishlist')
router.register('cart', views.CartViewSet, basename='cart')
router.register('orders', views.OrderViewSet, basename='order')
router.register('notifications', views.NotificationViewSet, basename='notification')

urlpatterns = [
    path('auth/register/', views.RegisterView.as_view(), name='register'),
    path('auth/login/', views.LoginView.as_view(), name='login'),
    path('auth/refresh/', views.RefreshView.as_view(), name='refresh'),
    path('auth/logout/', views.LogoutView.as_view(), name='logout'),
    path('auth/me/', views.MeView.as_view(), name='me'),
    path('shipping/', include('store.shipping_urls')),
    path('products/<int:product_id>/reviews/', views.ProductReviewPublicView.as_view(), name='product-reviews'),
    path('coupons/validate/', views.CouponValidateView.as_view(), name='coupon-validate'),
    path('storefront/', views.StorefrontPublicView.as_view(), name='storefront-public'),
    path('crm/', include('store.crm_urls')),
    path('', include(router.urls)),
]
