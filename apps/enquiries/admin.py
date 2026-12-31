from datetime import timedelta

from django.conf import settings
from django.contrib import admin, messages
from django.core.exceptions import ObjectDoesNotExist, PermissionDenied, ValidationError
from django.http import HttpResponseNotAllowed, JsonResponse
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils import timezone
from django.utils.html import format_html
from django.views.decorators.cache import never_cache

from .delivery import deliver, deliver_meet_link
from .models import ContactEnquiry, MeetingRequest, ProductEnquiry
from .services import (
    ClaimConflict,
    LinkNotShared,
    NotYourClaim,
    apply_link_change,
    claim_is_active,
    claim_meeting,
    claim_state,
    complete_meeting,
    desk_queryset,
    desk_scheduled_queryset,
    queue_link_email,
    release_meeting,
    set_meet_link,
    staff_name,
)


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
                    "visitor_type", "location", "sqft", "subscribe_newsletter", "status", "meeting_state", "email_state")
    list_select_related = ("meeting",)

    @admin.display(description="Meeting")
    def meeting_state(self, obj):
        """The Google Meet request created from this enquiry, if any (its status drives this one)."""
        return obj.meeting.get_status_display() if obj.meeting_id else "-"
    list_filter = (*DeliveryAdminMixin.list_filter, "preferred_contact", "visitor_type", "subscribe_newsletter")
    search_fields = ("name", "email", "phone", "product_name", "location")

    @admin.display(description="Emails", boolean=True)
    def email_state(self, obj):
        return obj.delivery_complete


@admin.register(ContactEnquiry)
class ContactEnquiryAdmin(DeliveryAdminMixin, admin.ModelAdmin):
    list_display = ("created_at", "name", "email", "phone", "location", "sqft", "subscribe_newsletter", "status",
                    "email_state")
    list_filter = (*DeliveryAdminMixin.list_filter, "subscribe_newsletter")
    search_fields = ("name", "email", "phone", "message", "location")

    @admin.display(description="Emails", boolean=True)
    def email_state(self, obj):
        return obj.delivery_complete


class AssignmentFilter(admin.SimpleListFilter):
    """Who is handling the request: me, nobody, or somebody else."""

    title = "handled by"
    parameter_name = "handler"

    def lookups(self, request, model_admin):
        return [("me", "Me"), ("none", "Nobody yet"), ("others", "Someone else")]

    def queryset(self, request, queryset):
        if self.value() == "me":
            return queryset.filter(assigned_to=request.user)
        if self.value() == "none":
            return queryset.filter(assigned_to__isnull=True)
        if self.value() == "others":
            return queryset.filter(assigned_to__isnull=False).exclude(assigned_to=request.user)
        return queryset


@admin.register(MeetingRequest)
class MeetingRequestAdmin(DeliveryAdminMixin, admin.ModelAdmin):
    list_display = ("created_at", "meeting_type", "live_state", "name", "phone", "location", "sqft",
                    "preferred_at", "status", "handled_by", "link_state", "email_state")
    change_list_template = "admin/enquiries/meetingrequest/change_list.html"  # adds the Meeting desk button
    list_filter = ("status", "meeting_type", AssignmentFilter, "created_at")
    search_fields = ("name", "email", "phone", "message", "location")
    editable_fields = {"status", "notes", "meet_link"}
    actions = ["claim_for_me", "mark_completed", "mark_cancelled", "resend_notifications", "resend_meet_link"]
    list_select_related = ("assigned_to",)

    @admin.display(description="Link emailed", boolean=True)
    def link_state(self, obj):
        return bool(obj.link_sent_at)

    @admin.display(description="Live", boolean=True)
    def live_state(self, obj):
        return obj.is_live

    @admin.display(description="Handled by", ordering="assigned_to")
    def handled_by(self, obj):
        return staff_name(obj.assigned_to) or "-"

    @admin.display(description="Emails", boolean=True)
    def email_state(self, obj):
        return obj.delivery_complete

    # ---- the detail page is view-only --------------------------------------------------------
    # Links are pasted on the Meeting desk; status changes through the list (its Status column and
    # the actions). Notes and the Meet link are not shown here (nor public_token, the visitor's
    # secret poll id, which staff never need): they are simply left out of the sections below.
    # Sections, top to bottom: who the visitor is first, then the meeting, who is handling it,
    # the emails, and the record's own timestamps. Every field on the page is read-only.
    detail_sections = (
        ("Visitor", ("name", "phone", "email", "visitor_type", "location", "sqft", "subscribe_newsletter",
                     "product", "message")),
        ("Meeting", ("meeting_type", "preferred_at", "status")),
        ("Handling", ("assigned_to", "assigned_at", "whatsapp_link")),
        ("Emails", ("link_sent_at", "link_attempts", "link_error", "delivery_state", "team_notified_at",
                    "visitor_confirmed_at", "delivery_attempts", "last_error")),
        ("Record", ("created_at", "updated_at")),
    )

    def get_readonly_fields(self, request, obj=None):
        return [name for _, names in self.detail_sections for name in names]

    def get_fieldsets(self, request, obj=None):
        return [(title, {"fields": names}) for title, names in self.detail_sections]

    @admin.display(description="Product")
    def product(self, obj):
        """The product the visitor asked about, when the meeting came from a product enquiry."""
        try:
            enquiry = obj.product_enquiry
        except ObjectDoesNotExist:
            return "-"
        url = reverse("admin:enquiries_productenquiry_change", args=[enquiry.pk])
        return format_html('{} (<a href="{}">open the enquiry</a>)', enquiry.product_name, url)

    def change_view(self, request, object_id, form_url="", extra_context=None):
        if request.method == "POST":
            return HttpResponseNotAllowed(["GET"])  # nothing can be saved from this page
        extra_context = {"title": "View meeting request", **(extra_context or {}), "show_save": False,
                         "show_save_and_continue": False, "show_save_and_add_another": False, "show_delete": False}
        if str(object_id).isdigit():  # anything else is Django's "does not exist" page, which has no desk
            # the Meeting desk section (change_form.html): same card and actions as the desk
            extra_context["desk"] = {
                "state_url": reverse("admin:enquiries_meetingrequest_desk_state", args=[object_id]),
                "can_paste": self.has_change_permission(request),
                "poll_seconds": settings.MEETING_DESK_POLL_SECONDS, **self._desk_urls()}
        return super().change_view(request, object_id, form_url, extra_context)

    @admin.display(description="Share by WhatsApp")
    def whatsapp_link(self, obj):
        url = obj.whatsapp_share_url() if obj.pk else ""
        if not url:
            return "Available once a Meet link has been sent (Meeting desk section above)."
        return format_html('<a href="{}" target="_blank" rel="noopener">Open WhatsApp with the link</a>', url)

    def save_model(self, request, obj, form, change):
        if change and "meet_link" in form.changed_data:
            apply_link_change(obj)  # a new/changed link must be emailed again (same rules as the desk)
            if obj.meet_link and not claim_is_active(obj):  # whoever provides the link is handling it
                obj.assigned_to, obj.assigned_at = request.user, timezone.now()
        super().save_model(request, obj, form, change)
        if queue_link_email(obj):
            self.message_user(request, "The Meet link is being emailed to the visitor.", messages.SUCCESS)

    # ---- Meeting desk: a live screen for staff -------------------------------------------------
    def get_urls(self):
        wrap = self.admin_site.admin_view  # login + staff check + CSRF
        custom = [
            path("desk/", wrap(never_cache(self.desk_view)), name="enquiries_meetingrequest_desk"),
            path("desk/data/", wrap(never_cache(self.desk_data)), name="enquiries_meetingrequest_desk_data"),
            path("desk/<int:pk>/link/", wrap(self.desk_set_link), name="enquiries_meetingrequest_desk_link"),
            path("desk/<int:pk>/claim/", wrap(self.desk_claim), name="enquiries_meetingrequest_desk_claim"),
            path("desk/<int:pk>/release/", wrap(self.desk_release), name="enquiries_meetingrequest_desk_release"),
            path("desk/<int:pk>/complete/", wrap(self.desk_complete), name="enquiries_meetingrequest_desk_complete"),
            path("desk/<int:pk>/state/", wrap(never_cache(self.desk_state)), name="enquiries_meetingrequest_desk_state"),
            path("notifications/", wrap(never_cache(self.notifications_data)),
                 name="enquiries_meetingrequest_notifications"),
        ]
        return custom + super().get_urls()  # before the catch-all "<id>/change/" patterns

    def desk_view(self, request):
        if not self.has_view_permission(request):
            raise PermissionDenied
        context = {
            **self.admin_site.each_context(request),
            "opts": self.model._meta,
            "title": "Meeting desk",
            "can_paste": self.has_change_permission(request),
            "data_url": reverse("admin:enquiries_meetingrequest_desk_data"),
            **self._desk_urls(),
            "poll_seconds": settings.MEETING_DESK_POLL_SECONDS,
            "claim_minutes": max(1, round(settings.MEETING_CLAIM_SECONDS / 60)),
        }
        return TemplateResponse(request, "admin/enquiries/meetingrequest/desk.html", context)

    def _desk_item(self, m, kind, request, now):
        try:
            product = m.product_enquiry.product_name
        except ObjectDoesNotExist:
            product = None
        message = m.message
        if product and message.startswith(f"Product enquiry: {product}"):
            # The meeting's message starts with an auto-generated product line; the desk already shows the product.
            message = message.split("\n", 1)[1].strip() if "\n" in message else ""
        state = claim_state(m, request.user, now)
        return {
            "id": m.pk, "kind": kind, "status": m.status, "name": m.name, "phone": m.phone, "email": m.email, "product": product,
            "visitor_type": m.get_visitor_type_display(), "message": message,
            "created_at": m.created_at.isoformat(),
            "preferred_at": m.preferred_at.isoformat() if m.preferred_at else None,
            "meet_link": m.meet_link, "link_emailed": bool(m.link_sent_at),
            "claim": {
                "state": state,  # none | mine | other
                "holder": staff_name(m.assigned_to) if state != "none" or m.meet_link else "",
                "seconds_ago": int((now - m.assigned_at).total_seconds()) if m.assigned_at else None,
            },
            "admin_url": reverse("admin:enquiries_meetingrequest_change", args=[m.pk]),
        }

    def desk_data(self, request):
        """JSON polled by the desk page: live requests waiting for a link, recently handled ones,
        and the scheduled requests the team still has to confirm."""
        if not self.has_view_permission(request):
            raise PermissionDenied
        now = timezone.now()
        items = [self._desk_item(m, "live", request, now) for m in desk_queryset(now)]
        items += [self._desk_item(m, "scheduled", request, now) for m in desk_scheduled_queryset()]
        return JsonResponse({"server_time": now.isoformat(), "poll_seconds": settings.MEETING_DESK_POLL_SECONDS,
                             "claim_seconds": settings.MEETING_CLAIM_SECONDS, "me": request.user.pk,
                             "items": items})

    def desk_state(self, request, pk):
        """One request in the desk's JSON shape, for the Meeting desk section of its detail page
        (any status, unlike the desk, which lists open requests only)."""
        if not self.has_view_permission(request):
            raise PermissionDenied
        m = MeetingRequest.objects.select_related("product_enquiry", "assigned_to").filter(pk=pk).first()
        if m is None:
            return JsonResponse({"error": "This request no longer exists."}, status=404)
        now = timezone.now()
        return JsonResponse({"server_time": now.isoformat(), "poll_seconds": settings.MEETING_DESK_POLL_SECONDS,
                             "items": [self._desk_item(m, "live" if m.is_live else "scheduled", request, now)]})

    def _desk_urls(self):
        """URL templates the desk script fills in (__ID__ = the request's id)."""
        link_url = reverse("admin:enquiries_meetingrequest_desk_link", args=[0]).replace("/0/link/", "/__ID__/link/")
        return {"link_url": link_url, "claim_url": link_url.replace("/link/", "/claim/"),
                "release_url": link_url.replace("/link/", "/release/"),
                "complete_url": link_url.replace("/link/", "/complete/")}

    ENQUIRY_NOTIFY_DAYS = 7   # new enquiries older than this drop out of the bell (still in their lists)
    ENQUIRY_NOTIFY_LIMIT = 20

    def _enquiry_items(self, request, now):
        """New product enquiries (call / email) and contact messages, for staff who may see them.
        A Google Meet enquiry is left out: its meeting request is already in the bell. Each one
        needs someone until it is marked contacted or closed."""
        since = now - timedelta(days=self.ENQUIRY_NOTIFY_DAYS)
        items = []
        if request.user.has_perm("enquiries.view_productenquiry"):
            for e in (ProductEnquiry.objects.filter(status=ProductEnquiry.Status.NEW, meeting__isnull=True,
                                                    created_at__gte=since)[:self.ENQUIRY_NOTIFY_LIMIT]):
                items.append({
                    "id": e.pk, "kind": "enquiry", "name": e.name, "product": e.product_name,
                    "contact_by": e.get_preferred_contact_display(),
                    "preferred_at": e.callback_at.isoformat() if e.callback_at else None,
                    "url": reverse("admin:enquiries_productenquiry_change", args=[e.pk]),
                    "created_at": e.created_at.isoformat(),
                })
        if request.user.has_perm("enquiries.view_contactenquiry"):
            for e in ContactEnquiry.objects.filter(status=ContactEnquiry.Status.NEW,
                                                   created_at__gte=since)[:self.ENQUIRY_NOTIFY_LIMIT]:
                items.append({
                    "id": e.pk, "kind": "contact", "name": e.name, "product": "", "contact_by": "",
                    "preferred_at": None, "url": reverse("admin:enquiries_contactenquiry_change", args=[e.pk]),
                    "created_at": e.created_at.isoformat(),
                })
        for item in items:
            item.update({"status": "New", "needs_action": True, "has_link": False, "handled_by": ""})
        return items

    def notifications_data(self, request):
        """JSON for the bell in the admin header (every page): open live and scheduled meetings,
        and new enquiries (see _enquiry_items).
        `needs_action` marks what someone must do now: a live visitor nobody is handling and who
        has no link yet, or a scheduled request nobody has confirmed. Only what the bell shows is
        sent (no phone numbers, emails or messages)."""
        if not self.has_view_permission(request):
            raise PermissionDenied
        now = timezone.now()
        items = []
        for kind, meetings in (("live", desk_queryset(now)), ("scheduled", desk_scheduled_queryset())):
            for m in meetings:
                try:
                    product = m.product_enquiry.product_name
                except ObjectDoesNotExist:
                    product = ""
                state = claim_state(m, request.user, now)
                if kind == "live":
                    needs_action = not m.meet_link and state == "none"
                else:
                    needs_action = m.status == MeetingRequest.MeetingStatus.NEW and not m.assigned_to_id
                items.append({
                    "id": m.pk, "kind": kind, "name": m.name, "product": product,
                    "status": m.get_status_display(), "needs_action": needs_action,
                    "has_link": bool(m.meet_link),
                    "handled_by": staff_name(m.assigned_to) if state != "none" else "",
                    "created_at": m.created_at.isoformat(),
                    "preferred_at": m.preferred_at.isoformat() if m.preferred_at else None,
                    "url": reverse("admin:enquiries_meetingrequest_change", args=[m.pk]),
                })
        items += self._enquiry_items(request, now)
        items.sort(key=lambda i: i["created_at"], reverse=True)
        return JsonResponse({
            "server_time": now.isoformat(),
            "poll_seconds": settings.MEETING_NOTIFY_POLL_SECONDS,
            "count": sum(1 for i in items if i["needs_action"]),
            "desk_url": reverse("admin:enquiries_meetingrequest_desk"),
            "list_url": reverse("admin:enquiries_meetingrequest_changelist"),
            "items": items,
        })

    def _conflict(self, exc):
        return JsonResponse({"error": f"{exc.holder} is handling this request. Use Take over if you need to step in.",
                             "holder": exc.holder, "seconds_ago": exc.seconds_ago}, status=409)

    def desk_set_link(self, request, pk):
        """Staff pasted a Meet link for a waiting visitor. Same rules as the normal admin form;
        pasting claims the request for the staff member unless someone else is handling it."""
        if request.method != "POST":
            return HttpResponseNotAllowed(["POST"])
        if not self.has_change_permission(request):
            raise PermissionDenied
        try:
            meeting, changed = set_meet_link(pk, request.POST.get("link", ""), user=request.user)
        except ValidationError as exc:
            return JsonResponse({"error": exc.messages[0]}, status=400)
        except ClaimConflict as exc:
            return self._conflict(exc)
        except MeetingRequest.DoesNotExist:
            return JsonResponse({"error": "This request no longer exists."}, status=404)
        if changed:
            self.log_change(request, meeting, "Meeting desk: Google Meet link pasted")
        return JsonResponse({"ok": True, "id": meeting.pk, "changed": changed})

    def desk_claim(self, request, pk):
        """'I'll handle this' (first click wins) or, with take_over=1, step in for someone else."""
        if request.method != "POST":
            return HttpResponseNotAllowed(["POST"])
        if not self.has_change_permission(request):
            raise PermissionDenied
        try:
            meeting, outcome = claim_meeting(pk, request.user, take_over=request.POST.get("take_over") == "1")
        except ClaimConflict as exc:
            return self._conflict(exc)
        except MeetingRequest.DoesNotExist:
            return JsonResponse({"error": "This request no longer exists."}, status=404)
        if outcome == "took_over":
            self.log_change(request, meeting, f"Meeting desk: took over from {staff_name(meeting.previous_holder)}")
        elif outcome == "claimed":
            self.log_change(request, meeting, "Meeting desk: claimed")
        return JsonResponse({"ok": True, "id": meeting.pk, "outcome": outcome,
                             "holder": staff_name(request.user)})

    def desk_complete(self, request, pk):
        """The call is over. Closes the request and the product enquiry it came from."""
        if request.method != "POST":
            return HttpResponseNotAllowed(["POST"])
        if not self.has_change_permission(request):
            raise PermissionDenied
        try:
            meeting, changed = complete_meeting(pk, request.user)
        except ClaimConflict as exc:
            return JsonResponse({"error": f"{exc.holder} is handling this request. Use Take over before "
                                          "marking it completed.", "holder": exc.holder,
                                 "seconds_ago": exc.seconds_ago}, status=409)
        except LinkNotShared as exc:
            return JsonResponse({"error": str(exc)}, status=400)
        except MeetingRequest.DoesNotExist:
            return JsonResponse({"error": "This request no longer exists."}, status=404)
        if changed:
            self.log_change(request, meeting, "Meeting desk: marked completed")
        return JsonResponse({"ok": True, "id": meeting.pk, "changed": changed})

    def desk_release(self, request, pk):
        """Give the request back so someone else can pick it up."""
        if request.method != "POST":
            return HttpResponseNotAllowed(["POST"])
        if not self.has_change_permission(request):
            raise PermissionDenied
        try:
            meeting = release_meeting(pk, request.user)
        except NotYourClaim as exc:
            return JsonResponse({"error": str(exc)}, status=409)
        except MeetingRequest.DoesNotExist:
            return JsonResponse({"error": "This request no longer exists."}, status=404)
        self.log_change(request, meeting, "Meeting desk: released")
        return JsonResponse({"ok": True, "id": meeting.pk})

    @admin.action(description="Mark as completed (also closes the linked enquiries)")
    def mark_completed(self, request, queryset):
        ready = queryset.exclude(meet_link="")  # same rule as the desk: the link must have been shared
        skipped = [m.name for m in queryset.filter(meet_link="")]
        count = self._set_status(ready, MeetingRequest.MeetingStatus.COMPLETED)
        self.message_user(request, f"Marked {count} meeting(s) completed. Linked product enquiries were closed.")
        if skipped:
            self.message_user(request, "Skipped because no Meet link was shared yet: " + ", ".join(skipped),
                              messages.WARNING)

    @admin.action(description="Mark as cancelled")
    def mark_cancelled(self, request, queryset):
        count = self._set_status(queryset, MeetingRequest.MeetingStatus.CANCELLED)
        self.message_user(request, f"Marked {count} meeting(s) cancelled.")

    @staticmethod
    def _set_status(queryset, status):
        count = 0
        for meeting in queryset:  # one by one (not update()) so the linked enquiry follows
            if meeting.status != status:
                meeting.status = status
                meeting.save(update_fields=["status", "updated_at"])
                count += 1
        return count

    @admin.action(description="I'll handle the selected requests")
    def claim_for_me(self, request, queryset):
        claimed, skipped = 0, []
        for m in queryset:
            try:
                claim_meeting(m.pk, request.user)
                claimed += 1
            except ClaimConflict as exc:
                skipped.append(f"{m.name} ({exc.holder})")
        if claimed:
            self.message_user(request, f"You are now handling {claimed} request(s).", messages.SUCCESS)
        if skipped:
            self.message_user(request, "Already being handled by someone else, left alone: " + ", ".join(skipped),
                              messages.WARNING)

    @admin.action(description="Resend the Meet link email")
    def resend_meet_link(self, request, queryset):
        count = 0
        for obj in queryset.exclude(meet_link=""):
            obj.link_sent_at = None
            obj.save(update_fields=["link_sent_at"])
            deliver_meet_link(obj.pk)
            count += 1
        self.message_user(request, f"Resent {count} link email(s). Requests without a link were skipped.")
