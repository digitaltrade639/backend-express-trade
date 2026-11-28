from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from .constants import VisitorType


@api_view(["GET"])
@permission_classes([AllowAny])
def visitor_types(request):
    return Response([{"value": v, "label": label} for v, label in VisitorType.choices])
