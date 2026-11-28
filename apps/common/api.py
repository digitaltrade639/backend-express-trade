import logging

from django.conf import settings
from django.utils.cache import patch_cache_control
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.permissions import AllowAny

logger = logging.getLogger(__name__)


def log_honeypot(request):
    """A bot (or a tester who filled the hidden `website` field) was ignored. The response looks exactly
    like a success on purpose, so leave a clear trace in the server log for whoever wonders why
    nothing was saved. (No personal data is logged.)"""
    logger.warning("Spam trap triggered on %s %s: the hidden 'website' field was filled in, so the "
                   "submission was ignored and nothing was saved.", request.method, request.path)


class DetailSerializer(serializers.Serializer):
    detail = serializers.CharField()


class PublicAPIMixin:
    """Every public endpoint must opt in to this. The project default is deny-by-default
    (no authentication, IsAdminUser), so a view that forgets it is closed, not open.

    - no authentication: the public API never reads session cookies, so a logged-in staff
      member browsing the site does not hit CSRF failures and cookies cannot be abused.
    - successful reads are cacheable for a short time; everything else is never cached.
    """

    authentication_classes = []
    permission_classes = [AllowAny]
    cache_public = True  # views whose answer changes by the second (e.g. live status) set this to False

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        if self.cache_public and request.method in ("GET", "HEAD") and response.status_code == 200:
            patch_cache_control(response, public=True, max_age=settings.PUBLIC_CACHE_SECONDS)
        else:
            patch_cache_control(response, no_store=True)
        return response


def detail_response(*codes):
    """Schema helper: endpoints that reply {"detail": "..."}."""
    return extend_schema(responses={code: DetailSerializer for code in codes})
