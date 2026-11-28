from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.common.api import PublicAPIMixin

from .constants import VisitorType


class VisitorTypesView(PublicAPIMixin, APIView):
    read_message = "Visitor types retrieved."
    @extend_schema(responses=inline_serializer(
        "VisitorTypeOption",
        {"value": serializers.CharField(), "label": serializers.CharField()}, many=True))
    def get(self, request):
        return Response([{"value": v, "label": label} for v, label in VisitorType.choices])
