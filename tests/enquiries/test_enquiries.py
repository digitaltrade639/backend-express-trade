import json
from datetime import timedelta

import pytest
from django.core import mail
from django.core.management import call_command
from django.utils import timezone
from rest_framework.throttling import ScopedRateThrottle

from apps.enquiries.models import ContactEnquiry, ProductEnquiry

pytestmark = pytest.mark.django_db

PRODUCT_URL = "/api/v1/enquiries/product/"
CONTACT_URL = "/api/v1/enquiries/contact/"


def product_payload(product, **extra):
    return {"product": product.slug, "name": "Asha", "email": "asha@example.com",
            "phone": "+91 98765 43210", **extra}


def send(post, url, payload):
    return post(url, json.dumps(payload), content_type="application/json")


def test_product_enquiry_saved_and_emailed(post, product, site_setting):
    res = send(post, PRODUCT_URL, product_payload(
        product, preferred_contact="google_meet", visitor_type="retailer", message="Need 50 pcs"))
    assert res.status_code == 201
    enquiry = ProductEnquiry.objects.get()
    assert enquiry.product == product and enquiry.product_name == "Ring Light"
    assert enquiry.visitor_type == "retailer"
    assert enquiry.delivery_complete and enquiry.last_error == ""
    team, visitor = mail.outbox
    assert team.to == ["sales@example.com", "owner@example.com"]
    assert team.reply_to == ["asha@example.com"]
    assert "Ring Light" in team.subject and "Need 50 pcs" in team.body
    assert "Google Meet" in team.body
    assert visitor.to == ["asha@example.com"]


def test_product_enquiry_location_and_sqft(post, product, site_setting):
    res = send(post, PRODUCT_URL, product_payload(product, location="Ranchi, Jharkhand", sqft="1200 sq ft"))
    assert res.status_code == 201
    enquiry = ProductEnquiry.objects.get()
    assert (enquiry.location, enquiry.sqft) == ("Ranchi, Jharkhand", "1200 sq ft")
    team = mail.outbox[0]
    assert "Ranchi, Jharkhand" in team.body and "1200 sq ft" in team.body
    assert send(post, PRODUCT_URL, product_payload(product)).status_code == 201  # both optional


def test_admin_enquiry_list_and_page_show_location_and_sqft(admin_client, post, product, site_setting):
    send(post, PRODUCT_URL, product_payload(product, location="Ranchi, Jharkhand", sqft="1200 sq ft"))
    listing = admin_client.get("/admin/enquiries/productenquiry/").content.decode()
    assert "Location" in listing and "Area (sq ft)" in listing
    assert "Ranchi, Jharkhand" in listing and "1200 sq ft" in listing
    page = admin_client.get(f"/admin/enquiries/productenquiry/{ProductEnquiry.objects.get().pk}/change/").content.decode()
    assert "Ranchi, Jharkhand" in page and "1200 sq ft" in page


def test_product_enquiry_validation(post, product, site_setting):
    bad_cases = [
        {"product": "nope"},
        {"phone": "abc"},
        {"email": "not-an-email"},
        {"visitor_type": "emperor"},
        {"preferred_contact": "pigeon"},
        {"callback_at": (timezone.now() - timedelta(days=1)).isoformat()},
        {"name": ""},
        {"location": "x" * 251},
        {"sqft": "1" * 251},
    ]
    for override in bad_cases:
        res = send(post, PRODUCT_URL, {**product_payload(product), **override})
        assert res.status_code == 400, override
    assert ProductEnquiry.objects.count() == 0 and mail.outbox == []


def test_unpublished_product_rejected(post, product, site_setting):
    product.is_active = False
    product.save()
    assert send(post, PRODUCT_URL, product_payload(product)).status_code == 400


def test_future_callback_accepted(post, product, site_setting):
    when = (timezone.now() + timedelta(days=2)).isoformat()
    assert send(post, PRODUCT_URL, product_payload(product, callback_at=when)).status_code == 201
    assert ProductEnquiry.objects.get().callback_at is not None


def test_contact_enquiry(post, site_setting):
    res = send(post, CONTACT_URL, {"name": "Ravi", "email": "r@example.com", "message": "Hello"})
    assert res.status_code == 201
    assert ContactEnquiry.objects.get().phone == ""
    assert len(mail.outbox) == 2


def test_contact_form_takes_location_and_sqft(post, admin_client, site_setting):
    payload = {"name": "Ravi", "email": "r@example.com", "location": "Ranchi, Jharkhand", "sqft": "1200 sq ft"}
    assert send(post, CONTACT_URL, payload).status_code == 201
    enquiry = ContactEnquiry.objects.get()
    assert (enquiry.location, enquiry.sqft) == ("Ranchi, Jharkhand", "1200 sq ft")
    assert "Ranchi, Jharkhand" in mail.outbox[0].body and "1200 sq ft" in mail.outbox[0].body  # team alert
    assert send(post, CONTACT_URL, {**payload, "sqft": "1" * 251}).status_code == 400
    listing = admin_client.get("/admin/enquiries/contactenquiry/").content.decode()
    assert "Area (sq ft)" in listing and "Ranchi, Jharkhand" in listing and "1200 sq ft" in listing
    page = admin_client.get(f"/admin/enquiries/contactenquiry/{enquiry.pk}/change/").content.decode()
    assert "Ranchi, Jharkhand" in page and "1200 sq ft" in page


def test_contact_message_is_optional(post, site_setting):
    assert send(post, CONTACT_URL, {"name": "Ravi", "email": "r@example.com"}).status_code == 201
    assert send(post, CONTACT_URL, {"name": "Asha", "email": "a@example.com", "message": ""}).status_code == 201
    assert list(ContactEnquiry.objects.values_list("message", flat=True)) == ["", ""]
    assert len(mail.outbox) == 4  # team alert and visitor confirmation for each
    assert send(post, CONTACT_URL, {"name": "A", "email": "b@example.com", "message": "x" * 2001}).status_code == 400


def test_honeypot_fakes_success_and_saves_nothing(post, site_setting):
    res = send(post, CONTACT_URL, {"name": "Bot", "email": "b@example.com", "message": "spam",
                                   "website": "http://spam.example"})
    assert res.status_code == 201
    assert ContactEnquiry.objects.count() == 0 and mail.outbox == []


def test_subject_header_injection_is_neutralised(post, site_setting):
    send(post, CONTACT_URL, {"name": "Evil\r\nBcc: victim@example.com", "email": "e@example.com",
                             "message": "x"})
    for m in mail.outbox:
        assert "\n" not in m.subject and "\r" not in m.subject
        assert "victim@example.com" not in m.bcc


def test_form_throttling(post, site_setting, monkeypatch):
    monkeypatch.setitem(ScopedRateThrottle.THROTTLE_RATES, "forms", "2/hour")
    payload = {"name": "A", "email": "a@example.com", "message": "m"}
    codes = [send(post, CONTACT_URL, payload).status_code for _ in range(3)]
    assert codes == [201, 201, 429]


def test_no_recipient_configured_then_retry(post, db, settings):
    """Saved even though the team can't be notified; the visitor confirmation still goes out;
    once a recipient exists the retry command finishes the job without re-sending."""
    res = send(post, CONTACT_URL, {"name": "A", "email": "a@example.com", "message": "m"})
    assert res.status_code == 201
    enquiry = ContactEnquiry.objects.get()
    assert enquiry.team_notified_at is None and enquiry.visitor_confirmed_at is not None
    assert enquiry.delivery_attempts == 1 and "team" in enquiry.last_error
    assert len(mail.outbox) == 1

    from apps.content.models import SiteSetting

    s = SiteSetting.load()
    s.contact_email = "fallback@example.com"
    s.save()
    call_command("retry_failed_deliveries", "--min-age-minutes", "0")
    enquiry.refresh_from_db()
    assert enquiry.delivery_complete and enquiry.last_error == ""
    assert len(mail.outbox) == 2  # only the missing team email was sent
    assert mail.outbox[1].to == ["fallback@example.com"]
    call_command("retry_failed_deliveries", "--min-age-minutes", "0")
    assert len(mail.outbox) == 2  # idempotent


def test_retry_gives_up_after_max_attempts(post, db, settings):
    settings.DELIVERY_MAX_ATTEMPTS = 2
    send(post, CONTACT_URL, {"name": "A", "email": "a@example.com", "message": "m"})  # attempt 1
    call_command("retry_failed_deliveries", "--min-age-minutes", "0")  # attempt 2
    call_command("retry_failed_deliveries", "--min-age-minutes", "0")  # skipped
    assert ContactEnquiry.objects.get().delivery_attempts == 2


def test_retry_skips_very_recent_items(post, db):
    send(post, CONTACT_URL, {"name": "A", "email": "a@example.com", "message": "m"})
    call_command("retry_failed_deliveries")  # default min age 2 minutes
    assert ContactEnquiry.objects.get().delivery_attempts == 1


def test_smtp_failure_does_not_break_submission(post, site_setting, monkeypatch):
    def boom(*a, **k):
        raise OSError("smtp down")

    monkeypatch.setattr("apps.enquiries.delivery.send_email", boom)
    res = send(post, CONTACT_URL, {"name": "A", "email": "a@example.com", "message": "m"})
    assert res.status_code == 201
    enquiry = ContactEnquiry.objects.get()
    assert "smtp down" in enquiry.last_error and not enquiry.delivery_complete


def test_admin_cannot_add_and_can_resend(admin_client, post, site_setting):
    assert admin_client.get("/admin/enquiries/contactenquiry/add/").status_code == 403
    send(post, CONTACT_URL, {"name": "A", "email": "a@example.com", "message": "m"})
    pk = ContactEnquiry.objects.get().pk
    assert admin_client.get(f"/admin/enquiries/contactenquiry/{pk}/change/").status_code == 200
    res = admin_client.post("/admin/enquiries/contactenquiry/", {
        "action": "resend_notifications", "_selected_action": [pk]})
    assert res.status_code == 302
