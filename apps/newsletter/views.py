from django.db import transaction
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.common.api import DetailSerializer, PublicAPIMixin, log_honeypot
from apps.common.background import run_in_background

from .models import Subscriber
from .serializers import SubscribeSerializer
from .services import request_subscription, send_confirmation

SUBSCRIBE_MESSAGE = {
    "detail": "Thank you. If this address can be subscribed, we have sent a confirmation email. "
              "Please click the link in it to finish."
}


class SubscribeView(PublicAPIMixin, APIView):
    """Same response whether or not the address is new, so it cannot be used to probe the list."""

    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "forms"

    @extend_schema(request=SubscribeSerializer, responses={202: DetailSerializer})
    def post(self, request):
        serializer = SubscribeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        if serializer.validated_data.get("website"):  # honeypot
            log_honeypot(request)
            return Response(SUBSCRIBE_MESSAGE, status=status.HTTP_202_ACCEPTED)
        with transaction.atomic():
            sub = request_subscription(serializer.validated_data["email"])
            if sub:
                run_in_background(send_confirmation, sub.pk)
        return Response(SUBSCRIBE_MESSAGE, status=status.HTTP_202_ACCEPTED)


def _find(token):
    return Subscriber.objects.filter(token=token).first()


class ConfirmView(PublicAPIMixin, APIView):
    """POST only: email scanners pre-fetch GET links and would confirm on the user's behalf."""

    @extend_schema(request=None, responses={200: DetailSerializer, 404: DetailSerializer})
    def post(self, request, token):
        sub = _find(token)
        if sub is None or sub.unsubscribed_at:
            return Response({"detail": "This link is invalid or has expired."}, status=404)
        if not sub.is_active:
            sub.confirm()
        return Response({"detail": "Your subscription is confirmed. Thank you!"})


class UnsubscribeView(PublicAPIMixin, APIView):
    """POST only (also the RFC 8058 one-click endpoint). Idempotent."""

    @extend_schema(request=None, responses={200: DetailSerializer, 404: DetailSerializer})
    def post(self, request, token):
        sub = _find(token)
        if sub is None:
            return Response({"detail": "This link is invalid or has expired."}, status=404)
        if not sub.unsubscribed_at:
            sub.unsubscribe()
        return Response({"detail": "You have been unsubscribed and will no longer receive our emails."})
