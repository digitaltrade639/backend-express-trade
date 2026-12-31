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
    data = client.get("/api/v1/banners/").json()["data"]
    assert [b["title"] for b in data] == ["First", "Second"]


def test_banner_image_optimised(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    b = Banner.objects.create(title="x", image_desktop=png((4000, 1000)))
    assert b.image_desktop.name.endswith(".webp")
    assert Image.open(b.image_desktop.path).size[0] == 2560


@pytest.mark.parametrize("link", ["/products", "/products/ring-light?x=1", "https://example.com/a", "http://example.com"])
def test_good_links_accepted(link):
    Banner(title="x", link_url=link).clean_fields(exclude=["image_desktop"])


@pytest.mark.parametrize("link", [
    "javascript:alert(1)", "//evil.example/phish", "\\\\evil.example", "/\\evil.example",
    "data:text/html,<script>", "ftp://example.com/x", "products", "/has space", "https://",
])
def test_dangerous_links_rejected(link):
    with pytest.raises(ValidationError):
        Banner(title="x", link_url=link).clean_fields(exclude=["image_desktop"])
    with pytest.raises(ValidationError):
        SiteSetting(ambiance_url=link).clean_fields()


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
    data = client.get("/api/v1/site-settings/").json()["data"]
    assert data["whatsapp_url"].startswith("https://wa.me/919876543210?text=")
    assert data["mailto_url"] == "mailto:sales@example.com"


def test_site_settings_empty_defaults(client):
    data = client.get("/api/v1/site-settings/").json()["data"]
    assert data["whatsapp_url"] == "" and data["mailto_url"] == ""
    assert data["ambiance_url"] == "/ambiance"


def test_pages_published_only(client):
    Page.objects.create(slug="ambiance", title="Ambiance", body="<p>Hi</p>")
    Page.objects.create(slug="draft", title="Draft", is_published=False)
    assert client.get("/api/v1/pages/ambiance/").json()["data"]["title"] == "Ambiance"
    assert client.get("/api/v1/pages/draft/").status_code == 404
    assert len(client.get("/api/v1/pages/").json()["data"]) == 1


def test_import_testimonials(client, tmp_path):
    f = tmp_path / "t.json"
    f.write_text(json.dumps([
        {"author": "A", "company": "Acme", "text": "Great"},
        {"author": "B", "text": "Good"},
    ]))
    call_command("import_testimonials", str(f))
    call_command("import_testimonials", str(f))  # replaces, no duplicates
    assert Testimonial.objects.count() == 2
    data = client.get("/api/v1/testimonials/").json()["data"]
    assert [t["author"] for t in data] == ["A", "B"]


def test_import_testimonials_rejects_bad_file(tmp_path):
    f = tmp_path / "t.json"
    f.write_text(json.dumps([{"author": "A"}]))
    with pytest.raises(Exception, match="required"):
        call_command("import_testimonials", str(f))
    assert Testimonial.objects.count() == 0


def test_reading_site_settings_never_writes(client, django_assert_max_num_queries):
    assert SiteSetting.objects.count() == 0
    with django_assert_max_num_queries(1):
        assert client.get("/api/v1/site-settings/").status_code == 200
    assert SiteSetting.objects.count() == 0  # a public GET must not create rows


def test_banner_title_is_limited_to_50_and_subtitle_to_150(admin_client, settings, tmp_path):
    from django.core.files.uploadedfile import SimpleUploadedFile

    from tests.helpers import png_bytes

    settings.MEDIA_ROOT = tmp_path
    page = admin_client.get("/admin/content/banner/add/").content.decode()
    assert 'data-char-limit="50"' in page and "At most 50 characters." in page            # title
    assert 'data-char-limit="150"' in page and "At most 150 characters." in page          # subtitle
    assert "common/admin/char_limit.js" in page

    def form(**kw):
        image = SimpleUploadedFile("b.png", png_bytes((1280, 720)), content_type="image/png")
        return {"title": "Summer sale", "subtitle": "", "image_desktop": image, "order": "0", "is_active": "on", **kw}

    for field, limit in (("title", 50), ("subtitle", 150)):
        res = admin_client.post("/admin/content/banner/add/", form(**{field: "x" * (limit + 1)}))
        assert res.status_code == 200 and f"at most {limit} characters" in res.content.decode(), field
    assert not Banner.objects.exists()
    assert admin_client.post("/admin/content/banner/add/", form(title="T" * 50, subtitle="S" * 150)).status_code == 302
    assert Banner.objects.get().subtitle == "S" * 150
