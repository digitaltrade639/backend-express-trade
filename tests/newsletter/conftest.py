"""Newsletter fixtures. `post` and `product` deliberately differ from the shared ones in tests/conftest.py:
JSON bodies by default, and a product with a short description (used in campaign auto-fill)."""
import pytest
from django.core.cache import cache
from django.utils import timezone

from apps.catalog.models import Category, Product
from apps.newsletter.models import Subscriber
from tests.newsletter.helpers import FlakyBackend


@pytest.fixture(autouse=True)
def _clear_cache():
    cache.clear()  # (the shared conftest does this too; kept so this package is self-contained)


@pytest.fixture
def post(client, django_capture_on_commit_callbacks):
    def _post(url, data=None, **kw):
        with django_capture_on_commit_callbacks(execute=True):
            return client.post(url, data or {}, content_type="application/json", **kw)

    return _post


@pytest.fixture
def product(db):
    cat = Category.objects.create(name="Lighting")
    return Product.objects.create(
        name="Ring Light", short_description="Modern pendant", category=cat, is_published=True)


@pytest.fixture
def make_subscriber(db):
    def _make(email, state="active"):
        now = timezone.now()
        kw = {"consent_at": now}
        if state in ("active", "unsubscribed"):
            kw["confirmed_at"] = now
        if state == "unsubscribed":
            kw["unsubscribed_at"] = now
        return Subscriber.objects.create(email=email, **kw)

    return _make


@pytest.fixture
def flaky(settings):
    settings.NEWSLETTER_BACKEND = "tests.newsletter.helpers.FlakyBackend"
    FlakyBackend.FAIL, FlakyBackend.SENT = set(), []
    yield FlakyBackend
    FlakyBackend.FAIL, FlakyBackend.SENT = set(), []

