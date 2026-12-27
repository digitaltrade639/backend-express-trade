"""Helpers shared by several test packages."""
from django.core.files.uploadedfile import SimpleUploadedFile

PNG = (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde"
       b"\x00\x00\x00\x0cIDATx\x9cc\xf8\xcf\xc0\x00\x00\x03\x01\x01\x00\xc9\xfe\x92\xef\x00\x00\x00\x00IEND\xaeB`\x82")


def png_bytes(size):
    """A real PNG of the given size (the admin checks image ratios: see apps.common.images)."""
    from io import BytesIO

    from PIL import Image

    buf = BytesIO()
    Image.new("RGB", size, "red").save(buf, format="PNG")
    return buf.getvalue()


def product_form(category_pk, name, **extra):
    """POST body for the admin 'add product' page, including its inline tables."""
    from apps.catalog.models import Brand

    brand, _ = Brand.objects.get_or_create(name="Test Brand")  # brand is required in the admin
    data = {
        "name": name, "category": category_pk, "brand": brand.pk,
        "short_description": "Short text",
        "images-TOTAL_FORMS": "1", "images-INITIAL_FORMS": "0", "images-MIN_NUM_FORMS": "0",
        "images-MAX_NUM_FORMS": "1", 
        "images-0-image": SimpleUploadedFile("pic.png", png_bytes((720, 576)), content_type="image/png"),
        "documents-TOTAL_FORMS": "1", "documents-INITIAL_FORMS": "0", "documents-MIN_NUM_FORMS": "0",
        "documents-MAX_NUM_FORMS": "1",
        "documents-0-file": SimpleUploadedFile("sheet.pdf", b"%PDF-1.4 data", content_type="application/pdf"),
    }
    return {**data, **extra}
