"""The meeting notifications bell in the admin header and its JSON feed."""
from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.contrib.staticfiles import finders
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from apps.enquiries import services
from apps.enquiries.models import MeetingRequest

pytestmark = pytest.mark.django_db

PASSWORD = "s3cret-pass-123"


def url():
    return reverse("admin:enquiries_meetingrequest_notifications")


def live(name="Kiran", **kw):
    return services.create_meeting(meeting_type="instant", name=name, email="k@example.com",
                                   phone="9876543210", live=True, **kw)


def scheduled(name="Asha", days=2, **kw):
    return services.create_meeting(meeting_type="scheduled", name=name, email="a@example.com", phone="9876543211",
                                   preferred_at=timezone.now() + timedelta(days=days), **kw)


def login_as(role):
    get_user_model().objects.create_user(role, password=PASSWORD, role=role)
    c = Client()
    assert c.login(username=role, password=PASSWORD)
    return c


def by_name(data):
    return {i["name"]: i for i in data["items"]}


def test_feed_lists_open_meetings_and_counts_what_needs_someone(admin_client):
    waiting = live("Waiting")
    handled = live("Handled")
    services.claim_meeting(handled.pk, get_user_model().objects.create_user("sam", password=PASSWORD, role="editor"))
    to_confirm = scheduled("To Confirm")
    done = scheduled("Done")
    done.status = MeetingRequest.MeetingStatus.COMPLETED
    done.save()

    data = admin_client.get(url()).json()
    items = by_name(data)
    assert set(items) == {"Waiting", "Handled", "To Confirm"}  # completed ones are not shown
    assert items["Waiting"]["needs_action"] and items["Waiting"]["kind"] == "live"
    assert not items["Handled"]["needs_action"] and items["Handled"]["handled_by"]
    assert items["To Confirm"]["needs_action"] and items["To Confirm"]["kind"] == "scheduled"
    assert data["count"] == 2
    assert items["Waiting"]["url"] == reverse("admin:enquiries_meetingrequest_change", args=[waiting.pk])
    assert items["To Confirm"]["preferred_at"] and to_confirm.pk
    assert data["desk_url"] == reverse("admin:enquiries_meetingrequest_desk") and data["poll_seconds"] > 0


def test_a_live_request_with_a_link_no_longer_needs_action(admin_client):
    m = live()
    before = admin_client.get(url()).json()["items"][0]
    assert before["has_link"] is False and before["needs_action"]  # the bell tags it "New"

    services.set_meet_link(m.pk, "https://meet.google.com/abc-defg-hij", user=get_user_model().objects.get(username="admin"))
    data = admin_client.get(url()).json()
    after = data["items"][0]
    assert data["count"] == 0
    assert after["has_link"] is True and not after["needs_action"]  # the "New" tag goes
    assert after["handled_by"]  # shown as "Link sent by ..."


def test_feed_sends_no_contact_details(admin_client):
    live(message="Call me about bulk pricing")
    item = admin_client.get(url()).json()["items"][0]
    assert not {"phone", "email", "message"} & set(item)
    assert "9876543210" not in admin_client.get(url()).content.decode()


def test_feed_is_staff_only(client):
    live()
    res = client.get(url())
    assert res.status_code == 302 and "/login/" in res["Location"]


@pytest.mark.parametrize("role", ["viewer", "editor"])
def test_every_role_that_can_view_meetings_gets_the_bell(role):
    c = login_as(role)
    assert c.get(url()).status_code == 200
    assert 'id="et-bell"' in c.get(reverse("admin:index")).content.decode()


def test_bell_is_on_every_admin_page_but_not_the_login_page(admin_client, client):
    for page in ("admin:index", "admin:catalog_product_changelist", "admin:enquiries_meetingrequest_desk"):
        html = admin_client.get(reverse(page)).content.decode()
        assert 'id="et-bell"' in html and "common/admin/notifications.js" in html, page
    login_page = client.get(reverse("admin:login")).content.decode()
    assert 'id="et-bell"' not in login_page


def test_bell_needs_permission_to_view_meetings():
    from django.contrib.auth.models import Group, Permission

    # take meetings away from the viewer role (logging in re-syncs a user's role group, so change the group)
    Group.objects.get(name="Viewer").permissions.remove(Permission.objects.get(codename="view_meetingrequest"))
    c = login_as("viewer")
    html = c.get(reverse("admin:index")).content.decode()
    assert 'id="et-bell"' not in html
    assert c.get(url()).status_code == 403


def test_scripts_and_tone_are_served_from_this_server(admin_client):
    for name in ("notifications.js", "notify_worker.js", "notify_tone.mp3"):
        assert finders.find(f"common/admin/{name}")
    with open(finders.find("common/admin/notify_tone.mp3"), "rb") as f:
        head = f.read(3)
    assert head[:2] in (b"\xff\xfb", b"\xff\xf3", b"\xff\xf2") or head == b"ID3"  # an MP3 file
    html = admin_client.get(reverse("admin:index")).content.decode()
    assert 'data-tone="/static/common/admin/notify_tone.mp3?v=' in html  # the alert tone every page uses
    desk_js = open(finders.find("enquiries/desk.js")).read()
    assert "ETAlerts.claim" in desk_js  # desk and bell share one alert per meeting


def test_desk_and_bell_share_one_alert_setting(admin_client):
    html = admin_client.get(reverse("admin:enquiries_meetingrequest_desk")).content.decode()
    assert "Turn on alerts" in html and 'id="et-bell"' in html
    desk_js = open(finders.find("enquiries/desk.js")).read()
    bell_js = open(finders.find("common/admin/notifications.js")).read()
    assert '"etAlertsOn"' in desk_js and '"etAlertsOn"' in bell_js  # turning alerts on in one turns them on in both
    assert "deskAlertsEnabled" in desk_js  # staff who enabled the old desk alerts keep them on


def test_bell_tags_live_requests_new_until_a_link_is_pasted():
    js = open(finders.find("common/admin/notifications.js")).read()
    assert '"New"' in js and "!item.has_link" in js and '"Live"' not in js


def test_clicking_a_notification_opens_the_meeting_request_page():
    bell_js = open(finders.find("common/admin/notifications.js")).read()
    desk_js = open(finders.find("enquiries/desk.js")).read()
    assert '"meet-" + item.id, item.url,' in bell_js and "data.desk_url" not in bell_js
    assert "window.location.href = item.admin_url" in desk_js


# ---- new enquiries in the bell ------------------------------------------------------------

def make_enquiry(name="Ravi", **kw):
    from apps.catalog.models import Category, Product
    from apps.enquiries.models import ProductEnquiry

    product = Product.objects.first() or Product.objects.create(
        name="Usha Fan", category=Category.objects.create(name="Fans"), is_active=True)
    return ProductEnquiry.objects.create(product=product, product_name=product.name, name=name,
                                         email="r@example.com", phone="9876543212", **kw)


def test_new_enquiries_and_contact_messages_are_in_the_bell(admin_client):
    from apps.enquiries.models import ContactEnquiry

    enquiry = make_enquiry("Call Me", preferred_contact="call", message="Need 50 pcs")
    make_enquiry("Contacted", status="contacted")                                   # handled: not shown
    old = make_enquiry("Old")
    type(old).objects.filter(pk=old.pk).update(created_at=timezone.now() - timedelta(days=8))  # too old
    contact = ContactEnquiry.objects.create(name="Asha", email="a@example.com", phone="9876543213", message="Hi")

    data = admin_client.get(url()).json()
    items = by_name(data)
    assert set(items) == {"Call Me", "Asha"} and data["count"] == 2
    assert items["Call Me"]["kind"] == "enquiry" and items["Call Me"]["product"] == "Usha Fan"
    assert items["Call Me"]["contact_by"] == "Call" and items["Call Me"]["needs_action"]
    assert items["Call Me"]["url"] == reverse("admin:enquiries_productenquiry_change", args=[enquiry.pk])
    assert items["Asha"]["kind"] == "contact"
    assert items["Asha"]["url"] == reverse("admin:enquiries_contactenquiry_change", args=[contact.pk])
    body = admin_client.get(url()).content.decode()
    assert "9876543212" not in body and "r@example.com" not in body and "Need 50 pcs" not in body  # no contact details

    enquiry.status = "contacted"
    enquiry.save()
    assert set(by_name(admin_client.get(url()).json())) == {"Asha"}  # marked contacted: gone from the bell


def test_a_google_meet_enquiry_is_shown_once_as_its_meeting(admin_client):
    meeting = live("Meet Me")
    make_enquiry("Meet Me", preferred_contact="google_meet", meeting=meeting)
    items = admin_client.get(url()).json()["items"]
    assert [(i["name"], i["kind"]) for i in items] == [("Meet Me", "live")]


def test_enquiries_have_their_own_tone(admin_client):
    with open(finders.find("common/admin/enquiry_tone.mp3"), "rb") as f:
        head = f.read(3)
    assert head[:2] in (b"\xff\xfb", b"\xff\xf3", b"\xff\xf2") or head == b"ID3"  # an MP3 file
    assert open(finders.find("common/admin/enquiry_tone.mp3"), "rb").read() != \
        open(finders.find("common/admin/notify_tone.mp3"), "rb").read()
    html = admin_client.get(reverse("admin:index")).content.decode()
    assert 'data-tone-enquiry="/static/common/admin/enquiry_tone.mp3?v=' in html
    js = open(finders.find("common/admin/notifications.js")).read()
    assert 'play(2, "enquiry")' in js and '"enq-" + item.id' in js
