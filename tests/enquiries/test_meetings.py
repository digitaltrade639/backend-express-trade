import json
from datetime import timedelta

import pytest
from django.core import mail
from django.core.management import call_command
from django.utils import timezone

from apps.enquiries.models import MeetingRequest

pytestmark = pytest.mark.django_db

SCHEDULED = "/api/v1/meetings/scheduled/"
INSTANT = "/api/v1/meetings/instant/"
LINK = "https://meet.google.com/abc-defg-hij"


def future(days=2):
    return (timezone.now() + timedelta(days=days)).isoformat()


def base(**extra):
    return {"name": "Kiran", "email": "kiran@example.com", "phone": "98765 43210", **extra}


def send(post, url, payload):
    return post(url, json.dumps(payload), content_type="application/json")


def make_meeting(**kw):
    defaults = dict(meeting_type="instant", name="Kiran", email="kiran@example.com", phone="9876543210")
    return MeetingRequest.objects.create(**{**defaults, **kw})


def paste_link(admin_client, capture, meeting, link):
    """Staff paste a link on the Meeting desk (the only place links are entered)."""
    with capture(execute=True):
        return admin_client.post(f"/admin/enquiries/meetingrequest/desk/{meeting.pk}/link/", {"link": link})


# ---- public API -------------------------------------------------------------------------

def test_scheduled_request(post, site_setting):
    res = send(post, SCHEDULED, base(preferred_at=future(), message="Demo please", visitor_type="consultant"))
    assert res.status_code == 201
    m = MeetingRequest.objects.get()
    assert m.meeting_type == "scheduled" and m.status == "new" and m.meet_link == ""
    assert m.delivery_complete
    team, visitor = mail.outbox
    assert team.subject.startswith("[Meeting]") and "X-Priority" not in team.extra_headers
    assert "paste it into this request" in team.body
    assert visitor.to == ["kiran@example.com"] and "Google Meet request for" in visitor.body


def test_instant_request_is_urgent_and_ignores_time(post, site_setting):
    res = send(post, INSTANT, base(preferred_at=future()))
    assert res.status_code == 201
    m = MeetingRequest.objects.get()
    assert m.meeting_type == "instant" and m.preferred_at is None
    team = mail.outbox[0]
    assert team.subject.startswith("[URGENT]")
    assert team.extra_headers["X-Priority"] == "1" and team.extra_headers["Importance"] == "High"
    assert "NOW" in team.body


@pytest.mark.parametrize("override", [
    {},  # missing preferred_at
    {"preferred_at": (timezone.now() - timedelta(hours=1)).isoformat()},
    {"preferred_at": (timezone.now() + timedelta(days=200)).isoformat()},
    {"preferred_at": "not a date"},
])
def test_scheduled_requires_valid_future_time(post, site_setting, override):
    assert send(post, SCHEDULED, base(**override)).status_code == 400
    assert MeetingRequest.objects.count() == 0 and mail.outbox == []


def test_instant_needs_no_time_but_validates_contact(post, site_setting):
    assert send(post, INSTANT, base()).status_code == 201
    assert send(post, INSTANT, base(phone="abc")).status_code == 400
    assert send(post, INSTANT, base(email="nope")).status_code == 400


def test_client_cannot_set_type_status_or_link(post, site_setting):
    send(post, SCHEDULED, base(preferred_at=future(), meeting_type="instant", status="completed",
                               meet_link=LINK))
    m = MeetingRequest.objects.get()
    assert (m.meeting_type, m.status, m.meet_link) == ("scheduled", "new", "")


def test_honeypot(post, site_setting):
    res = send(post, INSTANT, base(website="spam"))
    assert res.status_code == 201 and MeetingRequest.objects.count() == 0 and mail.outbox == []


# ---- admin: paste link -> emailed to visitor ------------------------------------------

def test_pasting_link_emails_visitor_and_marks_shared(admin_client, django_capture_on_commit_callbacks,
                                                      site_setting):
    m = make_meeting(preferred_at=timezone.now() + timedelta(days=1), meeting_type="scheduled")
    res = paste_link(admin_client, django_capture_on_commit_callbacks, m, LINK)
    assert res.status_code == 200
    m.refresh_from_db()
    assert m.status == "link_shared" and m.link_sent_at and m.link_error == ""
    assert len(mail.outbox) == 1
    msg = mail.outbox[0]
    assert msg.to == ["kiran@example.com"] and LINK in msg.body and "Scheduled time" in msg.body


@pytest.mark.parametrize("bad", [
    "https://evil.example/abc-defg-hij",
    "http://meet.google.com/abc-defg-hij",
    "https://meet.google.com.evil.com/abc-defg-hij",
    "https://meet.google.com/abc-defg-hij evil",
    "javascript:alert(1)",
    "https://meet.google.com/",
    "abc-defg-hij",
])
def test_non_meet_links_rejected(admin_client, django_capture_on_commit_callbacks, site_setting, bad):
    m = make_meeting()
    res = paste_link(admin_client, django_capture_on_commit_callbacks, m, bad)
    assert res.status_code == 400 and res.json()["error"]
    m.refresh_from_db()
    assert m.meet_link == "" and mail.outbox == []


def test_unchanged_link_is_not_resent_but_changed_link_is(admin_client, django_capture_on_commit_callbacks,
                                                          site_setting):
    m = make_meeting()
    paste_link(admin_client, django_capture_on_commit_callbacks, m, LINK)
    paste_link(admin_client, django_capture_on_commit_callbacks, m, LINK)  # same link again
    assert len(mail.outbox) == 1
    new_link = "https://meet.google.com/xyz-abcd-efg"
    paste_link(admin_client, django_capture_on_commit_callbacks, m, new_link)
    assert len(mail.outbox) == 2 and new_link in mail.outbox[1].body


def test_clearing_link_resets_status(admin_client, django_capture_on_commit_callbacks, site_setting):
    m = make_meeting()
    paste_link(admin_client, django_capture_on_commit_callbacks, m, LINK)
    paste_link(admin_client, django_capture_on_commit_callbacks, m, "")
    m.refresh_from_db()
    assert m.status == "new" and m.meet_link == "" and len(mail.outbox) == 1


def test_detail_page_is_view_only(admin_client, site_setting):
    m = make_meeting(meet_link=LINK, notes="private note")
    url = f"/admin/enquiries/meetingrequest/{m.pk}/change/"
    html = admin_client.get(url).content.decode()
    assert "Kiran" in html and "kiran@example.com" in html  # the request itself is shown
    for hidden in ('name="status"', 'name="notes"', 'name="meet_link"', "private note", LINK):
        assert hidden not in html, hidden  # no inputs; notes and the Meet link are not shown
    for button in ('name="_save"', 'name="_continue"', 'name="_addanother"', "deletelink"):
        assert button not in html, button  # no Save / Save and continue / Delete
    res = admin_client.post(url, {"status": "completed", "notes": "x", "meet_link": "", "name": "HACKED"})
    assert res.status_code == 405  # nothing can be saved from this page, even by a crafted request
    m.refresh_from_db()
    assert (m.status, m.notes, m.name, m.meet_link) == ("new", "private note", "Kiran", LINK)


def test_link_email_failure_recorded_then_retried(admin_client, django_capture_on_commit_callbacks,
                                                  site_setting, monkeypatch):
    m = make_meeting()
    monkeypatch.setattr("apps.enquiries.delivery.send_email",
                        lambda *a, **k: (_ for _ in ()).throw(OSError("smtp down")))
    paste_link(admin_client, django_capture_on_commit_callbacks, m, LINK)
    m.refresh_from_db()
    assert m.link_sent_at is None and m.link_attempts == 1 and "smtp down" in m.link_error
    assert m.status == "new"

    monkeypatch.undo()
    call_command("retry_failed_deliveries", "--min-age-minutes", "0")
    m.refresh_from_db()
    assert m.link_sent_at and m.link_error == "" and m.status == "link_shared"
    sent = [x for x in mail.outbox if LINK in x.body]
    assert len(sent) == 1
    call_command("retry_failed_deliveries", "--min-age-minutes", "0")
    assert len([x for x in mail.outbox if LINK in x.body]) == 1  # idempotent


def test_resend_link_action(admin_client, django_capture_on_commit_callbacks, site_setting):
    with_link = make_meeting(meet_link=LINK)
    no_link = make_meeting(name="NoLink")
    res = admin_client.post("/admin/enquiries/meetingrequest/", {
        "action": "resend_meet_link", "_selected_action": [with_link.pk, no_link.pk]})
    assert res.status_code == 302
    assert [m.to for m in mail.outbox] == [["kiran@example.com"]]
    html = mail.outbox[0].alternatives[0][0]
    assert f'background:#1e8e3e;border-radius:6px;">\n        <a href="{LINK}"' in html  # green button
    assert ">Join Meeting</a>" in html and "Join Google Meet" not in html
    assert f"Join Meeting: {LINK}" in mail.outbox[0].body


def test_other_email_buttons_stay_red():
    from apps.common.email import Email

    assert "background:#e10613;border-radius:6px;" in Email("S", "H", button=("Open", "https://x.example")).html()


def test_meeting_admin_cannot_add(admin_client):
    assert admin_client.get("/admin/enquiries/meetingrequest/add/").status_code == 403


# ---- WhatsApp share link ----------------------------------------------------------------

@pytest.mark.parametrize("phone,expected", [
    ("9876543210", "919876543210"),          # local 10 digits -> default country code
    ("+91 98765 43210", "919876543210"),
    ("+44 7700 900123", "447700900123"),
])
def test_whatsapp_share_url(phone, expected):
    m = make_meeting(phone=phone, meet_link=LINK)
    url = m.whatsapp_share_url()
    assert url.startswith(f"https://wa.me/{expected}?text=")
    assert "meet.google.com" in url.replace("%2F", "/").replace("%3A", ":")


def test_whatsapp_share_url_empty_without_link():
    assert make_meeting().whatsapp_share_url() == ""


def test_admin_detail_shows_whatsapp_link(admin_client):
    m = make_meeting(meet_link=LINK)
    res = admin_client.get(f"/admin/enquiries/meetingrequest/{m.pk}/change/")
    assert res.status_code == 200 and b"wa.me/919876543210" in res.content


# ---- delivery of the request notification itself ----------------------------------------

def test_meeting_notification_retried_when_no_recipient(post, db):
    send(post, INSTANT, base())
    m = MeetingRequest.objects.get()
    assert m.team_notified_at is None and m.visitor_confirmed_at is not None
    from apps.content.models import SiteSetting

    s = SiteSetting.load()
    s.contact_email = "owner@example.com"
    s.save()
    call_command("retry_failed_deliveries", "--min-age-minutes", "0")
    m.refresh_from_db()
    assert m.delivery_complete and mail.outbox[-1].subject.startswith("[URGENT]")


def test_detail_page_shows_the_visitor_first(admin_client, site_setting):
    from apps.enquiries.admin import MeetingRequestAdmin
    from apps.enquiries.models import ProductEnquiry

    m = make_meeting(message="Show me the switches")
    ProductEnquiry.objects.create(meeting=m, product_name="Arteor Advance", name="Kiran",
                                  email="kiran@example.com", phone="9876543210")
    html = admin_client.get(f"/admin/enquiries/meetingrequest/{m.pk}/change/").content.decode()
    order = [html.index(text) for text in ("Visitor", "kiran@example.com", "Arteor Advance", "Show me the switches",
                                           ">Meeting<", "Handling", "Emails", "Record")]
    assert order == sorted(order)  # visitor details on top, the record's timestamps last
    shown = {n for _, names in MeetingRequestAdmin.detail_sections for n in names}
    assert not {"notes", "meet_link", "public_token"} & shown
    assert {f.name for f in MeetingRequest._meta.fields} - shown == {"id", "notes", "meet_link", "public_token"}


def test_meeting_requests_take_location_and_sqft(post, admin_client, site_setting):
    for url, extra in ((SCHEDULED, {"preferred_at": future()}), (INSTANT, {})):
        mail.outbox.clear()
        res = send(post, url, base(location="Ranchi, Jharkhand", sqft="1200 sq ft", **extra))
        assert res.status_code == 201, url
        assert "Ranchi, Jharkhand" in mail.outbox[0].body and "1200 sq ft" in mail.outbox[0].body  # team alert
    assert set(MeetingRequest.objects.values_list("location", "sqft")) == {("Ranchi, Jharkhand", "1200 sq ft")}
    assert send(post, INSTANT, base(location="x" * 251)).status_code == 400
    listing = admin_client.get("/admin/enquiries/meetingrequest/").content.decode()
    assert "Area (sq ft)" in listing and "Ranchi, Jharkhand" in listing and "1200 sq ft" in listing
    page = admin_client.get(f"/admin/enquiries/meetingrequest/{MeetingRequest.objects.first().pk}/change/")
    assert "Ranchi, Jharkhand" in page.content.decode() and "1200 sq ft" in page.content.decode()


def test_a_google_meet_product_enquiry_copies_location_and_sqft_to_its_meeting(post, site_setting):
    from apps.catalog.models import Category, Product

    product = Product.objects.create(name="Fan", category=Category.objects.create(name="Fans"), is_active=True)
    res = send(post, "/api/v1/enquiries/product/", base(product=product.slug, preferred_contact="google_meet",
                                                         location="Pune", sqft="900"))
    assert res.status_code == 201
    assert MeetingRequest.objects.values_list("location", "sqft").get() == ("Pune", "900")
