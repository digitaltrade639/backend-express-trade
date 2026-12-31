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


def location_field():
    """Optional on every enquiry form: product enquiry, contact form and meeting requests."""
    return models.CharField(max_length=250, blank=True, help_text="Where the visitor needs the product")


def sqft_field():
    return models.CharField("Area (sq ft)", max_length=250, blank=True, help_text="Area of the site, as typed")


def newsletter_field():
    """The visitor's tick on "Send me product news": their consent, kept with the submission."""
    return models.BooleanField("Newsletter", default=False,
                               help_text="Ticked 'Send me product news' on the form (added as a subscriber)")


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
    location = location_field()
    sqft = sqft_field()
    subscribe_newsletter = newsletter_field()
    message = models.TextField(blank=True, max_length=2000)
    meeting = models.OneToOneField(
        "MeetingRequest", null=True, blank=True, editable=False, on_delete=models.SET_NULL,
        related_name="product_enquiry",
        help_text="The Google Meet request created from this enquiry (when Google Meet was chosen)",
    )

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
    location = location_field()
    sqft = sqft_field()
    subscribe_newsletter = newsletter_field()
    message = models.TextField(blank=True, max_length=2000, help_text='"How can we help?" (optional)')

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
    location = location_field()
    sqft = sqft_field()
    subscribe_newsletter = newsletter_field()
    message = models.TextField(blank=True, max_length=2000, help_text="Topic / what they want to discuss")
    meet_link = models.CharField(
        max_length=200, blank=True, validators=[validate_meet_link],
        help_text="Create a meeting in your Google account and paste the link. Saving emails it to the visitor.",
    )
    link_sent_at = models.DateTimeField(null=True, blank=True, editable=False)
    link_attempts = models.PositiveSmallIntegerField(default=0, editable=False)
    link_error = models.TextField(blank=True, editable=False)
    assigned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, editable=False, on_delete=models.SET_NULL,
        related_name="claimed_meetings",
        help_text="The staff member handling this request (claimed on the Meeting desk, or by pasting the link)",
    )
    assigned_at = models.DateTimeField(null=True, blank=True, editable=False)
    public_token = models.CharField(
        max_length=43, null=True, blank=True, unique=True, editable=False,
        help_text="Unguessable id the visitor's page uses to watch for the link. Only live meetings "
                  "have one; scheduled meetings and older rows stay empty (NULL).",
    )

    class Meta(DeliveryTrackedModel.Meta):
        pass

    def __str__(self):
        return f"{self.get_meeting_type_display()} meeting - {self.name}"

    def clean(self):
        if self.meeting_type == self.Type.SCHEDULED and not self.preferred_at:
            raise ValidationError({"preferred_at": "A preferred date and time is required."})

    # How a meeting's progress moves the product enquiry it came from (forward only). A cancelled
    # meeting says nothing about the enquiry (the visitor may still want a quote), so it is not mapped.
    ENQUIRY_STATUS_FOR_MEETING = {
        MeetingStatus.LINK_SHARED: DeliveryTrackedModel.Status.CONTACTED,
        MeetingStatus.COMPLETED: DeliveryTrackedModel.Status.CLOSED,
    }
    ENQUIRY_STATUS_ORDER = (DeliveryTrackedModel.Status.NEW, DeliveryTrackedModel.Status.CONTACTED,
                            DeliveryTrackedModel.Status.CLOSED)

    def sync_enquiry_status(self):
        """Move the linked product enquiry forward to match this meeting. Never moves it backwards
        (staff may have set it by hand), and uses update() so notes and other edits are untouched.
        Returns True if the enquiry changed."""
        target = self.ENQUIRY_STATUS_FOR_MEETING.get(self.status)
        if target is None:
            return False
        try:
            enquiry = self.product_enquiry
        except ProductEnquiry.DoesNotExist:  # not every meeting comes from an enquiry
            return False
        order = self.ENQUIRY_STATUS_ORDER
        if order.index(enquiry.status) >= order.index(target):
            return False
        changed = ProductEnquiry.objects.filter(pk=enquiry.pk, status=enquiry.status).update(
            status=target, updated_at=timezone.now())
        return bool(changed)

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        fields = kwargs.get("update_fields")
        if fields is None or "status" in fields:  # e.g. claiming a request does not touch the enquiry
            self.sync_enquiry_status()

    @property
    def is_live(self):
        """The visitor is watching this meeting live (it was issued a token)."""
        return bool(self.public_token)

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
