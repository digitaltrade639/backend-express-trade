from django.contrib import admin, messages
from django.db import transaction
from django.utils.html import format_html

from apps.common.background import run_in_background

from .delivery import deliver, deliver_meet_link
from .models import ContactEnquiry, MeetingRequest, ProductEnquiry


class DeliveryAdminMixin:
    """Staff may change only status and notes; submitted data is read-only."""

    actions = ["resend_notifications", "mark_contacted", "mark_closed"]
    editable_fields = {"status", "notes"}
    list_filter = ("status", "created_at")
    list_editable = ("status",)
    date_hierarchy = "created_at"

    def has_add_permission(self, request):
        return False

    def get_readonly_fields(self, request, obj=None):
        editable = self.editable_fields
        return [f.name for f in self.model._meta.fields if f.name not in editable and f.name != "id"] + [
            "delivery_state"
        ]

    @admin.display(description="Email delivery")
    def delivery_state(self, obj):
        if obj.delivery_complete:
            return "Sent"
        return f"PENDING ({obj.delivery_attempts} failed attempts): {obj.last_error or 'not yet sent'}"

    @admin.action(description="Resend pending notification emails")
    def resend_notifications(self, request, queryset):
        for obj in queryset:
            deliver(obj)
        self.message_user(request, f"Processed {queryset.count()} item(s).", messages.INFO)

    @admin.action(description="Mark as contacted")
    def mark_contacted(self, request, queryset):
        queryset.update(status="contacted")

    @admin.action(description="Mark as closed")
    def mark_closed(self, request, queryset):
        queryset.update(status="closed")


@admin.register(ProductEnquiry)
class ProductEnquiryAdmin(DeliveryAdminMixin, admin.ModelAdmin):
    list_display = ("created_at", "name", "product_name", "phone", "preferred_contact",
                    "visitor_type", "status", "email_state")
    list_filter = (*DeliveryAdminMixin.list_filter, "preferred_contact", "visitor_type")
    search_fields = ("name", "email", "phone", "product_name")

    @admin.display(description="Emails", boolean=True)
    def email_state(self, obj):
        return obj.delivery_complete


@admin.register(ContactEnquiry)
class ContactEnquiryAdmin(DeliveryAdminMixin, admin.ModelAdmin):
    list_display = ("created_at", "name", "email", "phone", "status", "email_state")
    search_fields = ("name", "email", "phone", "message")

    @admin.display(description="Emails", boolean=True)
    def email_state(self, obj):
        return obj.delivery_complete


@admin.register(MeetingRequest)
class MeetingRequestAdmin(DeliveryAdminMixin, admin.ModelAdmin):
    list_display = ("created_at", "meeting_type", "name", "phone", "preferred_at", "status",
                    "link_state", "email_state")
    list_filter = ("status", "meeting_type", "created_at")
    search_fields = ("name", "email", "phone", "message")
    editable_fields = {"status", "notes", "meet_link"}
    actions = ["resend_notifications", "resend_meet_link"]

    @admin.display(description="Link emailed", boolean=True)
    def link_state(self, obj):
        return bool(obj.link_sent_at)

    @admin.display(description="Emails", boolean=True)
    def email_state(self, obj):
        return obj.delivery_complete

    def get_readonly_fields(self, request, obj=None):
        return [*super().get_readonly_fields(request, obj), "whatsapp_link"]

    @admin.display(description="Share by WhatsApp")
    def whatsapp_link(self, obj):
        url = obj.whatsapp_share_url() if obj.pk else ""
        if not url:
            return "Paste a Meet link and save to get a WhatsApp share link."
        return format_html('<a href="{}" target="_blank" rel="noopener">Open WhatsApp with the link</a>', url)

    def save_model(self, request, obj, form, change):
        if change and "meet_link" in form.changed_data:
            obj.link_sent_at = None  # a new/changed link must be emailed again
            obj.link_attempts = 0
            obj.link_error = ""
            if not obj.meet_link and obj.status == MeetingRequest.MeetingStatus.LINK_SHARED:
                obj.status = MeetingRequest.MeetingStatus.NEW
        super().save_model(request, obj, form, change)
        if obj.link_pending:
            transaction.on_commit(lambda: run_in_background(deliver_meet_link, obj.pk))
            self.message_user(request, "The Meet link is being emailed to the visitor.", messages.SUCCESS)

    @admin.action(description="Resend the Meet link email")
    def resend_meet_link(self, request, queryset):
        count = 0
        for obj in queryset.exclude(meet_link=""):
            obj.link_sent_at = None
            obj.save(update_fields=["link_sent_at"])
            deliver_meet_link(obj.pk)
            count += 1
        self.message_user(request, f"Resent {count} link email(s). Requests without a link were skipped.")
