from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.common.files import RESUME_TYPES_TEXT, validate_resume
from apps.enquiries.serializers import HoneypotMixin

from .models import CareerApplication


@extend_schema_field(OpenApiTypes.BINARY)
class ResumeField(serializers.FileField):
    """The uploaded resume. Shown in the API docs as a file to choose (multipart/form-data)."""


class CareerApplicationSerializer(HoneypotMixin, serializers.ModelSerializer):
    resume = ResumeField(
        max_length=100,  # the file *name*
        validators=[validate_resume],
        help_text=f"{RESUME_TYPES_TEXT}, up to 5 MB. The file's content must match its type.",
    )

    class Meta:
        model = CareerApplication
        fields = ["name", "email", "phone", "message", "resume", "website"]

    def create(self, validated_data):
        validated_data.pop("website", None)
        return super().create(validated_data)
