"""Live Google Meet requests: creating them, giving staff's pasted link to the visitor, and
working out what the visitor's page should show.

No Google API is involved. A staff member creates the Meet link in their own Google account and
pastes it in (admin form or the Meeting desk); both paths go through `set_meet_link` /
`apply_link_change` so there is one set of rules.
"""
import logging
import re
import secrets
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from apps.common.background import run_in_background

from .delivery import deliver_meet_link
from .models import MeetingRequest, validate_meet_link

logger = logging.getLogger(__name__)


class ClaimConflict(Exception):
    """Someone else is handling this request."""

    def __init__(self, meeting, now=None):
        self.holder = staff_name(meeting.assigned_to)
        self.seconds_ago = int(((now or timezone.now()) - meeting.assigned_at).total_seconds()) if meeting.assigned_at else 0
        super().__init__(f"{self.holder} is handling this request.")


class LinkNotShared(Exception):
    """A request cannot be completed before the Meet link was shared with the visitor."""


class NotYourClaim(Exception):
    """Only the person handling a request can release it."""


def staff_name(user):
    return (user.get_full_name() or user.get_username()) if user else ""


CLOSED_STATUSES = (MeetingRequest.MeetingStatus.COMPLETED, MeetingRequest.MeetingStatus.CANCELLED)
DELAYED_MESSAGE = "Our team will email you the link shortly."
# What `message` says for each state of GET /meetings/{token}/status/
STATE_MESSAGES = {
    "waiting": "Waiting for the Meet link.",
    "ready": "Your Google Meet link is ready.",
    "delayed": DELAYED_MESSAGE,
    "closed": "This meeting request has ended.",
}


def new_public_token():
    """256-bit unguessable id (43 URL-safe characters) that lets the visitor's page poll one meeting."""
    return secrets.token_urlsafe(32)


# ---- repeat requests and spam ------------------------------------------------------------------
# A visitor (or a bot reusing one email or phone) must not be able to fill the team's queue and
# inbox. Rate limits per IP are in the views; these rules are per contact, so they still hold when
# a bot changes IP address.

OPEN_STATUSES = (MeetingRequest.MeetingStatus.NEW, MeetingRequest.MeetingStatus.LINK_SHARED)
DUPLICATE_MESSAGE = ("You already have a meeting request with us. Our team will contact you shortly "
                     "at the email or phone number you gave.")
LIMIT_MESSAGE = ("You have sent several meeting requests today. Please wait for our team to contact "
                 "you, or try again tomorrow.")


def _phone_key(phone):
    """Last 10 digits: '+91 98765 43210', '09876543210' and '9876543210' are the same number."""
    digits = re.sub(r"\D", "", phone or "")
    return digits[-10:] if len(digits) >= 7 else ""


def _same_contact(meetings, email, phone):
    """The meetings (dicts with email/phone) that share the email address or the phone number."""
    email = (email or "").strip().lower()
    phone = _phone_key(phone)
    return [m for m in meetings
            if (email and m["email"].strip().lower() == email) or (phone and _phone_key(m["phone"]) == phone)]


def meeting_block_reason(email, phone, meeting_type, now=None):
    """Why a new meeting request from this contact must not be created, or None if it may be.

    "duplicate": the contact already has an open request of the same kind from the last
                 MEETING_DUPLICATE_HOURS (the team is on it; another one would only alert them again).
    "limit":     the contact sent MEETING_MAX_PER_CONTACT_PER_DAY requests in the last 24 hours.
    The checks look at one day of requests only, matched by email or by phone number.
    """
    now = now or timezone.now()
    recent = list(MeetingRequest.objects.filter(created_at__gte=now - timedelta(hours=24))
                  .values("email", "phone", "meeting_type", "status", "created_at"))
    mine = _same_contact(recent, email, phone)
    since = now - timedelta(hours=settings.MEETING_DUPLICATE_HOURS)
    if any(m["meeting_type"] == meeting_type and m["status"] in OPEN_STATUSES and m["created_at"] >= since
           for m in mine):
        return "duplicate"
    if len(mine) >= settings.MEETING_MAX_PER_CONTACT_PER_DAY:
        return "limit"
    return None


def log_blocked_meeting(reason, request, meeting_type):
    """A line in the log per refused request: a burst of these is a bot or a very impatient visitor."""
    ip = request.META.get("REMOTE_ADDR", "") if request is not None else ""
    logger.warning("Meeting request refused (%s, %s) from %s", reason, meeting_type, ip)


# ---- creating meetings -------------------------------------------------------------------------

def create_meeting(*, meeting_type, name, email, phone, visitor_type="", message="", preferred_at=None,
                   live=False, already_notified=False, location="", sqft="", subscribe_newsletter=False):
    """Create a MeetingRequest.

    live: the visitor is watching for the link, so it gets a public token (status polling).
    already_notified: the team and the visitor were already emailed by something else (a product
    enquiry sends its own emails), so mark both as done and `deliver()` will skip this row.
    """
    now = timezone.now()
    return MeetingRequest.objects.create(
        meeting_type=meeting_type, name=name, email=email, phone=phone, visitor_type=visitor_type,
        message=message[:2000], preferred_at=preferred_at, location=location[:250], sqft=sqft[:250],
        subscribe_newsletter=subscribe_newsletter,
        public_token=new_public_token() if live else None,
        team_notified_at=now if already_notified else None,
        visitor_confirmed_at=now if already_notified else None,
    )


def meeting_payload(meeting):
    """The `meeting` object returned to the browser right after a live request is submitted."""
    return {
        "token": meeting.public_token,
        "state": "waiting",
        "poll_url": reverse("meeting-status", kwargs={"token": meeting.public_token}),
        "poll_after_seconds": settings.MEETING_POLL_SECONDS,
        "wait_seconds": settings.MEETING_LIVE_WAIT_SECONDS,
    }


def fake_meeting_payload():
    """Same shape for a honeypot hit: nothing was saved, so polling it just returns 404."""
    token = new_public_token()
    return {
        "token": token,
        "state": "waiting",
        "poll_url": reverse("meeting-status", kwargs={"token": token}),
        "poll_after_seconds": settings.MEETING_POLL_SECONDS,
        "wait_seconds": settings.MEETING_LIVE_WAIT_SECONDS,
    }


# ---- who is handling a request ------------------------------------------------------------------

def claim_is_active(meeting, now=None):
    """Is somebody currently handling this request?

    - A claim on a LIVE request lapses MEETING_CLAIM_SECONDS after it was made if no link was
      provided yet (the person got distracted), so it is offered to everyone again.
    - Once a link was provided the claim stays: it records who handled the request, and replacing
      their link needs an explicit take-over.
    - Claims on scheduled requests do not lapse (nobody is watching a clock), but can be released
      or taken over."""
    if not meeting.assigned_to_id:
        return False
    if meeting.meet_link or not meeting.is_live:
        return True
    now = now or timezone.now()
    return meeting.assigned_at is not None and (now - meeting.assigned_at).total_seconds() < settings.MEETING_CLAIM_SECONDS


def claim_state(meeting, user, now=None):
    """'none' (free), 'mine' or 'other' from one staff member's point of view."""
    if not claim_is_active(meeting, now):
        return "none"
    return "mine" if meeting.assigned_to_id == user.pk else "other"


def claim_meeting(meeting_id, user, *, take_over=False):
    """First click wins. Returns (meeting, outcome) with outcome 'claimed', 'renewed' (already
    yours) or 'took_over'. Raises ClaimConflict when someone else holds it and take_over is False.
    The row is locked, so simultaneous clicks are serialised and exactly one wins."""
    with transaction.atomic():
        meeting = MeetingRequest.objects.select_for_update(of=("self",)).select_related("assigned_to").get(pk=meeting_id)
        now = timezone.now()
        outcome = "claimed"
        if claim_is_active(meeting, now):
            if meeting.assigned_to_id == user.pk:
                outcome = "renewed"
            elif take_over:
                outcome = "took_over"
            else:
                raise ClaimConflict(meeting, now)
        previous = meeting.assigned_to
        meeting.assigned_to, meeting.assigned_at = user, now
        # update_fields without updated_at: claiming is not an edit of the request's content
        meeting.save(update_fields=["assigned_to", "assigned_at"])
        meeting.previous_holder = previous
        return meeting, outcome


def release_meeting(meeting_id, user):
    """Give a request back to the pool. Only the current holder can do this."""
    with transaction.atomic():
        meeting = MeetingRequest.objects.select_for_update().get(pk=meeting_id)
        if meeting.assigned_to_id != user.pk:
            raise NotYourClaim("Only the person handling this request can release it.")
        meeting.assigned_to = meeting.assigned_at = None
        meeting.save(update_fields=["assigned_to", "assigned_at"])
        return meeting


def complete_meeting(meeting_id, user):
    """The call is over: mark the request completed (which also closes the product enquiry it came
    from). Same ownership rule as pasting a link: if a colleague is handling it, take it over first.
    Only possible once the Meet link has been shared (a click before that is almost always a
    mistake). Whoever completes an unclaimed request is recorded as its handler.
    Returns (meeting, changed). Raises ClaimConflict or LinkNotShared."""
    with transaction.atomic():
        meeting = MeetingRequest.objects.select_for_update(of=("self",)).select_related("assigned_to").get(pk=meeting_id)
        now = timezone.now()
        if claim_is_active(meeting, now) and meeting.assigned_to_id != user.pk:
            raise ClaimConflict(meeting, now)
        if meeting.status == MeetingRequest.MeetingStatus.COMPLETED:
            return meeting, False
        if not meeting.meet_link:
            raise LinkNotShared("Share the Meet link with the visitor first, then mark the request completed.")
        meeting.status = MeetingRequest.MeetingStatus.COMPLETED
        fields = ["status", "updated_at"]
        if not claim_is_active(meeting, now):
            meeting.assigned_to, meeting.assigned_at = user, now
            fields += ["assigned_to", "assigned_at"]
        meeting.save(update_fields=fields)  # save() also moves the linked product enquiry to "closed"
        return meeting, True


# ---- the link ---------------------------------------------------------------------------------

def apply_link_change(meeting):
    """Call after `meeting.meet_link` was changed (not saved yet): a new link must be emailed
    again, and clearing the link undoes 'link shared'."""
    meeting.link_sent_at = None
    meeting.link_attempts = 0
    meeting.link_error = ""
    if not meeting.meet_link and meeting.status == MeetingRequest.MeetingStatus.LINK_SHARED:
        meeting.status = MeetingRequest.MeetingStatus.NEW


def queue_link_email(meeting):
    """Email the visitor the link after the current transaction commits (in a background thread).
    Returns True if an email was queued."""
    if not meeting.link_pending:
        return False
    transaction.on_commit(lambda: run_in_background(deliver_meet_link, meeting.pk))
    return True


def set_meet_link(meeting_id, link, user=None):
    """Staff pasted a link (Meeting desk). Validates, saves, emails the visitor.

    With a `user`: pasting claims the request for them if nobody holds it, and raises
    ClaimConflict if someone else does (they must take it over first). Without a user (scripts,
    tests) no ownership rules apply.

    Raises django ValidationError for a bad link. Returns (meeting, changed). The row is locked
    so two staff pasting at once cannot interleave. The visitor's page shows the link on its next
    poll, whether or not the email succeeds."""
    link = (link or "").strip()
    validate_meet_link(link)
    with transaction.atomic():
        meeting = MeetingRequest.objects.select_for_update(of=("self",)).select_related("assigned_to").get(pk=meeting_id)
        now = timezone.now()
        if user is not None and claim_is_active(meeting, now) and meeting.assigned_to_id != user.pk:
            raise ClaimConflict(meeting, now)
        if link == meeting.meet_link:
            return meeting, False
        meeting.meet_link = link
        apply_link_change(meeting)
        fields = ["meet_link", "link_sent_at", "link_attempts", "link_error", "status", "updated_at"]
        if user is not None and link:  # whoever provides the link is the one handling it
            meeting.assigned_to, meeting.assigned_at = user, now
            fields += ["assigned_to", "assigned_at"]
        meeting.save(update_fields=fields)
        queue_link_email(meeting)
    return meeting, True


# ---- what the visitor's page shows --------------------------------------------------------------

def live_status(meeting, now=None):
    """What the visitor's poll returns (`data`). Never includes personal data; the link only when ready."""
    now = now or timezone.now()
    age = (now - meeting.created_at).total_seconds()
    if meeting.status in CLOSED_STATUSES or age > settings.MEETING_LINK_TTL_SECONDS:
        return {"state": "closed"}
    if meeting.meet_link:  # ready the instant the link is saved; the email is not awaited
        return {"state": "ready", "meet_link": meeting.meet_link}
    wait = settings.MEETING_LIVE_WAIT_SECONDS
    if age < wait:
        return {"state": "waiting", "elapsed_seconds": int(age), "wait_seconds": wait}
    return {"state": "delayed"}


# ---- the Meeting desk ---------------------------------------------------------------------------

def desk_queryset(now=None):
    """Live requests that are not finished yet, newest first: visitors still waiting for a link, and
    calls in progress (link sent) until staff mark them completed (or they pass the TTL)."""
    now = now or timezone.now()
    ttl_cutoff = now - timedelta(seconds=settings.MEETING_LINK_TTL_SECONDS)
    return (
        MeetingRequest.objects.filter(public_token__isnull=False, created_at__gte=ttl_cutoff)
        .exclude(status__in=CLOSED_STATUSES)
        .select_related("product_enquiry", "assigned_to")
        .order_by("-created_at")[:50]
    )


def desk_scheduled_queryset():
    """Scheduled requests that are not finished: still to confirm, or confirmed and waiting to take
    place until marked completed (no alerts; soonest first)."""
    return (
        MeetingRequest.objects.filter(meeting_type=MeetingRequest.Type.SCHEDULED)
        .exclude(status__in=CLOSED_STATUSES)
        .select_related("product_enquiry", "assigned_to")
        .order_by("preferred_at", "created_at")[:30]
    )
