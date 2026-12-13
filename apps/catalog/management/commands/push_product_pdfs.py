"""Send products and their PDFs from this computer to the live server, over HTTPS.

    IMPORT_TOKEN=... python manage.py push_product_pdfs products.csv --pdf-dir docs/products \\
        --server https://portal.expresstradecom.in

Same CSV as import_product_pdfs (make one with: import_product_pdfs --template --pdf-dir DIR).
The PDFs are not copied to the server by hand or committed to git: each one is uploaded once by
this command (a catalogue shared by several products is uploaded once and linked to the others),
and a PDF the server already has is not sent again, so re-running after a failure is safe.

The server must have the same IMPORT_TOKEN in its .env (see apps/catalog/import_api.py). It reads
the PDFs a few at a time afterwards (cron: reindex_product_pdfs --limit), never all at once.
"""
import json
import mimetypes
import os
import urllib.error
import urllib.request
import uuid

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.catalog import importing

TIMEOUT = 600  # seconds: a 30 MB catalogue on a slow uplink


def _multipart(fields, file_path=None, file_field="file"):
    boundary = uuid.uuid4().hex
    parts = []
    for key, value in fields.items():
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n{value}\r\n'.encode())
    if file_path:
        name = os.path.basename(file_path).replace('"', "")
        mime = mimetypes.guess_type(file_path)[0] or "application/pdf"
        with open(file_path, "rb") as fh:
            parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{file_field}"; filename="{name}"\r\n'
                         f"Content-Type: {mime}\r\n\r\n".encode() + fh.read() + b"\r\n")
    parts.append(f"--{boundary}--\r\n".encode())
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


def post(url, token, fields, file_path=None, file_field="file"):
    """POST one form (product or brand). Returns (status, body). Replaced in tests by the test client."""
    body, content_type = _multipart(fields, file_path, file_field)
    request = urllib.request.Request(url, data=body, method="POST", headers={
        "Authorization": f"Bearer {token}", "Content-Type": content_type, "User-Agent": "etpl-product-import"})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            return response.status, json.loads(response.read() or b"{}")
    except urllib.error.HTTPError as exc:
        try:
            return exc.code, json.loads(exc.read() or b"{}")
        except ValueError:
            return exc.code, {}


class Command(BaseCommand):
    help = "Upload products and their PDFs from a CSV to the live server (token-protected)."

    def add_arguments(self, parser):
        parser.add_argument("csv_path")
        parser.add_argument("--pdf-dir", default=".", help="Folder the CSV's file paths are relative to")
        parser.add_argument("--server", required=True, help="e.g. https://portal.expresstradecom.in")
        parser.add_argument("--token", default="",
                            help="Import token (better: set IMPORT_TOKEN in the environment, out of shell history)")

    def handle(self, csv_path, pdf_dir, server, token, **options):
        token = token or os.environ.get("IMPORT_TOKEN") or getattr(settings, "IMPORT_TOKEN", "")
        if not token:
            raise CommandError("Set IMPORT_TOKEN (the same value as in the server's .env).")
        server = server.rstrip("/")
        if not server.startswith("https://") and "localhost" not in server and "127.0.0.1" not in server:
            raise CommandError("Use the https:// address of the server: the token must not travel in clear text.")
        try:
            rows = importing.read_csv(csv_path, pdf_dir)
        except ValueError as exc:
            raise CommandError(str(exc)) from exc

        url = f"{server}/api/v1/import/products/"
        stored = {}  # local path -> file name on the server, for catalogues shared by several products
        failed, uploaded, total = [], 0, len(rows)
        for i, row in enumerate(rows, start=1):
            fields = {k: ("" if row[k] is None else ("true" if row[k] is True else "false" if row[k] is False else row[k]))
                      for k in importing.FIELDS}
            if not row["path"]:
                fields["document_title"] = ""
            elif row["path"] in stored:
                fields["stored_file"] = stored[row["path"]]
            try:
                status, body = post(url, token, fields)
                data = body.get("data") or {}
                if status < 300 and data.get("document") == "file_needed":
                    self.stdout.write(f"[{i}/{total}] uploading {os.path.basename(row['path'])} "
                                      f"({os.path.getsize(row['path']) / 1e6:.1f} MB)...")
                    status, body = post(url, token, fields, row["path"])
                    data = body.get("data") or {}
                    uploaded += status < 300
            except OSError as exc:  # network trouble: keep going, report at the end
                status, body, data = 0, {"message": str(exc)}, {}
            if status == 404:
                raise CommandError("The server refused the token (404). Check IMPORT_TOKEN on both sides, and "
                                   "that the server has been restarted since it was set.")
            if not 200 <= status < 300:
                errors = body.get("errors") or {}
                detail = "; ".join(sum((v if isinstance(v, list) else [str(v)] for v in errors.values()), [])) \
                    or body.get("message") or f"HTTP {status}"
                failed.append(f"{row['name']}: {detail}")
                self.stdout.write(self.style.ERROR(f"[{i}/{total}] {row['name']}: FAILED - {detail}"))
                continue
            if data.get("stored_file") and row["path"]:
                stored[row["path"]] = data["stored_file"]
            what = {"uploaded": "PDF uploaded", "linked": "PDF linked (shared catalogue)",
                    "exists": "PDF already there", "none": "no PDF"}.get(data.get("document"), data.get("document"))
            self.stdout.write(f"[{i}/{total}] {row['name']}: {'created' if data.get('created') else 'updated'}, {what}")

        summary = f"{total - len(failed)} of {total} product(s) sent, {uploaded} PDF file(s) uploaded."
        if failed:
            raise CommandError(summary + " Failed (fix and run again; finished rows are skipped):\n  "
                               + "\n  ".join(failed))
        self.stdout.write(self.style.SUCCESS(summary + " The server reads the PDFs a few at a time."))
