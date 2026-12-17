from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static
from django.http import JsonResponse
from django.views.generic import RedirectView


def health_check(request):
    return JsonResponse({'status': 'healthy', 'service': 'smart-hardware-api'})


urlpatterns = [
    path('', RedirectView.as_view(url='/api/v1/products/')),
    path('health', health_check),
    path('health/', health_check),
    path('admin/', admin.site.urls),
    path('api/v1/', include('store.urls')),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
