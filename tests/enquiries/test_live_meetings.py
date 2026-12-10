"""Live Meet requests: what the visitor gets back when they submit, and how the enquiry and its
meeting are created together."""
import json
from datetime import timedelta

import pytest
from django.core import mail
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.enquiries.models import MeetingRequest, ProductEnquiry
from apps.enquiries.services import create_meeting

pytestmark = pytest.mark.django_db

INSTANT = "/api/v1/meetings/instant/"
SCHEDULED = "/api/v1/meetings/scheduled/"
PRODUCT = "/api/v1/enquiries/product/"


def future(days=2):
    return (timezone.now() + timedelta(days=days)).isoformat()


def visitor(**extra):
    return {"name": "Kiran", "email": "kiran@example.com", "phone": "98765 43210", **extra}


def send(post, url, payload):
    return post(url, json.dumps(payload), content_type="application/json")


def enquiry(product, **extra):
    return visitor(product=product.slug, **extra)


# ---- instant meeting requests -------------------------------------------------------------------

def test_instant_request_returns_a_token_and_poll_url(post, site_setting):
    res = send(post, INSTANT, visitor())
    assert res.status_code == 201
    meeting = res.json()["data"]["meeting"]
    assert len(meeting["token"]) == 43 and meeting["state"] == "waiting"
    assert meeting["poll_url"] == f"/api/v1/meetings/{meeting['token']}/status/"
    assert (meeting["poll_after_seconds"], meeting["wait_seconds"]) == (3, 300)
    row = MeetingRequest.objects.get()
    assert row.public_token == meeting["token"] and row.is_live and row.meeting_type == "instant"
    assert res.json()["status"] == "success" and res.json()["message"]  # the thank-you text


def test_each_request_gets_its_own_unguessable_token(post, site_setting):
    tokens = {send(post, INSTANT, visitor(email=f"v{i}@example.com", phone=f"9876500{i:03d}")).json()["data"]["meeting"]["token"]
              for i in range(5)}  # five different visitors (one visitor cannot open five requests)
    assert len(tokens) == 5


def test_scheduled_request_is_unchanged_and_not_live(post, site_setting):
    res = send(post, SCHEDULED, visitor(preferred_at=future()))
    assert res.status_code == 201 and res.json()["data"] is None
    row = MeetingRequest.objects.get()
    assert row.public_token is None and not row.is_live


def test_honeypot_returns_the_same_shape_but_saves_nothing_and_cannot_be_polled(post, client, site_setting):
    res = send(post, INSTANT, visitor(website="spam"))
    assert res.status_code == 201
    fake = res.json()["data"]["meeting"]
    assert len(fake["token"]) == 43 and fake["poll_url"].endswith("/status/")
    assert MeetingRequest.objects.count() == 0 and mail.outbox == []
    assert client.get(fake["poll_url"]).status_code == 404


def test_instant_team_email_points_staff_to_the_meeting_desk(post, site_setting, settings):
    send(post, INSTANT, visitor())
    team = mail.outbox[0]
    assert team.subject.startswith("[URGENT]") and team.extra_headers["X-Priority"] == "1"
    assert "WAITING ON THE WEBSITE" in team.body
    assert f"{settings.API_BASE_URL}/{settings.ADMIN_URL}enquiries/meetingrequest/desk/" in team.body


# ---- product enquiries that choose Google Meet --------------------------------------------------

def test_meet_enquiry_without_a_time_creates_one_live_instant_meeting(post, product, site_setting):
    res = send(post, PRODUCT, enquiry(product, preferred_contact="google_meet", message="Need 50 pcs"))
    assert res.status_code == 201
    live = res.json()["data"]["meeting"]
    assert len(live["token"]) == 43

    assert MeetingRequest.objects.count() == 1 and ProductEnquiry.objects.count() == 1
    row, enq = MeetingRequest.objects.get(), ProductEnquiry.objects.get()
    assert enq.meeting == row and row.product_enquiry == enq
    assert row.public_token == live["token"] and row.meeting_type == "instant" and row.preferred_at is None
    assert "Ring Light" in row.message and "Need 50 pcs" in row.message
    assert (row.name, row.email, row.phone) == (enq.name, enq.email, enq.phone)


def test_live_product_enquiry_sends_exactly_one_urgent_team_email_and_one_ack(post, product, site_setting, settings):
    send(post, PRODUCT, enquiry(product, preferred_contact="google_meet"))
    assert len(mail.outbox) == 2  # not four: the spawned meeting must not send its own copies
    team, visitor_ack = mail.outbox
    assert team.subject.startswith("[URGENT] Meet now: Ring Light")
    assert team.extra_headers["X-Priority"] == "1" and "WAITING ON THE WEBSITE" in team.body
    assert "enquiries/meetingrequest/desk/" in team.body and "Product: Ring Light" in team.body
    assert visitor_ack.to == ["kiran@example.com"] and "link will appear on the website" in visitor_ack.body


def test_retry_command_does_not_send_duplicates_for_the_spawned_meeting(post, product, site_setting):
    send(post, PRODUCT, enquiry(product, preferred_contact="google_meet"))
    before = len(mail.outbox)
    meeting = MeetingRequest.objects.get()
    assert meeting.delivery_complete  # pre-marked: covered by the enquiry's own emails
    call_command("retry_failed_deliveries", "--min-age-minutes", "0")
    assert len(mail.outbox) == before


def test_meet_enquiry_with_a_time_creates_a_scheduled_meeting_that_is_not_live(post, product, site_setting):
    when = future(3)
    res = send(post, PRODUCT, enquiry(product, preferred_contact="google_meet", callback_at=when))
    assert res.status_code == 201 and res.json()["data"] is None
    row = MeetingRequest.objects.get()
    assert row.meeting_type == "scheduled" and row.public_token is None and not row.is_live
    assert row.preferred_at == ProductEnquiry.objects.get().callback_at
    assert mail.outbox[0].subject.startswith("[Enquiry]")  # not urgent: the team confirms a time


@pytest.mark.parametrize("contact", ["call", "email"])
def test_other_contact_methods_create_no_meeting(post, product, site_setting, contact):
    res = send(post, PRODUCT, enquiry(product, preferred_contact=contact))
    assert res.status_code == 201 and res.json()["data"] is None
    assert MeetingRequest.objects.count() == 0 and ProductEnquiry.objects.get().meeting is None


def test_honeypot_on_a_meet_enquiry_fakes_a_token_and_saves_nothing(post, product, site_setting):
    res = send(post, PRODUCT, enquiry(product, preferred_contact="google_meet", website="spam"))
    assert res.status_code == 201 and len(res.json()["data"]["meeting"]["token"]) == 43
    assert ProductEnquiry.objects.count() == 0 and MeetingRequest.objects.count() == 0 and mail.outbox == []


def test_honeypot_on_a_plain_enquiry_stays_plain(post, product, site_setting):
    res = send(post, PRODUCT, enquiry(product, preferred_contact="call", website="spam"))
    assert res.status_code == 201 and res.json()["data"] is None


def test_enquiry_and_meeting_are_saved_together_or_not_at_all(client, product, site_setting, monkeypatch):
    """If saving the enquiry fails after the meeting was created, the meeting must not be left behind.
    The visitor gets the common JSON error (not a crash page)."""
    from rest_framework import serializers

    def boom(self, validated_data):
        raise RuntimeError("database trouble")

    client.raise_request_exception = False
    monkeypatch.setattr(serializers.ModelSerializer, "create", boom)
    res = client.post(PRODUCT, json.dumps(enquiry(product, preferred_contact="google_meet")),
                      content_type="application/json")
    assert res.status_code == 500 and res.json()["status"] == "error"
    assert MeetingRequest.objects.count() == 0 and ProductEnquiry.objects.count() == 0


def test_invalid_enquiry_creates_nothing(post, product, site_setting):
    res = send(post, PRODUCT, enquiry(product, preferred_contact="google_meet", phone="abc"))
    assert res.status_code == 400 and MeetingRequest.objects.count() == 0


# ---- the model ------------------------------------------------------------------------------------

def test_many_meetings_can_have_no_token_but_tokens_are_unique():
    for _ in range(3):
        create_meeting(meeting_type="scheduled", name="A", email="a@example.com", phone="9876543210",
                       preferred_at=timezone.now() + timedelta(days=1))
    assert MeetingRequest.objects.filter(public_token__isnull=True).count() == 3

    live = create_meeting(meeting_type="instant", name="A", email="a@example.com", phone="9876543210", live=True)
    assert len(live.public_token) == 43
    with pytest.raises(IntegrityError), transaction.atomic():
        MeetingRequest.objects.create(
            meeting_type="instant", name="B", email="b@example.com", phone="9876543210",
            public_token=live.public_token)


def test_staff_never_see_the_visitors_secret_token_in_the_admin(admin_client):
    live = create_meeting(meeting_type="instant", name="A", email="a@example.com", phone="9876543210", live=True)
    page = admin_client.get(f"/admin/enquiries/meetingrequest/{live.pk}/change/").content.decode()
    assert live.public_token not in page
    assert live.public_token not in admin_client.get("/admin/enquiries/meetingrequest/").content.decode()
