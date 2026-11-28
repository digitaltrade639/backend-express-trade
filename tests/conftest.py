"""Fixtures shared by every app's tests. An app's own tests/<app>/conftest.py can override any of them."""
import pytest
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile

from apps.catalog.models import Category, Product
from apps.content.models import SiteSetting


@pytest.fixture(autouse=True)
def _clear_throttle_cache():
    """Rate-limit counters live in the cache; start every test with a clean slate."""
    cache.clear()


@pytest.fixture
def site_setting(db):
    s = SiteSetting.load()
    s.enquiry_recipient_emails = "sales@example.com, owner@example.com"
    s.save()
    return s


@pytest.fixture
def product(db):
    cat = Category.objects.create(name="Lighting")
    return Product.objects.create(name="Ring Light", category=cat, is_published=True)


@pytest.fixture
def post(client, django_capture_on_commit_callbacks):
    """POST and run on_commit callbacks (the background email thread runs inline in tests)."""

    def _post(url, data, **kw):
        with django_capture_on_commit_callbacks(execute=True):
            return client.post(url, data, **kw)

    return _post


@pytest.fixture
def pdf():
    return SimpleUploadedFile("cv.pdf", b"%PDF-1.4 fake pdf body", content_type="application/pdf")
