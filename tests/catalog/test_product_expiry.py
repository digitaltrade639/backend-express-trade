"""Product expiry date: shown on the website up to and including that date, then hidden."""
import json
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.catalog.models import Brand, Category, Product

pytestmark = pytest.mark.django_db


@pytest.fixture
def shop():
    fans = Category.objects.create(name="Fans")
    ceiling = Category.objects.create(name="Ceiling Fans", parent=fans)
    usha, bajaj = Brand.objects.create(name="Usha"), Brand.objects.create(name="Bajaj")
    today = timezone.localdate()

    def make(name, brand, expiry):
        return Product.objects.create(name=name, category=fans, sub_category=ceiling, brand=brand,
                                      is_active=True, expiry_date=expiry)

    return {
        "always": make("Always", usha, None),
        "today": make("Ends Today", usha, today),            # still shown on its expiry date
        "future": make("Ends Later", usha, today + timedelta(days=10)),
        "expired": make("Expired", bajaj, today - timedelta(days=1)),
    }


def names(client, url):
    data = client.get(url).json()["data"]
    items = data["results"] if isinstance(data, dict) and "results" in data else data
    return {i["name"] for i in items}


def test_listing_shows_products_until_and_on_their_expiry_date(client, shop):
    assert names(client, "/api/v1/products/") == {"Always", "Ends Today", "Ends Later"}


def test_an_expired_product_page_is_gone(client, shop):
    assert client.get(f"/api/v1/products/{shop['expired'].slug}/").status_code == 404
    assert client.get(f"/api/v1/products/{shop['today'].slug}/").status_code == 200


def test_expired_products_are_not_related_products_or_brand_filters(client, shop):
    related = client.get(f"/api/v1/products/{shop['always'].slug}/").json()["data"]["related_products"]
    assert {p["name"] for p in related} == {"Ends Today", "Ends Later"}
    assert names(client, "/api/v1/brands/?category=fans") == {"Usha"}  # Bajaj has only the expired product


def test_it_hides_by_itself_the_day_after(client, shop, monkeypatch):
    tomorrow = timezone.localdate() + timedelta(days=1)
    monkeypatch.setattr("apps.catalog.models.timezone.localdate", lambda: tomorrow)
    assert names(client, "/api/v1/products/") == {"Always", "Ends Later"}


def test_no_enquiry_for_an_expired_product(client, shop, site_setting):
    payload = {"name": "Asha", "email": "a@example.com", "phone": "9876543210"}
    url = "/api/v1/enquiries/product/"
    res = client.post(url, json.dumps({**payload, "product": shop["expired"].slug}), content_type="application/json")
    assert res.status_code == 400 and "product" in res.json()["errors"]
    res = client.post(url, json.dumps({**payload, "product": shop["today"].slug}), content_type="application/json")
    assert res.status_code == 201


def test_admin_shows_and_filters_the_expiry_date(admin_client, shop):
    page = admin_client.get("/admin/catalog/product/add/").content.decode()
    assert 'name="expiry_date"' in page and "up to and including this date" in page
    listing = admin_client.get("/admin/catalog/product/").content.decode()
    assert "(expired, hidden)" in listing
    expired = admin_client.get("/admin/catalog/product/?expiry=expired").content.decode()
    assert "Expired" in expired and "Ends Later" not in expired


def test_product_document_accepts_only_pdf(admin_client, settings, tmp_path):
    from django.core.files.uploadedfile import SimpleUploadedFile

    from apps.catalog.models import ProductDocument
    from tests.helpers import product_form

    settings.MEDIA_ROOT = tmp_path
    page = admin_client.get("/admin/catalog/product/add/").content.decode()
    assert 'accept=".pdf,application/pdf"' in page and "PDF files only (.pdf)." in page
    assert "file-remove" in page  # the Remove button is kept
    fans = Category.objects.create(name="Lamps")
    sub = Category.objects.create(name="Desk", parent=fans)
    for name, content in (("sheet.docx", b"PK\x03\x04data"), ("fake.pdf", b"<html>no</html>")):
        data = product_form(fans.pk, "Lamp", sub_category=sub.pk)
        data["documents-0-file"] = SimpleUploadedFile(name, content)
        res = admin_client.post("/admin/catalog/product/add/", data)
        assert res.status_code == 200 and not ProductDocument.objects.exists(), name
        assert "Only PDF documents are allowed." in res.content.decode() or "not a valid PDF" in res.content.decode()
    assert admin_client.post("/admin/catalog/product/add/", product_form(fans.pk, "Lamp", sub_category=sub.pk)).status_code == 302
    assert ProductDocument.objects.count() == 1


def test_expiry_date_picker_disables_past_days_and_past_dates_are_refused(admin_client, settings, tmp_path):
    from tests.helpers import product_form

    settings.MEDIA_ROOT = tmp_path
    today = timezone.localdate()
    page = admin_client.get("/admin/catalog/product/add/").content.decode()
    assert f'type="date" name="expiry_date" min="{today.isoformat()}"' in page
    fans = Category.objects.create(name="Lamps")
    sub = Category.objects.create(name="Desk", parent=fans)
    past = product_form(fans.pk, "Lamp", sub_category=sub.pk, expiry_date=(today - timedelta(days=1)).isoformat())
    res = admin_client.post("/admin/catalog/product/add/", past)
    assert res.status_code == 200 and "Choose today or a later date." in res.content.decode()
    ok = product_form(fans.pk, "Lamp", sub_category=sub.pk, expiry_date=today.isoformat())
    assert admin_client.post("/admin/catalog/product/add/", ok).status_code == 302
    assert Product.objects.get(name="Lamp").expiry_date == today


def test_an_expired_product_can_still_be_edited(admin_client, shop):
    from django.forms.models import model_to_dict

    from apps.catalog.admin import ProductAdminForm

    expired = shop["expired"]
    form = ProductAdminForm(instance=expired)
    assert form.fields["expiry_date"].widget.attrs["min"] == expired.expiry_date.isoformat()  # its own date allowed
    data = {**model_to_dict(expired), "name": "Expired Renamed", "key_features": json.dumps(expired.key_features)}
    form = ProductAdminForm(data, instance=expired)
    assert form.is_valid(), form.errors
    data["expiry_date"] = expired.expiry_date - timedelta(days=5)  # an even earlier date is still refused
    assert "expiry_date" in ProductAdminForm(data, instance=expired).errors
