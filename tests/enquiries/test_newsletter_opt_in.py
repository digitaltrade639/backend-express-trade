"""'Send me product news' on the enquiry, contact and meeting forms (subscribe_newsletter)."""
import json
from datetime import timedelta

import pytest
from django.core import mail
from django.utils import timezone

from apps.catalog.models import Category, Product
from apps.enquiries.models import ContactEnquiry, MeetingRequest, ProductEnquiry
from apps.newsletter.models import Subscriber

pytestmark = pytest.mark.django_db

PERSON = {"name": "Asha", "email": "Asha@Example.com", "phone": "9876543210"}


def send(post, url, payload):
    return post(url, json.dumps(payload), content_type="application/json")


@pytest.fixture
def product(db):
    return Product.objects.create(name="Usha Fan", category=Category.objects.create(name="Fans"), is_active=True)


def forms(product):
    future = (timezone.now() + timedelta(days=2)).isoformat()
    return [
        ("/api/v1/enquiries/product/", {"product": product.slug}, ProductEnquiry, "product enquiry"),
        ("/api/v1/enquiries/contact/", {}, ContactEnquiry, "contact form"),
        ("/api/v1/meetings/scheduled/", {"preferred_at": future}, MeetingRequest, "meeting request"),
    ]


def test_ticking_the_box_subscribes_with_the_form_as_consent(post, site_setting, product):
    for url, extra, model, source in forms(product):
        Subscriber.objects.all().delete()
        mail.outbox.clear()
        assert send(post, url, {**PERSON, **extra, "subscribe_newsletter": True}).status_code == 201, url
        assert model.objects.latest("created_at").subscribe_newsletter is True
        sub = Subscriber.objects.get()
        assert sub.email == "asha@example.com" and sub.is_active and sub.consent_source == source
        assert sub.consent_at and sub.welcome_sent_at  # welcome email (with unsubscribe link) sent
        subjects = [m.subject for m in mail.outbox]
        assert "Express Tradecom: you are subscribed" in subjects
        assert not any(s.startswith("[Newsletter] New subscriber") for s in subjects)  # no extra team alert
        team = next(m for m in mail.outbox if "asha@example.com" not in m.to)
        assert "Newsletter" in team.body and "Yes, subscribed" in team.body


def test_not_ticking_it_subscribes_no_one(post, site_setting, product):
    for url, extra, _model, _ in forms(product):
        assert send(post, url, {**PERSON, **extra}).status_code == 201
        assert send(post, url, {**PERSON, "email": "b@example.com", **extra,
                                "subscribe_newsletter": False}).status_code == 201
    assert not Subscriber.objects.exists()
    assert not ProductEnquiry.objects.filter(subscribe_newsletter=True).exists()


def test_an_existing_subscriber_gets_no_second_welcome(post, site_setting):
    Subscriber.objects.create(email="asha@example.com", confirmed_at=timezone.now(), consent_source="website")
    send(post, "/api/v1/enquiries/contact/", {**PERSON, "subscribe_newsletter": True})
    assert Subscriber.objects.get().consent_source == "website"
    assert "Express Tradecom: you are subscribed" not in [m.subject for m in mail.outbox]


def test_someone_who_unsubscribed_and_ticks_it_again_is_subscribed_with_new_links(post, site_setting):
    old = Subscriber.objects.create(email="asha@example.com", confirmed_at=timezone.now(),
                                    unsubscribed_at=timezone.now())
    old_token = old.token
    send(post, "/api/v1/enquiries/contact/", {**PERSON, "subscribe_newsletter": True})
    sub = Subscriber.objects.get()
    assert sub.is_active and sub.token != old_token and sub.consent_source == "contact form"


def test_honeypot_submissions_subscribe_no_one(post, site_setting):
    send(post, "/api/v1/enquiries/contact/", {**PERSON, "subscribe_newsletter": True, "website": "spam"})
    assert not Subscriber.objects.exists()


def test_a_google_meet_enquiry_subscribes_once(post, site_setting, product):
    send(post, "/api/v1/enquiries/product/", {**PERSON, "product": product.slug, "preferred_contact": "google_meet",
                                              "subscribe_newsletter": True})
    assert Subscriber.objects.count() == 1 and MeetingRequest.objects.get().subscribe_newsletter is True


def test_admin_shows_the_newsletter_tick(admin_client, post, site_setting):
    send(post, "/api/v1/enquiries/contact/", {**PERSON, "subscribe_newsletter": True})
    listing = admin_client.get("/admin/enquiries/contactenquiry/").content.decode()
    assert "Newsletter" in listing and "icon-yes.svg" in listing
    assert "subscribe_newsletter__exact" in listing  # filter by it
