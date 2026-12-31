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


HINTS = {
    "/admin/content/banner/add/": ["Image ratio 16:9, at least 1280×720 px (e.g. 2560×1440 or 1280×720).",
                                   "Image ratio 9:16, at least 720×1280 px (e.g. 720×1280 or 1080×1920)."],
    "/admin/catalog/brand/add/": ["Image ratio 5:4, at least 720×576 px"],
    "/admin/catalog/category/add/": ["Image ratio 5:4, at least 720×576 px",
                                     '<div class="help">Image ratio 16:9, at least 1280×720 px'],  # header/footer rows
    "/admin/catalog/product/add/": ["Image ratio 5:4, at least 720×576 px"],
}


@pytest.mark.parametrize("url", HINTS)
def test_the_admin_shows_the_recommended_size_under_each_image_field(admin_client, url):
    page = admin_client.get(url).content.decode()
    for hint in HINTS[url]:
        assert hint in page, hint


def test_images_of_any_size_are_accepted(admin_client, settings, tmp_path):
    """The sizes are hints only: staff may upload any image."""
    from apps.catalog.models import Category, CategoryImage, ProductImage
    from apps.content.models import Banner
    from tests.helpers import product_form

    settings.MEDIA_ROOT = tmp_path
    res = admin_client.post("/admin/catalog/brand/add/", {"name": "Usha", "image": upload((800, 800)), "is_active": "on"})
    assert res.status_code == 302 and Brand.objects.get().image
    res = admin_client.post("/admin/content/banner/add/", {
        "title": "Sale", "image_desktop": upload((800, 800)), "image_mobile": upload((500, 500)),
        "order": "0", "is_active": "on"})
    assert res.status_code == 302 and Banner.objects.get().image_mobile
    fans = Category.objects.create(name="Fans")
    CategoryImage(category=fans, placement="header", image=upload((300, 300))).full_clean()
    sub = Category.objects.create(name="Ceiling", parent=fans)
    data = product_form(fans.pk, "Fan", sub_category=sub.pk, brand=Brand.objects.get().pk)
    data["images-0-image"] = upload((640, 480))
    assert admin_client.post("/admin/catalog/product/add/", data).status_code == 302
    assert ProductImage.objects.count() == 1


def test_mobile_banners_are_kept_at_full_size(admin_client, settings, tmp_path):
    from apps.content.models import Banner

    settings.MEDIA_ROOT = tmp_path
    res = admin_client.post("/admin/content/banner/add/", {
        "title": "Sale", "image_desktop": upload((2560, 1440)), "image_mobile": upload((1080, 1920)),
        "order": "0", "is_active": "on"})
    assert res.status_code == 302
    banner = Banner.objects.get()
    assert (banner.image_desktop.width, banner.image_mobile.height) == (2560, 1920)
