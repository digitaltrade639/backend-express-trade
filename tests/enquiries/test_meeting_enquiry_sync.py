"""A product enquiry follows the Google Meet request that was created from it:
link shared -> "contacted", meeting completed -> "closed". Forward only."""
import json
from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.test import Client
from django.utils import timezone

from apps.enquiries import services
from apps.enquiries.delivery import deliver_meet_link
from apps.enquiries.models import MeetingRequest, ProductEnquiry

pytestmark = pytest.mark.django_db

LINK = "https://meet.google.com/abc-defg-hij"
PASSWORD = "s3cret-pass-123"


def make_pair(product, *, live=True, enquiry_status="new", notes=""):
    """A product enquiry and the meeting created from it (as the public API does)."""
    meeting = services.create_meeting(
        meeting_type="instant" if live else "scheduled", name="Asha", email="a@example.com", phone="9876543210",
        live=live, already_notified=True,
        preferred_at=None if live else timezone.now() + timedelta(days=2))
    enquiry = ProductEnquiry.objects.create(
        meeting=meeting, product=product, product_name=product.name, name="Asha", email="a@example.com",
        phone="9876543210", preferred_contact="google_meet", status=enquiry_status, notes=notes)
    return meeting, enquiry


def status_of(enquiry):
    return ProductEnquiry.objects.get(pk=enquiry.pk).status


def set_meeting_status(meeting, status):
    meeting = MeetingRequest.objects.get(pk=meeting.pk)
    meeting.status = status
    meeting.save()
    return meeting


# ---- the mapping --------------------------------------------------------------------------------------

def test_completing_the_meeting_closes_the_enquiry(product):
    meeting, enquiry = make_pair(product)
    set_meeting_status(meeting, "completed")
    assert status_of(enquiry) == "closed"


def test_sharing_the_link_marks_the_enquiry_contacted_once_the_email_went_out(product, site_setting):
    meeting, enquiry = make_pair(product)
    services.set_meet_link(meeting.pk, LINK)
    assert status_of(enquiry) == "new"  # the link is only saved so far: nobody has been contacted yet
    deliver_meet_link(meeting.pk)       # the email is sent -> status link_shared -> enquiry follows
    assert MeetingRequest.objects.get(pk=meeting.pk).status == "link_shared"
    assert status_of(enquiry) == "contacted"


def test_a_failed_link_email_does_not_mark_the_enquiry_contacted(product, site_setting, monkeypatch):
    meeting, enquiry = make_pair(product)
    services.set_meet_link(meeting.pk, LINK)
    monkeypatch.setattr("apps.enquiries.delivery.send_email",
                        lambda *a, **k: (_ for _ in ()).throw(OSError("smtp down")))
    deliver_meet_link(meeting.pk)
    assert status_of(enquiry) == "new" and MeetingRequest.objects.get(pk=meeting.pk).status == "new"


def test_full_journey_new_to_contacted_to_closed(product, site_setting):
    meeting, enquiry = make_pair(product)
    assert status_of(enquiry) == "new"
    services.set_meet_link(meeting.pk, LINK)
    deliver_meet_link(meeting.pk)
    assert status_of(enquiry) == "contacted"
    set_meeting_status(meeting, "completed")
    assert status_of(enquiry) == "closed"


def test_a_cancelled_meeting_leaves_the_enquiry_alone(product):
    meeting, enquiry = make_pair(product)
    set_meeting_status(meeting, "cancelled")
    assert status_of(enquiry) == "new"  # the visitor may still want a quote


def test_scheduled_meetings_from_an_enquiry_sync_too(product):
    meeting, enquiry = make_pair(product, live=False)
    assert meeting.public_token is None
    set_meeting_status(meeting, "completed")
    assert status_of(enquiry) == "closed"


# ---- never backwards, never clobbering -----------------------------------------------------------------

@pytest.mark.parametrize("enquiry_status,meeting_status,expected", [
    ("closed", "link_shared", "closed"),      # staff already closed it: sharing a link must not reopen it
    ("contacted", "link_shared", "contacted"),
    ("closed", "completed", "closed"),
    ("contacted", "completed", "closed"),     # forward
    ("new", "new", "new"),
])
def test_the_enquiry_only_ever_moves_forward(product, enquiry_status, meeting_status, expected):
    meeting, enquiry = make_pair(product, enquiry_status=enquiry_status)
    set_meeting_status(meeting, meeting_status)
    assert status_of(enquiry) == expected


def test_clearing_the_link_or_reopening_the_meeting_does_not_reopen_the_enquiry(product, site_setting):
    meeting, enquiry = make_pair(product)
    services.set_meet_link(meeting.pk, LINK)
    deliver_meet_link(meeting.pk)
    assert status_of(enquiry) == "contacted"
    services.set_meet_link(meeting.pk, "")  # link cleared: the meeting goes back to "new"
    assert MeetingRequest.objects.get(pk=meeting.pk).status == "new"
    assert status_of(enquiry) == "contacted"


def test_staff_notes_and_other_fields_on_the_enquiry_are_never_touched(product):
    meeting, enquiry = make_pair(product, notes="Quoted 50 pcs at the trade price")
    set_meeting_status(meeting, "completed")
    enquiry = ProductEnquiry.objects.get(pk=enquiry.pk)
    assert enquiry.status == "closed" and enquiry.notes == "Quoted 50 pcs at the trade price"


def test_a_status_set_by_staff_at_the_same_moment_is_not_overwritten(product):
    """The update only applies if the enquiry still has the status it was read with."""
    meeting, enquiry = make_pair(product)
    meeting = MeetingRequest.objects.get(pk=meeting.pk)
    meeting.status = "completed"
    stale = meeting.product_enquiry          # read while the enquiry was still "new"
    ProductEnquiry.objects.filter(pk=enquiry.pk).update(status="closed", notes="closed by Ravi")
    meeting.save()                            # would have set "closed" anyway; must not error or loop
    assert status_of(enquiry) == "closed" and stale.status == "new"
    # and a case where the stale read would have *regressed* the status: contacted must not overwrite closed
    other_meeting, other = make_pair(product)
    other_meeting = MeetingRequest.objects.get(pk=other_meeting.pk)
    other_meeting.status = "link_shared"
    stale_enquiry = other_meeting.product_enquiry  # "new"
    ProductEnquiry.objects.filter(pk=other.pk).update(status="closed")
    other_meeting.save()
    assert status_of(other) == "closed" and stale_enquiry.status == "new"


def test_a_meeting_with_no_enquiry_is_fine(product):
    m = services.create_meeting(meeting_type="instant", name="Solo", email="s@example.com", phone="9876543210", live=True)
    set_meeting_status(m, "completed")
    assert MeetingRequest.objects.get(pk=m.pk).status == "completed"


def test_claiming_a_request_does_not_touch_the_enquiry(product):
    user = get_user_model().objects.create_user("asha", password=PASSWORD, role="editor")
    meeting, enquiry = make_pair(product)
    services.claim_meeting(meeting.pk, user)
    assert status_of(enquiry) == "new"


# ---- through the admin ----------------------------------------------------------------------------------

def login(role="admin"):
    get_user_model().objects.create_user(role, password=PASSWORD, role=role)
    c = Client()
    assert c.login(username=role, password=PASSWORD)
    return c


def test_editing_the_meeting_status_in_the_admin_form_updates_the_enquiry(product):
    meeting, enquiry = make_pair(product)
    c = login()
    res = c.post(f"/admin/enquiries/meetingrequest/{meeting.pk}/change/",
                 {"status": "completed", "notes": "", "meet_link": ""})
    assert res.status_code == 302 and status_of(enquiry) == "closed"


def test_the_editable_status_column_in_the_meeting_list_updates_the_enquiry(product):
    meeting, enquiry = make_pair(product)
    c = login()
    res = c.post("/admin/enquiries/meetingrequest/", {
        "form-TOTAL_FORMS": "1", "form-INITIAL_FORMS": "1", "form-MIN_NUM_FORMS": "0", "form-MAX_NUM_FORMS": "1000",
        "form-0-id": meeting.pk, "form-0-status": "completed", "_save": "Save"})
    assert res.status_code == 302 and status_of(enquiry) == "closed"


def test_mark_completed_action_closes_the_linked_enquiries_and_skips_requests_with_no_link(product):
    linked, enquiry = make_pair(product)
    solo = services.create_meeting(meeting_type="instant", name="Solo", email="s@example.com", phone="9876543210",
                                   live=True)
    services.set_meet_link(linked.pk, LINK)
    services.set_meet_link(solo.pk, LINK)
    never_started, never_started_enquiry = make_pair(product)  # no link was ever shared
    c = login()
    res = c.post("/admin/enquiries/meetingrequest/", {
        "action": "mark_completed", "_selected_action": [linked.pk, solo.pk, never_started.pk]}, follow=True)
    assert b"Marked 2 meeting(s) completed" in res.content and b"no Meet link was shared yet" in res.content
    assert status_of(enquiry) == "closed"
    assert MeetingRequest.objects.get(pk=never_started.pk).status == "new"
    assert status_of(never_started_enquiry) == "new"


def test_mark_cancelled_action_leaves_the_enquiry_alone(product):
    meeting, enquiry = make_pair(product)
    login().post("/admin/enquiries/meetingrequest/", {"action": "mark_cancelled", "_selected_action": [meeting.pk]})
    assert MeetingRequest.objects.get(pk=meeting.pk).status == "cancelled" and status_of(enquiry) == "new"


def test_the_enquiry_list_shows_the_state_of_its_meeting(product):
    meeting, enquiry = make_pair(product)
    ProductEnquiry.objects.create(product=product, product_name="Ring Light", name="Phone only", email="p@example.com",
                                  phone="9876543210", preferred_contact="call")
    c = login()
    page = c.get("/admin/enquiries/productenquiry/").content.decode()
    assert "Meeting" in page and "New" in page  # column header and the meeting's status
    set_meeting_status(meeting, "completed")
    page = c.get("/admin/enquiries/productenquiry/").content.decode()
    assert "Completed" in page


# ---- the whole journey, from the public API --------------------------------------------------------------

def test_end_to_end_from_the_public_form_to_a_closed_enquiry(client, product, site_setting,
                                                              django_capture_on_commit_callbacks):
    payload = {"product": product.slug, "name": "Asha", "email": "a@example.com", "phone": "9876543210",
               "preferred_contact": "google_meet"}
    with django_capture_on_commit_callbacks(execute=True):
        res = client.post("/api/v1/enquiries/product/", json.dumps(payload), content_type="application/json")
    assert res.status_code == 201 and "meeting" in res.json()["data"]
    enquiry, meeting = ProductEnquiry.objects.get(), MeetingRequest.objects.get()
    assert enquiry.status == "new"

    staff = get_user_model().objects.create_user("asha", password=PASSWORD, role="editor")
    desk = Client()
    assert desk.login(username="asha", password=PASSWORD)
    with django_capture_on_commit_callbacks(execute=True):  # staff paste the link; the email goes out
        assert desk.post(f"/admin/enquiries/meetingrequest/desk/{meeting.pk}/link/", {"link": LINK}).status_code == 200
    assert status_of(enquiry) == "contacted" and staff.pk == MeetingRequest.objects.get().assigned_to_id

    desk.post("/admin/enquiries/meetingrequest/", {"action": "mark_completed", "_selected_action": [meeting.pk]})
    assert status_of(enquiry) == "closed"


# ---- catching up older data ----------------------------------------------------------------------------

def test_the_catch_up_command_fixes_enquiries_whose_meeting_finished_before_the_sync_existed(product, capsys):
    from django.core.management import call_command

    done, behind = make_pair(product)
    shared, behind_shared = make_pair(product)
    cancelled, untouched = make_pair(product)
    hand_closed_meeting, hand_closed = make_pair(product, enquiry_status="closed")
    # simulate rows written before the feature: change the meeting status without triggering the sync
    MeetingRequest.objects.filter(pk=done.pk).update(status="completed")
    MeetingRequest.objects.filter(pk=shared.pk).update(status="link_shared")
    MeetingRequest.objects.filter(pk=cancelled.pk).update(status="cancelled")
    MeetingRequest.objects.filter(pk=hand_closed_meeting.pk).update(status="link_shared")
    assert [status_of(e) for e in (behind, behind_shared, untouched, hand_closed)] == ["new", "new", "new", "closed"]

    call_command("sync_enquiry_statuses", "--dry-run")
    assert "Would update 2 enquiry(ies)" in capsys.readouterr().out
    assert status_of(behind) == "new"  # a dry run changes nothing

    call_command("sync_enquiry_statuses")
    assert "Updated 2 enquiry(ies)" in capsys.readouterr().out
    assert [status_of(e) for e in (behind, behind_shared, untouched, hand_closed)] == ["closed", "contacted", "new", "closed"]

    call_command("sync_enquiry_statuses")  # re-running changes nothing
    assert "Updated 0 enquiry(ies)" in capsys.readouterr().out
