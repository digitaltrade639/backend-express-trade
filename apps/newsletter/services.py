import logging
import re
import time
from datetime import timedelta

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.db import transaction
from django.db.models import Q
from django.template.loader import render_to_string
from django.utils import timezone
from django.utils.html import linebreaks
from django.utils.module_loading import import_string

from apps.common.email import Email, clean_header, logo_url, message_id, send_email
from apps.common.html import clean_html, html_to_text, looks_like_html
from apps.content.models import SiteSetting

from .models import Campaign, CampaignDelivery, Subscriber

logger = logging.getLogger(__name__)

CONFIRMATION_COOLDOWN = timedelta(minutes=10)  # stops the form being used to spam an address
CLAIM_TIMEOUT = timedelta(minutes=15)


def get_backend():
    return import_string(settings.NEWSLETTER_BACKEND)()


def _send(email, to, **kwargs):
    send_email(email.subject, email.text(), to, html=email.html(), **kwargs)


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
    now = timezone.now()
    # Cooldown counts from when the email was *queued*, not when it finished sending: sending takes
    # a moment, and a quick second request (double click) must not queue a second email.
    recently = sub.confirmation_requested_at and now - sub.confirmation_requested_at < CONFIRMATION_COOLDOWN
    sub.consent_at = now
    sub.consent_source = source
    if not recently:
        sub.confirmation_requested_at = now
        sub.confirmation_sent_at = None  # allow send_confirmation to send a fresh email
    sub.save()
    return None if recently else sub


def subscribe_from_form(email, source):
    """The visitor ticked "Send me product news" on an enquiry, contact or meeting form: that tick
    is their consent, recorded with its source and time, so they are subscribed straight away (no
    confirmation email). They get the welcome email, which carries the unsubscribe link. The team
    alert is skipped: the form's own team email already says "Newsletter: Yes".
    Returns the subscriber when the welcome email should be sent, else None (already subscribed)."""
    email = email.strip().lower()
    sub, _ = Subscriber.objects.get_or_create(email=email, defaults={"consent_source": source})
    if sub.is_active:
        return None
    if sub.unsubscribed_at:
        sub.restart_subscription()  # ticking the box again is a fresh consent; old links stop working
    now = timezone.now()
    sub.consent_at = sub.confirmed_at = sub.welcome_requested_at = now
    sub.consent_source = source
    sub.team_notified_at = now
    sub.welcome_sent_at = None
    sub.save()
    return sub


def send_confirmation(pk):
    """Idempotent: sends the double opt-in email once; failures are recorded for the retry job."""
    sub = Subscriber.objects.filter(pk=pk).first()
    if sub is None or sub.is_active or sub.unsubscribed_at or sub.confirmation_sent_at:
        return
    email = Email(
        subject="Express Tradecom: please confirm your subscription",
        badge="Newsletter", heading="Please confirm your subscription", greeting="Hello,",
        intro=["Please confirm that you want to receive product news from Express Tradecom."],
        button=("Confirm my subscription", confirm_url(sub)),
        outro=["If you did not ask for this, ignore this email and you will not be subscribed."],
        footer_note="You are receiving this because this address was entered in the newsletter form on our website.",
    )
    try:
        _send(email, [sub.email])
    except Exception as exc:
        logger.exception("Confirmation email failed for subscriber %s", pk)
        Subscriber.objects.filter(pk=pk).update(
            confirmation_attempts=sub.confirmation_attempts + 1, last_error=str(exc)[:1000])
        return
    Subscriber.objects.filter(pk=pk).update(confirmation_sent_at=timezone.now(), last_error="")


def send_confirmed_emails(pk):
    """After a subscriber confirms: welcome them and tell the team. Idempotent, like the enquiry
    emails: each has its own timestamp, so a retry only sends what is still missing."""
    sub = Subscriber.objects.filter(pk=pk).first()
    if sub is None or not sub.is_active or not sub.welcome_pending:
        return
    updates, errors = {}, []

    if not sub.welcome_sent_at:
        email = Email(
            subject="Express Tradecom: you are subscribed",
            badge="Newsletter", heading="You are subscribed", greeting="Hello,",
            intro=["Thank you for confirming. You are now subscribed to product news from Express Tradecom: "
                   "new products, launches and offers."],
            button=("Visit our website", f"{settings.FRONTEND_URL}/"),
            footer_note=f"You can unsubscribe at any time: {unsubscribe_page_url(sub)}",
        )
        try:
            _send(email, [sub.email])
            updates["welcome_sent_at"] = timezone.now()
        except Exception as exc:
            logger.exception("Welcome email failed for subscriber %s", pk)
            errors.append(f"welcome: {exc}")

    if not sub.team_notified_at:
        email = Email(
            subject=f"[Newsletter] New subscriber - {sub.email}",
            badge="New subscriber", heading="A new newsletter subscriber",
            intro=["Someone has confirmed their newsletter subscription."],
            details=[("Email", sub.email), ("Source", sub.consent_source),
                     ("Confirmed", f"{timezone.localtime(sub.confirmed_at):%d %b %Y, %H:%M %Z}"),
                     ("Active subscribers now", Subscriber.objects.active().count())],
            signoff=False,
        )
        try:
            _send(email, SiteSetting.load().enquiry_recipients(), reply_to=sub.email)
            updates["team_notified_at"] = timezone.now()
        except Exception as exc:
            logger.exception("New-subscriber alert failed for subscriber %s", pk)
            errors.append(f"team: {exc}")

    if errors:
        updates["welcome_attempts"] = sub.welcome_attempts + 1
    updates["last_error"] = "; ".join(errors)[:1000]
    Subscriber.objects.filter(pk=pk).update(**updates)


# ---- campaigns ---------------------------------------------------------------------------

def _absolute_links(html):
    """Relative links (/products/x) do not work inside an email: point them at the website."""
    return re.sub(r'href="/(?!/)', f'href="{settings.FRONTEND_URL}/', html)


def _product_card(campaign):
    """The product shown under the message: main image (absolute URL, as emails need), name and
    short description. None when the campaign has no product."""
    product = campaign.product
    if product is None or not campaign.product_url:
        return None
    image = product.images.order_by("pk").first()
    image_url = ""
    if image and image.image:
        image_url = image.image.url
        if not image_url.startswith(("http://", "https://")):
            image_url = f"{settings.API_BASE_URL}{image_url}"
    return {"name": product.name, "short_description": product.short_description.strip(),
            "image_url": image_url, "url": campaign.product_url}


def build_message(campaign, subscriber, *, test=False):
    """A multipart email: HTML (campaign body inside a simple layout) plus a plain-text version."""
    body_html = campaign.body if looks_like_html(campaign.body) else linebreaks(campaign.body)  # older plain-text bodies
    # Sanitised again here, not only on save: rows written before the editor existed, or by a
    # bulk update, were never sanitised, and this HTML goes straight into every subscriber's inbox.
    body_html = _absolute_links(clean_html(body_html))
    address = SiteSetting.load().address.strip()
    unsubscribe = unsubscribe_page_url(subscriber)
    product = _product_card(campaign)
    html = render_to_string("newsletter/email.html", {
        "body": body_html, "address": address, "unsubscribe_url": unsubscribe, "subject": campaign.subject,
        "product": product,
        "logo_url": logo_url(), "website": settings.FRONTEND_URL, "website_label": settings.FRONTEND_URL.split("://", 1)[-1]})
    text_footer = []
    if product:
        text_footer += ["", product["name"]] + ([product["short_description"]] if product["short_description"] else [])
        text_footer.append(f"View product: {product['url']}")
    text_footer += ["", "--", "You are receiving this because you subscribed to Express Tradecom product news."]
    if address:
        text_footer.append(" ".join(address.split()))
    text_footer.append(f"Unsubscribe: {unsubscribe}")
    message = EmailMultiAlternatives(
        subject=clean_header(("[TEST] " if test else "") + campaign.subject),
        body=html_to_text(body_html) + "\n" + "\n".join(text_footer),
        from_email=settings.DEFAULT_FROM_EMAIL,
        to=[subscriber.email],
        headers={
            "Message-ID": message_id(),
            "List-Unsubscribe": f"<{unsubscribe_api_url(subscriber)}>",
            "List-Unsubscribe-Post": "List-Unsubscribe=One-Click",
        },
    )
    message.attach_alternative(html, "text/html")
    return message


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
    if campaign.product_id and (not campaign.product.is_active or campaign.product.is_expired):
        return "its product is not published or has expired"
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
    if settings.NEWSLETTER_MAX_PER_DAY:
        # Stay under the mail provider's daily quota: the rest simply waits for tomorrow, and is
        # not counted as a failure (a quota error would burn the retry attempts).
        sent_today = CampaignDelivery.objects.filter(sent_at__date=timezone.localdate()).count()
        limit = min(limit, max(settings.NEWSLETTER_MAX_PER_DAY - sent_today, 0))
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
                try:
                    backend.open()  # SMTP login: a wrong password fails here, before any send
                except Exception as exc:
                    error = str(exc)[:500] or exc.__class__.__name__
                    logger.warning("Newsletter could not connect to the mail server: %s", error)
                    CampaignDelivery.objects.filter(pk=delivery.pk).update(
                        attempts=delivery.attempts + 1, error=f"Could not connect: {error}", claimed_at=None)
                    return handled  # nothing else can be sent this run; the cron job tries again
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
    welcomes = Subscriber.objects.active().filter(
        Q(welcome_sent_at__isnull=True) | Q(team_notified_at__isnull=True),
        welcome_requested_at__lte=cutoff, welcome_attempts__lt=settings.DELIVERY_MAX_ATTEMPTS,
    )
    for pk in welcomes.values_list("pk", flat=True):
        send_confirmed_emails(pk)
    for pk in Campaign.objects.filter(status=Campaign.Status.SENDING).values_list("pk", flat=True):
        process_campaign(pk)
