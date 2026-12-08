"""A brand has an optional `image`, besides its logo."""
import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from apps.catalog.models import Brand
from tests.helpers import PNG

pytestmark = pytest.mark.django_db


def test_brand_image_is_converted_to_webp_and_returned(client, settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    Brand.objects.create(name="Usha", image=SimpleUploadedFile("range.png", PNG, content_type="image/png"))
    Brand.objects.create(name="Bare")

    images = {b["name"]: b["image"] for b in client.get("/api/v1/brands/").json()["data"]}
    assert images["Usha"].endswith(".webp")
    assert images["Bare"] is None
