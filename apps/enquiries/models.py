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
