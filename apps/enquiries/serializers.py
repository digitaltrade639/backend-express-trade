from datetime import timedelta

from django.conf import settings
from django.utils import timezone
from rest_framework import serializers

from apps.catalog.models import Product

from .models import ContactEnquiry, MeetingRequest, ProductEnquiry


class HoneypotMixin(serializers.Serializer):
    """Bots fill every field. `website` is hidden from humans; if it is filled we pretend
    success but save nothing (see HoneypotCreateMixin)."""

    website = serializers.CharField(required=False, allow_blank=True, write_only=True)


class ProductEnquirySerializer(HoneypotMixin, serializers.ModelSerializer):
    product = serializers.SlugRelatedField(
        slug_field="slug", queryset=Product.objects.filter(is_published=True)
    )

    class Meta:
        model = ProductEnquiry
        fields = ["product", "name", "email", "phone", "preferred_contact", "callback_at",
                  "visitor_type", "message", "website"]

    def validate_callback_at(self, value):
        if value and value < timezone.now():
            raise serializers.ValidationError("Preferred callback time must be in the future.")
        return value

    def create(self, validated_data):
        validated_data.pop("website", None)
        validated_data["product_name"] = validated_data["product"].name
        return super().create(validated_data)


class ContactEnquirySerializer(HoneypotMixin, serializers.ModelSerializer):
    class Meta:
        model = ContactEnquiry
        fields = ["name", "email", "phone", "message", "website"]

    def create(self, validated_data):
        validated_data.pop("website", None)
        return super().create(validated_data)


class MeetingRequestSerializer(HoneypotMixin, serializers.ModelSerializer):
    """`meeting_type` is fixed by the endpoint (scheduled / instant), never by the client."""

    class Meta:
        model = MeetingRequest
        fields = ["name", "email", "phone", "preferred_at", "visitor_type", "message", "website"]

    def validate_preferred_at(self, value):
        now = timezone.now()
        if value and value < now:
            raise serializers.ValidationError("Preferred time must be in the future.")
        if value and value > now + timedelta(days=settings.MEETING_MAX_DAYS_AHEAD):
            raise serializers.ValidationError(
                f"Please choose a date within the next {settings.MEETING_MAX_DAYS_AHEAD} days.")
        return value

    def validate(self, attrs):
        if self.context["meeting_type"] == MeetingRequest.Type.SCHEDULED and not attrs.get("preferred_at"):
            raise serializers.ValidationError({"preferred_at": "This field is required."})
        return attrs

    def create(self, validated_data):
        validated_data.pop("website", None)
        validated_data["meeting_type"] = self.context["meeting_type"]
        if validated_data["meeting_type"] == MeetingRequest.Type.INSTANT:
            validated_data["preferred_at"] = None
        return super().create(validated_data)
