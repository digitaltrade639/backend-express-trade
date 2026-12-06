from datetime import timedelta

from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.common.files import RESUME_TYPES_TEXT, validate_resume
from apps.enquiries.serializers import HoneypotMixin

from .models import CareerApplication, JobOpening

DUPLICATE_WINDOW_HOURS = 24


@extend_schema_field(OpenApiTypes.BINARY)
class ResumeField(serializers.FileField):
    """The uploaded resume. Shown in the API docs as a file to choose (multipart/form-data)."""


class JobOpeningSerializer(serializers.ModelSerializer):
    class Meta:
        model = JobOpening
        fields = ["title", "slug", "location", "employment_type", "description", "created_at"]


class CareerApplicationSerializer(HoneypotMixin, serializers.ModelSerializer):
    job = serializers.SlugRelatedField(
        slug_field="slug",
        queryset=JobOpening.objects.filter(is_active=True),
        required=False,
        allow_null=True,
        help_text="Slug of the job opening applied for. Leave out for a general application.",
    )
    resume = ResumeField(
        max_length=100,  # the file *name*
        validators=[validate_resume],
        help_text=f"{RESUME_TYPES_TEXT}, up to 5 MB. The file's content must match its type.",
    )

    class Meta:
        model = CareerApplication
        fields = ["name", "email", "phone", "message", "resume", "job", "website"]

    def validate(self, attrs):
        # The same person cannot re-apply for the same role within a day (stops resubmit floods
        # that would otherwise fill the disk and the HR inbox).
        since = timezone.now() - timedelta(hours=DUPLICATE_WINDOW_HOURS)
        if CareerApplication.objects.filter(
            email__iexact=attrs["email"], job=attrs.get("job"), created_at__gte=since
        ).exists():
            raise serializers.ValidationError("You have already applied recently. We will be in touch.")
        return attrs

    def create(self, validated_data):
        validated_data.pop("website", None)
        return super().create(validated_data)
