from django.urls import path
from .views import ShippingViewSet

urlpatterns = [
    path('', ShippingViewSet.as_view({'get': 'list'})),
    path('calculate/', ShippingViewSet.as_view({'post': 'calculate'})),
]
