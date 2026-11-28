import logging
import time
from datetime import timedelta

from django.conf import settings
from django.core.mail import EmailMessage
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from django.utils.module_loading import import_string

from apps.common.email import clean_header, send_email
from apps.content.models import SiteSetting

from .models import Campaign, CampaignDelivery, Subscriber

logger = logging.getLogger(__name__)

CONFIRMATION_COOLDOWN = timedelta(minutes=10)  # stops the form being used to spam an address
CLAIM_TIMEOUT = timedelta(minutes=15)


def get_backend():
    return import_string(settings.NEWSLETTER_BACKEND)()


def confirm_url(sub):
    return f"{settings.FRONTEND_URL}/newsletter/confirm/{sub.token}"


def unsubscribe_page_url(sub):
    return f"{settings.FRONTEND_URL}/newsletter/unsubscribe/{sub.token}"


def unsubscribe_api_url(sub):
    return f"{settings.API_BASE_URL}/api/v1/newsletter/unsubscribe/{sub.token}/"


# ---- subscribing -------------------------------------------------------------------------

def request_subscription(email, source="website"):
    """Create or restart a subscription. Returns the subscriber if a confirmation email should
    be sent now, else None. Callers must give the same response either way (no enumeration)."""
    email = email.strip().lower()
    sub, _ = Subscriber.objects.get_or_create(email=email, defaults={"consent_source": source})
    if sub.is_active:
        return None
    if sub.unsubscribed_at:
        sub.restart_subscription()
    recently = sub.confirmation_sent_at and timezone.now() - sub.confirmation_sent_at < CONFIRMATION_COOLDOWN
    sub.consent_at = timezone.now()
    sub.consent_source = source
    if not recently:
        sub.confirmation_sent_at = None  # allow send_confirmation to send a fresh email
    sub.save()
    return None if recently else sub


def send_confirmation(pk):
    """Idempotent: sends the double opt-in email once; failures are recorded for the retry job."""
    sub = Subscriber.objects.filter(pk=pk).first()
    if sub is None or sub.is_active or sub.unsubscribed_at or sub.confirmation_sent_at:
        return
    body = (
        "Hello,\n\nPlease confirm that you want to receive product news from Express Tradecom:\n\n"
        f"{confirm_url(sub)}\n\nIf you did not ask for this, ignore this email and you will "
        "not be subscribed.\n\nRegards,\nExpress Tradecom"
    )
    try:
        send_email("Express Tradecom: please confirm your subscription", body, [sub.email])
    except Exception as exc:
        logger.exception("Confirmation email failed for subscriber %s", pk)
        Subscriber.objects.filter(pk=pk).update(
            confirmation_attempts=sub.confirmation_attempts + 1, last_error=str(exc)[:1000])
        return
    Subscriber.objects.filter(pk=pk).update(confirmation_sent_at=timezone.now(), last_error="")


# ---- campaigns ---------------------------------------------------------------------------

def build_message(campaign, subscriber, *, test=False):
    footer = ["", "--", "You are receiving this because you subscribed to Express Tradecom product news."]
    address = SiteSetting.load().address.strip()
    if address:
        footer.append(" ".join(address.split()))
    footer.append(f"Unsubscribe: {unsubscribe_page_url(subscriber)}")
    subject = clean_header(("[TEST] " if test else "") + campaign.subject)
    return EmailMessage(
        subject=subject,
        body=campaign.body + "\n" + "\n".join(footer),
        from_email=settings.DEFAULT_FROM_EMAIL,
        to=[subscriber.email],
        headers={
            "List-Unsubscribe": f"<{unsubscribe_api_url(subscriber)}>",
            "List-Unsubscribe-Post": "List-Unsubscribe=One-Click",
        },
    )


def send_test(campaign, email):
    dummy = Subscriber(email=email, token="test-token")
    backend = get_backend()
    backend.open()
    try:
        error = backend.send(build_message(campaign, dummy, test=True))
    finally:
        backend.close()
    return error


def check_can_start(campaign):
    """Return an error string if the campaign must not be sent yet, else None."""
    if campaign.status != Campaign.Status.DRAFT:
        return f"already {campaign.get_status_display().lower()}"
    if not campaign.ready_to_send:
        return "not marked ready to send"
    if not campaign.subject or not campaign.body:
        return "subject or message is empty"
    if campaign.product_id and not campaign.product.is_published:
        return "its product is not published"
    if not Subscriber.objects.active().exists():
        return "there are no confirmed subscribers"
    return None


@transaction.atomic
def start_campaign(campaign):
    """Snapshot the current active subscribers and switch to SENDING. Returns recipient count."""
    campaign = Campaign.objects.select_for_update().get(pk=campaign.pk)
    error = check_can_start(campaign)
    if error:
        raise ValueError(error)
    CampaignDelivery.objects.bulk_create(
        [CampaignDelivery(campaign=campaign, subscriber=s) for s in Subscriber.objects.active()],
        ignore_conflicts=True,
    )
    campaign.status = Campaign.Status.SENDING
    campaign.started_at = timezone.now()
    campaign.save(update_fields=["status", "started_at", "updated_at"])
    return campaign.deliveries.count()


def _pending(campaign):
    return campaign.deliveries.filter(
        sent_at__isnull=True, skipped=False, attempts__lt=settings.DELIVERY_MAX_ATTEMPTS)


def process_campaign(campaign_id, limit=None):
    """Send up to `limit` pending emails. Safe to run concurrently (rows are claimed atomically)
    and to re-run after a crash. Marks the campaign SENT once nothing is left to send."""
    campaign = Campaign.objects.filter(pk=campaign_id, status=Campaign.Status.SENDING).first()
    if campaign is None:
        return 0
    limit = settings.NEWSLETTER_MAX_PER_RUN if limit is None else limit
    stale = timezone.now() - CLAIM_TIMEOUT
    backend, opened, handled = get_backend(), False, 0
    try:
        for delivery in _pending(campaign).select_related("subscriber"):
            if handled >= limit:
                break
            claimed = CampaignDelivery.objects.filter(
                pk=delivery.pk, sent_at__isnull=True
            ).filter(Q(claimed_at__isnull=True) | Q(claimed_at__lt=stale)).update(claimed_at=timezone.now())
            if not claimed:
                continue  # another worker has it
            sub = delivery.subscriber
            if not sub.is_active:  # unsubscribed since the campaign started
                CampaignDelivery.objects.filter(pk=delivery.pk).update(
                    skipped=True, error="unsubscribed", claimed_at=None)
                continue
            if not opened:
                backend.open()
                opened = True
            error = backend.send(build_message(campaign, sub))
            if error:
                CampaignDelivery.objects.filter(pk=delivery.pk).update(
                    attempts=delivery.attempts + 1, error=error, claimed_at=None)
            else:
                CampaignDelivery.objects.filter(pk=delivery.pk).update(
                    sent_at=timezone.now(), error="", claimed_at=None)
            handled += 1
            if settings.NEWSLETTER_SEND_INTERVAL:
                time.sleep(settings.NEWSLETTER_SEND_INTERVAL)
    finally:
        if opened:
            backend.close()
    if not _pending(campaign).exists():
        Campaign.objects.filter(pk=campaign.pk, status=Campaign.Status.SENDING).update(
            status=Campaign.Status.SENT, finished_at=timezone.now())
    return handled


def process_pending():
    """Cron entry point: unsent confirmations, then campaigns still sending."""
    cutoff = timezone.now() - timedelta(minutes=2)
    confirmations = Subscriber.objects.filter(
        confirmed_at__isnull=True, unsubscribed_at__isnull=True, confirmation_sent_at__isnull=True,
        confirmation_attempts__lt=settings.DELIVERY_MAX_ATTEMPTS, updated_at__lte=cutoff,
    )
    for sub in confirmations:
        send_confirmation(sub.pk)
    for pk in Campaign.objects.filter(status=Campaign.Status.SENDING).values_list("pk", flat=True):
        process_campaign(pk)
