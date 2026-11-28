from rest_framework import serializers

from apps.enquiries.serializers import HoneypotMixin


class SubscribeSerializer(HoneypotMixin, serializers.Serializer):
    email = serializers.EmailField(max_length=254)
    consent = serializers.BooleanField()

    def validate_consent(self, value):
        if value is not True:
            raise serializers.ValidationError("Please agree to receive product news by email.")
        return value
