import io

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from apps.catalog.models import Category, Product, ProductDocument
from apps.catalog.serializers import pdf_snippet

pytestmark = pytest.mark.django_db
URL = "/api/v1/products/"


def text_pdf(text):
    """A real one-page PDF whose page text is `text`."""
    writer = PdfWriter()
    page = writer.add_blank_page(width=300, height=300)
    font = DictionaryObject({
        NameObject("/Type"): NameObject("/Font"),
        NameObject("/Subtype"): NameObject("/Type1"),
        NameObject("/BaseFont"): NameObject("/Helvetica"),
    })
    page[NameObject("/Resources")] = DictionaryObject({
        NameObject("/Font"): DictionaryObject({NameObject("/F1"): writer._add_object(font)})
    })
    stream = DecodedStreamObject()
    lines = text if isinstance(text, list) else [text]
    ops = ""
    for line in lines:  # a (text, size) tuple sets the font size for that line
        line, size = line if isinstance(line, tuple) else (line, 12)
        ops += f"/F1 {size} Tf ({line}) Tj 0 -22 Td "
    stream.set_data(f"BT 20 250 Td {ops}ET".encode())
    page[NameObject("/Contents")] = writer._add_object(stream)
    buf = io.BytesIO()
    writer.write(buf)
    return SimpleUploadedFile("spec.pdf", buf.getvalue(), content_type="application/pdf")


@pytest.fixture
def cat():
    return Category.objects.create(name="Lighting")


@pytest.fixture
def add_doc(django_capture_on_commit_callbacks):
    """Create a document and run the on_commit text extraction (inline in tests)."""

    def _add(product, upload, title="Datasheet"):
        with django_capture_on_commit_callbacks(execute=True):
            return ProductDocument.objects.create(product=product, title=title, file=upload)

    return _add


def results(client, term):
    return client.get(URL, {"search": term}).json()["data"]["results"]


def test_text_extracted_on_upload(cat, add_doc):
    doc = add_doc(Product.objects.create(name="A", category=cat), text_pdf("Rated IP65 waterproof"))
    doc.refresh_from_db()
    assert doc.text_status == "done" and "IP65" in doc.extracted_text


def test_search_finds_product_by_pdf_only_term(client, cat, add_doc):
    p = Product.objects.create(name="Tube Light", category=cat, is_active=True)
    add_doc(p, text_pdf(["Overview of this lamp", "Rating: IP65 waterproof"]))
    add_doc(p, text_pdf(["- IP65 certified housing"]), title="Second")
    Product.objects.create(name="Other", category=cat, is_active=True)
    res = results(client, "ip65")
    assert [r["name"] for r in res] == ["Tube Light"]  # once, despite two matching PDFs
    assert "<mark>IP65</mark>" in res[0]["pdf_match"]["snippet"]


def test_only_key_points_are_searchable_not_body_text(client, cat, add_doc):
    p = Product.objects.create(name="Lamp", category=cat, is_active=True)
    doc = add_doc(p, text_pdf(["This sentence mentions zebra stripes.", "- Dimmable driver", "Wattage: 12W"]))
    doc.refresh_from_db()
    assert doc.key_points.splitlines() == ["Dimmable driver", "Wattage: 12W"]
    assert results(client, "zebra") == []
    assert [r["name"] for r in results(client, "dimmable")] == ["Lamp"]


def test_reindex_keeps_edited_key_points_unless_all(cat, add_doc):
    doc = add_doc(Product.objects.create(name="A", category=cat), text_pdf(["Wattage: 12W"]))
    ProductDocument.objects.filter(pk=doc.pk).update(key_points="my custom point")
    call_command("reindex_product_pdfs", "--all")
    doc.refresh_from_db()
    assert doc.key_points == "Wattage: 12W"
    ProductDocument.objects.filter(pk=doc.pk).update(key_points="my custom point")
    from apps.catalog.pdf_text import index_document
    index_document(doc.pk)
    doc.refresh_from_db()
    assert doc.key_points == "my custom point"


def test_no_pdf_match_without_search(client, cat, add_doc):
    p = Product.objects.create(name="A", category=cat, is_active=True)
    add_doc(p, text_pdf("hello"))
    assert client.get(URL).json()["data"]["results"][0]["pdf_match"] is None


def test_unpublished_product_pdf_not_searchable(client, cat, add_doc):
    add_doc(Product.objects.create(name="Hidden", category=cat), text_pdf("secretword"))
    assert results(client, "secretword") == []


def test_corrupt_pdf_does_not_break_upload(cat, add_doc):
    doc = add_doc(
        Product.objects.create(name="A", category=cat),
        SimpleUploadedFile("bad.pdf", b"%PDF-1.4 not really a pdf"),
    )
    doc.refresh_from_db()
    assert doc.text_status == "failed" and doc.extracted_text == ""


def test_snippet_is_escaped():
    out = pdf_snippet("a <script>x</script> widget b", "widget")
    assert "<script>" not in out and "&lt;script&gt;" in out and "<mark>widget</mark>" in out


def test_reindex_command_backfills(cat, add_doc):
    doc = add_doc(Product.objects.create(name="A", category=cat), text_pdf("alpha beta"))
    ProductDocument.objects.filter(pk=doc.pk).update(extracted_text="", text_status="pending")
    call_command("reindex_product_pdfs")
    doc.refresh_from_db()
    assert doc.text_status == "done" and "alpha" in doc.extracted_text


def image_pdf():
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (200, 120), "red").save(buf, format="PDF")
    return SimpleUploadedFile("img.pdf", buf.getvalue(), content_type="application/pdf")


def test_html_has_text_and_is_escaped(cat, add_doc):
    doc = add_doc(Product.objects.create(name="A", category=cat), text_pdf("Fits &lt;b&gt; 12W"))
    doc.refresh_from_db()
    assert '<section class="pdf-page" data-page="1"><p>' in doc.html_content
    assert "<b>" not in doc.html_content


def test_images_inside_pdf_are_saved_and_linked(client, cat, add_doc):
    from django.core.files.storage import default_storage

    p = Product.objects.create(name="A", category=cat, is_active=True)
    doc = add_doc(p, image_pdf())
    doc.refresh_from_db()
    assert doc.text_status == "done"
    assert f'src="/media/product_docs/html/{doc.pk}/p1-1.webp"' in doc.html_content
    assert default_storage.exists(f"product_docs/html/{doc.pk}/p1-1.webp")
    detail = client.get(f"{URL}{p.slug}/").json()["data"]
    assert "<img" in detail["documents"][0]["html"]
    doc.delete()
    assert not default_storage.exists(f"product_docs/html/{doc.pk}/p1-1.webp")


def test_admin_product_page_shows_pdf_html(admin_client, cat, add_doc):
    p = Product.objects.create(name="A", category=cat)
    add_doc(p, image_pdf())
    res = admin_client.get(f"/admin/catalog/product/{p.pk}/change/")
    assert res.status_code == 200
    assert b'class="pdf-page"' in res.content and b"<img src=" in res.content


def test_pdf_headings_are_key_points_and_searchable(client, cat, add_doc):
    p = Product.objects.create(name="Lamp", category=cat, is_active=True)
    doc = add_doc(p, text_pdf([
        ("Smart Panel Light", 24), "A plain sentence about the lamp body.",
        ("Installation Guide", 18), "Another plain sentence here.", "A third sentence for body text.",
    ]))
    doc.refresh_from_db()
    assert doc.key_points.splitlines() == ["Smart Panel Light", "Installation Guide"]
    assert "<h3>Smart Panel Light</h3>" in doc.html_content
    assert [r["name"] for r in results(client, "installation")] == ["Lamp"]


def test_document_title_is_searchable(client, cat, add_doc):
    p = Product.objects.create(name="Lamp", category=cat, is_active=True)
    add_doc(p, text_pdf(["- Dimmable"]), title="Installation Manual")
    res = results(client, "manual")
    assert [r["name"] for r in res] == ["Lamp"]
    assert res[0]["pdf_match"] == {"document_title": "Installation Manual", "snippet": "Installation <mark>Manual</mark>"}


def test_contact_details_and_generic_headings_are_not_key_points(client, cat, add_doc):
    p = Product.objects.create(name="Lamp", category=cat, is_active=True)
    doc = add_doc(p, text_pdf([
        ("ABOUT US", 20), "- Dimmable driver", "Wattage: 12W",
        "Ph.: +91-22-2432 7070/4, 6735 1400",
        "Email: enquiry@polycab.com, Toll Free No.: 1800 267 0008",
        "Website: www.polycab.com",
    ]))
    doc.refresh_from_db()
    assert doc.key_points.splitlines() == ["Dimmable driver", "Wattage: 12W"]
    assert results(client, "polycab") == [] and results(client, "toll") == []


def test_junk_titles_and_contact_lines_are_ignored():
    from apps.catalog.pdf_text import _blocks, is_contact_line, is_junk_title
    assert is_junk_title("untitled") and is_junk_title("Document1") and not is_junk_title("Fontana Range")
    address = "401,4th Floor, Pride Hulkul Building, Lalbagh Road, Bangalore 560027, Tel No: 0880-22223234."
    assert is_contact_line(address)
    assert not is_contact_line("Speed 340 350 360 RPM")
    assert list(_blocks(address + "\n\nSweep 1200 mm")) == [("p", "Sweep 1200 mm")]


from io import BytesIO  # noqa: E402


def test_ocr_reads_image_only_pages_and_is_skipped_when_tools_are_missing(monkeypatch):
    from apps.catalog import pdf_text
    monkeypatch.setattr(pdf_text, "ocr_available", lambda: True)
    monkeypatch.setattr(pdf_text, "_ocr_page", lambda path, n: "Fontana Maple\n\n+ 3-speed pull cord control")
    html, text, points = pdf_text.pdf_to_html(
        BytesIO(_blank_pdf()), 0, images=False, ocr=True)
    assert "Fontana Maple" in html and "3-speed pull cord control" in points
    monkeypatch.setattr(pdf_text, "ocr_available", lambda: False)
    assert pdf_text.pdf_to_html(BytesIO(_blank_pdf()), 0, images=False, ocr=True)[0] == ""


def _blank_pdf():
    from io import BytesIO

    from pypdf import PdfWriter
    writer = PdfWriter()
    writer.add_blank_page(200, 200)
    buf = BytesIO()
    writer.write(buf)
    return buf.getvalue()


def test_document_title_is_first_key_point(cat, add_doc):
    doc = add_doc(Product.objects.create(name="A", category=cat), text_pdf("alpha beta"), title="Fontana Range")
    doc.refresh_from_db()
    assert doc.key_points.splitlines()[0] == "Fontana Range"


def test_document_title_is_h1_at_top_of_html(cat, add_doc):
    doc = add_doc(Product.objects.create(name="A", category=cat), text_pdf("alpha beta"), title="Fontana <Range>")
    doc.refresh_from_db()
    assert doc.html_content.startswith("<h1>Fontana &lt;Range&gt;</h1><section")


def test_title_shows_as_key_point_while_extracting(cat):
    doc = ProductDocument(product=Product.objects.create(name="A", category=cat), title="Fontana Range",
                          file=text_pdf("alpha"))
    doc.save()
    assert doc.key_points == "Fontana Range"


def test_location_lines_are_not_key_points():
    from apps.catalog.pdf_text import extract_key_points
    text = "\n".join([
        "COMPANY SHOWROOMS", "LOCATION SALES OFFICES", "GUWAHATI", "NEW DELHI", "BENGALURU",
        "Registered Office: Surya Kiran Building, 19, Kasturba Gandhi Marg, New Delhi (India) - 110001,",
        "401, 4th Floor, Lalbagh Road, Bangalore 560027",
        "+ 3-speed pull cord control", "Sweep: 1200 mm",
    ])
    assert extract_key_points(text) == ["3-speed pull cord control", "Sweep: 1200 mm"]


def _pdf(width, height, rotate=0):
    writer = PdfWriter()
    page = writer.add_blank_page(width=width, height=height)
    if rotate:
        page.rotate(rotate)
    buf = io.BytesIO()
    writer.write(buf)
    return SimpleUploadedFile("doc.pdf", buf.getvalue(), content_type="application/pdf")


@pytest.mark.parametrize("width,height,rotate,expected", [
    (842, 595, 0, "horizontal"), (595, 842, 0, "vertical"), (595, 842, 90, "horizontal"),
])
def test_orientation_is_detected_on_upload_and_returned(cat, client, width, height, rotate, expected):
    product = Product.objects.create(name="Lamp", category=cat, is_active=True)
    ProductDocument.objects.create(product=product, title="Sheet", file=_pdf(width, height, rotate))
    assert ProductDocument.objects.get().orientation == expected
    docs = client.get(f"/api/v1/products/{product.slug}/").json()["data"]["documents"]
    assert docs[0]["orientation"] == expected


def test_orientation_set_by_staff_is_kept(cat):
    product = Product.objects.create(name="Lamp", category=cat, is_active=True)
    doc = ProductDocument.objects.create(product=product, title="Sheet", file=_pdf(842, 595), orientation="vertical")
    assert doc.orientation == "vertical"
