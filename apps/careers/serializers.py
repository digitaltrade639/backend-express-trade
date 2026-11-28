from rest_framework import serializers

from apps.enquiries.serializers import HoneypotMixin

from .models import CareerApplication


class CareerApplicationSerializer(HoneypotMixin, serializers.ModelSerializer):
    class Meta:
        model = CareerApplication
        fields = ["name", "email", "phone", "message", "resume", "website"]

    def create(self, validated_data):
        validated_data.pop("website", None)
        return super().create(validated_data)
