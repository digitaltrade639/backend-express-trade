"""Helpers shared by several test packages."""
from django.core.files.uploadedfile import SimpleUploadedFile

PNG = (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde"
       b"\x00\x00\x00\x0cIDATx\x9cc\xf8\xcf\xc0\x00\x00\x03\x01\x01\x00\xc9\xfe\x92\xef\x00\x00\x00\x00IEND\xaeB`\x82")


def product_form(category_pk, name, **extra):
    """POST body for the admin 'add product' page, including its four inline tables."""
    data = {
        "name": name, "slug": "", "category": category_pk, "vertical": "main",
        "short_description": "Short text", "description": "<p>Overview</p>", "key_features": '["LED", "Easy install"]',
        "seo_title": "", "seo_description": "",
        "images-TOTAL_FORMS": "1", "images-INITIAL_FORMS": "0", "images-MIN_NUM_FORMS": "0",
        "images-MAX_NUM_FORMS": "1000", "images-0-order": "0",
        "images-0-image": SimpleUploadedFile("pic.png", PNG, content_type="image/png"),
        "specs-TOTAL_FORMS": "2", "specs-INITIAL_FORMS": "0", "specs-MIN_NUM_FORMS": "0", "specs-MAX_NUM_FORMS": "1000",
        "specs-0-group": "Physical", "specs-0-key": "Material", "specs-0-value": "Aluminium", "specs-0-order": "0",
        "specs-1-group": "", "specs-1-key": "Wattage", "specs-1-value": "12W", "specs-1-order": "1",
        "variants-TOTAL_FORMS": "0", "variants-INITIAL_FORMS": "0", "variants-MIN_NUM_FORMS": "0",
        "variants-MAX_NUM_FORMS": "1000",
        "documents-TOTAL_FORMS": "1", "documents-INITIAL_FORMS": "0", "documents-MIN_NUM_FORMS": "0",
        "documents-MAX_NUM_FORMS": "1000", "documents-0-title": "Datasheet", "documents-0-doc_type": "datasheet",
        "documents-0-file": SimpleUploadedFile("sheet.pdf", b"%PDF-1.4 data", content_type="application/pdf"),
    }
    return {**data, **extra}
