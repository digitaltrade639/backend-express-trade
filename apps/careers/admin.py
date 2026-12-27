from django.contrib import admin
from django.http import FileResponse, Http404
from django.urls import path, reverse
from django.utils.html import format_html

from apps.common.admin import RichTextAdminMixin
from apps.enquiries.admin import DeliveryAdminMixin

from .models import CareerApplication, JobOpening


@admin.register(JobOpening)
class JobOpeningAdmin(RichTextAdminMixin, admin.ModelAdmin):
    rich_text_fields = ("description",)
    list_display = ("title", "location", "employment_type", "is_active", "order", "updated_at")
    list_filter = ("is_active", "employment_type")
    list_editable = ("is_active", "order")
    search_fields = ("title", "location")
    prepopulated_fields = {"slug": ("title",)}


@admin.register(CareerApplication)
class CareerApplicationAdmin(DeliveryAdminMixin, admin.ModelAdmin):
    list_display = ("created_at", "name", "job_title", "email", "phone", "status", "resume_link", "email_state")
    search_fields = ("name", "email", "phone")
    # No "Resend pending notification emails" here: failed career emails are retried by the
    # `retry_failed_deliveries` cron job.
    actions = ["mark_contacted", "mark_closed"]

    def get_readonly_fields(self, request, obj=None):
        return [f for f in super().get_readonly_fields(request, obj) if f != "resume"] + ["resume_link"]

    def get_fields(self, request, obj=None):
        names = [f.name for f in self.model._meta.fields if f.name != "id"]
        return [n for n in names if n != "resume"] + ["resume_link"]

    @admin.display(description="Emails", boolean=True)
    def email_state(self, obj):
        return obj.delivery_complete

    @admin.display(description="Resume")
    def resume_link(self, obj):
        if not obj.pk or not obj.resume:
            return "-"
        url = reverse("admin:careers_careerapplication_resume", args=[obj.pk])
        return format_html('<a href="{}">Download</a>', url)

    def get_urls(self):
        custom = [
            path("<int:pk>/resume/", self.admin_site.admin_view(self.download_resume),
                 name="careers_careerapplication_resume"),
        ]
        return custom + super().get_urls()

    def download_resume(self, request, pk):
        """Staff-only. Resumes are not under MEDIA_URL, so this is the only way to fetch one."""
        if not self.has_view_permission(request):
            raise Http404
        obj = self.get_object(request, str(pk))
        if obj is None or not obj.resume:
            raise Http404
        ext = obj.resume.name[obj.resume.name.rfind("."):]
        response = FileResponse(obj.resume.open("rb"), as_attachment=True,
                                filename=f"resume-{obj.name}{ext}")
        response["X-Content-Type-Options"] = "nosniff"
        return response
