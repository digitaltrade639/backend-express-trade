import re

import pytest
from django.contrib.staticfiles import finders
from django.core.files.uploadedfile import SimpleUploadedFile

from apps.catalog.models import Category, Product
from apps.common.html import ALLOWED_TAGS, clean_html
from tests.helpers import PNG, product_form

pytestmark = pytest.mark.django_db


def editors_on(client, url):
    return client.get(url).content.decode().count("data-mce-conf")


@pytest.mark.parametrize("url", [
    "/admin/catalog/product/add/",     # description
    "/admin/content/page/add/",        # body
    "/admin/catalog/category/add/",    # description
    "/admin/newsletter/campaign/add/", # email body
])
def test_rich_text_editor_on_html_fields(admin_client, url):
    assert editors_on(admin_client, url) == 1


@pytest.mark.parametrize("url", [
    "/admin/content/sitesetting/add/",        # address is used in plain-text footers
    "/admin/content/banner/add/",
    "/admin/accounts/user/add/",
])
def test_plain_text_fields_have_no_editor(admin_client, url):
    assert editors_on(admin_client, url) == 0


def test_short_description_stays_a_plain_input(admin_client):
    page = admin_client.get("/admin/catalog/product/add/").content.decode()
    assert re.search(r'<input[^>]+name="short_description"', page)


def test_editor_is_served_locally_not_from_a_cdn(admin_client):
    assert finders.find("tinymce/tinymce.min.js")
    page = admin_client.get("/admin/catalog/product/add/").content.decode()
    scripts = re.findall(r'<script[^>]+src="([^"]+)"', page)
    assert any("tinymce" in s for s in scripts)
    assert not [s for s in scripts if s.startswith(("http://", "https://", "//"))]


def test_editor_branding_and_upgrade_prompts_are_hidden(settings):
    cfg = settings.TINYMCE_DEFAULT_CONFIG
    assert cfg["branding"] is False and cfg["promotion"] is False


def test_editor_config_only_offers_formatting_the_sanitiser_keeps(settings):
    cfg = settings.TINYMCE_DEFAULT_CONFIG
    headings = re.findall(r"=(h\d)", cfg["block_formats"])
    assert headings and set(headings) <= ALLOWED_TAGS
    assert {f["inline"] for f in cfg["formats"].values()} <= ALLOWED_TAGS
    # Every toolbar feature maps to a tag we allow (no colour/alignment, which need inline styles)
    for forbidden in ("forecolor", "backcolor", "align", "fontsize", "fontfamily", "image", "media"):
        assert forbidden not in cfg["toolbar"]


def test_typical_editor_output_survives_sanitising():
    html = ('<h2>Overview</h2><p><strong>Bold</strong> <em>it</em> <u>under</u> <s>strike</s> '
            '<a href="https://example.com">link</a></p><ul><li>One</li></ul><ol><li>Two</li></ol>'
            '<blockquote><p>Quote</p></blockquote>'
            '<table><tbody><tr><th>Size</th></tr><tr><td>12W</td></tr></tbody></table>')
    out = clean_html(html)
    for fragment in ("<h2>", "<strong>", "<em>", "<u>", "<s>", "<ul>", "<ol>", "<blockquote>",
                     "<table>", "<th>", "<td>"):
        assert fragment in out


def test_malicious_html_submitted_through_the_admin_is_cleaned(admin_client, settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    cat = Category.objects.create(name="Lighting")
    data = product_form(cat.pk, "Evil", description='<p>ok</p><script>steal()</script><img src=x onerror=alert(1)>')
    data["images-0-image"] = SimpleUploadedFile("pic.png", PNG, content_type="image/png")
    assert admin_client.post("/admin/catalog/product/add/", data).status_code == 302
    stored = Product.objects.get(name="Evil").description
    assert "<p>ok</p>" in stored and "script" not in stored and "onerror" not in stored


def test_category_description_is_sanitised():
    cat = Category.objects.create(name="C", description="<p>Hi</p><script>x()</script>")
    assert "script" not in Category.objects.get(pk=cat.pk).description
