import secrets

from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone
from django.utils.html import format_html

from apps.catalog.models import Product
from apps.common.html import clean_html
from apps.common.models import TimeStampedModel


def new_token():
    return secrets.token_urlsafe(32)


class SubscriberQuerySet(models.QuerySet):
    def active(self):
        return self.filter(confirmed_at__isnull=False, unsubscribed_at__isnull=True)


class Subscriber(TimeStampedModel):
    """Double opt-in: a subscriber is only mailed once they confirm via the emailed link."""

    email = models.EmailField(unique=True)
    token = models.CharField(max_length=64, unique=True, default=new_token, editable=False)
    consent_at = models.DateTimeField(null=True, blank=True, help_text="When they asked to subscribe")
    consent_source = models.CharField(max_length=30, default="website")
    confirmed_at = models.DateTimeField(null=True, blank=True)
    unsubscribed_at = models.DateTimeField(null=True, blank=True)
    confirmation_requested_at = models.DateTimeField(
        null=True, blank=True, editable=False,
        help_text="When we last queued a confirmation email (set before sending, so quick repeats are ignored)")
    confirmation_sent_at = models.DateTimeField(null=True, blank=True, editable=False)
    confirmation_attempts = models.PositiveSmallIntegerField(default=0, editable=False)
    last_error = models.TextField(blank=True, editable=False)
    # After a subscriber confirms: a welcome email to them and an alert to the team. Only set by
    # confirm(), so imported subscribers (and ones confirmed before this existed) are never mailed.
    welcome_requested_at = models.DateTimeField(null=True, blank=True, editable=False)
    welcome_sent_at = models.DateTimeField(null=True, blank=True, editable=False)
    team_notified_at = models.DateTimeField(null=True, blank=True, editable=False)
    welcome_attempts = models.PositiveSmallIntegerField(default=0, editable=False)

    objects = SubscriberQuerySet.as_manager()

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.email

    def save(self, *args, **kwargs):
        self.email = self.email.strip().lower()
        super().save(*args, **kwargs)

    @property
    def is_active(self):
        return bool(self.confirmed_at and not self.unsubscribed_at)

    @property
    def status(self):
        if self.unsubscribed_at:
            return "unsubscribed"
        return "active" if self.confirmed_at else "pending"

    @property
    def welcome_pending(self):
        return bool(self.welcome_requested_at and not (self.welcome_sent_at and self.team_notified_at))

    def confirm(self):
        self.confirmed_at = self.welcome_requested_at = timezone.now()
        self.save(update_fields=["confirmed_at", "welcome_requested_at", "updated_at"])

    def unsubscribe(self):
        self.unsubscribed_at = timezone.now()
        self.save(update_fields=["unsubscribed_at", "updated_at"])

    def restart_subscription(self):
        """Re-subscribing after an unsubscribe: needs a fresh confirmation and invalidates old links."""
        self.unsubscribed_at = None
        self.confirmed_at = None
        self.token = new_token()
        self.confirmation_requested_at = None
        self.confirmation_sent_at = None
        self.confirmation_attempts = 0
        self.last_error = ""
        self.welcome_requested_at = self.welcome_sent_at = self.team_notified_at = None
        self.welcome_attempts = 0


class Campaign(TimeStampedModel):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        SENDING = "sending", "Sending"
        SENT = "sent", "Sent"
        CANCELLED = "cancelled", "Cancelled"

    product = models.ForeignKey(
        Product, null=True, blank=True, on_delete=models.SET_NULL, related_name="campaigns",
        help_text="Announce a product. Leave subject and message blank to auto-fill them.",
    )
    subject = models.CharField(max_length=150, blank=True)
    body = models.TextField(
        blank=True,
        help_text="The email message. An unsubscribe link and your address are added automatically.",
    )
    ready_to_send = models.BooleanField(
        default=False, help_text="Tick once you have reviewed the text and sent yourself a test."
    )
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT)
    started_at = models.DateTimeField(null=True, blank=True, editable=False)
    finished_at = models.DateTimeField(null=True, blank=True, editable=False)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.subject or f"Campaign {self.pk}"

    def fill_defaults(self):
        from django.conf import settings

        if self.product_id:
            if not self.subject:
                self.subject = f"New product: {self.product.name}"
            if not self.body:
                url = f"{settings.FRONTEND_URL}/products/{self.product.slug}"
                html = format_html("<p>We have added a new product: <strong>{}</strong></p>", self.product.name)
                if self.product.short_description:
                    html += format_html("<p>{}</p>", self.product.short_description)
                self.body = html + format_html('<p><a href="{}">View details and enquire</a></p>', url)

    def clean(self):
        self.fill_defaults()
        if not self.subject or not self.body:
            raise ValidationError("Choose a product, or write a subject and a message.")

    def save(self, *args, **kwargs):
        if self.status == self.Status.DRAFT:
            self.fill_defaults()
        self.body = clean_html(self.body)
        super().save(*args, **kwargs)


class CampaignDelivery(models.Model):
    """One row per recipient, created when the campaign starts. Makes sending resumable and
    prevents duplicates if the process crashes or cron overlaps with the sending thread."""

    campaign = models.ForeignKey(Campaign, on_delete=models.CASCADE, related_name="deliveries")
    subscriber = models.ForeignKey(Subscriber, on_delete=models.CASCADE, related_name="deliveries")
    sent_at = models.DateTimeField(null=True, blank=True)
    claimed_at = models.DateTimeField(null=True, blank=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    skipped = models.BooleanField(default=False)
    error = models.TextField(blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["campaign", "subscriber"], name="uniq_delivery_per_subscriber")
        ]
        indexes = [models.Index(fields=["campaign", "sent_at", "skipped"])]

    def __str__(self):
        return f"{self.campaign_id} -> {self.subscriber_id}"
