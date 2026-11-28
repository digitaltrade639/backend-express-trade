from django.utils import timezone
from rest_framework import serializers

from apps.catalog.models import Product

from .models import ContactEnquiry, ProductEnquiry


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
