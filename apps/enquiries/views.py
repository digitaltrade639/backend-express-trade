from rest_framework import status
from rest_framework.generics import CreateAPIView
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle

from apps.common.background import run_in_background

from .delivery import deliver
from .serializers import ContactEnquirySerializer, ProductEnquirySerializer

THANKS = {"detail": "Thank you. Your enquiry has been received and our team will get back to you."}


class PublicFormView(CreateAPIView):
    """Anonymous form endpoint: throttled, honeypot-protected, saves then emails in the background."""

    throttle_scope = "forms"
    throttle_classes = [ScopedRateThrottle]
    success_message = THANKS

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        if serializer.validated_data.get("website"):  # honeypot tripped: fake success
            return Response(self.success_message, status=status.HTTP_201_CREATED)
        obj = serializer.save()
        run_in_background(deliver, type(obj), obj.pk)
        return Response(self.success_message, status=status.HTTP_201_CREATED)


class ProductEnquiryView(PublicFormView):
    serializer_class = ProductEnquirySerializer


class ContactEnquiryView(PublicFormView):
    serializer_class = ContactEnquirySerializer
