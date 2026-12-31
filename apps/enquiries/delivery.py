"""Send the team notification and visitor confirmation for a saved submission.

Idempotent: each email has its own timestamp, so calling `deliver` again (from the
retry command, or the admin "resend" action) only sends what is still missing.
Uses queryset.update() so staff edits to status/notes are never overwritten.
"""
import logging
import mimetypes

from django.conf import settings
from django.utils import timezone

from apps.common.email import GREEN, SITE, Email, send_email
from apps.content.models import SiteSetting

from .models import ContactEnquiry, MeetingRequest, ProductEnquiry

logger = logging.getLogger(__name__)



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


def _send(email, to, **kwargs):
    send_email(email.subject, email.text(), to, html=email.html(), **kwargs)


def _when(dt, fmt="%d %b %Y, %H:%M %Z"):
    """A date for an email, in the site's time zone (IST), not UTC."""
    return timezone.localtime(dt).strftime(fmt) if dt else ""


def _contact_rows(obj):
    return [("Name", obj.name), ("Email", obj.email), ("Phone", obj.phone or "-")]


def _site_rows(obj):
    return [("Location", obj.location or "-"), ("Area (sq ft)", obj.sqft or "-"),
            ("Newsletter", "Yes, subscribed" if obj.subscribe_newsletter else "No")]


def _team_message(obj, kind):
    """The alert to staff. Replying goes to the visitor (Reply-To)."""
    desk = ("Open the Meeting desk", desk_url())
    reply_note = f"Reply to this email to answer {obj.name} directly."
    if kind == "product":
        live = _live_meeting(obj)
        email = Email(
            subject=(f"[URGENT] Meet now: {obj.product_name} - {obj.name}" if live
                     else f"[Enquiry] {obj.product_name} - {obj.name}"),
            badge="Meet now" if live else "New product enquiry", urgent=bool(live),
            heading=(f"{obj.name} is waiting for a Google Meet link" if live
                     else f"New enquiry: {obj.product_name}"),
            alert=("THE VISITOR IS WAITING ON THE WEBSITE FOR A GOOGLE MEET LINK.\n"
                   "Create a Meet link in your Google account and paste it in the Meeting desk." if live else ""),
            button=desk if live else None,
            details=_contact_rows(obj) + [
                ("Product", obj.product_name),
                ("Preferred contact", obj.get_preferred_contact_display()),
                ("Preferred callback/meeting", _when(obj.callback_at)),
                ("Visitor type", obj.get_visitor_type_display() or "-"),
                *_site_rows(obj),
            ],
        )
    elif kind == "contact":
        email = Email(subject=f"[Contact] New message from {obj.name}", badge="Contact form",
                      heading=f"New message from {obj.name}", details=_contact_rows(obj) + _site_rows(obj))
    elif kind == "meeting":
        instant = obj.meeting_type == "instant"
        email = Email(
            subject=(f"[URGENT] Instant meeting request - {obj.name}" if instant
                     else f"[Meeting] Scheduled meeting request - {obj.name}"),
            badge="Instant meeting" if instant else "Meeting request", urgent=instant,
            heading=f"{'Instant' if instant else 'Scheduled'} Google Meet request from {obj.name}",
            details=_contact_rows(obj) + [
                ("Type", obj.get_meeting_type_display()),
                ("Preferred time", _when(obj.preferred_at) or "NOW"),
                ("Visitor type", obj.get_visitor_type_display() or "-"),
                *_site_rows(obj),
            ],
            button=desk,
        )
        if obj.is_live:  # the visitor's page is waiting for the link right now
            email.alert = ("THE VISITOR IS WAITING ON THE WEBSITE FOR THE LINK.\n"
                           "Create a Meet link in your Google account and paste it in the Meeting desk.")
        else:
            email.outro = ["Action: create a Google Meet link in your Google account and paste it into this "
                           "request in the admin; saving it emails the link to the visitor."]
    else:
        email = Email(
            subject=f"[Career] Application from {obj.name}" + (f" - {obj.job_title}" if obj.job_title else ""),
            badge="Career application",
            heading=f"Job application from {obj.name}",
            details=_contact_rows(obj) + [
                ("Position", obj.job_title or "General application"),
                ("Resume", "Attached to this email" if obj.resume else "Not provided"),
            ],
        )
    email.details.append(("Received", _when(obj.created_at)))
    email.message = obj.message or "-"
    email.signoff = False
    email.footer_note = reply_note
    return email


VISITOR_FOOTER = "You are receiving this email because you contacted Express Tradecom through our website."


def _visitor_message(obj, kind):
    """The acknowledgement to the visitor or applicant."""
    hello = f"Hello {obj.name},"
    if kind == "meeting":
        when = (f"for {_when(obj.preferred_at, '%d %b %Y at %H:%M %Z')}" if obj.preferred_at
                else "- our team will respond as soon as possible")
        return Email(
            subject=f"{SITE}: we received your meeting request",
            heading="We received your meeting request", greeting=hello,
            intro=[f"Thank you. We have received your Google Meet request {when}.",
                   "We will send you the meeting link by email or WhatsApp."],
            details=[("Meeting", obj.get_meeting_type_display()),
                     ("Preferred time", _when(obj.preferred_at) or "As soon as possible")],
            footer_note=VISITOR_FOOTER,
        )
    if kind == "career":
        return Email(
            subject=f"{SITE}: we received your application",
            heading="Thank you for applying", greeting=hello,
            intro=[f"Thank you for your interest in working with {SITE}. We have received your application "
                   "and will contact you if there is a suitable opening."],
            details=[("Position", obj.job_title or "General application"),
                     ("Resume", "Received" if obj.resume else "")],
            footer_note=VISITOR_FOOTER,
        )
    about = f" about {obj.product_name}" if kind == "product" else ""
    email = Email(
        subject=f"{SITE}: we received your enquiry",
        heading="Thank you for getting in touch", greeting=hello,
        intro=[f"Thank you for contacting {SITE}{about}. Our team will get back to you shortly."],
        details=[("Product", obj.product_name)] if kind == "product" else [],
        message=obj.message or None, message_label="Your message",
        footer_note=VISITOR_FOOTER,
    )
    if _live_meeting(obj):
        email.alert = ("You asked for a Google Meet call. The link will appear on the website page you are on "
                       "as soon as our team is ready, and we will email it to you too.")
    return email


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
            attachments = []
            if kind == "career" and obj.resume:
                with obj.resume.open("rb") as fh:
                    name = f"resume-{obj.name}{obj.resume.name[obj.resume.name.rfind('.'):]}"
                    mime = mimetypes.guess_type(obj.resume.name)[0] or "application/octet-stream"
                    attachments.append((name, fh.read(), mime))
            _send(_team_message(obj, kind),
                _recipients(setting, kind), reply_to=obj.email, attachments=attachments,
                urgent=(kind == "meeting" and obj.meeting_type == "instant") or bool(_live_meeting(obj)))
            updates["team_notified_at"] = timezone.now()
        except Exception as exc:
            logger.exception("Team notification failed for %s %s", kind, pk)
            errors.append(f"team: {exc}")

    if not obj.visitor_confirmed_at:
        try:
            _send(_visitor_message(obj, kind), [obj.email])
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
    email = Email(
        subject=f"{SITE}: your Google Meet link",
        badge="Meeting link", heading="Your Google Meet link is ready", greeting=f"Hello {obj.name},",
        intro=[f"Your Google Meet with {SITE} is ready. Use the button below to join."],
        details=[("Scheduled time", _when(obj.preferred_at))],
        button=("Join Meeting", obj.meet_link), button_color=GREEN,
        outro=["Open the link at the meeting time to join. No sign-up is needed."],
        footer_note=VISITOR_FOOTER,
    )
    link = obj.meet_link
    try:
        _send(email, [obj.email], urgent=obj.meeting_type == "instant")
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
