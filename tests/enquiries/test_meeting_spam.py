"""Repeat meeting requests and bots: one visitor (matched by email or phone, whatever their IP)
cannot open a second request while one is open, nor send more than a few a day; each IP has its
own burst and hourly limits for meeting requests."""
import json
from datetime import timedelta

import pytest
from django.core import mail
from django.core.cache import cache
from django.utils import timezone

from apps.catalog.models import Category, Product
from apps.enquiries import services
from apps.enquiries.models import MeetingRequest, ProductEnquiry

pytestmark = [
    pytest.mark.django_db,
    pytest.mark.skip(reason="meeting spam rules are switched off for now (see MeetingRequestView in views.py)"),
]

INSTANT = "/api/v1/meetings/instant/"
SCHEDULED = "/api/v1/meetings/scheduled/"
PRODUCT = "/api/v1/enquiries/product/"


@pytest.fixture(autouse=True)
def fresh_throttles():
    cache.clear()  # throttle counters live in the cache
    yield
    cache.clear()


def later(days=2):
    return (timezone.now() + timedelta(days=days)).isoformat()


def visitor(**extra):
    return {"name": "Kiran", "email": "kiran@example.com", "phone": "98765 43210", **extra}


def send(client, url, payload, ip="203.0.113.5"):
    return client.post(url, json.dumps(payload), content_type="application/json", REMOTE_ADDR=ip)


def test_a_second_live_request_from_the_same_visitor_is_refused(client, site_setting):
    assert send(client, INSTANT, visitor()).status_code == 201
    emails_before = len(mail.outbox)
    again = send(client, INSTANT, visitor(), ip="198.51.100.7")  # a new IP does not help
    assert again.status_code == 429
    body = again.json()
    assert body["status"] == "error" and "already have a meeting request" in body["message"]
    assert "token" not in again.content.decode()  # never hands out the first request's token
    assert MeetingRequest.objects.count() == 1 and len(mail.outbox) == emails_before  # no new alert


@pytest.mark.parametrize("same", [
    {"email": "KIRAN@example.com ", "phone": "91234 00000"},       # same email, other phone
    {"email": "someone@example.com", "phone": "+91 98765-43210"},  # same phone, written differently
    {"email": "someone@example.com", "phone": "098765 43210"},
])
def test_the_visitor_is_recognised_by_email_or_phone(client, site_setting, same):
    send(client, INSTANT, visitor())
    assert send(client, INSTANT, visitor(**same), ip="198.51.100.9").status_code == 429


def test_different_visitors_are_not_affected(client, site_setting):
    send(client, INSTANT, visitor())
    other = visitor(email="asha@example.com", phone="91234 56789", name="Asha")
    assert send(client, INSTANT, other, ip="198.51.100.10").status_code == 201


def test_a_finished_request_does_not_block_a_new_one(client, site_setting):
    send(client, INSTANT, visitor())
    MeetingRequest.objects.update(status=MeetingRequest.MeetingStatus.COMPLETED)
    assert send(client, INSTANT, visitor(), ip="198.51.100.11").status_code == 201


def test_scheduled_and_live_requests_are_counted_separately(client, site_setting):
    assert send(client, INSTANT, visitor()).status_code == 201
    assert send(client, SCHEDULED, visitor(preferred_at=later()), ip="198.51.100.12").status_code == 201
    assert send(client, SCHEDULED, visitor(preferred_at=later(3)), ip="198.51.100.13").status_code == 429


def test_daily_limit_per_visitor(client, site_setting, settings):
    settings.MEETING_MAX_PER_CONTACT_PER_DAY = 3
    for i in range(3):
        assert send(client, INSTANT, visitor(), ip=f"198.51.100.{20 + i}").status_code == 201
        MeetingRequest.objects.update(status=MeetingRequest.MeetingStatus.CANCELLED)  # not open any more
    res = send(client, INSTANT, visitor(), ip="198.51.100.30")
    assert res.status_code == 429 and "several meeting requests today" in res.json()["message"]
    # requests older than a day no longer count
    MeetingRequest.objects.update(created_at=timezone.now() - timedelta(hours=25))
    assert send(client, INSTANT, visitor(), ip="198.51.100.31").status_code == 201


def test_burst_limit_per_ip(client, site_setting, monkeypatch):
    from apps.enquiries.views import BurstRateThrottle

    # the real default (2/min); test settings raise every limit so other tests are not throttled
    monkeypatch.setattr(BurstRateThrottle, "THROTTLE_RATES",
                        {**BurstRateThrottle.THROTTLE_RATES, "meetings_burst": "2/min"})
    codes = [send(client, INSTANT, visitor(email=f"bot{i}@example.com", phone=f"90000000{i:02d}")).status_code
             for i in range(4)]
    assert codes == [201, 201, 429, 429]  # many different "visitors" from one IP
    assert send(client, INSTANT, visitor(email="real@example.com", phone="9111111111"),
                ip="198.51.100.40").status_code == 201  # other IPs are unaffected


def test_meeting_endpoints_use_their_own_limits():
    from apps.enquiries.views import InstantMeetingView, ScheduledMeetingView

    for view in (InstantMeetingView, ScheduledMeetingView):
        assert view.throttle_scope == "meetings" and view.throttle_burst_scope == "meetings_burst"
    from django.conf import settings as dj

    from config.settings import base
    assert base.REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"]["meetings_burst"] == "2/min"
    assert base.REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"]["meetings"] == "6/hour"
    assert dj.MEETING_DUPLICATE_HOURS == 24 and dj.MEETING_MAX_PER_CONTACT_PER_DAY == 5


def test_product_enquiry_is_kept_but_no_second_meeting(client, site_setting):
    product = Product.objects.create(name="Arteor", category=Category.objects.create(name="Switches"),
                                     is_active=True)
    payload = {**visitor(), "product": product.slug, "preferred_contact": "google_meet"}
    assert send(client, PRODUCT, payload).status_code == 201
    second = send(client, PRODUCT, payload, ip="198.51.100.50")
    assert second.status_code == 201  # the enquiry is a real lead: always saved
    assert ProductEnquiry.objects.count() == 2 and MeetingRequest.objects.count() == 1
    assert ProductEnquiry.objects.order_by("-pk").first().meeting is None


def test_refusals_are_logged(client, site_setting, caplog):
    send(client, INSTANT, visitor())
    send(client, INSTANT, visitor(), ip="198.51.100.60")
    assert "Meeting request refused (duplicate" in caplog.text and "198.51.100.60" in caplog.text


def test_block_reason_unit():
    assert services.meeting_block_reason("a@example.com", "9876543210", "instant") is None
    services.create_meeting(meeting_type="instant", name="A", email="a@example.com", phone="9876543210", live=True)
    assert services.meeting_block_reason("A@Example.com", "", "instant") == "duplicate"
    assert services.meeting_block_reason("b@example.com", "+91 98765 43210", "instant") == "duplicate"
    assert services.meeting_block_reason("b@example.com", "1234", "instant") is None  # too short to match on
