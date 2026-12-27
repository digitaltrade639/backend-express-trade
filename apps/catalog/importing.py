"""Shared by the bulk product import: the local command (import_product_pdfs) and the upload endpoint
that push_product_pdfs talks to. Documents are saved 'pending'; their PDF extraction is started by
`reindex_product_pdfs`, one at a time, never here (see apps.catalog.signals.defer_indexing)."""
import os

from django.core.exceptions import ValidationError

from .models import NAME_MAX, PRODUCT_NAME_MAX, Brand, Category, Product, ProductDocument

TRUE, FALSE = {"1", "true", "yes", "y"}, {"0", "false", "no", "n"}
FIELDS = ["name", "category", "subcategory", "brand", "document_title", "doc_type", "published"]
DOC_TYPES = {choice.value for choice in ProductDocument.Type}


def title_from_file(path):
    return os.path.splitext(os.path.basename(path))[0].replace("_", " ").strip()[:150]


def clean_row(raw):
    """Normalise one product row (CSV line or upload form). Returns (row, errors)."""
    row = {k: str(raw.get(k) or "").strip() for k in FIELDS}
    errors = []
    if not row["name"] or not row["category"]:
        errors.append("'name' and 'category' are required")
    if len(row["name"]) > PRODUCT_NAME_MAX:
        errors.append(f"'name' is longer than {PRODUCT_NAME_MAX} characters")
    for key in ("category", "subcategory", "brand"):
        if len(row[key]) > NAME_MAX:
            errors.append(f"'{key}' is longer than {NAME_MAX} characters")
    row["doc_type"] = row["doc_type"].lower()
    if row["doc_type"] and row["doc_type"] not in DOC_TYPES:
        errors.append(f"doc_type must be one of {', '.join(sorted(DOC_TYPES))}")
    published = row["published"].lower()
    if published and published not in TRUE | FALSE:
        errors.append("published must be true or false")
    row["published"] = None if not published else published in TRUE
    row["document_title"] = row["document_title"][:150]
    return row, errors


def upsert_product(row):
    """Create the product, or update the existing one with the same name. Returns (product, created).
    Only category, subcategory, brand (and published, when given) change: text, images and specs
    edited in the admin are kept."""
    category, _ = Category.objects.get_or_create(name=row["category"], parent=None)
    sub = Category.objects.get_or_create(name=row["subcategory"], parent=category)[0] if row["subcategory"] else None
    brand = Brand.objects.get_or_create(name=row["brand"])[0] if row["brand"] else None
    product = Product.objects.filter(name=row["name"]).order_by("pk").first()
    created = product is None
    if created:
        product = Product(name=row["name"], is_active=row["published"] is not False)
    elif row["published"] is not None:
        product.is_active = row["published"]
    product.category, product.sub_category, product.brand = category, sub, brand
    product.save()
    return product, created


def existing_document(product, title):
    return product.documents.filter(title=title).first()


def attach_document(product, title, doc_type, *, upload=None, stored_name=None):
    """Attach a PDF to the product: a new upload (a Django File with a name), or a file already
    stored for another product (one catalogue shared by many products). Returns the document."""
    doc = ProductDocument(product=product, title=title, doc_type=doc_type or "datasheet")
    if stored_name:
        doc.file.name = stored_name
        doc.save()
    else:
        doc.file.save(os.path.basename(upload.name), upload, save=True)
    return doc


def check_stored_name(name):
    """A file name sent back by a client may only point at a product PDF we already store."""
    if (not name.startswith("product_docs/") or ".." in name or "/html/" in name
            or not ProductDocument.objects.filter(file=name).exists()):
        raise ValidationError("stored_file is not a product PDF on this server")
    return name


def read_csv(csv_path, pdf_dir):
    """Read and check a product CSV (columns: file + FIELDS) and its PDFs on this computer.
    Returns the rows, each with an absolute `path` ("" when it has no PDF). Raises ValueError
    listing every problem, so nothing is imported from a CSV with mistakes."""
    import csv

    from django.core.files import File

    from apps.common.files import validate_pdf

    try:
        with open(csv_path, newline="", encoding="utf-8-sig") as fh:
            raw_rows = list(csv.DictReader(fh))
    except OSError as exc:
        raise ValueError(str(exc)) from exc
    rows, problems = [], []
    for line, raw in enumerate(raw_rows, start=2):
        row, errors = clean_row(raw)
        problems += [f"line {line}: {e}" for e in errors]
        row["path"] = ""
        file = (raw.get("file") or "").strip()
        if file:
            path = os.path.abspath(file if os.path.isabs(file) else os.path.join(pdf_dir, file))
            if not os.path.isfile(path):
                problems.append(f"line {line}: file not found: {path}")
            else:
                try:
                    with open(path, "rb") as fh:
                        validate_pdf(File(fh, name=path))
                except ValidationError as exc:
                    problems.append(f"line {line}: {path}: {' '.join(exc.messages)}")
                row["path"] = path
            row["document_title"] = row["document_title"] or title_from_file(path)
        rows.append(row)
    if not rows:
        problems.append("the CSV has no rows")
    if problems:
        raise ValueError("Nothing was imported. Fix these first:\n  " + "\n  ".join(problems))
    shared = {}
    for row in rows:
        if row["path"]:
            shared[row["path"]] = shared.get(row["path"], 0) + 1
    for row in rows:  # a PDF named by several products is a catalogue
        if row["path"] and not row["doc_type"]:
            row["doc_type"] = "catalogue" if shared[row["path"]] > 1 else "datasheet"
    return rows
