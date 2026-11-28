"""GET /api/v1/meetings/<token>/status/: what the visitor's page sees while waiting for the link."""
from datetime import timedelta

import pytest
from django.core import mail
from django.utils import timezone
from rest_framework.throttling import ScopedRateThrottle

from apps.enquiries import services
from apps.enquiries.models import MeetingRequest

pytestmark = pytest.mark.django_db

LINK = "https://meet.google.com/abc-defg-hij"
OTHER = "https://meet.google.com/xyz-abcd-efg"


def make_live(**kw):
    return services.create_meeting(
        meeting_type="instant", name="Kiran", email="kiran@example.com", phone="9876543210", live=True, **kw)


def url(token):
    return f"/api/v1/meetings/{token}/status/"


def poll(client, meeting):
    res = client.get(url(meeting.public_token))
    assert res.status_code == 200
    return res.json()["data"]


def age(meeting, **delta):
    """Make the meeting look older (no time-freezing library is installed)."""
    MeetingRequest.objects.filter(pk=meeting.pk).update(created_at=timezone.now() - timedelta(**delta))


# ---- the four states ----------------------------------------------------------------------------

def test_waiting_until_a_link_is_provided(client):
    m = make_live()
    body = poll(client, m)
    assert body["state"] == "waiting" and body["wait_seconds"] == 300 and 0 <= body["elapsed_seconds"] < 5
    assert set(body) == {"state", "elapsed_seconds", "wait_seconds"}


def test_ready_the_moment_the_link_is_saved_even_though_no_email_was_sent_yet(client):
    m = make_live()
    services.set_meet_link(m.pk, LINK)  # email is only queued (on_commit never runs inside this test)
    body = poll(client, m)
    assert body == {"state": "ready", "meet_link": LINK}
    assert mail.outbox == []


def test_ready_even_if_the_email_fails(client, django_capture_on_commit_callbacks, monkeypatch):
    m = make_live()
    monkeypatch.setattr("apps.enquiries.delivery.send_email",
                        lambda *a, **k: (_ for _ in ()).throw(OSError("smtp down")))
    with django_capture_on_commit_callbacks(execute=True):
        services.set_meet_link(m.pk, LINK)
    m.refresh_from_db()
    assert m.link_attempts == 1 and "smtp down" in m.link_error  # the email failed...
    assert poll(client, m) == {"state": "ready", "meet_link": LINK}  # ...the visitor still has the link


def test_delayed_after_the_wait_with_a_helpful_message(client):
    m = make_live()
    age(m, seconds=301)
    body = client.get(url(m.public_token)).json()
    assert body == {"status": "success", "message": "Our team will email you the link shortly.",
                    "data": {"state": "delayed"}}


def test_a_late_link_still_arrives_after_the_delayed_message(client):
    m = make_live()
    age(m, minutes=10)
    assert poll(client, m)["state"] == "delayed"
    services.set_meet_link(m.pk, LINK)
    assert poll(client, m) == {"state": "ready", "meet_link": LINK}


@pytest.mark.parametrize("status", ["completed", "cancelled"])
def test_closed_when_staff_finish_or_cancel_and_the_link_is_hidden(client, status):
    m = make_live()
    services.set_meet_link(m.pk, LINK)
    MeetingRequest.objects.filter(pk=m.pk).update(status=status)
    assert poll(client, m) == {"state": "closed"}


def test_closed_after_the_ttl_and_the_link_is_hidden(client, settings):
    m = make_live()
    services.set_meet_link(m.pk, LINK)
    age(m, seconds=settings.MEETING_LINK_TTL_SECONDS + 60)
    assert poll(client, m) == {"state": "closed"}


def test_changing_the_link_while_the_visitor_waits_shows_the_new_link(client):
    m = make_live()
    services.set_meet_link(m.pk, LINK)
    assert poll(client, m)["meet_link"] == LINK
    services.set_meet_link(m.pk, OTHER)
    assert poll(client, m)["meet_link"] == OTHER


def test_clearing_the_link_goes_back_to_waiting(client):
    m = make_live()
    services.set_meet_link(m.pk, LINK)
    services.set_meet_link(m.pk, "")
    assert poll(client, m)["state"] == "waiting"


# ---- unknown / wrong tokens -----------------------------------------------------------------------

def test_unknown_token_is_a_plain_404(client):
    res = client.get(url("A" * 43))
    assert res.status_code == 404 and res.json() == {"status": "error", "message": "Not found.", "errors": None}


# (A token containing "/" is a different URL path altogether, so it gets Django's ordinary 404.)
@pytest.mark.parametrize("token", ["short", "A" * 42, "A" * 44, "a b" * 15, "<script>alert(1)<>", "ünïcödé" * 7])
def test_wrongly_shaped_tokens_get_the_identical_404_without_a_database_query(client, django_assert_num_queries, token):
    with django_assert_num_queries(0):
        res = client.get(url(token))
    assert res.status_code == 404 and res.json() == {"status": "error", "message": "Not found.", "errors": None}


def test_scheduled_meetings_cannot_be_polled(client):
    scheduled = services.create_meeting(meeting_type="scheduled", name="A", email="a@example.com",
                                        phone="9876543210", preferred_at=timezone.now() + timedelta(days=1))
    assert scheduled.public_token is None
    assert client.get(url("A" * 43)).status_code == 404
    assert client.get(url("None")).status_code == 404


def test_the_link_is_only_given_for_the_exact_token(client):
    a, b = make_live(), make_live()
    services.set_meet_link(a.pk, LINK)
    assert poll(client, b)["state"] == "waiting"  # b's token never reveals a's link


# ---- privacy, caching, throttling ------------------------------------------------------------------

def test_responses_never_contain_personal_data(client):
    m = make_live(message="private message", visitor_type="retailer")
    for state in ("waiting", "delayed", "ready", "closed"):
        MeetingRequest.objects.filter(pk=m.pk).update(
            meet_link=LINK if state == "ready" else "", status="cancelled" if state == "closed" else "new",
            created_at=timezone.now() - timedelta(minutes=10 if state == "delayed" else 0))
        text = client.get(url(m.public_token)).content.decode()
        for secret in ("Kiran", "kiran@example.com", "9876543210", "private message", "retailer"):
            assert secret not in text, (state, secret)


def test_polling_is_never_cached_but_normal_public_reads_still_are(client):
    m = make_live()
    cc = client.get(url(m.public_token))["Cache-Control"]
    assert "no-store" in cc and "max-age=60" not in cc and "public" not in cc
    assert "public" in client.get("/api/v1/visitor-types/")["Cache-Control"]  # unchanged elsewhere
    assert "no-store" in client.get(url("A" * 43))["Cache-Control"]  # errors too


def test_polling_is_rate_limited_per_client(client, monkeypatch):
    monkeypatch.setitem(ScopedRateThrottle.THROTTLE_RATES, "meeting_status", "3/min")
    m = make_live()
    assert [client.get(url(m.public_token)).status_code for _ in range(5)] == [200, 200, 200, 429, 429]


def test_polling_does_not_use_up_the_form_submission_limit(client, post, monkeypatch, site_setting):
    monkeypatch.setitem(ScopedRateThrottle.THROTTLE_RATES, "forms", "2/hour")
    m = make_live()
    for _ in range(20):
        assert client.get(url(m.public_token)).status_code == 200
    payload = '{"name":"A","email":"a@example.com","message":"m"}'
    assert post("/api/v1/enquiries/contact/", payload, content_type="application/json").status_code == 201


def test_polling_costs_one_query(client, django_assert_num_queries):
    m = make_live()
    with django_assert_num_queries(1):
        client.get(url(m.public_token))
