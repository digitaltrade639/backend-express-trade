import csv
import logging

from django.conf import settings
from django.contrib import admin, messages
from django.db import transaction
from django.db.models import Count, Q
from django.http import HttpResponse

from apps.common.admin import RichTextAdminMixin
from apps.common.background import run_in_background

from .models import Campaign, Subscriber
from .services import (
    check_can_start,
    confirm_url,
    process_campaign,
    send_confirmation,
    send_test,
    start_campaign,
    unsubscribe_page_url,
)

logger = logging.getLogger(__name__)


def _send_test_and_log(campaign_pk, email):
    """Background job for the "send a test" action: the admin page has already returned, so a
    failure can only be logged."""
    campaign = Campaign.objects.filter(pk=campaign_pk).first()
    if campaign is None:
        return
    error = send_test(campaign, email)
    if error:
        logger.error("Test email for campaign %s failed: %s", campaign_pk, error)


def _csv_safe(value):
    """Stop spreadsheet formula injection when staff open the export in Excel."""
    value = "" if value is None else str(value)
    return "'" + value if value[:1] in ("=", "+", "-", "@", "\t", "\r") else value


@admin.register(Subscriber)
class SubscriberAdmin(admin.ModelAdmin):
    """Subscribers can only join through the double opt-in flow (or the import command), so
    staff cannot add them here. Deleting is allowed for erasure requests."""

    list_display = ("email", "state", "confirmation_email", "confirmation_link", "unsubscribe_link", "consent_at",
                    "confirmed_at", "unsubscribed_at")
    readonly_fields = ("confirmation_link", "unsubscribe_link")
    list_filter = ("created_at",)
    search_fields = ("email",)
    actions = ["export_active_csv", "resend_confirmation"]
    date_hierarchy = "created_at"

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    @admin.display(description="Status")
    def state(self, obj):
        return obj.status

    @admin.display(description="Confirmation email")
    def confirmation_email(self, obj):
        if obj.is_active:
            if obj.welcome_pending and obj.last_error:
                return f"confirmed; welcome/team email NOT SENT: {obj.last_error[:80]}"
            return "confirmed"
        if obj.unsubscribed_at:
            return "-"
        if obj.confirmation_sent_at:
            return "sent, waiting for the visitor to click"
        if obj.last_error:
            return f"NOT SENT: {obj.last_error[:90]}"
        return "queued"

    @admin.display(description="Confirmation link")
    def confirmation_link(self, obj):
        """The token on the website's base URL: the same link the confirmation email carries.
        Plain text, not a link, so a staff click cannot confirm on the subscriber's behalf."""
        return confirm_url(obj)

    @admin.display(description="Unsubscribe link")
    def unsubscribe_link(self, obj):
        """The website's unsubscribe page for this subscriber (newsletter/unsubscribe/<token>): the
        same link every newsletter email carries. Plain text, so a staff click cannot unsubscribe them."""
        if obj.unsubscribed_at:
            return "-"  # already unsubscribed
        return unsubscribe_page_url(obj)

    def has_resend_permission(self, request):
        return request.user.has_perm("newsletter.change_subscriber")

    @admin.action(description="Resend the confirmation email (pending subscribers)", permissions=["resend"])
    def resend_confirmation(self, request, queryset):
        """Sends on a background thread so the page does not wait on the mail server. The outcome
        is recorded on each subscriber and shown in the 'Confirmation email' column."""
        pks = list(queryset.filter(confirmed_at__isnull=True, unsubscribed_at__isnull=True)
                   .values_list("pk", flat=True))
        Subscriber.objects.filter(pk__in=pks).update(confirmation_sent_at=None, last_error="")
        for pk in pks:
            run_in_background(send_confirmation, pk)
        self.message_user(request, f"Sending the confirmation email to {len(pks)} subscriber(s). "
                                   "Refresh this page to see the result in the 'Confirmation email' column.",
                          messages.SUCCESS)

    @admin.action(description="Export confirmed subscribers (CSV)")
    def export_active_csv(self, request, queryset):
        response = HttpResponse(content_type="text/csv")
        response["Content-Disposition"] = 'attachment; filename="subscribers.csv"'
        writer = csv.writer(response)
        writer.writerow(["email", "confirmed_at", "consent_source"])
        for s in queryset.active():
            writer.writerow([_csv_safe(s.email), s.confirmed_at.isoformat(), _csv_safe(s.consent_source)])
        return response


@admin.register(Campaign)
class CampaignAdmin(RichTextAdminMixin, admin.ModelAdmin):
    rich_text_fields = ("body",)
    list_display = ("__str__", "product", "status", "ready_to_send", "recipients", "sent", "failed",
                    "last_error", "started_at", "finished_at")
    list_filter = ("status",)
    actions = ["send_test_to_me", "send_campaigns", "cancel_campaigns"]
    autocomplete_fields = ["product"]

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(
            _total=Count("deliveries"),
            _sent=Count("deliveries", filter=Q(deliveries__sent_at__isnull=False)),
            _failed=Count("deliveries", filter=Q(deliveries__sent_at__isnull=True, deliveries__skipped=False,
                                                 deliveries__attempts__gt=0)),
        )

    @admin.display(description="Recipients")
    def recipients(self, obj):
        return obj._total

    @admin.display(description="Sent")
    def sent(self, obj):
        return obj._sent

    @admin.display(description="Last error")
    def last_error(self, obj):
        """Why emails are failing (e.g. a rejected SMTP login), so staff do not have to read the log."""
        error = (obj.deliveries.filter(sent_at__isnull=True, skipped=False).exclude(error="")
                 .order_by("-attempts", "-pk").values_list("error", flat=True).first())
        return error[:120] if error else "-"

    @admin.display(description="Failed / retrying")
    def failed(self, obj):
        return obj._failed

    def get_readonly_fields(self, request, obj=None):
        if obj and obj.status != Campaign.Status.DRAFT:
            return ["product", "subject", "body", "ready_to_send", "status"]
        return ["status"]

    def has_delete_permission(self, request, obj=None):
        return obj is None or obj.status == Campaign.Status.DRAFT

    @admin.action(description="Send a test email to me")
    def send_test_to_me(self, request, queryset):
        email = request.user.email
        if not email:
            self.message_user(request, "Your admin user has no email address set.", messages.ERROR)
            return
        for campaign in queryset:
            run_in_background(_send_test_and_log, campaign.pk, email)  # the page does not wait on the mail server
            self.message_user(request, f"Sending a test of '{campaign}' to {email}. If it does not arrive in "
                                       "a few minutes, the server log has the reason.", messages.SUCCESS)

    @admin.action(description="Send selected campaigns to all confirmed subscribers")
    def send_campaigns(self, request, queryset):
        for campaign in queryset:
            error = check_can_start(campaign)
            if error:
                self.message_user(request, f"'{campaign}' was not sent: {error}.", messages.WARNING)
                continue
            count = start_campaign(campaign)
            transaction.on_commit(lambda pk=campaign.pk: run_in_background(process_campaign, pk))
            note = ""
            daily = settings.NEWSLETTER_MAX_PER_DAY
            if daily and count > daily:
                note = f" The daily limit is {daily}, so it will take about {-(-count // daily)} days."
            self.message_user(
                request, f"'{campaign}' is sending to {count} subscriber(s).{note}", messages.SUCCESS)

    @admin.action(description="Cancel sending (stops remaining emails)")
    def cancel_campaigns(self, request, queryset):
        updated = queryset.filter(status__in=[Campaign.Status.DRAFT, Campaign.Status.SENDING]).update(
            status=Campaign.Status.CANCELLED)
        self.message_user(request, f"Cancelled {updated} campaign(s).")
