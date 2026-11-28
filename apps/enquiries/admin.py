from django.contrib import admin, messages

from .delivery import deliver
from .models import ContactEnquiry, ProductEnquiry


class DeliveryAdminMixin:
    """Staff may change only status and notes; submitted data is read-only."""

    actions = ["resend_notifications", "mark_contacted", "mark_closed"]
    list_filter = ("status", "created_at")
    list_editable = ("status",)
    date_hierarchy = "created_at"

    def has_add_permission(self, request):
        return False

    def get_readonly_fields(self, request, obj=None):
        editable = {"status", "notes"}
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
