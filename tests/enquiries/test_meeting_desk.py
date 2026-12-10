"""The staff Meeting desk: the live page, its JSON feed and the paste-a-link action."""
from datetime import timedelta

import pytest
from django.contrib.admin.models import LogEntry
from django.contrib.auth import get_user_model
from django.core import mail
from django.db import connection
from django.test import Client
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from apps.enquiries import services
from apps.enquiries.models import MeetingRequest

pytestmark = pytest.mark.django_db

LINK = "https://meet.google.com/abc-defg-hij"
PASSWORD = "s3cret-pass-123"


def page_url():
    return reverse("admin:enquiries_meetingrequest_desk")


def data_url():
    return reverse("admin:enquiries_meetingrequest_desk_data")


def link_url(pk):
    return reverse("admin:enquiries_meetingrequest_desk_link", args=[pk])


def make_live(**kw):
    kw.setdefault("name", "Kiran")
    return services.create_meeting(meeting_type="instant", email="kiran@example.com", phone="9876543210",
                                   live=True, **kw)


def login_as(role):
    get_user_model().objects.create_user(role, password=PASSWORD, role=role)
    c = Client()
    assert c.login(username=role, password=PASSWORD)
    return c


@pytest.fixture
def editor():
    return login_as("editor")


@pytest.fixture
def viewer():
    return login_as("viewer")


def ids(client, kind="live"):
    return {item["id"] for item in client.get(data_url()).json()["items"] if item["kind"] == kind}


# ---- who can do what ------------------------------------------------------------------------------

@pytest.mark.parametrize("make_url", [page_url, data_url, lambda: link_url(1)])
def test_anonymous_visitors_are_sent_to_the_login_page(client, make_url):
    res = client.get(make_url())
    assert res.status_code == 302 and "login" in res["Location"]


def test_a_visitor_session_that_is_not_staff_cannot_post_a_link(client):
    m = make_live()
    res = client.post(link_url(m.pk), {"link": LINK})
    assert res.status_code == 302 and MeetingRequest.objects.get().meet_link == ""


def test_viewer_can_watch_but_not_send_links(viewer):
    m = make_live()
    page = viewer.get(page_url())
    assert page.status_code == 200 and b'data-can-paste="0"' in page.content
    assert viewer.get(data_url()).status_code == 200
    assert viewer.post(link_url(m.pk), {"link": LINK}).status_code == 403
    assert MeetingRequest.objects.get().meet_link == ""


def test_editor_gets_the_paste_form(editor):
    page = editor.get(page_url())
    assert page.status_code == 200 and b'data-can-paste="1"' in page.content
    assert b"meeting-desk" in page.content and b"enquiries/desk.js" in page.content


def test_the_changelist_has_a_meeting_desk_button(admin_client):
    page = admin_client.get("/admin/enquiries/meetingrequest/").content.decode()
    assert page_url() in page and "Meeting desk" in page


# ---- pasting a link ---------------------------------------------------------------------------------

def test_editor_pastes_a_link_the_visitor_sees_it_and_gets_an_email(editor, client, django_capture_on_commit_callbacks):
    m = make_live()
    with django_capture_on_commit_callbacks(execute=True):
        res = editor.post(link_url(m.pk), {"link": f"  {LINK}  "})
    assert res.status_code == 200 and res.json() == {"ok": True, "id": m.pk, "changed": True}

    m.refresh_from_db()
    assert m.meet_link == LINK and m.link_sent_at and m.status == "link_shared"
    assert client.get(f"/api/v1/meetings/{m.public_token}/status/").json()["data"] == {"state": "ready", "meet_link": LINK}
    assert [x.to for x in mail.outbox] == [["kiran@example.com"]] and LINK in mail.outbox[0].body

    entry = LogEntry.objects.get()
    assert entry.user.username == "editor" and "Meeting desk" in entry.change_message
    assert entry.object_id == str(m.pk)


@pytest.mark.parametrize("bad", ["", "   ", "https://evil.example/abc-defg-hij", "http://meet.google.com/abc-defg-hij",
                                 "javascript:alert(1)", "https://meet.google.com.evil.com/abc-defg-hij", "abc-defg-hij"])
def test_invalid_links_are_rejected_with_a_clear_message(editor, bad):
    m = make_live()
    res = editor.post(link_url(m.pk), {"link": bad})
    if bad.strip() == "":
        # an empty value means "clear the link": nothing was set, so there is nothing to change
        assert res.status_code == 200 and res.json()["changed"] is False
    else:
        assert res.status_code == 400 and "Google Meet link" in res.json()["error"]
    assert MeetingRequest.objects.get().meet_link == "" and mail.outbox == []


def test_pasting_the_same_link_twice_does_not_email_twice(editor, django_capture_on_commit_callbacks):
    m = make_live()
    with django_capture_on_commit_callbacks(execute=True):
        editor.post(link_url(m.pk), {"link": LINK})
        again = editor.post(link_url(m.pk), {"link": LINK})
    assert again.json()["changed"] is False and len(mail.outbox) == 1
    assert LogEntry.objects.count() == 1  # only the real change is logged


def test_unknown_request_is_a_404_and_get_is_not_allowed(editor):
    assert editor.post(link_url(99999), {"link": LINK}).status_code == 404
    m = make_live()
    assert editor.get(link_url(m.pk)).status_code == 405


def test_the_paste_action_is_csrf_protected(editor):
    m = make_live()
    strict = Client(enforce_csrf_checks=True)
    assert strict.login(username="editor", password=PASSWORD)
    assert strict.post(link_url(m.pk), {"link": LINK}).status_code == 403
    assert MeetingRequest.objects.get().meet_link == ""


def test_clearing_a_link_resets_the_status_the_same_way_everywhere():
    m = make_live()
    services.set_meet_link(m.pk, LINK)
    MeetingRequest.objects.filter(pk=m.pk).update(status="link_shared", link_sent_at=timezone.now())
    meeting, changed = services.set_meet_link(m.pk, "")
    assert changed and (meeting.meet_link, meeting.status, meeting.link_sent_at) == ("", "new", None)


# ---- what the desk shows ----------------------------------------------------------------------------

def test_desk_lists_live_requests_until_they_are_finished(editor):
    waiting = make_live(name="Waiting")
    just_linked = make_live(name="JustLinked")
    services.set_meet_link(just_linked.pk, LINK)
    scheduled = services.create_meeting(meeting_type="scheduled", name="Sched", email="s@example.com",
                                        phone="9876543210", preferred_at=timezone.now() + timedelta(days=1))
    cancelled = make_live(name="Cancelled")
    MeetingRequest.objects.filter(pk=cancelled.pk).update(status="cancelled")
    expired = make_live(name="Expired")
    MeetingRequest.objects.filter(pk=expired.pk).update(created_at=timezone.now() - timedelta(days=2))
    long_call = make_live(name="LongCall")
    services.set_meet_link(long_call.pk, LINK)
    MeetingRequest.objects.filter(pk=long_call.pk).update(updated_at=timezone.now() - timedelta(hours=3))
    finished = make_live(name="Finished")
    MeetingRequest.objects.filter(pk=finished.pk).update(status="completed")

    # a call still in progress (link sent hours ago) stays until staff mark it completed
    assert ids(editor) == {waiting.pk, just_linked.pk, long_call.pk}
    assert scheduled.pk not in ids(editor)  # scheduled requests have their own section
    assert ids(editor, "scheduled") == {scheduled.pk}


def test_desk_item_has_what_staff_need_and_the_feed_is_not_cached(editor, product):
    from apps.enquiries.models import ProductEnquiry

    m = make_live(message="Product enquiry: Ring Light\nNeed a demo", visitor_type="retailer")
    ProductEnquiry.objects.create(meeting=m, product=product, product_name="Ring Light", name="Kiran",
                                  email="kiran@example.com", phone="9876543210", preferred_contact="google_meet")
    res = editor.get(data_url())
    body = res.json()
    assert "no-store" in res["Cache-Control"] and body["poll_seconds"] == 4 and body["server_time"]
    item = body["items"][0]
    assert item["product"] == "Ring Light" and item["visitor_type"] == "Retailer"
    assert item["message"] == "Need a demo"  # the auto-generated "Product enquiry: ..." line is not repeated
    assert item["admin_url"] == f"/admin/enquiries/meetingrequest/{m.pk}/change/" and item["meet_link"] == ""
    assert "public_token" not in item and m.public_token not in res.content.decode()  # visitors' secret stays secret


def test_visitor_text_is_returned_as_plain_data_never_as_page_markup(editor):
    evil = '<img src=x onerror=alert(1)><script>alert(2)</script>'
    make_live(name=evil, message=evil)
    res = editor.get(data_url())
    assert res["Content-Type"].startswith("application/json")
    assert res.json()["items"][0]["name"] == evil  # carried as data; the page script uses textContent
    assert evil not in editor.get(page_url()).content.decode()  # the page itself never embeds visitor data


def test_the_desk_script_never_builds_html_from_visitor_data():
    """Guards the XSS rule in desk.js: visitor text may only enter the page through textContent."""
    import re
    from pathlib import Path

    source = (Path(__file__).resolve().parents[2] / "apps/enquiries/static/enquiries/desk.js").read_text()
    source = re.sub(r"/\*.*?\*/", "", source, flags=re.S)  # ignore comments (this file's own header mentions the rule)
    source = re.sub(r"(?m)^\s*//.*$", "", source)
    for forbidden in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval(", "new Function"):
        assert forbidden not in source, forbidden
    assert "textContent" in source


def test_desk_feed_costs_the_same_number_of_queries_however_many_requests(editor):
    def count():
        with CaptureQueriesContext(connection) as ctx:
            editor.get(data_url())
        return len(ctx)

    make_live()
    few = count()
    for i in range(15):
        make_live(name=f"Visitor {i}")
    assert count() == few


def test_desk_shows_no_message_when_the_visitor_wrote_none(editor, product):
    from apps.enquiries.models import ProductEnquiry

    m = make_live(message="Product enquiry: Ring Light\n")
    ProductEnquiry.objects.create(meeting=m, product=product, product_name="Ring Light", name="Kiran",
                                  email="kiran@example.com", phone="9876543210", preferred_contact="google_meet")
    assert editor.get(data_url()).json()["items"][0]["message"] == ""


# ---- marking a request completed from the desk -----------------------------------------------------------

def complete_url(pk):
    return reverse("admin:enquiries_meetingrequest_desk_complete", args=[pk])


def test_editor_marks_a_request_completed_and_it_leaves_the_desk(editor, client):
    m = make_live()
    services.set_meet_link(m.pk, LINK)
    res = editor.post(complete_url(m.pk))
    assert res.status_code == 200 and res.json() == {"ok": True, "id": m.pk, "changed": True}
    assert MeetingRequest.objects.get(pk=m.pk).status == "completed"
    assert m.pk not in ids(editor)  # gone from the list on the next refresh
    assert client.get(f"/api/v1/meetings/{m.public_token}/status/").json()["data"] == {"state": "closed"}  # visitor's page ends
    entry = LogEntry.objects.get()
    assert entry.user.username == "editor" and "marked completed" in entry.change_message


def test_completing_closes_the_linked_product_enquiry(editor, product):
    from apps.enquiries.models import ProductEnquiry

    m = make_live()
    enquiry = ProductEnquiry.objects.create(meeting=m, product=product, product_name="Ring Light", name="Kiran",
                                            email="kiran@example.com", phone="9876543210",
                                            preferred_contact="google_meet", notes="keep me")
    services.set_meet_link(m.pk, LINK)
    editor.post(complete_url(m.pk))
    enquiry.refresh_from_db()
    assert enquiry.status == "closed" and enquiry.notes == "keep me"


def test_completing_works_for_a_scheduled_request_once_its_link_was_shared(editor):
    scheduled = services.create_meeting(meeting_type="scheduled", name="Sched", email="s@example.com",
                                        phone="9876543210", preferred_at=timezone.now() + timedelta(days=1))
    services.set_meet_link(scheduled.pk, LINK)
    assert editor.post(complete_url(scheduled.pk)).json()["changed"] is True
    assert MeetingRequest.objects.get(pk=scheduled.pk).status == "completed"


def test_whoever_completes_an_unclaimed_request_is_recorded_as_its_handler(editor):
    m = make_live()
    services.set_meet_link(m.pk, LINK)  # sent by a script, so nobody holds it
    editor.post(complete_url(m.pk))
    assert MeetingRequest.objects.get(pk=m.pk).assigned_to.username == "editor"


def test_completing_twice_is_harmless_and_logged_once(editor):
    m = make_live()
    services.set_meet_link(m.pk, LINK)
    editor.post(complete_url(m.pk))
    again = editor.post(complete_url(m.pk))
    assert again.status_code == 200 and again.json()["changed"] is False
    assert LogEntry.objects.count() == 1


def test_a_colleagues_request_must_be_taken_over_before_it_can_be_completed(editor):
    ravi = get_user_model().objects.create_user("ravi", password=PASSWORD, role="editor", first_name="Ravi", last_name="Shah")
    m = make_live()
    services.set_meet_link(m.pk, LINK, user=ravi)  # Ravi sent the link, so he holds the request
    res = editor.post(complete_url(m.pk))
    assert res.status_code == 409 and "Ravi Shah is handling this request" in res.json()["error"]
    assert MeetingRequest.objects.get(pk=m.pk).status == "new"  # (link sent, but not completed)
    editor.post(reverse("admin:enquiries_meetingrequest_desk_claim", args=[m.pk]), {"take_over": "1"})
    assert editor.post(complete_url(m.pk)).status_code == 200
    assert MeetingRequest.objects.get(pk=m.pk).status == "completed"


def test_viewers_cannot_complete_and_the_endpoint_needs_post_login_and_csrf(viewer, client, editor):
    m = make_live()
    assert viewer.post(complete_url(m.pk)).status_code == 403
    assert client.post(complete_url(m.pk)).status_code == 302
    assert editor.get(complete_url(m.pk)).status_code == 405
    strict = Client(enforce_csrf_checks=True)
    assert strict.login(username="editor", password=PASSWORD)
    assert strict.post(complete_url(m.pk)).status_code == 403
    assert editor.post(complete_url(99999)).status_code == 404
    assert MeetingRequest.objects.get(pk=m.pk).status == "new"


def test_the_desk_page_offers_the_complete_button_to_editors_only(editor, viewer):
    assert b"data-complete-url" in editor.get(page_url()).content
    assert b'data-can-paste="1"' in editor.get(page_url()).content and b'data-can-paste="0"' in viewer.get(page_url()).content
    assert "Mark completed" in (__import__("pathlib").Path(__file__).resolve().parents[2]
                                / "apps/enquiries/static/enquiries/desk.js").read_text()


# ---- "Mark completed" only once the link has been shared --------------------------------------------------

def test_a_request_cannot_be_completed_before_the_link_was_shared(editor, client):
    m = make_live()
    res = editor.post(complete_url(m.pk))
    assert res.status_code == 400 and "Share the Meet link" in res.json()["error"]
    row = MeetingRequest.objects.get(pk=m.pk)
    assert row.status == "new" and row.assigned_to is None and LogEntry.objects.count() == 0
    assert client.get(f"/api/v1/meetings/{m.public_token}/status/").json()["data"]["state"] == "waiting"  # visitor unaffected


def test_it_works_as_soon_as_the_link_is_shared(editor):
    m = make_live()
    assert editor.post(complete_url(m.pk)).status_code == 400
    services.set_meet_link(m.pk, LINK)
    assert editor.post(complete_url(m.pk)).status_code == 200
    assert MeetingRequest.objects.get(pk=m.pk).status == "completed"


def test_clearing_the_link_makes_completing_unavailable_again(editor):
    m = make_live()
    services.set_meet_link(m.pk, LINK)
    services.set_meet_link(m.pk, "")
    assert editor.post(complete_url(m.pk)).status_code == 400


def test_the_complete_button_is_disabled_in_the_desk_script_until_a_link_was_shared():
    import re
    from pathlib import Path

    js = (Path(__file__).resolve().parents[2] / "apps/enquiries/static/enquiries/desk.js").read_text()
    assert "c.completeBtn.disabled = !c.done" in js  # disabled while no link was shared
    assert js.count("completeBtn.disabled = !c.done") >= 2  # ...and restored correctly after a failed click
    assert re.search(r'title = c\.done \? "" : "Send the Meet link first"', js)


def test_the_feed_tells_the_page_whether_a_link_was_shared(editor):
    make_live(name="Waiting")
    linked = make_live(name="Linked")
    services.set_meet_link(linked.pk, LINK)
    items = {i["name"]: i for i in editor.get(data_url()).json()["items"]}
    assert items["Waiting"]["meet_link"] == "" and items["Linked"]["meet_link"] == LINK


# ---- the Meeting desk section on a request's detail page ------------------------------------

def detail_url(pk):
    return reverse("admin:enquiries_meetingrequest_change", args=[pk])


def state_url(pk):
    return reverse("admin:enquiries_meetingrequest_desk_state", args=[pk])


def test_detail_page_has_the_meeting_desk_section(admin_client):
    m = make_live()
    html = admin_client.get(detail_url(m.pk)).content.decode()
    assert "Meeting desk" in html and 'data-single="1"' in html and 'data-can-paste="1"' in html
    assert f'data-data-url="{state_url(m.pk)}"' in html and "enquiries/desk.js" in html
    # the section comes right after the visitor's details
    assert html.index(">Visitor<") < html.index('id="meeting-desk"') < html.index(">Meeting<")


def test_state_feed_covers_one_request_in_any_status(admin_client):
    m = make_live()
    services.set_meet_link(m.pk, LINK, user=get_user_model().objects.get(username="admin"))
    services.complete_meeting(m.pk, get_user_model().objects.get(username="admin"))
    data = admin_client.get(state_url(m.pk)).json()
    [item] = data["items"]
    assert item["id"] == m.pk and item["status"] == "completed" and item["kind"] == "live"
    assert admin_client.get(state_url(999999)).status_code == 404


def test_viewers_see_the_section_but_cannot_act(viewer):
    m = make_live()
    html = viewer.get(detail_url(m.pk)).content.decode()
    assert 'data-can-paste="0"' in html and "read-only" in html
    assert viewer.get(state_url(m.pk)).status_code == 200
    assert viewer.post(link_url(m.pk), {"link": LINK}).status_code == 403
    m.refresh_from_db()
    assert m.meet_link == ""


def test_the_section_acts_through_the_desk_endpoints(editor):
    """The section's buttons call the same endpoints as the desk, so the same rules apply."""
    m = make_live()
    assert editor.post(reverse("admin:enquiries_meetingrequest_desk_claim", args=[m.pk])).status_code == 200
    assert editor.post(link_url(m.pk), {"link": LINK}).status_code == 200
    assert editor.get(state_url(m.pk)).json()["items"][0]["claim"]["state"] == "mine"


def test_a_bad_id_in_the_address_does_not_break_the_detail_page(admin_client):
    res = admin_client.get("/admin/enquiries/meetingrequest/not-a-number/change/")
    assert res.status_code in (302, 404)


def test_detail_page_works_without_sending_people_to_the_desk_page(admin_client):
    m = make_live()
    html = admin_client.get(detail_url(m.pk)).content.decode()
    section = html[html.index('id="meeting-desk"'):html.index(">Meeting<")]
    # no link away to the Meeting desk page: everything happens right here
    assert f'href="{reverse("admin:enquiries_meetingrequest_desk")}"' not in section


def test_cards_can_start_the_call():
    """Create a Google Meet room before a link exists, join it once sent: both in a new tab."""
    from django.contrib.staticfiles import finders

    js = open(finders.find("enquiries/desk.js")).read()
    assert '"https://meet.google.com/new"' in js and '"Create Google Meet"' in js and '"Join meeting"' in js
    assert 'a.target = "_blank"' in js and "noopener" in js
    assert r"meet\.google\.com" in js  # only a real Meet link becomes the Join button's address
