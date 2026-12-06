from drf_spectacular.utils import extend_schema_view
from rest_framework import viewsets
from rest_framework.parsers import MultiPartParser

from apps.common.api import PublicAPIMixin, form_response
from apps.enquiries.views import PublicFormView

from .models import JobOpening
from .serializers import CareerApplicationSerializer, JobOpeningSerializer


class JobOpeningViewSet(PublicAPIMixin, viewsets.ReadOnlyModelViewSet):
    resource_name, resource_name_plural = "Job opening", "Job openings"
    serializer_class = JobOpeningSerializer
    lookup_field = "slug"
    pagination_class = None

    def get_queryset(self):
        return JobOpening.objects.filter(is_active=True)


@extend_schema_view(post=form_response(201))
class CareerApplyView(PublicFormView):
    serializer_class = CareerApplicationSerializer
    throttle_scope = "careers"  # stricter than the shared "forms" scope: uploads + email
    parser_classes = [MultiPartParser]  # a file cannot travel in JSON or a url-encoded form
    success_message = "Thank you. Your application has been received."
