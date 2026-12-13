"""Security regression tests: each one pins a behaviour that protects the public site."""
import io
import json

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from PIL import Image

from apps.catalog.models import Category, Product, ProductDocument, ProductImage
from apps.common.html import clean_html
from apps.common.images import optimise_image
from apps.common.middleware import client_ip
from apps.content.models import Page

pytestmark = pytest.mark.django_db


@pytest.fixture
def product():
    return Product.objects.create(name="P", category=Category.objects.create(name="C"), is_active=True)


# ---- deny by default -------------------------------------------------------------------------

def test_api_is_deny_by_default(settings):
    rest = settings.REST_FRAMEWORK
    assert rest["DEFAULT_AUTHENTICATION_CLASSES"] == []
    assert rest["DEFAULT_PERMISSION_CLASSES"] == ["rest_framework.permissions.IsAdminUser"]


def test_a_view_without_the_public_mixin_is_closed(rf):
    from rest_framework.response import Response
    from rest_framework.views import APIView

    class Forgotten(APIView):  # a developer "forgot" PublicAPIMixin
        def get(self, request):
            return Response({"secret": 1})

    assert Forgotten.as_view()(rf.get("/")).status_code == 403


@pytest.mark.parametrize("method", ["post", "put", "patch", "delete"])
@pytest.mark.parametrize("url", ["/api/v1/products/", "/api/v1/categories/", "/api/v1/banners/",
                                 "/api/v1/pages/", "/api/v1/testimonials/", "/api/v1/brands/"])
def test_read_only_endpoints_reject_writes(client, url, method):
    res = getattr(client, method)(url, "{}", content_type="application/json")
    assert res.status_code in (403, 405)


def test_api_docs_are_not_exposed_in_production_settings(client, settings):
    assert settings.ENABLE_API_DOCS is False
    assert client.get("/api/v1/docs/").status_code == 404
    assert client.get("/api/v1/schema/").status_code == 404


def test_logged_in_staff_are_not_blocked_by_csrf_on_public_forms(admin_client):
    """Public endpoints ignore session cookies, so a logged-in admin can still use the forms."""
    res = admin_client.post("/api/v1/enquiries/contact/",
                            json.dumps({"name": "A", "email": "a@example.com", "message": "m"}),
                            content_type="application/json")
    assert res.status_code == 201


# ---- caching headers -------------------------------------------------------------------------

def test_public_reads_are_briefly_cacheable_and_writes_are_not(client):
    res = client.get("/api/v1/products/")
    assert "public" in res["Cache-Control"] and "max-age=60" in res["Cache-Control"]
    assert res["ETag"]
    again = client.get("/api/v1/products/", HTTP_IF_NONE_MATCH=res["ETag"])
    assert again.status_code == 304
    post = client.post("/api/v1/enquiries/contact/", "{}", content_type="application/json")
    assert "no-store" in post["Cache-Control"]
    assert "no-store" in client.post("/api/v1/newsletter/confirm/x/")["Cache-Control"]


def test_errors_are_not_cached(client):
    assert "no-store" in client.get("/api/v1/products/does-not-exist/")["Cache-Control"]


# ---- CORS ------------------------------------------------------------------------------------

def test_cors_only_for_configured_origins(client, settings):
    settings.CORS_ALLOWED_ORIGINS = ["https://www.example.com"]
    ok = client.get("/api/v1/products/", HTTP_ORIGIN="https://www.example.com")
    bad = client.get("/api/v1/products/", HTTP_ORIGIN="https://evil.example")
    assert ok["Access-Control-Allow-Origin"] == "https://www.example.com"
    assert "Access-Control-Allow-Origin" not in bad
    assert "Access-Control-Allow-Credentials" not in ok  # cookies are never shared cross-origin


# ---- admin login throttling / client IP --------------------------------------------------------

def test_admin_login_is_rate_limited(client, settings):
    settings.ADMIN_LOGIN_MAX_ATTEMPTS = 3
    from django.core.cache import cache

    cache.clear()
    codes = [client.post("/admin/login/", {"username": "x", "password": "y"}).status_code for _ in range(5)]
    assert codes[:3] == [200, 200, 200] and codes[3:] == [429, 429]
    assert client.get("/admin/login/").status_code == 200  # only POSTs are counted
    cache.clear()


def test_login_limit_is_per_ip(client, settings):
    settings.ADMIN_LOGIN_MAX_ATTEMPTS = 1
    from django.core.cache import cache

    cache.clear()
    assert client.post("/admin/login/", {}, REMOTE_ADDR="10.0.0.1").status_code == 200
    assert client.post("/admin/login/", {}, REMOTE_ADDR="10.0.0.1").status_code == 429
    assert client.post("/admin/login/", {}, REMOTE_ADDR="10.0.0.2").status_code == 200
    cache.clear()


def test_client_ip_uses_forwarded_header_only_behind_a_proxy(rf, settings):
    req = rf.get("/", HTTP_X_FORWARDED_FOR="6.6.6.6, 203.0.113.9", REMOTE_ADDR="127.0.0.1")
    settings.REST_FRAMEWORK = {**settings.REST_FRAMEWORK, "NUM_PROXIES": None}
    assert client_ip(req) == "127.0.0.1"  # not behind a proxy: a spoofed header is ignored
    settings.REST_FRAMEWORK = {**settings.REST_FRAMEWORK, "NUM_PROXIES": 1}
    assert client_ip(req) == "203.0.113.9"  # last hop is the one our own nginx recorded


def test_admin_url_is_configurable():
    import importlib

    from django.urls import clear_url_caches, resolve

    import config.urls

    try:
        with override_settings(ADMIN_URL="staff-x/"):
            importlib.reload(config.urls)
            clear_url_caches()
            assert resolve("/staff-x/login/").url_name == "login"
    finally:
        importlib.reload(config.urls)  # after the override ended: back to the real admin URL
        clear_url_caches()
    assert resolve("/admin/login/").url_name == "login"


# ---- stored XSS: rich text -------------------------------------------------------------------

@pytest.mark.parametrize("dirty,must_not_contain", [
    ('<p>Hi</p><script>alert(1)</script>', "script"),
    ('<img src=x onerror="alert(1)">', "onerror"),
    ('<a href="javascript:alert(1)">click</a>', "javascript"),
    ('<a href="data:text/html;base64,PHNjcmlwdD4=">x</a>', "data:"),
    ('<iframe src="https://evil.example"></iframe>', "iframe"),
    ('<p style="background:url(javascript:alert(1))">x</p>', "style"),
    ('<svg onload=alert(1)>', "onload"),
    ('<form action="https://evil.example"><input></form>', "form"),
    ('<p onclick="x()">t</p>', "onclick"),
])
def test_dangerous_html_is_removed(dirty, must_not_contain):
    assert must_not_contain not in clean_html(dirty).lower()


def test_safe_html_is_kept_and_links_get_rel():
    out = clean_html('<h2>Title</h2><p><strong>Bold</strong> <a href="https://example.com/x">link</a></p>'
                     '<ul><li>One</li></ul><img src="/media/a.webp" alt="A">')
    assert "<h2>Title</h2>" in out and "<strong>Bold</strong>" in out and "<li>One</li>" in out
    assert 'href="https://example.com/x"' in out and "noopener" in out
    assert 'src="/media/a.webp"' in out


def test_product_description_and_page_body_are_sanitised_on_save(product, client):
    product.description = '<p>ok</p><script>steal()</script>'
    product.save()
    page = Page.objects.create(slug="about", title="About", body='<img src=x onerror=alert(1)>text')
    assert "script" not in Product.objects.get(pk=product.pk).description
    assert "onerror" not in Page.objects.get(pk=page.pk).body
    assert "script" not in client.get(f"/api/v1/products/{product.slug}/").json()["data"]["description"]


# ---- upload hardening ------------------------------------------------------------------------

def test_decompression_bomb_is_rejected_cleanly():
    buf = io.BytesIO()
    Image.new("1", (20000, 20000)).save(buf, format="PNG")  # ~50 KB file, 400 megapixels
    assert len(buf.getvalue()) < 200_000
    with pytest.raises(ValueError, match="valid image"):
        optimise_image(SimpleUploadedFile("b.png", buf.getvalue()))


def test_oversized_but_below_bomb_threshold_is_rejected():
    buf = io.BytesIO()
    Image.new("1", (7000, 7000)).save(buf, format="PNG")  # 49 MP: above our 40 MP cap
    with pytest.raises(ValueError, match="too large"):
        optimise_image(SimpleUploadedFile("b.png", buf.getvalue()))


def test_image_gets_a_small_thumbnail_too(product, settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    buf = io.BytesIO()
    Image.new("RGB", (3000, 2000), "red").save(buf, format="PNG")
    img = ProductImage.objects.create(product=product, image=SimpleUploadedFile("a.png", buf.getvalue()))
    assert max(Image.open(img.image.path).size) == 1600
    assert max(Image.open(img.thumbnail.path).size) == 480
    assert img.thumbnail.size < img.image.size


def test_list_uses_thumbnail_and_detail_exposes_both(client, product, settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    buf = io.BytesIO()
    Image.new("RGB", (2000, 2000), "blue").save(buf, format="PNG")
    ProductImage.objects.create(product=product, image=SimpleUploadedFile("a.png", buf.getvalue()))
    card = client.get("/api/v1/products/").json()["data"]["results"][0]["primary_image"]
    assert "/thumbs/" in card
    detail = client.get(f"/api/v1/products/{product.slug}/").json()["data"]["images"][0]
    assert "/thumbs/" in detail["thumbnail"] and "/thumbs/" not in detail["image"]


@pytest.mark.parametrize("name,content", [
    ("a.pdf", b"<html><script>alert(1)</script></html>"),
    ("a.exe", b"%PDF-1.4"),
    ("a.pdf.html", b"%PDF-1.4"),
])
def test_product_documents_must_be_real_pdfs(product, name, content):
    from django.core.exceptions import ValidationError

    doc = ProductDocument(product=product, title="t", file=SimpleUploadedFile(name, content))
    with pytest.raises(ValidationError):
        doc.clean_fields()


def test_real_pdf_is_accepted(product):
    ProductDocument(product=product, title="t", file=SimpleUploadedFile("a.pdf", b"%PDF-1.7 x")).clean_fields()


def test_page_redirect_url_must_be_http(db):
    from django.core.exceptions import ValidationError

    for bad in ("javascript:alert(1)", "//evil.example", "/relative", "ftp://x.example"):
        with pytest.raises(ValidationError):
            Page(slug="p", title="p", redirect_url=bad).clean_fields()
    Page(slug="p", title="p", redirect_url="https://ambiance.example.com").clean_fields()


# ---- session / password policy -----------------------------------------------------------------

def test_hardened_session_and_password_settings(settings):
    assert settings.SESSION_COOKIE_AGE <= 12 * 3600 and settings.SESSION_COOKIE_HTTPONLY
    assert settings.X_FRAME_OPTIONS == "DENY"
    min_len = [v["OPTIONS"]["min_length"] for v in settings.AUTH_PASSWORD_VALIDATORS if "OPTIONS" in v]
    assert min_len == [12]


# ---- throttle settings: relaxed in dev and production, tightened from .env ------------------------

def _rates(module, **env):
    """Read the form throttle and login limit as the given settings module would load them."""
    import os
    import subprocess
    import sys

    code = ("import django;django.setup();from django.conf import settings as s;"
            "print(s.REST_FRAMEWORK['DEFAULT_THROTTLE_RATES']['forms'], s.ADMIN_LOGIN_MAX_ATTEMPTS)")
    base = {k: v for k, v in os.environ.items() if k not in ("THROTTLE_FORMS", "ADMIN_LOGIN_MAX_ATTEMPTS")}
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True,
                         env={**base, "DJANGO_SETTINGS_MODULE": module, **env})
    return out.stdout.split()


def test_dev_settings_do_not_get_in_the_way_of_testing():
    assert _rates("config.settings.dev") == ["10000/hour", "1000"]


def test_production_uses_the_relaxed_limits_like_dev():
    assert _rates("config.settings.prod") == ["10000/hour", "1000"]


def test_limits_can_still_be_changed_from_the_environment():
    assert _rates("config.settings.dev", THROTTLE_FORMS="3/hour", ADMIN_LOGIN_MAX_ATTEMPTS="5") == ["3/hour", "5"]
    assert _rates("config.settings.prod", THROTTLE_FORMS="20/hour") == ["20/hour", "1000"]
    assert _rates("config.settings.prod", THROTTLE_FORMS="10/hour", ADMIN_LOGIN_MAX_ATTEMPTS="10") == ["10/hour", "10"]


# ---- CORS: any local port in development, an explicit list in production -------------------------

def _cors(module):
    import json
    import os
    import subprocess
    import sys

    code = ("import django,json;django.setup();from django.conf import settings as s;"
            "print(json.dumps([list(getattr(s,'CORS_ALLOWED_ORIGIN_REGEXES',[])), list(s.CORS_ALLOWED_ORIGINS)]))")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True,
                         env={**os.environ, "DJANGO_SETTINGS_MODULE": module})
    return json.loads(out.stdout)


def test_development_allows_local_frontends_on_any_port_but_nothing_else():
    import re

    regexes, _ = _cors("config.settings.dev")
    allowed = ["http://localhost:3000", "http://localhost:3001", "http://127.0.0.1:5173", "http://localhost"]
    blocked = ["https://evil.example", "http://localhost.evil.example", "http://localhost:3000.evil.example",
               "http://evil.example:3000", "http://localhost:3000/path", "http://127.0.0.1.evil.example"]
    assert all(any(re.match(r, o) for r in regexes) for o in allowed)
    assert not any(re.match(r, o) for r in regexes for o in blocked)


def test_production_cors_has_no_wildcards():
    regexes, origins = _cors("config.settings.prod")
    assert regexes == []  # only the explicit list from the environment
    assert "*" not in origins


# ---- the spam-trap field must not trip up people testing through the API docs -----------------------------

def test_api_docs_do_not_show_the_hidden_spam_trap_field():
    """Swagger UI pre-fills every field it shows with "string". The hidden `website` trap would then be
    filled in, and every test submission would be silently ignored."""
    from drf_spectacular.generators import SchemaGenerator

    schema = SchemaGenerator().get_schema(request=None, public=True)
    shown = {name: list(spec.get("properties", {})) for name, spec in schema["components"]["schemas"].items()}
    assert not [name for name, props in shown.items() if "website" in props], shown
    # the real fields are still documented
    assert "email" in shown["ProductEnquiry"] and "product" in shown["ProductEnquiry"]
    assert "consent" in " ".join(" ".join(p) for p in shown.values())


def test_the_spam_trap_still_works_even_though_it_is_not_documented(client, site_setting):
    import json

    from apps.enquiries.models import ContactEnquiry

    res = client.post("/api/v1/enquiries/contact/", json.dumps(
        {"name": "Bot", "email": "b@example.com", "message": "buy now", "website": "http://spam"}),
        content_type="application/json")
    assert res.status_code == 201 and ContactEnquiry.objects.count() == 0


@pytest.mark.parametrize("url,payload", [
    ("/api/v1/enquiries/contact/", {"name": "B", "email": "b@example.com", "message": "m", "website": "x"}),
    ("/api/v1/enquiries/product/", None),
    ("/api/v1/meetings/instant/", {"name": "B", "email": "b@example.com", "phone": "9876543210", "website": "x"}),
    ("/api/v1/newsletter/subscribe/", {"email": "b@example.com", "consent": True, "website": "x"}),
])
def test_a_tripped_spam_trap_leaves_a_clear_message_in_the_server_log(client, caplog, product, url, payload):
    import json
    import logging

    payload = payload or {"product": product.slug, "name": "B", "email": "b@example.com",
                          "phone": "9876543210", "website": "x"}
    with caplog.at_level(logging.WARNING, logger="apps.common.api"):
        res = client.post(url, json.dumps(payload), content_type="application/json")
    assert res.status_code in (201, 202)
    assert any("Spam trap triggered" in r.message and url in r.message for r in caplog.records), caplog.text
    assert "b@example.com" not in caplog.text  # no personal data in the log
