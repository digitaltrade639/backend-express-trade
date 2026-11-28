"""Several staff share the Meeting desk: who is handling a request, and how they avoid stepping
on each other."""
import threading
from datetime import timedelta

import pytest
from django.contrib.admin.models import LogEntry
from django.contrib.auth import get_user_model
from django.core import mail
from django.db import connection
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from apps.enquiries import services
from apps.enquiries.models import MeetingRequest
from apps.enquiries.services import ClaimConflict, NotYourClaim

pytestmark = pytest.mark.django_db

LINK = "https://meet.google.com/abc-defg-hij"
OTHER_LINK = "https://meet.google.com/xyz-abcd-efg"
PASSWORD = "s3cret-pass-123"
User = get_user_model()


def staff(name, role="editor", full_name=""):
    first, _, last = full_name.partition(" ")
    return User.objects.create_user(name, password=PASSWORD, role=role, first_name=first, last_name=last)


def client_for(user):
    c = Client()
    assert c.login(username=user.username, password=PASSWORD)
    return c


def make_live(**kw):
    kw.setdefault("name", "Visitor")
    return services.create_meeting(meeting_type="instant", email="v@example.com", phone="9876543210", live=True, **kw)


def make_scheduled(**kw):
    return services.create_meeting(meeting_type="scheduled", name="Sched", email="s@example.com", phone="9876543210",
                                   preferred_at=timezone.now() + timedelta(days=1), **kw)


def reload(m):
    return MeetingRequest.objects.select_related("assigned_to").get(pk=m.pk)


def url(name, pk):
    return reverse(f"admin:enquiries_meetingrequest_desk_{name}", args=[pk])


def feed(client):
    return {i["id"]: i for i in client.get(reverse("admin:enquiries_meetingrequest_desk_data")).json()["items"]}


# ---- the rules (service layer) ----------------------------------------------------------------------

def test_first_to_claim_wins_and_the_second_is_told_who_has_it():
    asha, ravi = staff("asha", full_name="Asha Rao"), staff("ravi")
    m = make_live()
    claimed, outcome = services.claim_meeting(m.pk, asha)
    assert outcome == "claimed" and reload(m).assigned_to == asha
    with pytest.raises(ClaimConflict) as err:
        services.claim_meeting(m.pk, ravi)
    assert err.value.holder == "Asha Rao" and reload(m).assigned_to == asha  # nothing changed


def test_claiming_again_yourself_just_renews():
    asha = staff("asha")
    m = make_live()
    services.claim_meeting(m.pk, asha)
    _, outcome = services.claim_meeting(m.pk, asha)
    assert outcome == "renewed"


def test_take_over_replaces_the_holder():
    asha, ravi = staff("asha"), staff("ravi")
    m = make_live()
    services.claim_meeting(m.pk, asha)
    taken, outcome = services.claim_meeting(m.pk, ravi, take_over=True)
    assert outcome == "took_over" and taken.previous_holder == asha and reload(m).assigned_to == ravi


def test_a_live_claim_lapses_when_no_link_arrives_in_time(settings):
    asha, ravi = staff("asha"), staff("ravi")
    settings.MEETING_CLAIM_SECONDS = 120
    m = make_live()
    services.claim_meeting(m.pk, asha)
    assert services.claim_state(reload(m), ravi) == "other"
    MeetingRequest.objects.filter(pk=m.pk).update(assigned_at=timezone.now() - timedelta(seconds=121))
    assert services.claim_state(reload(m), ravi) == "none"  # offered to everyone again
    _, outcome = services.claim_meeting(m.pk, ravi)  # and Ravi can simply claim it, no take-over needed
    assert outcome == "claimed" and reload(m).assigned_to == ravi


def test_claims_on_scheduled_requests_never_lapse():
    asha, ravi = staff("asha"), staff("ravi")
    m = make_scheduled()
    services.claim_meeting(m.pk, asha)
    MeetingRequest.objects.filter(pk=m.pk).update(assigned_at=timezone.now() - timedelta(days=3))
    assert services.claim_state(reload(m), ravi) == "other"
    with pytest.raises(ClaimConflict):
        services.claim_meeting(m.pk, ravi)


def test_once_a_link_is_provided_the_claim_stays_so_replacing_the_link_needs_a_take_over():
    asha, ravi = staff("asha"), staff("ravi")
    m = make_live()
    services.set_meet_link(m.pk, LINK, user=asha)
    MeetingRequest.objects.filter(pk=m.pk).update(assigned_at=timezone.now() - timedelta(hours=1))
    assert services.claim_state(reload(m), ravi) == "other"
    with pytest.raises(ClaimConflict):
        services.set_meet_link(m.pk, OTHER_LINK, user=ravi)
    assert reload(m).meet_link == LINK


def test_only_the_holder_can_release():
    asha, ravi = staff("asha"), staff("ravi")
    m = make_live()
    services.claim_meeting(m.pk, asha)
    with pytest.raises(NotYourClaim):
        services.release_meeting(m.pk, ravi)
    assert reload(m).assigned_to == asha
    services.release_meeting(m.pk, asha)
    assert reload(m).assigned_to is None and reload(m).assigned_at is None


def test_pasting_a_link_claims_an_unclaimed_request_for_you():
    asha = staff("asha")
    m = make_live()
    services.set_meet_link(m.pk, LINK, user=asha)
    assert reload(m).assigned_to == asha and reload(m).meet_link == LINK


def test_pasting_on_a_request_someone_else_holds_is_refused_and_changes_nothing(django_capture_on_commit_callbacks):
    asha, ravi = staff("asha"), staff("ravi")
    m = make_live()
    services.claim_meeting(m.pk, asha)
    with django_capture_on_commit_callbacks(execute=True), pytest.raises(ClaimConflict):
        services.set_meet_link(m.pk, LINK, user=ravi)
    assert reload(m).meet_link == "" and mail.outbox == []


def test_claiming_is_not_an_edit_so_it_does_not_disturb_other_staff_editing_the_same_record():
    asha = staff("asha")
    m = make_live()
    before = reload(m).updated_at
    services.claim_meeting(m.pk, asha)
    assert reload(m).updated_at == before


def test_scripts_without_a_user_are_not_subject_to_ownership():
    asha = staff("asha")
    m = make_live()
    services.claim_meeting(m.pk, asha)
    services.set_meet_link(m.pk, LINK)  # no user: system/script path
    assert reload(m).meet_link == LINK


@pytest.mark.django_db(transaction=True)
def test_when_many_staff_click_at_the_same_instant_exactly_one_wins():
    users = [staff(f"s{i}") for i in range(8)]
    m = make_live()
    barrier = threading.Barrier(len(users))
    results, lock = [], threading.Lock()

    def click(user):
        try:
            barrier.wait(timeout=10)
            services.claim_meeting(m.pk, user)
            outcome = "won"
        except ClaimConflict:
            outcome = "lost"
        finally:
            connection.close()
        with lock:
            results.append((user.username, outcome))

    threads = [threading.Thread(target=click, args=(u,)) for u in users]
    [t.start() for t in threads]
    [t.join(timeout=20) for t in threads]
    winners = [name for name, outcome in results if outcome == "won"]
    assert len(results) == 8 and len(winners) == 1
    assert reload(m).assigned_to.username == winners[0]


# ---- the desk (HTTP) ----------------------------------------------------------------------------------

def test_desk_feed_shows_each_viewer_their_own_point_of_view():
    asha, ravi = staff("asha", full_name="Asha Rao"), staff("ravi", full_name="Ravi Shah")
    m = make_live()
    services.claim_meeting(m.pk, asha)
    mine, theirs = feed(client_for(asha))[m.pk]["claim"], feed(client_for(ravi))[m.pk]["claim"]
    assert mine["state"] == "mine" and theirs["state"] == "other"
    assert theirs["holder"] == "Asha Rao" and theirs["seconds_ago"] is not None


def test_desk_feed_offers_a_lapsed_claim_to_everyone_again(settings):
    asha, ravi = staff("asha"), staff("ravi")
    m = make_live()
    services.claim_meeting(m.pk, asha)
    MeetingRequest.objects.filter(pk=m.pk).update(assigned_at=timezone.now() - timedelta(seconds=999))
    claim = feed(client_for(ravi))[m.pk]["claim"]
    assert claim["state"] == "none" and claim["holder"] == ""


def test_desk_feed_has_a_scheduled_section_and_it_is_not_pollable_by_visitors(client):
    asha = staff("asha")
    s = make_scheduled()
    item = feed(client_for(asha))[s.pk]
    assert item["kind"] == "scheduled" and item["preferred_at"] and item["claim"]["state"] == "none"
    assert s.public_token is None


def test_scheduled_requests_stay_on_the_desk_until_completed():
    asha = staff("asha")
    s = make_scheduled()
    MeetingRequest.objects.filter(pk=s.pk).update(status="link_shared")
    assert feed(client_for(asha))[s.pk]["status"] == "link_shared"  # confirmed, but the call has not happened yet
    MeetingRequest.objects.filter(pk=s.pk).update(status="completed")
    assert s.pk not in feed(client_for(asha))


def test_claim_endpoint_first_click_wins_second_gets_409_with_the_name():
    asha, ravi = staff("asha", full_name="Asha Rao"), staff("ravi")
    m = make_live()
    first = client_for(asha).post(url("claim", m.pk))
    assert first.status_code == 200 and first.json()["outcome"] == "claimed"
    second = client_for(ravi).post(url("claim", m.pk))
    assert second.status_code == 409 and second.json()["holder"] == "Asha Rao"
    assert "Asha Rao is handling this" in second.json()["error"]


def test_take_over_endpoint_and_it_is_written_to_the_admin_history():
    asha, ravi = staff("asha", full_name="Asha Rao"), staff("ravi")
    m = make_live()
    client_for(asha).post(url("claim", m.pk))
    res = client_for(ravi).post(url("claim", m.pk), {"take_over": "1"})
    assert res.status_code == 200 and res.json()["outcome"] == "took_over" and reload(m).assigned_to == ravi
    messages = [e.change_message for e in LogEntry.objects.order_by("id")]
    assert any("claimed" in x for x in messages) and any("took over from Asha Rao" in x for x in messages)


def test_release_endpoint_owner_only():
    asha, ravi = staff("asha"), staff("ravi")
    m = make_live()
    client_for(asha).post(url("claim", m.pk))
    assert client_for(ravi).post(url("release", m.pk)).status_code == 409
    assert reload(m).assigned_to == asha
    assert client_for(asha).post(url("release", m.pk)).status_code == 200
    assert reload(m).assigned_to is None


def test_pasting_over_a_colleague_through_the_desk_is_a_409_and_sends_nothing(django_capture_on_commit_callbacks):
    asha, ravi = staff("asha", full_name="Asha Rao"), staff("ravi")
    m = make_live()
    client_for(asha).post(url("claim", m.pk))
    with django_capture_on_commit_callbacks(execute=True):
        res = client_for(ravi).post(url("link", m.pk), {"link": LINK})
    assert res.status_code == 409 and "Asha Rao is handling this" in res.json()["error"]
    assert reload(m).meet_link == "" and mail.outbox == []


def test_pasting_on_a_free_request_claims_it(django_capture_on_commit_callbacks):
    asha = staff("asha")
    m = make_live()
    with django_capture_on_commit_callbacks(execute=True):
        assert client_for(asha).post(url("link", m.pk), {"link": LINK}).status_code == 200
    assert reload(m).assigned_to == asha and len(mail.outbox) == 1


def test_viewers_can_watch_and_see_who_has_what_but_cannot_claim_release_or_paste():
    asha, viewer = staff("asha", full_name="Asha Rao"), staff("vera", role="viewer")
    m = make_live()
    services.claim_meeting(m.pk, asha)
    v = client_for(viewer)
    assert feed(v)[m.pk]["claim"]["holder"] == "Asha Rao"
    for action in ("claim", "release", "link"):
        assert v.post(url(action, m.pk), {"link": LINK, "take_over": "1"}).status_code == 403
    assert reload(m).assigned_to == asha and reload(m).meet_link == ""


@pytest.mark.parametrize("action", ["claim", "release", "link"])
def test_claim_endpoints_need_post_login_and_csrf(client, action):
    asha = staff("asha")
    m = make_live()
    assert client.post(url(action, m.pk)).status_code == 302  # anonymous: sent to login
    assert client_for(asha).get(url(action, m.pk)).status_code == 405
    strict = Client(enforce_csrf_checks=True)
    assert strict.login(username="asha", password=PASSWORD)
    assert strict.post(url(action, m.pk)).status_code == 403
    assert reload(m).assigned_to is None


def test_unknown_request_is_a_404():
    asha = staff("asha")
    assert client_for(asha).post(url("claim", 99999)).status_code == 404
    assert client_for(asha).post(url("release", 99999)).status_code == 404


def test_visitors_never_learn_who_is_handling_their_request(client):
    asha = staff("asha", full_name="Asha Rao")
    m = make_live()
    services.claim_meeting(m.pk, asha)
    text = client.get(f"/api/v1/meetings/{m.public_token}/status/").content.decode()
    assert "Asha" not in text and "asha" not in text
    services.set_meet_link(m.pk, LINK, user=asha)
    assert client.get(f"/api/v1/meetings/{m.public_token}/status/").json()["data"] == {"state": "ready", "meet_link": LINK}


# ---- the classic admin list and form ---------------------------------------------------------------------

def test_changelist_shows_who_is_handling_and_filters_by_handler():
    asha, ravi = staff("asha", role="admin", full_name="Asha Rao"), staff("ravi")
    mine, theirs = make_live(name="Mine"), make_live(name="Theirs")
    make_live(name="Free")
    services.claim_meeting(mine.pk, asha)
    services.claim_meeting(theirs.pk, ravi)
    c = client_for(asha)
    page = c.get("/admin/enquiries/meetingrequest/").content.decode()
    assert "Asha Rao" in page and "ravi" in page
    names = lambda q: {  # noqa: E731
        n for n in ("Mine", "Theirs", "Free") if f">{n}<" in c.get(f"/admin/enquiries/meetingrequest/?handler={q}").content.decode()
    }
    assert names("me") == {"Mine"} and names("none") == {"Free"} and names("others") == {"Theirs"}


def test_claim_action_in_the_list_skips_requests_someone_else_has():
    asha, ravi = staff("asha", role="admin"), staff("ravi")
    free, held = make_live(name="Free"), make_live(name="Held")
    services.claim_meeting(held.pk, ravi)
    res = client_for(asha).post("/admin/enquiries/meetingrequest/", {
        "action": "claim_for_me", "_selected_action": [free.pk, held.pk]}, follow=True)
    assert reload(free).assigned_to == asha and reload(held).assigned_to == ravi
    assert b"You are now handling 1" in res.content and b"left alone" in res.content


def change_url(m):
    return f"/admin/enquiries/meetingrequest/{m.pk}/change/"


def form_data(m, **extra):
    return {"status": m.status, "notes": m.notes, "meet_link": m.meet_link, **extra}


def test_changing_the_link_of_a_request_a_colleague_holds_is_blocked_in_the_classic_form_too():
    asha, ravi = staff("asha", role="admin", full_name="Asha Rao"), staff("ravi", role="admin")
    m = make_live()
    services.claim_meeting(m.pk, asha)
    res = client_for(ravi).post(change_url(m), form_data(m, meet_link=LINK))
    assert res.status_code == 200 and "Asha Rao is handling this request" in res.content.decode()
    assert reload(m).meet_link == ""
    # the holder herself can
    assert client_for(asha).post(change_url(m), form_data(m, meet_link=LINK)).status_code == 302
    assert reload(m).meet_link == LINK


def test_the_classic_form_claims_an_unclaimed_request_when_a_link_is_saved():
    ravi = staff("ravi", role="admin")
    m = make_live()
    assert client_for(ravi).post(change_url(m), form_data(m, meet_link=LINK)).status_code == 302
    assert reload(m).assigned_to == ravi


def test_saving_notes_on_a_request_a_colleague_changed_meanwhile_is_stopped_with_a_clear_message():
    asha, ravi = staff("asha", role="admin"), staff("ravi", role="admin")
    m = make_scheduled()
    ravi_client, asha_client = client_for(ravi), client_for(asha)
    # both open the record...
    page = ravi_client.get(change_url(m)).content.decode()
    loaded = page.split('name="loaded_at" value="')[1].split('"')[0]
    # ...Asha saves first
    assert asha_client.post(change_url(m), form_data(m, notes="Asha called the customer")).status_code == 302
    # Ravi then saves from the stale page: refused, and Asha's note is not lost
    res = ravi_client.post(change_url(m), form_data(m, notes="Ravi's note", loaded_at=loaded))
    assert res.status_code == 200 and "changed by someone else" in res.content.decode()
    assert reload(m).notes == "Asha called the customer"


def test_saving_from_a_fresh_page_works_and_a_missing_marker_does_not_block_scripts():
    asha = staff("asha", role="admin")
    m = make_scheduled()
    c = client_for(asha)
    page = c.get(change_url(m)).content.decode()
    loaded = page.split('name="loaded_at" value="')[1].split('"')[0]
    assert c.post(change_url(m), form_data(m, notes="first", loaded_at=loaded)).status_code == 302
    assert c.post(change_url(m), form_data(reload(m), notes="second")).status_code == 302  # no marker sent
    assert reload(m).notes == "second"


def test_the_handler_columns_are_read_only_in_the_form():
    asha, ravi = staff("asha", role="admin"), staff("ravi", role="admin")
    m = make_live()
    services.claim_meeting(m.pk, asha)
    client_for(ravi).post(change_url(m), form_data(m, assigned_to=ravi.pk))
    assert reload(m).assigned_to == asha  # cannot be set by posting a field
