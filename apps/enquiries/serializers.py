from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from rest_framework import serializers

from apps.catalog.models import Product

from .models import ContactEnquiry, MeetingRequest, ProductEnquiry
from .services import (
    create_meeting,  # , log_blocked_meeting, meeting_block_reason (spam rules, off for now)
)


class HoneypotMixin(serializers.Serializer):
    # Bots fill every field. `website` is hidden from humans; if it is filled we pretend success but
    # save nothing (see PublicFormView.create). A comment, not a docstring, so it stays out of the
    # public API docs, and apps.common.schema removes the field from them too.

    website = serializers.CharField(required=False, allow_blank=True, write_only=True)


class LiveProductField(serializers.SlugRelatedField):
    """A product shown on the website (not hidden, not expired). The queryset is built on each
    request: a class-level filter would freeze "today" at server start."""

    def get_queryset(self):
        return Product.objects.live()


class ProductEnquirySerializer(HoneypotMixin, serializers.ModelSerializer):
    product = LiveProductField(slug_field="slug", queryset=Product.objects.all())

    class Meta:
        model = ProductEnquiry
        fields = ["product", "name", "email", "phone", "preferred_contact", "callback_at",
                  "visitor_type", "location", "sqft", "message", "subscribe_newsletter", "website"]

    def validate_callback_at(self, value):
        if value and value < timezone.now():
            raise serializers.ValidationError("Preferred callback time must be in the future.")
        return value

    def create(self, validated_data):
        validated_data.pop("website", None)
        product = validated_data["product"]
        validated_data["product_name"] = product.name
        with transaction.atomic():  # the enquiry and its meeting are saved together or not at all
            callback_at = validated_data.get("callback_at")
            meeting_type = MeetingRequest.Type.SCHEDULED if callback_at else MeetingRequest.Type.INSTANT
            wants_meet = validated_data.get("preferred_contact") == ProductEnquiry.Contact.GOOGLE_MEET
            # Meeting spam rules, SWITCHED OFF FOR NOW (see MeetingRequestView in views.py):
            # if wants_meet:
            #     # Same per-contact rules as the meeting forms. The enquiry itself is a real lead and
            #     # is always saved; only a repeat Google Meet request is not created (no new alert).
            #     reason = meeting_block_reason(validated_data["email"], validated_data["phone"], meeting_type)
            #     if reason:
            #         log_blocked_meeting(reason, self.context.get("request"), meeting_type)
            #         wants_meet = False
            if wants_meet:
                # No time chosen -> the visitor wants to talk now: a live (watched) instant meeting.
                # A time chosen -> a scheduled meeting the team confirms later (not live).
                validated_data["meeting"] = create_meeting(
                    meeting_type=meeting_type,
                    name=validated_data["name"], email=validated_data["email"], phone=validated_data["phone"],
                    visitor_type=validated_data.get("visitor_type", ""),
                    location=validated_data.get("location", ""), sqft=validated_data.get("sqft", ""),
                    subscribe_newsletter=validated_data.get("subscribe_newsletter", False),
                    message=f"Product enquiry: {product.name}\n{validated_data.get('message', '')}",
                    preferred_at=callback_at, live=not callback_at,
                    already_notified=True,  # the enquiry's own emails cover the team and the visitor
                )
            return super().create(validated_data)


class ContactEnquirySerializer(HoneypotMixin, serializers.ModelSerializer):
    class Meta:
        model = ContactEnquiry
        fields = ["name", "email", "phone", "location", "sqft", "message", "subscribe_newsletter", "website"]

    def create(self, validated_data):
        validated_data.pop("website", None)
        return super().create(validated_data)


class MeetingRequestSerializer(HoneypotMixin, serializers.ModelSerializer):
    """`meeting_type` is fixed by the endpoint (scheduled / instant), never by the client."""

    class Meta:
        model = MeetingRequest
        fields = ["name", "email", "phone", "preferred_at", "visitor_type", "location", "sqft", "message",
                  "subscribe_newsletter", "website"]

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
        instant = self.context["meeting_type"] == MeetingRequest.Type.INSTANT
        return create_meeting(
            meeting_type=self.context["meeting_type"],
            name=validated_data["name"], email=validated_data["email"], phone=validated_data["phone"],
            visitor_type=validated_data.get("visitor_type", ""), message=validated_data.get("message", ""),
            location=validated_data.get("location", ""), sqft=validated_data.get("sqft", ""),
            subscribe_newsletter=validated_data.get("subscribe_newsletter", False),
            preferred_at=None if instant else validated_data.get("preferred_at"),
            live=instant,  # only instant requests are watched live; scheduled ones stay with the team
        )


class MeetingStatusSerializer(serializers.Serializer):
    """`data` of GET /meetings/{token}/status/."""

    state = serializers.ChoiceField(choices=["waiting", "ready", "delayed", "closed"])
    meet_link = serializers.CharField(required=False, help_text="Only when state is ready")
    elapsed_seconds = serializers.IntegerField(required=False, help_text="Only when state is waiting")
    wait_seconds = serializers.IntegerField(required=False, help_text="Only when state is waiting")
