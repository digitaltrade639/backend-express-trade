import re

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator
from django.db import models
from django.utils import timezone

from apps.catalog.models import Product
from apps.common.models import TimeStampedModel
from apps.visitors.constants import VisitorType

phone_validator = RegexValidator(
    r"^\+?[0-9][0-9 \-]{6,18}$", "Enter a valid phone / WhatsApp number (digits, optional +)."
)


class DeliveryTrackedModel(TimeStampedModel):
    """Saved first; emails are sent in the background and the outcome is recorded here
    so `retry_failed_deliveries` can finish the job after a crash or SMTP outage."""

    class Status(models.TextChoices):
        NEW = "new", "New"
        CONTACTED = "contacted", "Contacted"
        CLOSED = "closed", "Closed"

    status = models.CharField(max_length=10, choices=Status.choices, default=Status.NEW)
    notes = models.TextField(blank=True, help_text="Internal follow-up notes")
    team_notified_at = models.DateTimeField(null=True, blank=True, editable=False)
    visitor_confirmed_at = models.DateTimeField(null=True, blank=True, editable=False)
    delivery_attempts = models.PositiveSmallIntegerField(default=0, editable=False)
    last_error = models.TextField(blank=True, editable=False)

    class Meta:
        abstract = True
        ordering = ["-created_at"]

    @property
    def delivery_complete(self):
        return bool(self.team_notified_at and self.visitor_confirmed_at)


class ProductEnquiry(DeliveryTrackedModel):
    class Contact(models.TextChoices):
        CALL = "call", "Call"
        EMAIL = "email", "Email"
        GOOGLE_MEET = "google_meet", "Google Meet"

    product = models.ForeignKey(Product, null=True, on_delete=models.SET_NULL, related_name="enquiries")
    product_name = models.CharField(max_length=200, help_text="Snapshot taken at submission")
    name = models.CharField(max_length=120)
    email = models.EmailField()
    phone = models.CharField(max_length=20, validators=[phone_validator])
    preferred_contact = models.CharField(max_length=12, choices=Contact.choices, default=Contact.CALL)
    callback_at = models.DateTimeField(null=True, blank=True)
    visitor_type = models.CharField(max_length=20, choices=VisitorType.choices, blank=True)
    message = models.TextField(blank=True, max_length=2000)

    class Meta(DeliveryTrackedModel.Meta):
        verbose_name_plural = "product enquiries"

    def __str__(self):
        return f"{self.name} - {self.product_name}"

    def clean(self):
        if self.callback_at and self.callback_at < timezone.now():
            raise ValidationError({"callback_at": "Preferred callback time must be in the future."})


class ContactEnquiry(DeliveryTrackedModel):
    name = models.CharField(max_length=120)
    email = models.EmailField()
    phone = models.CharField(max_length=20, blank=True, validators=[phone_validator])
    message = models.TextField(max_length=2000)

    class Meta(DeliveryTrackedModel.Meta):
        verbose_name_plural = "contact enquiries"

    def __str__(self):
        return f"{self.name} ({self.created_at:%Y-%m-%d})"


MEET_LINK_RE = re.compile(r"^https://meet\.google\.com/(?:[a-z]{3}-[a-z]{4}-[a-z]{3}|lookup/[A-Za-z0-9]+)(?:\?[^\s]*)?$")


def validate_meet_link(value):
    if value and not MEET_LINK_RE.match(value):
        raise ValidationError(
            "Enter a Google Meet link such as https://meet.google.com/abc-defg-hij"
        )


class MeetingRequest(DeliveryTrackedModel):
    """Google Meet request from the website. No Google API is used: a staff member creates
    the Meet link in their own Google account and pastes it into `meet_link` in the admin,
    which emails it to the visitor."""

    class Type(models.TextChoices):
        SCHEDULED = "scheduled", "Scheduled"
        INSTANT = "instant", "Instant"

    class MeetingStatus(models.TextChoices):
        NEW = "new", "New"
        LINK_SHARED = "link_shared", "Link shared"
        COMPLETED = "completed", "Completed"
        CANCELLED = "cancelled", "Cancelled"

    status = models.CharField(max_length=12, choices=MeetingStatus.choices, default=MeetingStatus.NEW)
    meeting_type = models.CharField(max_length=10, choices=Type.choices)
    name = models.CharField(max_length=120)
    email = models.EmailField()
    phone = models.CharField(max_length=20, validators=[phone_validator])
    preferred_at = models.DateTimeField(null=True, blank=True, help_text="Scheduled requests only")
    visitor_type = models.CharField(max_length=20, choices=VisitorType.choices, blank=True)
    message = models.TextField(blank=True, max_length=2000, help_text="Topic / what they want to discuss")
    meet_link = models.CharField(
        max_length=200, blank=True, validators=[validate_meet_link],
        help_text="Create a meeting in your Google account and paste the link. Saving emails it to the visitor.",
    )
    link_sent_at = models.DateTimeField(null=True, blank=True, editable=False)
    link_attempts = models.PositiveSmallIntegerField(default=0, editable=False)
    link_error = models.TextField(blank=True, editable=False)

    class Meta(DeliveryTrackedModel.Meta):
        pass

    def __str__(self):
        return f"{self.get_meeting_type_display()} meeting - {self.name}"

    def clean(self):
        if self.meeting_type == self.Type.SCHEDULED and not self.preferred_at:
            raise ValidationError({"preferred_at": "A preferred date and time is required."})

    @property
    def link_pending(self):
        return bool(self.meet_link and not self.link_sent_at)

    def whatsapp_share_url(self):
        """wa.me link with the Meet link prefilled, to send it to the visitor by WhatsApp."""
        from urllib.parse import quote

        digits = re.sub(r"\D", "", self.phone)
        if len(digits) == 10:
            digits = settings.DEFAULT_COUNTRY_CODE + digits
        if not (self.meet_link and digits):
            return ""
        text = f"Hello {self.name}, here is your Express Tradecom Google Meet link: {self.meet_link}"
        return f"https://wa.me/{digits}?text={quote(text)}"
