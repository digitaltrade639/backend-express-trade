from rest_framework.parsers import FormParser, MultiPartParser

from apps.enquiries.views import PublicFormView

from .serializers import CareerApplicationSerializer


class CareerApplyView(PublicFormView):
    serializer_class = CareerApplicationSerializer
    parser_classes = [MultiPartParser, FormParser]
    success_message = {"detail": "Thank you. Your application has been received."}
