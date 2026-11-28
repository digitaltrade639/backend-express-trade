import io
import json

import pytest
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from PIL import Image

from apps.content.models import Banner, Page, SiteSetting, Testimonial

pytestmark = pytest.mark.django_db


def png(size=(3000, 1000)):
    buf = io.BytesIO()
    Image.new("RGB", size, "blue").save(buf, format="PNG")
    return SimpleUploadedFile("b.png", buf.getvalue(), content_type="image/png")


def test_banners_active_only_and_ordered(client, settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    Banner.objects.create(title="Second", order=2, image_desktop=png())
    Banner.objects.create(title="First", order=1, image_desktop=png())
    Banner.objects.create(title="Off", order=0, is_active=False, image_desktop=png())
    data = client.get("/api/v1/banners/").json()
    assert [b["title"] for b in data] == ["First", "Second"]


def test_banner_image_optimised(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    b = Banner.objects.create(title="x", image_desktop=png((4000, 1000)))
    assert b.image_desktop.name.endswith(".webp")
    assert Image.open(b.image_desktop.path).size[0] == 2400


def test_banner_link_validation():
    with pytest.raises(ValidationError):
        Banner(title="x", link_url="javascript:alert(1)").clean()
    Banner(title="x", link_url="/products").clean()


def test_site_settings_singleton_and_links(client):
    first = SiteSetting.load()
    first.whatsapp_number = "+919876543210"
    first.contact_email = "sales@example.com"
    first.save()
    created = SiteSetting.objects.get().created_at
    SiteSetting(contact_email="other@example.com").save()  # still the same single row
    assert SiteSetting.objects.count() == 1
    assert SiteSetting.objects.get().created_at == created
    SiteSetting(contact_email="sales@example.com", whatsapp_number="+919876543210").save()
    SiteSetting.objects.get().delete()  # no-op
    assert SiteSetting.objects.count() == 1
    data = client.get("/api/v1/site-settings/").json()
    assert data["whatsapp_url"].startswith("https://wa.me/919876543210?text=")
    assert data["mailto_url"] == "mailto:sales@example.com"


def test_site_settings_empty_defaults(client):
    data = client.get("/api/v1/site-settings/").json()
    assert data["whatsapp_url"] == "" and data["mailto_url"] == ""
    assert data["ambiance_url"] == "/ambiance"


def test_pages_published_only(client):
    Page.objects.create(slug="ambiance", title="Ambiance", body="<p>Hi</p>")
    Page.objects.create(slug="draft", title="Draft", is_published=False)
    assert client.get("/api/v1/pages/ambiance/").json()["title"] == "Ambiance"
    assert client.get("/api/v1/pages/draft/").status_code == 404
    assert len(client.get("/api/v1/pages/").json()) == 1


def test_visitor_types(client):
    data = client.get("/api/v1/visitor-types/").json()
    assert [v["value"] for v in data] == [
        "customer", "retailer", "trader", "distributor", "premium_retailer"
    ]


def test_import_testimonials(client, tmp_path):
    f = tmp_path / "t.json"
    f.write_text(json.dumps([
        {"author": "A", "company": "Acme", "text": "Great"},
        {"author": "B", "text": "Good"},
    ]))
    call_command("import_testimonials", str(f))
    call_command("import_testimonials", str(f))  # replaces, no duplicates
    assert Testimonial.objects.count() == 2
    data = client.get("/api/v1/testimonials/").json()
    assert [t["author"] for t in data] == ["A", "B"]


def test_import_testimonials_rejects_bad_file(tmp_path):
    f = tmp_path / "t.json"
    f.write_text(json.dumps([{"author": "A"}]))
    with pytest.raises(Exception, match="required"):
        call_command("import_testimonials", str(f))
    assert Testimonial.objects.count() == 0
