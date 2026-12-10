"""Helpers shared by several test packages."""
from django.core.files.uploadedfile import SimpleUploadedFile

PNG = (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde"
       b"\x00\x00\x00\x0cIDATx\x9cc\xf8\xcf\xc0\x00\x00\x03\x01\x01\x00\xc9\xfe\x92\xef\x00\x00\x00\x00IEND\xaeB`\x82")


def product_form(category_pk, name, **extra):
    """POST body for the admin 'add product' page, including its inline tables."""
    from apps.catalog.models import Brand

    brand, _ = Brand.objects.get_or_create(name="Test Brand")  # brand is required in the admin
    data = {
        "name": name, "category": category_pk, "brand": brand.pk,
        "short_description": "Short text",
        "images-TOTAL_FORMS": "1", "images-INITIAL_FORMS": "0", "images-MIN_NUM_FORMS": "0",
        "images-MAX_NUM_FORMS": "1", 
        "images-0-image": SimpleUploadedFile("pic.png", PNG, content_type="image/png"),
        "documents-TOTAL_FORMS": "1", "documents-INITIAL_FORMS": "0", "documents-MIN_NUM_FORMS": "0",
        "documents-MAX_NUM_FORMS": "1",
        "documents-0-file": SimpleUploadedFile("sheet.pdf", b"%PDF-1.4 data", content_type="application/pdf"),
    }
    return {**data, **extra}
