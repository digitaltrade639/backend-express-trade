import json
from datetime import timedelta

import pytest
from django.core import mail
from django.core.exceptions import ValidationError
from django.core.management import CommandError, call_command
from django.utils import timezone
from rest_framework.throttling import ScopedRateThrottle

from apps.content.models import SiteSetting
from apps.newsletter import services
from apps.newsletter.models import Campaign, CampaignDelivery, Subscriber

pytestmark = pytest.mark.django_db

SUBSCRIBE = "/api/v1/newsletter/subscribe/"


def subscribe(post, email="asha@example.com", **extra):
    return post(SUBSCRIBE, json.dumps({"email": email, "consent": True, **extra}))


def ready_campaign(**kw):
    kw.setdefault("subject", "Hello")
    kw.setdefault("body", "News body")
    kw.setdefault("ready_to_send", True)
    return Campaign.objects.create(**kw)


def send_all(campaign):
    services.start_campaign(campaign)
    services.process_campaign(campaign.pk)
    campaign.refresh_from_db()


class FlakyBackend:
    """Test double: fails for addresses in FAIL; records what it sent."""

    FAIL = set()
    SENT = []

    def open(self): ...
    def close(self): ...

    def send(self, message):
        if message.to[0] in self.FAIL:
            return "mailbox full"
        self.SENT.append(message.to[0])
        return None


@pytest.fixture
def flaky(settings):
    settings.NEWSLETTER_BACKEND = "apps.newsletter.tests.FlakyBackend"
    FlakyBackend.FAIL, FlakyBackend.SENT = set(), []
    yield FlakyBackend
    FlakyBackend.FAIL, FlakyBackend.SENT = set(), []


# ---- subscribe / confirm / unsubscribe ----------------------------------------------------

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
    Subscriber.objects.update(confirmation_sent_at=timezone.now() - timedelta(minutes=11))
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


# ---- campaigns ---------------------------------------------------------------------------

def test_product_campaign_autofills_subject_and_body(product, settings):
    c = Campaign.objects.create(product=product)
    assert c.subject == "New product: Ring Light"
    assert "Modern pendant" in c.body
    assert f"{settings.FRONTEND_URL}/products/{product.slug}" in c.body
    custom = Campaign.objects.create(product=product, subject="Mine", body="Own text")
    assert (custom.subject, custom.body) == ("Mine", "Own text")


def test_campaign_needs_content():
    with pytest.raises(ValidationError):
        Campaign().clean()


@pytest.mark.parametrize("kwargs,expected", [
    ({"ready_to_send": False}, "not marked ready"),
    ({"status": "sent"}, "already sent"),
])
def test_cannot_start_when(make_subscriber, kwargs, expected):
    make_subscriber("a@example.com")
    c = ready_campaign(**kwargs)
    assert expected in services.check_can_start(c)
    with pytest.raises(ValueError):
        services.start_campaign(c)


def test_cannot_start_without_subscribers_or_with_unpublished_product(make_subscriber, product):
    c = ready_campaign(product=product)
    assert "no confirmed subscribers" in services.check_can_start(c)
    make_subscriber("a@example.com")
    assert services.check_can_start(c) is None
    product.is_published = False
    product.save()
    assert "not published" in services.check_can_start(c)


def test_only_confirmed_active_subscribers_are_mailed(make_subscriber, settings):
    make_subscriber("a@example.com")
    make_subscriber("b@example.com")
    make_subscriber("pending@example.com", "pending")
    make_subscriber("gone@example.com", "unsubscribed")
    s = SiteSetting.load()
    s.address = "12 Market Road,\nMumbai"
    s.save()
    c = ready_campaign()
    send_all(c)
    assert c.status == "sent" and c.finished_at
    assert sorted(m.to[0] for m in mail.outbox) == ["a@example.com", "b@example.com"]
    for m in mail.outbox:
        sub = Subscriber.objects.get(email=m.to[0])
        assert f"{settings.FRONTEND_URL}/newsletter/unsubscribe/{sub.token}" in m.body
        assert m.extra_headers["List-Unsubscribe"] == f"<{settings.API_BASE_URL}/api/v1/newsletter/unsubscribe/{sub.token}/>"
        assert m.extra_headers["List-Unsubscribe-Post"] == "List-Unsubscribe=One-Click"
        assert "12 Market Road, Mumbai" in m.body and m.body.startswith("News body")
    assert c.deliveries.filter(sent_at__isnull=False).count() == 2


def test_unsubscribe_during_sending_is_respected(make_subscriber, flaky):
    make_subscriber("a@example.com")
    b = make_subscriber("b@example.com")
    c = ready_campaign()
    services.start_campaign(c)
    b.unsubscribe()
    services.process_campaign(c.pk)
    assert flaky.SENT == ["a@example.com"]
    assert CampaignDelivery.objects.get(subscriber=b).skipped
    c.refresh_from_db()
    assert c.status == "sent"


def test_per_run_cap_resumes_without_duplicates(make_subscriber, flaky, settings):
    settings.NEWSLETTER_MAX_PER_RUN = 2
    for i in range(5):
        make_subscriber(f"u{i}@example.com")
    c = ready_campaign()
    services.start_campaign(c)
    assert services.process_campaign(c.pk) == 2
    c.refresh_from_db()
    assert c.status == "sending"
    call_command("process_newsletter")
    call_command("process_newsletter")
    c.refresh_from_db()
    assert c.status == "sent"
    assert sorted(flaky.SENT) == [f"u{i}@example.com" for i in range(5)]  # each exactly once


def test_failures_are_retried_then_given_up(make_subscriber, flaky, settings):
    settings.DELIVERY_MAX_ATTEMPTS = 2
    make_subscriber("ok@example.com")
    make_subscriber("bad@example.com")
    flaky.FAIL = {"bad@example.com"}
    c = ready_campaign()
    services.start_campaign(c)
    services.process_campaign(c.pk)
    c.refresh_from_db()
    bad = CampaignDelivery.objects.get(subscriber__email="bad@example.com")
    assert c.status == "sending" and bad.attempts == 1 and "mailbox full" in bad.error
    services.process_campaign(c.pk)  # 2nd failure hits the cap -> campaign can finish
    c.refresh_from_db()
    bad.refresh_from_db()
    assert c.status == "sent" and bad.attempts == 2 and bad.sent_at is None
    assert flaky.SENT == ["ok@example.com"]  # the good address was not re-sent


def test_recovers_after_provider_comes_back(make_subscriber, flaky):
    make_subscriber("bad@example.com")
    flaky.FAIL = {"bad@example.com"}
    c = ready_campaign()
    services.start_campaign(c)
    services.process_campaign(c.pk)
    flaky.FAIL = set()
    services.process_campaign(c.pk)
    c.refresh_from_db()
    assert c.status == "sent" and flaky.SENT == ["bad@example.com"]


def test_delivery_claimed_by_another_worker_is_not_duplicated(make_subscriber, flaky):
    make_subscriber("a@example.com")
    c = ready_campaign()
    services.start_campaign(c)
    d = c.deliveries.get()
    d.claimed_at = timezone.now()  # a live worker owns it
    d.save()
    assert services.process_campaign(c.pk) == 0 and flaky.SENT == []
    d.claimed_at = timezone.now() - timedelta(minutes=30)  # that worker died
    d.save()
    assert services.process_campaign(c.pk) == 1 and flaky.SENT == ["a@example.com"]


def test_cancelled_campaign_is_not_sent(make_subscriber, flaky):
    make_subscriber("a@example.com")
    c = ready_campaign()
    services.start_campaign(c)
    Campaign.objects.filter(pk=c.pk).update(status="cancelled")
    assert services.process_campaign(c.pk) == 0 and flaky.SENT == []


def test_subject_newlines_cannot_inject_headers(make_subscriber):
    make_subscriber("a@example.com")
    c = ready_campaign(subject="Hi\r\nBcc: victim@example.com")
    send_all(c)
    assert "\n" not in mail.outbox[0].subject and not mail.outbox[0].bcc


def test_deleting_product_keeps_campaign(product):
    c = Campaign.objects.create(product=product)
    product.delete()
    c.refresh_from_db()
    assert c.product is None and c.subject


# ---- admin -------------------------------------------------------------------------------

def run_action(admin_client, capture, model, action, pks):
    with capture(execute=True):
        return admin_client.post(f"/admin/newsletter/{model}/", {"action": action, "_selected_action": pks},
                                 follow=True)


def test_admin_send_action(admin_client, django_capture_on_commit_callbacks, make_subscriber):
    make_subscriber("a@example.com")
    ready, not_ready = ready_campaign(), ready_campaign(subject="Draft", ready_to_send=False)
    res = run_action(admin_client, django_capture_on_commit_callbacks, "campaign", "send_campaigns",
                     [ready.pk, not_ready.pk])
    assert b"is sending to 1 subscriber" in res.content and b"not marked ready" in res.content
    ready.refresh_from_db(), not_ready.refresh_from_db()
    assert (ready.status, not_ready.status) == ("sent", "draft")
    assert [m.to[0] for m in mail.outbox] == ["a@example.com"]


def test_admin_cannot_send_twice(admin_client, django_capture_on_commit_callbacks, make_subscriber):
    make_subscriber("a@example.com")
    c = ready_campaign()
    run_action(admin_client, django_capture_on_commit_callbacks, "campaign", "send_campaigns", [c.pk])
    run_action(admin_client, django_capture_on_commit_callbacks, "campaign", "send_campaigns", [c.pk])
    assert len(mail.outbox) == 1


def test_admin_send_test_goes_only_to_the_admin(admin_client, django_capture_on_commit_callbacks,
                                                 make_subscriber):
    make_subscriber("customer@example.com")
    c = ready_campaign()
    run_action(admin_client, django_capture_on_commit_callbacks, "campaign", "send_test_to_me", [c.pk])
    assert [m.to for m in mail.outbox] == [["admin@example.com"]]
    assert mail.outbox[0].subject.startswith("[TEST]")
    assert Campaign.objects.get().status == "draft" and CampaignDelivery.objects.count() == 0


def test_admin_cancel_action(admin_client, django_capture_on_commit_callbacks):
    c = ready_campaign()
    run_action(admin_client, django_capture_on_commit_callbacks, "campaign", "cancel_campaigns", [c.pk])
    assert Campaign.objects.get().status == "cancelled"


def test_sent_campaign_fields_are_read_only(admin_client):
    c = ready_campaign(status="sent")
    from django.contrib import admin as dj_admin

    ma = dj_admin.site._registry[Campaign]
    assert {"subject", "body", "product", "ready_to_send"} <= set(ma.get_readonly_fields(None, c))
    assert not ma.has_delete_permission(None, c)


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


# ---- import command ----------------------------------------------------------------------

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
