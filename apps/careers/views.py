from drf_spectacular.utils import extend_schema_view
from rest_framework.parsers import MultiPartParser

from apps.common.api import form_response
from apps.enquiries.views import PublicFormView

from .serializers import CareerApplicationSerializer


@extend_schema_view(post=form_response(201))
class CareerApplyView(PublicFormView):
    serializer_class = CareerApplicationSerializer
    parser_classes = [MultiPartParser]  # a file cannot travel in JSON or a url-encoded form
    success_message = "Thank you. Your application has been received."
