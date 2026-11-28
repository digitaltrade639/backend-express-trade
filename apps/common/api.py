"""One response format for the whole public API.

    success: {"status": "success", "message": "...", "data": <payload, or null>}
    error:   {"status": "error",   "message": "...", "errors": <field errors, or null>}

The HTTP status code is still the real outcome (200/201/400/404/429/500). `message` is always a
short sentence that is safe to show to a visitor. `data` holds exactly what the endpoint returns
(a list, an object, a paginated page). `errors` is {"<field>": ["message", ...]} for validation
problems and null otherwise.
"""
import logging

from django.conf import settings
from django.utils.cache import patch_cache_control
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.exceptions import ParseError, ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import exception_handler as drf_exception_handler
from rest_framework.views import set_rollback

logger = logging.getLogger(__name__)

VALIDATION_MESSAGE = "Please correct the highlighted fields."
SERVER_ERROR_MESSAGE = "Something went wrong on our side. Please try again later."
PARSE_ERROR_MESSAGE = "The request body could not be read. Send valid JSON."


class Envelope(dict):
    """A response body that is already in the common format (so it is never wrapped twice)."""


def success_body(message, data=None):
    return Envelope(status="success", message=message, data=data)


def error_body(message, errors=None):
    return Envelope(status="error", message=message, errors=errors)


def api_response(message, data=None, status=200, headers=None):
    """A success response in the common format. Views use this when they choose the message."""
    return Response(success_body(message, data), status=status, headers=headers)


def log_honeypot(request):
    """A bot (or a tester who filled the hidden `website` field) was ignored. The response looks exactly
    like a success on purpose, so leave a clear trace in the server log for whoever wonders why
    nothing was saved. (No personal data is logged.)"""
    logger.warning("Spam trap triggered on %s %s: the hidden 'website' field was filled in, so the "
                   "submission was ignored and nothing was saved.", request.method, request.path)


class PublicAPIMixin:
    """Every public endpoint must opt in to this. The project default is deny-by-default
    (no authentication, IsAdminUser), so a view that forgets it is closed, not open.

    - no authentication: the public API never reads session cookies, so a logged-in staff
      member browsing the site does not hit CSRF failures and cookies cannot be abused.
    - every successful response is wrapped in the common format (errors are shaped by
      `api_exception_handler`).
    - successful reads are cacheable for a short time; everything else is never cached.
    """

    authentication_classes = []
    permission_classes = [AllowAny]
    cache_public = True  # views whose answer changes by the second (e.g. live status) set this to False
    # How reads are described in `message`: "<Product> retrieved." / "<Products> retrieved."
    resource_name = None
    resource_name_plural = None
    read_message = None  # fixed message for single-purpose reads

    def success_message(self):
        if self.read_message:
            return self.read_message
        if self.resource_name:
            if getattr(self, "action", None) == "list":
                return f"{self.resource_name_plural or self.resource_name + 's'} retrieved."
            return f"{self.resource_name} retrieved."
        return "Request completed."

    def finalize_response(self, request, response, *args, **kwargs):
        if isinstance(response, Response) and 200 <= response.status_code < 300 \
                and not isinstance(response.data, Envelope):
            response.data = success_body(self.success_message(), response.data)
        response = super().finalize_response(request, response, *args, **kwargs)
        if self.cache_public and request.method in ("GET", "HEAD") and response.status_code == 200:
            patch_cache_control(response, public=True, max_age=settings.PUBLIC_CACHE_SECONDS)
        else:
            patch_cache_control(response, no_store=True)
        return response


def api_exception_handler(exc, context):
    """Every error leaves the API in the common error format.

    Unexpected errors (bugs, a database that is down) become a JSON 500 instead of an HTML page,
    and their traceback is written to the server log: that is where to look when a visitor
    reports "something went wrong"."""
    response = drf_exception_handler(exc, context)
    if response is None:
        request = context.get("request")
        logger.error("Unhandled error on %s %s", getattr(request, "method", "?"), getattr(request, "path", "?"),
                     exc_info=exc)
        set_rollback()
        return Response(error_body(SERVER_ERROR_MESSAGE), status=500)

    data = response.data
    if isinstance(exc, ValidationError):
        errors = data if isinstance(data, dict) else {"non_field_errors": [str(e) for e in data]}
        response.data = error_body(VALIDATION_MESSAGE, errors)
    elif isinstance(exc, ParseError):  # DRF's own text names the parser internals
        response.data = error_body(PARSE_ERROR_MESSAGE)
    else:
        message = data.get("detail", "") if isinstance(data, dict) else str(data)
        response.data = error_body(str(message) or "Request failed.")
    return response


# ---- schema helpers (drf-spectacular) -----------------------------------------------------------------

class LiveMeetingSerializer(serializers.Serializer):
    """The `meeting` object returned after a live Meet request: use `poll_url` to watch for the link."""

    token = serializers.CharField()
    state = serializers.CharField()
    poll_url = serializers.CharField()
    poll_after_seconds = serializers.IntegerField()
    wait_seconds = serializers.IntegerField()


class LiveFormDataSerializer(serializers.Serializer):
    """`data` of a form response. `meeting` is present only when the visitor will get a live link."""

    meeting = LiveMeetingSerializer(required=False)


def form_response(*codes):
    """Schema helper: form endpoints answer with a message and `data: null`."""
    return extend_schema(responses={code: OpenApiTypes.NONE for code in codes})
