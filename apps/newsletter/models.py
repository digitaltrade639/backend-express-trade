import secrets

from django.db import models
from django.utils import timezone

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
        help_text="Optional. Adds a 'View product' button that opens this product's page on the website.",
    )
    subject = models.CharField(max_length=150)
    body = models.TextField(
        help_text="The email message. An unsubscribe link and your address are added automatically.",
    )
    ready_to_send = models.BooleanField(
        default=True, help_text="Untick to hold a campaign back from sending."
    )
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT)
    started_at = models.DateTimeField(null=True, blank=True, editable=False)
    finished_at = models.DateTimeField(null=True, blank=True, editable=False)

    class Meta:
        ordering = ["-created_at"]
        # Shown as "Newsletters" in the admin; the model, table and URLs keep the name "campaign".
        verbose_name, verbose_name_plural = "newsletter", "newsletters"

    def __str__(self):
        return self.subject or f"Newsletter {self.pk}"

    @property
    def product_url(self):
        """The product's page on the website (/products/<category>/<product>), or "" without a product."""
        from django.conf import settings

        product = self.product
        if product is None or not product.category_id:
            return ""
        return f"{settings.FRONTEND_URL}/products/{product.category.slug}/{product.slug}"

    def save(self, *args, **kwargs):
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
