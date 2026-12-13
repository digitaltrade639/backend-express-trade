import json
from datetime import timedelta

import pytest
from django.core import mail
from django.core.management import CommandError, call_command
from django.utils import timezone
from rest_framework.throttling import ScopedRateThrottle

from apps.newsletter.models import Subscriber
from tests.newsletter.helpers import SUBSCRIBE, subscribe

pytestmark = pytest.mark.django_db


def test_subscribe_sends_confirmation_and_is_pending(post, settings):
    res = subscribe(post)
    assert res.status_code == 202
    sub = Subscriber.objects.get()
    assert sub.status == "pending" and sub.consent_at and sub.confirmation_sent_at
    msg = mail.outbox[0]
    assert msg.to == ["asha@example.com"]
    assert f"{settings.FRONTEND_URL}/newsletter/confirm/{sub.token}" in msg.body


def test_consent_is_required(post):
    assert post(SUBSCRIBE, json.dumps({"email": "a@example.com"})).status_code == 400
    assert post(SUBSCRIBE, json.dumps({"email": "a@example.com", "consent": False})).status_code == 400
    assert post(SUBSCRIBE, json.dumps({"email": "bad", "consent": True})).status_code == 400
    assert Subscriber.objects.count() == 0 and mail.outbox == []


def test_honeypot(post):
    assert subscribe(post, website="spam").status_code == 202
    assert Subscriber.objects.count() == 0 and mail.outbox == []


def test_email_is_normalised_and_deduplicated(post):
    subscribe(post, "Asha@Example.COM")
    subscribe(post, "asha@example.com")
    assert Subscriber.objects.count() == 1 and Subscriber.objects.get().email == "asha@example.com"


def test_response_does_not_reveal_whether_address_is_subscribed(post, make_subscriber):
    make_subscriber("existing@example.com")
    new = subscribe(post, "new@example.com")
    existing = subscribe(post, "existing@example.com")
    assert (new.status_code, new.json()) == (existing.status_code, existing.json())
    assert [m.to for m in mail.outbox] == [["new@example.com"]]  # no mail to the active subscriber


def test_confirmation_not_resent_within_cooldown_but_resent_after(post):
    subscribe(post)
    subscribe(post)
    assert len(mail.outbox) == 1
    Subscriber.objects.update(confirmation_requested_at=timezone.now() - timedelta(minutes=11))
    subscribe(post)
    assert len(mail.outbox) == 2


def test_confirm_requires_post_and_activates(client, post):
    subscribe(post)
    sub = Subscriber.objects.get()
    url = f"/api/v1/newsletter/confirm/{sub.token}/"
    assert client.get(url).status_code == 405  # link prefetchers must not confirm
    assert Subscriber.objects.get().status == "pending"
    assert client.post(url).status_code == 200
    assert Subscriber.objects.get().status == "active"
    assert client.post(url).status_code == 200  # idempotent


def _confirm(post):
    """Subscribe, clear the confirmation email, then click the confirm link."""
    subscribe(post)
    sub = Subscriber.objects.get()
    mail.outbox.clear()
    assert post(f"/api/v1/newsletter/confirm/{sub.token}/").status_code == 200
    return Subscriber.objects.get()


def test_confirming_sends_a_welcome_and_alerts_the_team(post, site_setting, settings):
    sub = _confirm(post)
    welcome, team = mail.outbox
    assert welcome.to == ["asha@example.com"] and "you are subscribed" in welcome.subject
    assert f"{settings.FRONTEND_URL}/newsletter/unsubscribe/{sub.token}" in welcome.body
    assert team.to == ["sales@example.com", "owner@example.com"]
    assert team.subject == "[Newsletter] New subscriber - asha@example.com"
    assert team.reply_to == ["asha@example.com"] and "Active subscribers now: 1" in team.body
    assert sub.welcome_sent_at and sub.team_notified_at and sub.last_error == ""
    # Clicking the link again, or the cron job, sends nothing more.
    post(f"/api/v1/newsletter/confirm/{sub.token}/")
    Subscriber.objects.update(welcome_requested_at=timezone.now() - timedelta(minutes=5))
    call_command("process_newsletter")
    assert len(mail.outbox) == 2


def test_failed_team_alert_is_retried_without_resending_the_welcome(post, site_setting):
    site_setting.enquiry_recipient_emails = site_setting.contact_email = ""
    site_setting.save()
    sub = _confirm(post)
    assert [m.to for m in mail.outbox] == [["asha@example.com"]]
    assert sub.welcome_sent_at and sub.team_notified_at is None and sub.welcome_attempts == 1
    assert "team: No recipient configured" in sub.last_error

    site_setting.enquiry_recipient_emails = "sales@example.com"
    site_setting.save()
    Subscriber.objects.update(welcome_requested_at=timezone.now() - timedelta(minutes=5))
    call_command("process_newsletter")
    sub.refresh_from_db()
    assert [m.to for m in mail.outbox] == [["asha@example.com"], ["sales@example.com"]]
    assert sub.team_notified_at and sub.last_error == ""


def test_imported_or_previously_confirmed_subscribers_get_no_welcome(make_subscriber, site_setting):
    make_subscriber("old@example.com")
    call_command("process_newsletter")
    assert mail.outbox == []


def test_resubscribing_sends_a_fresh_welcome(client, post, site_setting):
    sub = _confirm(post)
    client.post(f"/api/v1/newsletter/unsubscribe/{sub.token}/")
    Subscriber.objects.update(confirmation_requested_at=timezone.now() - timedelta(minutes=11))
    subscribe(post)
    sub = Subscriber.objects.get()
    assert sub.welcome_sent_at is None and sub.team_notified_at is None
    mail.outbox.clear()
    post(f"/api/v1/newsletter/confirm/{sub.token}/")
    assert len(mail.outbox) == 2


def test_confirm_invalid_token(client):
    assert client.post("/api/v1/newsletter/confirm/nope/").status_code == 404


def test_unsubscribe_flow_and_idempotence(client, make_subscriber):
    sub = make_subscriber("a@example.com")
    url = f"/api/v1/newsletter/unsubscribe/{sub.token}/"
    assert client.get(url).status_code == 405
    assert client.post(url).status_code == 200
    first = Subscriber.objects.get().unsubscribed_at
    assert first and Subscriber.objects.get().status == "unsubscribed"
    assert client.post(url).status_code == 200
    assert Subscriber.objects.get().unsubscribed_at == first
    assert client.post("/api/v1/newsletter/unsubscribe/unknown/").status_code == 404
    # an unsubscribed person's old confirm link must not revive the subscription
    assert client.post(f"/api/v1/newsletter/confirm/{sub.token}/").status_code == 404


def test_resubscribe_after_unsubscribe_needs_new_confirmation(client, post, make_subscriber):
    sub = make_subscriber("a@example.com", "unsubscribed")
    old = sub.token
    subscribe(post, "a@example.com")
    sub.refresh_from_db()
    assert sub.status == "pending" and sub.token != old
    assert client.post(f"/api/v1/newsletter/confirm/{old}/").status_code == 404
    assert len(mail.outbox) == 1 and sub.token in mail.outbox[0].body


def test_subscribe_throttled(post, monkeypatch):
    monkeypatch.setitem(ScopedRateThrottle.THROTTLE_RATES, "forms", "2/hour")
    codes = [subscribe(post, f"u{i}@example.com").status_code for i in range(3)]
    assert codes == [202, 202, 429]


def test_confirmation_failure_recorded_then_retried(post, monkeypatch):
    monkeypatch.setattr("apps.newsletter.services.send_email",
                        lambda *a, **k: (_ for _ in ()).throw(OSError("smtp down")))
    assert subscribe(post).status_code == 202
    sub = Subscriber.objects.get()
    assert sub.confirmation_sent_at is None and sub.confirmation_attempts == 1 and "smtp down" in sub.last_error
    monkeypatch.undo()
    Subscriber.objects.update(updated_at=timezone.now() - timedelta(minutes=5))
    call_command("process_newsletter")
    sub.refresh_from_db()
    assert sub.confirmation_sent_at and sub.last_error == "" and len(mail.outbox) == 1
    call_command("process_newsletter")
    assert len(mail.outbox) == 1


def test_subscriber_admin_cannot_add_or_edit(admin_client, make_subscriber):
    s = make_subscriber("a@example.com")
    assert admin_client.get("/admin/newsletter/subscriber/add/").status_code == 403
    res = admin_client.post(f"/admin/newsletter/subscriber/{s.pk}/change/", {"email": "evil@example.com"})
    assert res.status_code in (200, 403)
    assert Subscriber.objects.get().email == "a@example.com"


def test_csv_export_only_confirmed_and_formula_safe(admin_client, make_subscriber):
    make_subscriber("ok@example.com")
    make_subscriber("=cmd|x@example.com")
    make_subscriber("pending@example.com", "pending")
    make_subscriber("gone@example.com", "unsubscribed")
    res = admin_client.post("/admin/newsletter/subscriber/", {
        "action": "export_active_csv",
        "_selected_action": list(Subscriber.objects.values_list("pk", flat=True))})
    text = res.content.decode()
    assert "ok@example.com" in text and "'=cmd|x@example.com" in text
    assert "pending@example.com" not in text and "gone@example.com" not in text


def test_import_requires_consent_flag(tmp_path):
    f = tmp_path / "s.csv"
    f.write_text("a@example.com\n")
    with pytest.raises(CommandError, match="consent-confirmed"):
        call_command("import_subscribers", str(f))
    assert Subscriber.objects.count() == 0


def test_import_adds_valid_skips_existing_and_never_resurrects(tmp_path, make_subscriber):
    gone = make_subscriber("gone@example.com", "unsubscribed")
    f = tmp_path / "s.csv"
    f.write_text("email\nNew@Example.com\nnot-an-email\n\ngone@example.com\nnew@example.com\n")
    call_command("import_subscribers", str(f), "--consent-confirmed")
    assert sorted(Subscriber.objects.values_list("email", flat=True)) == ["gone@example.com", "new@example.com"]
    new = Subscriber.objects.get(email="new@example.com")
    assert new.is_active and new.consent_source == "imported"
    gone.refresh_from_db()
    assert gone.status == "unsubscribed"


def test_quick_repeat_requests_queue_only_one_confirmation_while_the_first_is_still_sending(
        post, monkeypatch):
    """Sending takes a moment. A double click arriving before the first email finished must not
    queue a second one (the cooldown counts from queueing, not from finishing)."""
    queued = []
    monkeypatch.setattr("apps.newsletter.views.send_confirmation", lambda pk: queued.append(pk))  # "slow": never completes
    for _ in range(3):
        assert subscribe(post).status_code == 202
    assert len(queued) == 1


def test_admin_shows_why_a_confirmation_was_not_sent(admin_client, post, monkeypatch):
    monkeypatch.setattr("apps.newsletter.services.send_email",
                        lambda *a, **k: (_ for _ in ()).throw(OSError("535 Username and Password not accepted")))
    subscribe(post)
    page = admin_client.get("/admin/newsletter/subscriber/").content.decode()
    assert "NOT SENT" in page and "Username and Password not accepted" in page


def test_admin_can_resend_a_confirmation(admin_client, post, monkeypatch, django_capture_on_commit_callbacks):
    with monkeypatch.context() as m:
        m.setattr("apps.newsletter.services.send_email", lambda *a, **k: (_ for _ in ()).throw(OSError("down")))
        subscribe(post)
    assert mail.outbox == []
    sub = Subscriber.objects.get()
    with django_capture_on_commit_callbacks(execute=True):
        res = admin_client.post("/admin/newsletter/subscriber/", {
            "action": "resend_confirmation", "_selected_action": [sub.pk]}, follow=True)
    assert b"Sending the confirmation email to 1 subscriber(s)" in res.content
    sub.refresh_from_db()
    assert sub.confirmation_sent_at and sub.last_error == "" and [m.to for m in mail.outbox] == [["asha@example.com"]]


def test_admin_shows_the_confirmation_link_on_the_website_url(admin_client, make_subscriber, settings):
    settings.FRONTEND_URL = "https://www.example.com"
    sub = make_subscriber("p@example.com", "pending")
    link = f"https://www.example.com/newsletter/confirm/{sub.token}"
    assert link in admin_client.get("/admin/newsletter/subscriber/").content.decode()
    assert link in admin_client.get(f"/admin/newsletter/subscriber/{sub.pk}/change/").content.decode()


def test_admin_shows_the_website_unsubscribe_link(admin_client, make_subscriber, settings):
    from apps.newsletter.services import unsubscribe_page_url

    settings.FRONTEND_URL = "https://www.example.com"
    sub = make_subscriber("fan@example.com")
    gone = make_subscriber("gone@example.com", "unsubscribed")
    link = f"https://www.example.com/newsletter/unsubscribe/{sub.token}"
    assert unsubscribe_page_url(sub) == link  # the very link the newsletter emails carry
    listing = admin_client.get("/admin/newsletter/subscriber/").content.decode()
    assert link in listing
    assert f"/newsletter/unsubscribe/{gone.token}" not in listing  # already unsubscribed: shown as "-"
    assert link in admin_client.get(f"/admin/newsletter/subscriber/{sub.pk}/change/").content.decode()


def test_viewers_cannot_use_the_resend_action(client, post, make_subscriber):
    from django.contrib.auth import get_user_model

    pending = make_subscriber("p@example.com", "pending")
    get_user_model().objects.create_user("viewer", password="s3cret-pass-123", role="viewer")
    client.login(username="viewer", password="s3cret-pass-123")
    client.post("/admin/newsletter/subscriber/", {"action": "resend_confirmation", "_selected_action": [pending.pk]})
    assert mail.outbox == []

