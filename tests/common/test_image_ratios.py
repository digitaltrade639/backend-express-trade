"""Banners must be 16:9 and catalogue images 5:4, checked when they are uploaded in the admin."""
import pytest
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile

from apps.catalog.models import Brand
from apps.common.images import BANNER_RATIO, CATALOG_RATIO
from tests.helpers import png_bytes

pytestmark = pytest.mark.django_db


def upload(size):
    return SimpleUploadedFile("x.png", png_bytes(size), content_type="image/png")


@pytest.mark.parametrize("size", [(2560, 1440), (1280, 720), (1920, 1080)])
def test_banner_sizes_accepted(size):
    BANNER_RATIO(upload(size))


@pytest.mark.parametrize("size,message", [((1200, 1200), "16:9 ratio"), ((960, 540), "too small"),
                                          ((2560, 1600), "16:9 ratio")])
def test_banner_sizes_refused(size, message):
    with pytest.raises(ValidationError, match=message):
        BANNER_RATIO(upload(size))


@pytest.mark.parametrize("size", [(720, 576), (1440, 1152)])
def test_catalog_sizes_accepted(size):
    CATALOG_RATIO(upload(size))


@pytest.mark.parametrize("size,message", [((720, 540), "5:4 ratio"), ((500, 400), "too small")])
def test_catalog_sizes_refused(size, message):
    with pytest.raises(ValidationError, match=message):
        CATALOG_RATIO(upload(size))


def test_the_admin_shows_the_rule_and_refuses_a_wrong_brand_image(admin_client, settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    page = admin_client.get("/admin/catalog/brand/add/").content.decode()
    assert "Image ratio 5:4, at least 720×576 px" in page
    assert "Image ratio 16:9, at least 1280×720 px" in admin_client.get("/admin/content/banner/add/").content.decode()
    res = admin_client.post("/admin/catalog/brand/add/", {"name": "Usha", "image": upload((800, 800)), "is_active": "on"})
    assert res.status_code == 200 and "must have a 5:4 ratio" in res.content.decode() and not Brand.objects.exists()
    res = admin_client.post("/admin/catalog/brand/add/", {"name": "Usha", "image": upload((720, 576)), "is_active": "on"})
    assert res.status_code == 302 and Brand.objects.get().image


def test_images_saved_earlier_are_not_rechecked(admin_client, settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    brand = Brand.objects.create(name="Usha", image=upload((800, 800)))  # e.g. uploaded before the rule
    res = admin_client.post(f"/admin/catalog/brand/{brand.pk}/change/", {"name": "Usha Fans", "is_active": "on"})
    assert res.status_code == 302 and Brand.objects.get().name == "Usha Fans"


def test_category_header_and_footer_images_must_be_16_9(admin_client, settings, tmp_path):
    from apps.catalog.models import Category, CategoryImage

    settings.MEDIA_ROOT = tmp_path
    page = admin_client.get("/admin/catalog/category/add/").content.decode()
    assert '<div class="help">Image ratio 16:9, at least 1280×720 px' in page  # under each row's file picker
    fans = Category.objects.create(name="Fans")
    with pytest.raises(ValidationError, match="16:9 ratio"):
        CategoryImage(category=fans, placement="footer", image=upload((720, 576))).full_clean()
    img = CategoryImage(category=fans, placement="header", image=upload((2560, 1440)))
    img.full_clean()
    img.save()
    assert img.image.width == 2560  # not shrunk
