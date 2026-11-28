"""Django's own error pages (a URL that matches nothing, a crash outside the API code) as JSON for
/api/ paths, so the API never answers with an HTML page. Other URLs keep the normal pages."""
from django.http import JsonResponse
from django.views import defaults

from .api import SERVER_ERROR_MESSAGE, error_body


def _is_api(request):
    return request.path.startswith("/api/")


def not_found(request, exception=None):
    if _is_api(request):
        return JsonResponse(error_body("Not found."), status=404)
    return defaults.page_not_found(request, exception)


def server_error(request):
    if _is_api(request):
        return JsonResponse(error_body(SERVER_ERROR_MESSAGE), status=500)
    return defaults.server_error(request)


def bad_request(request, exception=None):
    if _is_api(request):
        return JsonResponse(error_body("The request could not be processed."), status=400)
    return defaults.bad_request(request, exception)


def permission_denied(request, exception=None):
    if _is_api(request):
        return JsonResponse(error_body("You do not have permission to do this."), status=403)
    return defaults.permission_denied(request, exception)
