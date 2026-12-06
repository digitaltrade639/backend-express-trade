"""Send the team notification and visitor confirmation for a saved submission.

Idempotent: each email has its own timestamp, so calling `deliver` again (from the
retry command, or the admin "resend" action) only sends what is still missing.
Uses queryset.update() so staff edits to status/notes are never overwritten.
"""
import logging
import mimetypes

from django.conf import settings
from django.utils import timezone

from apps.common.email import send_email
from apps.content.models import SiteSetting

from .models import ContactEnquiry, MeetingRequest, ProductEnquiry

logger = logging.getLogger(__name__)

SITE = "Express Tradecom"


def desk_url():
    """Absolute URL of the staff Meeting desk, for alert emails."""
    return f"{settings.API_BASE_URL}/{settings.ADMIN_URL}enquiries/meetingrequest/desk/"


def _live_meeting(obj):
    """The live (visitor-is-waiting) meeting attached to a product enquiry, if any."""
    return obj.meeting if isinstance(obj, ProductEnquiry) and obj.meeting_id and obj.meeting.is_live else None


def _kind(obj):
    # Imported lazily: careers depends on enquiries, not the other way round.
    from apps.careers.models import CareerApplication

    if isinstance(obj, ProductEnquiry):
        return "product"
    if isinstance(obj, ContactEnquiry):
        return "contact"
    if isinstance(obj, MeetingRequest):
        return "meeting"
    if isinstance(obj, CareerApplication):
        return "career"
    raise TypeError(type(obj))


def _team_message(obj, kind):
    lines = [f"Name: {obj.name}", f"Email: {obj.email}", f"Phone: {obj.phone or '-'}"]
    if kind == "product":
        live = _live_meeting(obj)
        subject = (f"[URGENT] Meet now: {obj.product_name} - {obj.name}" if live
                   else f"[Enquiry] {obj.product_name} - {obj.name}")
        if live:
            lines += [
                "THE VISITOR IS WAITING ON THE WEBSITE FOR A GOOGLE MEET LINK.",
                f"Open the Meeting desk, create a Meet link in your Google account and paste it there: {desk_url()}",
                "",
            ]
        lines += [
            f"Product: {obj.product_name}",
            f"Preferred contact: {obj.get_preferred_contact_display()}",
            f"Preferred callback/meeting: {obj.callback_at:%d %b %Y %H:%M %Z}" if obj.callback_at else "",
            f"Visitor type: {obj.get_visitor_type_display() or '-'}",
        ]
    elif kind == "contact":
        subject = f"[Contact] New message from {obj.name}"
    elif kind == "meeting":
        instant = obj.meeting_type == "instant"
        subject = (f"[URGENT] Instant meeting request - {obj.name}" if instant
                   else f"[Meeting] Scheduled meeting request - {obj.name}")
        lines += [
            f"Type: {obj.get_meeting_type_display()}",
            f"Preferred time: {obj.preferred_at:%d %b %Y %H:%M %Z}" if obj.preferred_at else "Preferred time: NOW",
            f"Visitor type: {obj.get_visitor_type_display() or '-'}",
            "",
        ]
        if obj.is_live:  # the visitor's page is waiting for the link right now
            lines += ["THE VISITOR IS WAITING ON THE WEBSITE FOR THE LINK.",
                      f"Open the Meeting desk, create a Meet link in your Google account and paste it there: {desk_url()}"]
        else:
            lines += ["Action: create a Google Meet link in your Google account and paste it into this request "
                      "in the admin; saving it emails the link to the visitor."]
    else:
        subject = f"[Career] Application from {obj.name}" + (f" - {obj.job_title}" if obj.job_title else "")
        if obj.job_title:
            lines.append(f"Position: {obj.job_title}")
    lines += ["", "Message:", obj.message or "-", "", f"Received: {obj.created_at:%d %b %Y %H:%M %Z}"]
    return subject, "\n".join(line for line in lines if line is not None)


def _visitor_message(obj, kind):
    if kind == "meeting":
        subject = f"{SITE}: we received your meeting request"
        when = (f"for {obj.preferred_at:%d %b %Y at %H:%M %Z}" if obj.preferred_at
                else "- our team will respond as soon as possible")
        body = (
            f"Hello {obj.name},\n\nThank you. We have received your Google Meet request {when}. "
            "We will send you the meeting link by email or WhatsApp.\n"
        )
    elif kind == "career":
        subject = f"{SITE}: we received your application"
        body = (
            f"Hello {obj.name},\n\nThank you for your interest in working with {SITE}. "
            "We have received your application and will contact you if there is a suitable opening.\n"
        )
    else:
        subject = f"{SITE}: we received your enquiry"
        about = f" about {obj.product_name}" if kind == "product" else ""
        body = (
            f"Hello {obj.name},\n\nThank you for contacting {SITE}{about}. "
            "Our team will get back to you shortly.\n"
        )
        if _live_meeting(obj):
            body += ("\nYou asked for a Google Meet call. The link will appear on the website page you are on "
                     "as soon as our team is ready, and we will email it to you too.\n")
    return subject, body + f"\nRegards,\n{SITE}"


def _recipients(setting, kind):
    return setting.career_recipients() if kind == "career" else setting.enquiry_recipients()


def deliver(obj_or_model, pk=None):
    """Accepts an instance, or (model_class, pk) when called from a background thread."""
    model = obj_or_model if pk is not None else type(obj_or_model)
    pk = pk if pk is not None else obj_or_model.pk
    obj = model.objects.filter(pk=pk).first()
    if obj is None or obj.delivery_complete:
        return
    kind = _kind(obj)
    setting = SiteSetting.load()
    updates, errors = {}, []

    if not obj.team_notified_at:
        try:
            subject, body = _team_message(obj, kind)
            attachments = []
            if kind == "career" and obj.resume:
                with obj.resume.open("rb") as fh:
                    name = f"resume-{obj.name}{obj.resume.name[obj.resume.name.rfind('.'):]}"
                    mime = mimetypes.guess_type(obj.resume.name)[0] or "application/octet-stream"
                    attachments.append((name, fh.read(), mime))
            send_email(subject, body, _recipients(setting, kind), reply_to=obj.email,
                       attachments=attachments,
                       urgent=(kind == "meeting" and obj.meeting_type == "instant") or bool(_live_meeting(obj)))
            updates["team_notified_at"] = timezone.now()
        except Exception as exc:
            logger.exception("Team notification failed for %s %s", kind, pk)
            errors.append(f"team: {exc}")

    if not obj.visitor_confirmed_at:
        try:
            subject, body = _visitor_message(obj, kind)
            send_email(subject, body, [obj.email])
            updates["visitor_confirmed_at"] = timezone.now()
        except Exception as exc:
            logger.exception("Visitor confirmation failed for %s %s", kind, pk)
            errors.append(f"visitor: {exc}")

    if errors:
        updates["delivery_attempts"] = obj.delivery_attempts + 1
    updates["last_error"] = "; ".join(errors)[:1000]
    model.objects.filter(pk=pk).update(**updates)


def max_attempts():
    return settings.DELIVERY_MAX_ATTEMPTS


def deliver_meet_link(pk):
    """Email the pasted Meet link to the visitor. Safe to call repeatedly; only sends once."""
    obj = MeetingRequest.objects.filter(pk=pk).first()
    if obj is None or not obj.link_pending:
        return
    when = f"Scheduled time: {obj.preferred_at:%d %b %Y %H:%M %Z}\n" if obj.preferred_at else ""
    body = (
        f"Hello {obj.name},\n\nYour Google Meet link with {SITE}:\n\n{obj.meet_link}\n\n{when}"
        "Open the link at the meeting time to join. No sign-up is needed.\n"
        f"\nRegards,\n{SITE}"
    )
    link = obj.meet_link
    try:
        send_email(f"{SITE}: your Google Meet link", body, [obj.email], urgent=obj.meeting_type == "instant")
    except Exception as exc:
        logger.exception("Meet link email failed for meeting %s", pk)
        MeetingRequest.objects.filter(pk=pk).update(
            link_attempts=obj.link_attempts + 1, link_error=str(exc)[:1000])
        return
    # Only mark sent if staff did not change the link while we were sending.
    updated = MeetingRequest.objects.filter(pk=pk, meet_link=link).update(
        link_sent_at=timezone.now(), link_error="", status=MeetingRequest.MeetingStatus.LINK_SHARED)
    if updated:  # update() skips save(), so move the linked product enquiry to "contacted" here
        MeetingRequest.objects.get(pk=pk).sync_enquiry_status()
