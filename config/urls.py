from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.http import JsonResponse
from django.urls import include, path, re_path
from django.views.static import serve
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

# The API answers with JSON even for unknown URLs and crashes (see apps/common/error_views.py)
handler400 = "apps.common.error_views.bad_request"
handler403 = "apps.common.error_views.permission_denied"
handler404 = "apps.common.error_views.not_found"
handler500 = "apps.common.error_views.server_error"


admin.site.site_header = "Express Tradecom"
admin.site.site_title = "Express Tradecom admin"
admin.site.index_title = "Dashboard"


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
elif settings.SERVE_MEDIA:  # no nginx in front (staging): serve public uploads from Django
    urlpatterns += [re_path(rf"^{settings.MEDIA_URL.strip('/')}/(?P<path>.*)$", serve,
                            {"document_root": settings.MEDIA_ROOT})]
if settings.ENABLE_API_DOCS:
    urlpatterns += [
        path("api/v1/schema/", SpectacularAPIView.as_view(), name="schema"),
        path("api/v1/docs/", SpectacularSwaggerView.as_view(url_name="schema")),
    ]
