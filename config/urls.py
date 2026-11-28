from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path
from django.views.generic import RedirectView

from backoffice.views import register

urlpatterns = [
    path('', RedirectView.as_view(pattern_name='backoffice:entity_list', permanent=False)),
    path('admin/', admin.site.urls),
    path('accounts/register/', register, name='register'),
    path('accounts/', include('django.contrib.auth.urls')),
    path('backoffice/', include('backoffice.urls')),
    path('backoffice/', include('entities.urls')),
    path('map/', include('geomap.urls')),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
