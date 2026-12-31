import re

from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_view
from rest_framework import status
from rest_framework.exceptions import NotFound

# from rest_framework.exceptions import Throttled  # meeting spam rules, switched off for now (see MeetingRequestView)
from rest_framework.generics import CreateAPIView
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.common.api import (
    LiveFormDataSerializer,
    PublicAPIMixin,
    api_response,
    form_response,
    log_honeypot,
)
from apps.common.background import run_in_background

from .delivery import deliver
from .models import MeetingRequest
from .serializers import (
    ContactEnquirySerializer,
    MeetingRequestSerializer,
    MeetingStatusSerializer,
    ProductEnquirySerializer,
)
from .services import (  # DUPLICATE_MESSAGE, LIMIT_MESSAGE, log_blocked_meeting, meeting_block_reason: spam rules, off
    STATE_MESSAGES,
    fake_meeting_payload,
    live_status,
    meeting_payload,
)

TOKEN_SHAPE = re.compile(r"^[A-Za-z0-9_-]{43}$")  # secrets.token_urlsafe(32)

THANKS = "Thank you. Your enquiry has been received and our team will get back to you."


class BurstRateThrottle(ScopedRateThrottle):
    """A second, short-window limit next to the view's main one (scope from `throttle_burst_scope`)."""

    scope_attr = "throttle_burst_scope"


class PublicFormView(PublicAPIMixin, CreateAPIView):
    """Anonymous form endpoint: throttled, honeypot-protected, saves then emails in the background."""

    throttle_scope = "forms"
    throttle_classes = [ScopedRateThrottle]
    success_message = THANKS

    def build_response(self, obj):
        """The 201 body for a saved submission. Live views add a `meeting` object here."""
        return api_response(self.success_message, status=status.HTTP_201_CREATED)

    def honeypot_response(self, validated_data):
        """Bots get the same shape as a real submission, but nothing is saved."""
        return api_response(self.success_message, status=status.HTTP_201_CREATED)

    def check_allowed(self, validated_data):
        """Last check before saving; raise an API error to refuse the submission."""

    @form_response(201)
    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        if serializer.validated_data.get("website"):  # honeypot tripped: fake success
            log_honeypot(request)
            return self.honeypot_response(serializer.validated_data)
        self.check_allowed(serializer.validated_data)
        obj = serializer.save()
        run_in_background(deliver, type(obj), obj.pk)
        if getattr(obj, "subscribe_newsletter", False):
            _subscribe(obj)
        return self.build_response(obj)


NEWSLETTER_SOURCES = {"ProductEnquiry": "product enquiry", "ContactEnquiry": "contact form",
                      "MeetingRequest": "meeting request"}


def _subscribe(obj):
    """The visitor ticked "Send me product news": add them to the newsletter (see
    apps.newsletter.services.subscribe_from_form) and send the welcome email after saving."""
    from apps.newsletter.services import send_confirmed_emails, subscribe_from_form

    sub = subscribe_from_form(obj.email, NEWSLETTER_SOURCES.get(type(obj).__name__, "enquiry"))
    if sub:
        run_in_background(send_confirmed_emails, sub.pk)


def _with_meeting(message, payload):
    return api_response(message, {"meeting": payload}, status=status.HTTP_201_CREATED)


@extend_schema_view(post=extend_schema(responses={201: LiveFormDataSerializer}))
class ProductEnquiryView(PublicFormView):
    serializer_class = ProductEnquirySerializer

    @staticmethod
    def _wants_live_meet(data):
        return data.get("preferred_contact") == "google_meet" and not data.get("callback_at")

    def build_response(self, obj):
        if obj.meeting_id and obj.meeting.is_live:  # Google Meet chosen, no time -> watch for the link
            return _with_meeting(self.success_message, meeting_payload(obj.meeting))
        return super().build_response(obj)

    def honeypot_response(self, data):
        if self._wants_live_meet(data):
            return _with_meeting(self.success_message, fake_meeting_payload())
        return super().honeypot_response(data)


@extend_schema_view(post=form_response(201))
class ContactEnquiryView(PublicFormView):
    serializer_class = ContactEnquirySerializer


class MeetingRequestView(PublicFormView):
    serializer_class = MeetingRequestSerializer
    meeting_type = None

    # ---- Meeting spam rules: SWITCHED OFF FOR NOW --------------------------------------------
    # Uncomment the lines below (and the imports at the top, and the block in
    # ProductEnquirySerializer.create) to turn them back on. While off, meeting requests use the
    # same per-IP "forms" limit and honeypot as every other public form.
    #   - per IP: a burst limit (THROTTLE_MEETINGS_BURST, 2/min) and an hourly one (THROTTLE_MEETINGS, 6/hour)
    #   - per visitor (email or phone): no second open request of the same kind within
    #     MEETING_DUPLICATE_HOURS (24), at most MEETING_MAX_PER_CONTACT_PER_DAY (5) a day
    # throttle_scope = "meetings"
    # throttle_burst_scope = "meetings_burst"
    # throttle_classes = [ScopedRateThrottle, BurstRateThrottle]
    #
    # def check_allowed(self, data):
    #     reason = meeting_block_reason(data["email"], data["phone"], self.meeting_type)
    #     if reason:
    #         log_blocked_meeting(reason, self.request, self.meeting_type)
    #         raise Throttled(detail=DUPLICATE_MESSAGE if reason == "duplicate" else LIMIT_MESSAGE)

    def get_serializer_context(self):
        return {**super().get_serializer_context(), "meeting_type": self.meeting_type}


@extend_schema_view(post=form_response(201))
class ScheduledMeetingView(MeetingRequestView):
    meeting_type = MeetingRequest.Type.SCHEDULED
    success_message = ("Thank you. We have received your meeting request and will "
                       "send the Google Meet link by email or WhatsApp.")


@extend_schema_view(post=extend_schema(responses={201: LiveFormDataSerializer}))
class InstantMeetingView(MeetingRequestView):
    meeting_type = MeetingRequest.Type.INSTANT
    success_message = ("Thank you. Our team has been notified and will send you a "
                       "Google Meet link shortly.")

    def build_response(self, obj):
        return _with_meeting(self.success_message, meeting_payload(obj))

    def honeypot_response(self, data):
        return _with_meeting(self.success_message, fake_meeting_payload())


class MeetingStatusView(PublicAPIMixin, APIView):
    """The visitor's page polls this while waiting for staff to provide the Meet link.

    Answers by token only (unguessable, issued when the live request was created). Never returns
    personal data, and is never cached: the answer changes the moment staff paste the link."""

    cache_public = False
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "meeting_status"

    @extend_schema(
        parameters=[OpenApiParameter("token", str, OpenApiParameter.PATH)],
        responses={200: MeetingStatusSerializer},
    )
    def get(self, request, token):
        if not TOKEN_SHAPE.match(token):  # wrong shape: no need to ask the database
            raise NotFound()
        meeting = MeetingRequest.objects.filter(public_token=token).only("status", "meet_link", "created_at").first()
        if meeting is None:  # unknown, or a scheduled meeting (no token): all look identical
            raise NotFound()
        data = live_status(meeting)
        return api_response(STATE_MESSAGES[data["state"]], data)
