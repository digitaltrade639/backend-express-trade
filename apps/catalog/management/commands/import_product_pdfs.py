"""Bulk-load products with their PDF (datasheet or catalogue) from a CSV list.

    python manage.py import_product_pdfs products.csv --pdf-dir /srv/etpl/import/products

CSV columns (header row required):
    file            PDF path, relative to --pdf-dir (or absolute). Optional: blank = no document.
                    Several rows may name the same catalogue: it is stored once and read once.
    name            Product name (required). An existing product with this name is updated.
    category        Top-level category (required); created if missing.
    subcategory     Optional; created under the category if missing.
    brand           Optional; created if missing.
    document_title  Optional; defaults to the PDF's file name.
    doc_type        Optional: datasheet, catalogue or other. Default: catalogue when the PDF is shared
                    by several products, else datasheet.
    published       Optional: true/false. Blank = true for new products; existing products keep theirs.

Start with a CSV made from the folder:  --template --pdf-dir DIR > products.csv

PDF extraction (text, key points, HTML) is NOT started here: 100+ at once would overload a small
server. The documents are saved as 'pending' and read one at a time by:
    python manage.py reindex_product_pdfs            (or --process to do it right after the import)
Safe to run again: products are matched by name and a product's document by its title.
"""
import csv
import os

from django.core.files import File
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.catalog import importing
from apps.catalog.models import ProductDocument
from apps.catalog.signals import defer_indexing

COLUMNS = ["file"] + importing.FIELDS


class Command(BaseCommand):
    help = "Import products and their PDFs from a CSV list (PDF extraction is queued, not started)."

    def add_arguments(self, parser):
        parser.add_argument("csv_path", nargs="?")
        parser.add_argument("--pdf-dir", default=".", help="Folder the CSV's file paths are relative to")
        parser.add_argument("--dry-run", action="store_true", help="Check everything, change nothing")
        parser.add_argument("--template", action="store_true",
                            help="Print a starter CSV listing every PDF in --pdf-dir, then exit")
        parser.add_argument("--process", action="store_true",
                            help="After importing, extract the PDFs one at a time (same as reindex_product_pdfs)")

    def handle(self, csv_path=None, pdf_dir=".", dry_run=False, template=False, process=False, **options):
        if template:
            return self._template(pdf_dir)
        if not csv_path:
            raise CommandError("Give the CSV file, or use --template to create one.")
        try:
            rows = importing.read_csv(csv_path, pdf_dir)
        except ValueError as exc:
            raise CommandError(str(exc)) from exc

        created = updated = attached = skipped = 0
        stored = {}  # local PDF path -> stored file name, so a shared catalogue is uploaded once
        with transaction.atomic(), defer_indexing():
            for row in rows:
                product, is_new = importing.upsert_product(row)
                created, updated = created + is_new, updated + (not is_new)
                if not row["path"]:
                    continue
                if importing.existing_document(product, row["document_title"]):
                    skipped += 1
                    continue
                if row["path"] in stored:
                    importing.attach_document(product, row["document_title"], row["doc_type"],
                                              stored_name=stored[row["path"]])
                else:
                    with open(row["path"], "rb") as fh:
                        doc = importing.attach_document(product, row["document_title"], row["doc_type"],
                                                        upload=File(fh, name=os.path.basename(row["path"])))
                    stored[row["path"]] = doc.file.name
                attached += 1
            if dry_run:
                transaction.set_rollback(True)
        if dry_run:
            for name in stored.values():  # files written during a dry run are not wanted
                ProductDocument.file.field.storage.delete(name)

        verb = "Would import" if dry_run else "Imported"
        self.stdout.write(self.style.SUCCESS(
            f"{verb}: {created} new product(s), {updated} updated, {attached} document(s) attached "
            f"({len(stored)} PDF file(s) stored), {skipped} document(s) already there."))
        if dry_run:
            return
        if process:
            call_command("reindex_product_pdfs", stdout=self.stdout)
        elif attached:
            self.stdout.write(
                "PDF text/key points/HTML are queued. Read them one at a time with:\n"
                "  python manage.py reindex_product_pdfs   (add --limit 10 to work in batches)")

    def _template(self, pdf_dir):
        if not os.path.isdir(pdf_dir):
            raise CommandError(f"Folder not found: {pdf_dir}")
        writer = csv.writer(self.stdout, lineterminator="\n")
        writer.writerow(COLUMNS)
        for root, _, files in os.walk(pdf_dir):
            for name in sorted(files):
                if name.lower().endswith(".pdf"):
                    rel = os.path.relpath(os.path.join(root, name), pdf_dir)
                    writer.writerow([rel, importing.title_from_file(name)] + [""] * (len(COLUMNS) - 2))
