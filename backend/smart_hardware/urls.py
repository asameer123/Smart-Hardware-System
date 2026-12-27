from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static
from django.http import JsonResponse
from django.views.generic import RedirectView
from drf_spectacular.views import SpectacularAPIView

from store.permissions import IsCRMStaff


def health_check(request):
    return JsonResponse({'status': 'healthy', 'service': 'smart-hardware-api'})


urlpatterns = [
    path('', RedirectView.as_view(url='/api/v1/products/')),
    path('health', health_check),
    path('health/', health_check),
    path('admin/', admin.site.urls),
    path('api/v1/', include('store.urls')),
    # OpenAPI 3 schema (YAML). Staff-only so the internal surface is not public.
    path('api/schema/', SpectacularAPIView.as_view(permission_classes=[IsCRMStaff]), name='api-schema'),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
