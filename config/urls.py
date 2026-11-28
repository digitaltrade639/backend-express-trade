from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.http import JsonResponse
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView


def health(_request):
    return JsonResponse({"status": "ok"})


urlpatterns = [
    path(settings.ADMIN_URL, admin.site.urls),
    path("health/", health),
    path("api/v1/", include("apps.catalog.urls")),
    path("api/v1/", include("apps.content.urls")),
    path("api/v1/", include("apps.visitors.urls")),
    path("api/v1/", include("apps.enquiries.urls")),
    path("api/v1/", include("apps.careers.urls")),
    path("api/v1/", include("apps.newsletter.urls")),
    # more app routers are added per phase under api/v1/
]
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
if settings.ENABLE_API_DOCS:
    urlpatterns += [
        path("api/v1/schema/", SpectacularAPIView.as_view(), name="schema"),
        path("api/v1/docs/", SpectacularSwaggerView.as_view(url_name="schema")),
    ]
