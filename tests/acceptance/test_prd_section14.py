"""End-to-end walkthroughs of the PRD section 14 test list (backend side), written the way the
client's team would use the system. Items that are purely frontend (responsive layout, GA4
events firing) are listed in docs/development/06-prd-acceptance.md instead."""
import csv
import json
from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.utils import timezone

from apps.catalog.models import Product
from apps.content.models import Banner, Page, SiteSetting
from apps.enquiries.models import MeetingRequest, ProductEnquiry
from apps.newsletter.models import Campaign, Subscriber
from tests.helpers import PNG, product_form  # noqa: E402

pytestmark = pytest.mark.django_db
User = get_user_model()


def api(client, url, **kw):
    res = client.get(url, **kw)
    assert res.status_code == 200, (url, res.status_code)
    return res.json()["data"]




def test_initial_catalogue_upload_and_navigation(client, tmp_path):
    """PRD 3.1: up to 10 products per category, browsed by category, subcategory and filters."""
    rows = []
    for cat, subs in {"Lighting": ["Downlights", "Pendant"], "Ceiling Fans": [""], "Switchgears": [""]}.items():
        for i in range(10):
            sub = subs[i % len(subs)]
            rows.append({"name": f"{cat} {i}", "category": cat, "subcategory": sub, "published": "true",
                         "short_description": f"{cat} item {i}", "specs": "Electrical:Voltage=230V"})
    path = tmp_path / "initial.csv"
    with open(path, "w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    call_command("import_products", str(path))

    tree = {c["name"]: [k["name"] for k in c["children"]] for c in api(client, "/api/v1/categories/")}
    assert tree == {"Lighting": ["Downlights", "Pendant"], "Ceiling Fans": [], "Switchgears": []}
    assert api(client, "/api/v1/products/?category=lighting")["count"] == 10        # parent includes children
    assert api(client, "/api/v1/products/?category=pendant")["count"] == 5           # subcategory
    assert api(client, "/api/v1/products/?search=ceiling fans 3")["count"] == 1      # search
    assert api(client, "/api/v1/products/")["count"] == 30
    detail = api(client, f"/api/v1/products/{Product.objects.get(name='Lighting 0').slug}/")
    assert detail["specs"][0] == {"group": "Electrical", "key": "Voltage", "value": "230V"}


def test_team_manages_products_without_a_developer(client, settings, tmp_path):
    """PRD 4: an editor adds a product with image, specs and datasheet, publishes, edits and
    unpublishes it through the admin only."""
    settings.MEDIA_ROOT = tmp_path
    from apps.catalog.models import Category

    cat = Category.objects.create(name="Lighting")
    editor = User.objects.create_user("editor", password="s3cret-pass-123", role="editor")
    client.login(username="editor", password="s3cret-pass-123")

    res = client.post("/admin/catalog/product/add/", product_form(cat.pk, "Modern Ring LED Pendant"))
    assert res.status_code == 302, getattr(res, "context", None) and res.context["errors"]
    product = Product.objects.get(name="Modern Ring LED Pendant")
    assert not product.is_published
    assert client.get(f"/api/v1/products/{product.slug}/").status_code == 404          # draft is hidden
    assert product.images.count() == 1 and product.specs.count() == 2 and product.documents.count() == 1

    client.post("/admin/catalog/product/", {"action": "publish", "_selected_action": [product.pk]})
    live = api(client, f"/api/v1/products/{product.slug}/")
    assert live["key_features"] == ["LED", "Easy install"] and len(live["images"]) == 1
    assert live["documents"][0]["file"].endswith(".pdf") and "<p>Overview</p>" in live["description"]

    client.post("/admin/catalog/product/", {"action": "unpublish", "_selected_action": [product.pk]})
    assert client.get(f"/api/v1/products/{product.slug}/").status_code == 404
    assert editor.has_perm("catalog.add_product") and not editor.has_perm("catalog.delete_product")


def test_ambiance_navigation_and_redirection(client):
    """PRD 3.3: Ambiance page, products, and a link/redirect from the main site."""
    from apps.catalog.models import Category

    cat = Category.objects.create(name="Decorative Lighting")
    Product.objects.create(name="Amber Pendant", category=cat, is_ambiance=True, is_published=True)
    Product.objects.create(name="Plain Bulb", category=cat, is_ambiance=False, is_published=True)
    Page.objects.create(slug="ambiance", title="Ambiance", subtitle="Premium lighting", body="<p>Hello</p>")
    assert api(client, "/api/v1/site-settings/")["ambiance_url"] == "/ambiance"        # main-site link
    assert api(client, "/api/v1/pages/ambiance/")["title"] == "Ambiance"
    assert [p["name"] for p in api(client, "/api/v1/products/?vertical=ambiance")["results"]] == ["Amber Pendant"]
    # later moved to a subdomain: the same page now tells the frontend to redirect
    Page.objects.filter(slug="ambiance").update(redirect_url="https://ambiance.example.com")
    assert api(client, "/api/v1/pages/ambiance/")["redirect_url"] == "https://ambiance.example.com"


def test_homepage_data_and_direct_contact_options(client, settings, tmp_path):
    """PRD 3.4, 3.5, 5.3: hero carousel, visitor types, floating WhatsApp button and email option."""
    settings.MEDIA_ROOT = tmp_path
    for i in range(5):
        Banner.objects.create(title=f"Slide {i}", order=i, image_desktop=SimpleUploadedFile(
            "b.png", PNG, content_type="image/png"))
    s = SiteSetting.load()
    s.whatsapp_number, s.contact_email, s.ga4_measurement_id = "919876543210", "sales@example.com", "G-TEST123"
    s.save()
    assert len(api(client, "/api/v1/banners/")) == 5
    assert len(api(client, "/api/v1/visitor-types/")) == 5
    site = api(client, "/api/v1/site-settings/")
    assert site["whatsapp_url"].startswith("https://wa.me/919876543210") and site["mailto_url"] == "mailto:sales@example.com"
    assert site["ga4_measurement_id"] == "G-TEST123"


def test_enquiry_to_follow_up_workflow(client, admin_client, django_capture_on_commit_callbacks):
    """PRD 5 + 4: visitor enquires (no login) -> team is emailed -> staff sees it with product
    context and records follow-up."""
    from apps.catalog.models import Category

    s = SiteSetting.load()
    s.enquiry_recipient_emails = "sales@example.com"
    s.save()
    product = Product.objects.create(name="Ring Light", category=Category.objects.create(name="L"), is_published=True)
    with django_capture_on_commit_callbacks(execute=True):
        res = client.post("/api/v1/enquiries/product/", json.dumps({
            "product": product.slug, "name": "Asha", "email": "asha@example.com", "phone": "9876543210",
            "preferred_contact": "google_meet", "visitor_type": "distributor",
            "callback_at": (timezone.now() + timedelta(days=1)).isoformat()}), content_type="application/json")
    assert res.status_code == 201 and len(mail.outbox) == 2
    enquiry = ProductEnquiry.objects.get()
    page = admin_client.get(f"/admin/enquiries/productenquiry/{enquiry.pk}/change/").content.decode()
    assert "Ring Light" in page and "asha@example.com" in page
    admin_client.post(f"/admin/enquiries/productenquiry/{enquiry.pk}/change/",
                      {"status": "contacted", "notes": "Called, sending quote"})
    enquiry.refresh_from_db()
    assert (enquiry.status, enquiry.notes) == ("contacted", "Called, sending quote")


def test_meet_request_workflow_without_google_api(client, admin_client, django_capture_on_commit_callbacks):
    """PRD 5.4 (manual link): instant request -> team alerted urgently -> staff pastes link ->
    visitor receives it."""
    s = SiteSetting.load()
    s.enquiry_recipient_emails = "sales@example.com"
    s.save()
    with django_capture_on_commit_callbacks(execute=True):
        client.post("/api/v1/meetings/instant/", json.dumps(
            {"name": "Kiran", "email": "kiran@example.com", "phone": "9876543210"}), content_type="application/json")
    assert mail.outbox[0].subject.startswith("[URGENT]")
    meeting = MeetingRequest.objects.get()
    with django_capture_on_commit_callbacks(execute=True):
        admin_client.post(f"/admin/enquiries/meetingrequest/{meeting.pk}/change/", {
            "status": "new", "notes": "", "meet_link": "https://meet.google.com/abc-defg-hij"})
    assert mail.outbox[-1].to == ["kiran@example.com"] and "meet.google.com/abc-defg-hij" in mail.outbox[-1].body


def test_new_product_newsletter_announcement(client, admin_client, django_capture_on_commit_callbacks):
    """PRD 6: a new product is announced to confirmed subscribers only, after a test send."""
    from apps.catalog.models import Category

    now = timezone.now()
    Subscriber.objects.create(email="fan@example.com", confirmed_at=now, consent_at=now)
    Subscriber.objects.create(email="waiting@example.com", consent_at=now)                    # never confirmed
    Subscriber.objects.create(email="gone@example.com", confirmed_at=now, unsubscribed_at=now)
    product = Product.objects.create(name="Smart Switch", category=Category.objects.create(name="Switches"),
                                     is_published=True)
    campaign = Campaign.objects.create(product=product, ready_to_send=True)
    assert "Smart Switch" in campaign.subject

    def run(action):
        with django_capture_on_commit_callbacks(execute=True):
            admin_client.post("/admin/newsletter/campaign/", {"action": action, "_selected_action": [campaign.pk]})

    run("send_test_to_me")
    assert [m.to for m in mail.outbox] == [["admin@example.com"]]
    mail.outbox.clear()
    run("send_campaigns")
    assert [m.to for m in mail.outbox] == [["fan@example.com"]]
    assert f"/products/{product.slug}" in mail.outbox[0].body and "Unsubscribe:" in mail.outbox[0].body
    campaign.refresh_from_db()
    assert campaign.status == "sent"


def test_career_application_with_resume(client, admin_client, django_capture_on_commit_callbacks):
    """PRD 3.7: candidate applies with a resume; HR gets it; only staff can download it."""
    from apps.careers.models import CareerApplication

    s = SiteSetting.load()
    s.career_recipient_emails = "hr@example.com"
    s.save()
    with django_capture_on_commit_callbacks(execute=True):
        res = client.post("/api/v1/careers/apply/", {
            "name": "Meera", "email": "meera@example.com", "phone": "9876543210", "message": "Hello",
            "resume": SimpleUploadedFile("cv.pdf", b"%PDF-1.4 cv", content_type="application/pdf")})
    assert res.status_code == 201 and mail.outbox[0].to == ["hr@example.com"] and mail.outbox[0].attachments
    pk = CareerApplication.objects.get().pk
    assert client.get(f"/admin/careers/careerapplication/{pk}/resume/").status_code == 302   # anonymous
    assert admin_client.get(f"/admin/careers/careerapplication/{pk}/resume/").status_code == 200
