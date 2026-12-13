"""Bulk import of products with PDFs, and the one-at-a-time PDF extraction that follows it."""
import csv
import io
from urllib.parse import urlsplit

import pytest
from django.core.management import CommandError, call_command

from apps.catalog import pdf_text
from apps.catalog.models import Brand, Category, Product, ProductDocument
from tests.catalog.test_pdf_search import text_pdf

pytestmark = pytest.mark.django_db
Status = ProductDocument.TextStatus


@pytest.fixture
def pdfs(tmp_path):
    (tmp_path / "usha").mkdir()
    (tmp_path / "usha" / "Fontana Brochure.pdf").write_bytes(text_pdf(["Fontana range", "- Silent motor"]).read())
    (tmp_path / "Bajaj_Catalogue.pdf").write_bytes(text_pdf(["Bajaj fans", "- BLDC motor"]).read())
    (tmp_path / "notes.txt").write_text("not a pdf")
    return tmp_path


def write_csv(tmp_path, rows, header=("file", "name", "category", "subcategory", "brand")):
    path = tmp_path / "products.csv"
    with open(path, "w", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(header)
        writer.writerows(rows)
    return str(path)


def run(*args):
    out = io.StringIO()
    call_command("import_product_pdfs", *args, stdout=out)
    return out.getvalue()


ROWS = [
    ("usha/Fontana Brochure.pdf", "Fontana Ceiling Fan", "Fans", "Ceiling Fans", "Usha"),
    ("Bajaj_Catalogue.pdf", "Bajaj Energos", "Fans", "Ceiling Fans", "Bajaj"),
    ("Bajaj_Catalogue.pdf", "Bajaj Frore", "Fans", "Ceiling Fans", "Bajaj"),
    ("", "Usha Table Lamp", "Lighting", "", "Usha"),
]


def test_template_lists_every_pdf_with_a_name_from_its_file(pdfs):
    lines = run("--template", "--pdf-dir", str(pdfs)).splitlines()
    assert lines[0] == "file,name,category,subcategory,brand,document_title,doc_type,published"
    assert "Bajaj_Catalogue.pdf,Bajaj Catalogue,,,,,," in lines
    assert "usha/Fontana Brochure.pdf,Fontana Brochure,,,,,," in lines
    assert not any("notes" in line for line in lines)


def test_import_creates_products_and_queues_pdfs_without_starting_extraction(
        pdfs, monkeypatch, django_capture_on_commit_callbacks):
    started = []
    monkeypatch.setattr("apps.catalog.signals.index_document", lambda pk: started.append(pk))
    with django_capture_on_commit_callbacks(execute=True):
        out = run(write_csv(pdfs, ROWS), "--pdf-dir", str(pdfs))
    assert "4 new product(s)" in out and "3 document(s) attached (2 PDF file(s) stored)" in out
    assert started == []  # nothing extracted during the import: the server is not loaded

    fan = Product.objects.get(name="Fontana Ceiling Fan")
    assert fan.category.name == "Fans" and fan.sub_category.name == "Ceiling Fans" and fan.brand.name == "Usha"
    assert fan.is_active and Brand.objects.count() == 2 and Category.objects.count() == 3
    docs = ProductDocument.objects.all()
    assert {d.text_status for d in docs} == {Status.PENDING}
    # The shared catalogue is stored once, for both products, as a catalogue.
    energos, frore = (ProductDocument.objects.get(product__name=n) for n in ("Bajaj Energos", "Bajaj Frore"))
    assert energos.file.name == frore.file.name and energos.doc_type == frore.doc_type == "catalogue"
    assert fan.documents.get().doc_type == "datasheet" and fan.documents.get().title == "Fontana Brochure"
    assert not Product.objects.get(name="Usha Table Lamp").documents.exists()


def test_running_it_again_updates_without_duplicating(pdfs):
    path = write_csv(pdfs, ROWS)
    run(path, "--pdf-dir", str(pdfs))
    out = run(path, "--pdf-dir", str(pdfs))
    assert "0 new product(s), 4 updated, 0 document(s) attached" in out and "3 document(s) already there" in out
    assert Product.objects.count() == 4 and ProductDocument.objects.count() == 3


def test_any_bad_row_stops_the_whole_import(pdfs):
    rows = ROWS + [("missing.pdf", "Ghost", "Fans", "", ""), ("notes.txt", "Bad", "Fans", "", ""),
                   ("", "", "Fans", "", "")]
    with pytest.raises(CommandError) as exc:
        run(write_csv(pdfs, rows), "--pdf-dir", str(pdfs))
    msg = str(exc.value)
    assert "file not found" in msg and "Only PDF documents are allowed" in msg and "'name' and 'category'" in msg
    assert Product.objects.count() == 0 and ProductDocument.objects.count() == 0


def test_dry_run_changes_nothing(pdfs):
    out = run(write_csv(pdfs, ROWS), "--pdf-dir", str(pdfs), "--dry-run")
    assert out.startswith("Would import: 4 new product(s)")
    assert Product.objects.count() == 0 and ProductDocument.objects.count() == 0


def test_published_column(pdfs):
    run(write_csv(pdfs, [("", "Hidden Fan", "Fans", "", "", "false")],
                  header=("file", "name", "category", "subcategory", "brand", "published")))
    assert not Product.objects.get(name="Hidden Fan").is_active


def test_reindex_reads_each_pdf_once_and_copies_it_to_products_sharing_it(pdfs, monkeypatch):
    run(write_csv(pdfs, ROWS), "--pdf-dir", str(pdfs))
    reads = []
    real = pdf_text.index_document
    monkeypatch.setattr("apps.catalog.management.commands.reindex_product_pdfs.index_document",
                        lambda pk, force=False: (reads.append(pk), real(pk, force=force)))
    out = io.StringIO()
    call_command("reindex_product_pdfs", "--pause", "0", "--no-nice", stdout=out)
    assert len(reads) == 2  # two PDF files, three documents
    assert "2 extracted, 1 copied. 0 still pending." in out.getvalue()

    energos, frore = (ProductDocument.objects.get(product__name=n) for n in ("Bajaj Energos", "Bajaj Frore"))
    assert energos.text_status == frore.text_status == Status.DONE
    assert "BLDC motor" in frore.extracted_text and frore.html_content == energos.html_content
    assert frore.key_points == energos.key_points


def test_copy_keeps_each_documents_own_title(pdfs):
    rows = [("Bajaj_Catalogue.pdf", "Energos", "Fans", "", "", "Energos sheet"),
            ("Bajaj_Catalogue.pdf", "Frore", "Fans", "", "", "Frore sheet")]
    run(write_csv(pdfs, rows, header=("file", "name", "category", "subcategory", "brand", "document_title")),
        "--pdf-dir", str(pdfs))
    call_command("reindex_product_pdfs", "--pause", "0", "--no-nice", stdout=io.StringIO())
    frore = ProductDocument.objects.get(title="Frore sheet")
    assert frore.html_content.startswith("<h1>Frore sheet</h1>") and "Energos sheet" not in frore.html_content
    assert frore.key_points.splitlines()[0] == "Frore sheet" and "Energos sheet" not in frore.key_points


def test_limit_works_in_batches_and_leaves_the_rest_pending(pdfs):
    run(write_csv(pdfs, ROWS), "--pdf-dir", str(pdfs))
    out = io.StringIO()
    call_command("reindex_product_pdfs", "--limit", "1", "--pause", "0", "--no-nice", stdout=out)
    assert "Reached --limit 1" in out.getvalue()
    assert ProductDocument.objects.filter(text_status=Status.PENDING).count() == 2
    call_command("reindex_product_pdfs", "--pause", "0", "--no-nice", stdout=io.StringIO())
    assert not ProductDocument.objects.filter(text_status=Status.PENDING).exists()


def test_a_later_product_sharing_a_processed_pdf_is_copied_not_re_read(pdfs, monkeypatch):
    run(write_csv(pdfs, ROWS[1:2]), "--pdf-dir", str(pdfs))
    call_command("reindex_product_pdfs", "--pause", "0", "--no-nice", stdout=io.StringIO())
    first = ProductDocument.objects.get()
    # A new product added later that names the same stored file:
    later = ProductDocument.objects.create(product=Product.objects.create(name="Later", category=Category.objects.first()),
                                           title=first.title, file=first.file.name)
    monkeypatch.setattr("apps.catalog.management.commands.reindex_product_pdfs.index_document",
                        lambda *a, **k: pytest.fail("must copy, not re-read"))
    call_command("reindex_product_pdfs", "--pause", "0", "--no-nice", stdout=io.StringIO())
    later.refresh_from_db()
    assert later.text_status == Status.DONE and later.extracted_text == first.extracted_text


# ---- uploading from a developer's computer: push_product_pdfs -> /api/v1/import/products/ ---------

TOKEN = "t" * 40
URL = "/api/v1/import/products/"


@pytest.fixture
def server(settings, client, monkeypatch):
    """Point push_product_pdfs at the test server instead of the network. Records each call."""
    settings.IMPORT_TOKEN = TOKEN
    calls = []

    def fake_post(url, token, fields, file_path=None, file_field="file"):
        data = dict(fields)
        fh = open(file_path, "rb") if file_path else None
        if fh:
            data[file_field] = fh
        try:
            res = client.post(urlsplit(url).path, data, HTTP_AUTHORIZATION=f"Bearer {token}")
        finally:
            if fh:
                fh.close()
        calls.append((fields.get("name"), bool(file_path), fields.get("stored_file", "")))
        return res.status_code, res.json()

    monkeypatch.setattr("apps.catalog.management.commands.push_product_pdfs.post", fake_post)
    return calls


def push(path, pdf_dir, token=TOKEN):
    out = io.StringIO()
    call_command("push_product_pdfs", path, "--pdf-dir", str(pdf_dir), "--server", "https://portal.example.com",
                 "--token", token, stdout=out)
    return out.getvalue()


def test_push_uploads_each_pdf_once_and_links_shared_catalogues(pdfs, server, monkeypatch):
    started = []
    monkeypatch.setattr("apps.catalog.signals.index_document", lambda pk: started.append(pk))
    out = push(write_csv(pdfs, ROWS), pdfs)
    assert "4 of 4 product(s) sent, 2 PDF file(s) uploaded" in out
    uploads = [c for c in server if c[1]]
    assert [c[0] for c in uploads] == ["Fontana Ceiling Fan", "Bajaj Energos"]  # Frore reuses Energos' file
    assert ("Bajaj Frore", False, ProductDocument.objects.get(product__name="Bajaj Energos").file.name) in server
    energos, frore = (ProductDocument.objects.get(product__name=n) for n in ("Bajaj Energos", "Bajaj Frore"))
    assert energos.file.name == frore.file.name and frore.doc_type == "catalogue"
    assert {d.text_status for d in ProductDocument.objects.all()} == {Status.PENDING} and started == []
    assert Product.objects.get(name="Fontana Ceiling Fan").brand.name == "Usha"

    server.clear()
    out = push(write_csv(pdfs, ROWS), pdfs)  # running it again sends no PDF
    assert "0 PDF file(s) uploaded" in out and not any(c[1] for c in server)
    assert ProductDocument.objects.count() == 3


def test_the_endpoint_is_closed_without_the_right_token(client, settings, pdfs):
    data = {"name": "X", "category": "Fans"}
    settings.IMPORT_TOKEN = ""
    assert client.post(URL, data, HTTP_AUTHORIZATION="Bearer ").status_code == 404
    settings.IMPORT_TOKEN = "short"
    assert client.post(URL, data, HTTP_AUTHORIZATION="Bearer short").status_code == 404  # too short to be safe
    settings.IMPORT_TOKEN = TOKEN
    assert client.post(URL, data).status_code == 404
    assert client.post(URL, data, HTTP_AUTHORIZATION="Bearer " + "x" * 40).status_code == 404
    assert not Product.objects.exists()
    assert client.post(URL, data, HTTP_AUTHORIZATION=f"Bearer {TOKEN}").status_code == 201


def test_the_endpoint_rejects_non_pdfs_and_foreign_stored_files(client, settings, pdfs):
    settings.IMPORT_TOKEN = TOKEN
    auth = {"HTTP_AUTHORIZATION": f"Bearer {TOKEN}"}
    with open(pdfs / "notes.txt", "rb") as fh:
        res = client.post(URL, {"name": "X", "category": "Fans", "document_title": "Notes", "file": fh}, **auth)
    assert res.status_code == 400 and "Only PDF documents are allowed." in str(res.json()["errors"])
    for name in ("../../etc/passwd", "product_docs/nope.pdf", "resumes/cv.pdf"):
        res = client.post(URL, {"name": "X", "category": "Fans", "document_title": "D", "stored_file": name}, **auth)
        assert res.status_code == 400 and "stored_file" in str(res.json()["errors"])
    assert not Product.objects.exists()


def test_push_stops_at_once_on_a_wrong_token(pdfs, server):
    with pytest.raises(CommandError, match="refused the token"):
        push(write_csv(pdfs, ROWS), pdfs, token="w" * 40)


def test_push_refuses_plain_http(pdfs):
    with pytest.raises(CommandError, match="https"):
        call_command("push_product_pdfs", write_csv(pdfs, ROWS), "--pdf-dir", str(pdfs),
                     "--server", "http://portal.example.com", "--token", TOKEN, stdout=io.StringIO())
