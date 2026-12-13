"""Send brands and their logos from this computer to the live server, over HTTPS.

    IMPORT_TOKEN=... python manage.py push_brands docs/brand_logos/brands.csv \\
        --logo-dir docs/brand_logos --server https://portal.expresstradecom.in

CSV columns: name (required), logo (image file in --logo-dir: JPG, PNG or WEBP; optional).
The logos stay on this computer (docs/ is not in git); each is uploaded once by this command. A brand
that already exists on the server is matched by name (ignoring case), and a logo already set there,
e.g. an official one uploaded in the admin, is kept unless --replace-logos is given. Safe to re-run.

Uses the same IMPORT_TOKEN as push_product_pdfs (see apps/catalog/import_api.py).
"""
import csv
import os

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from . import push_product_pdfs as client


class Command(BaseCommand):
    help = "Upload brands and their logos from a CSV to the live server (token-protected)."

    def add_arguments(self, parser):
        parser.add_argument("csv_path")
        parser.add_argument("--logo-dir", default=".", help="Folder the CSV's logo files are in")
        parser.add_argument("--server", required=True, help="e.g. https://portal.expresstradecom.in")
        parser.add_argument("--token", default="", help="Import token (better: set IMPORT_TOKEN in the environment)")
        parser.add_argument("--replace-logos", action="store_true",
                            help="Replace logos already set on the server (e.g. ones uploaded in the admin)")

    def handle(self, csv_path, logo_dir, server, token, replace_logos=False, **options):
        token = token or os.environ.get("IMPORT_TOKEN") or getattr(settings, "IMPORT_TOKEN", "")
        if not token:
            raise CommandError("Set IMPORT_TOKEN (the same value as in the server's .env).")
        server = server.rstrip("/")
        if not server.startswith("https://") and "localhost" not in server and "127.0.0.1" not in server:
            raise CommandError("Use the https:// address of the server: the token must not travel in clear text.")
        rows = self._read(csv_path, logo_dir)

        url = f"{server}/api/v1/import/brands/"
        failed, counts = [], {"set": 0, "kept": 0, "none": 0}
        for i, (name, path) in enumerate(rows, start=1):
            fields = {"name": name, "replace_logo": "true" if replace_logos else ""}
            try:
                status, body = client.post(url, token, fields, path or None, file_field="logo")
            except OSError as exc:
                status, body = 0, {"message": str(exc)}
            if status == 404:
                raise CommandError("The server refused the token (404). Check IMPORT_TOKEN on both sides, and "
                                   "that the server has been restarted since it was set.")
            data = body.get("data") or {}
            if not 200 <= status < 300:
                errors = body.get("errors") or {}
                detail = "; ".join(sum((v if isinstance(v, list) else [str(v)] for v in errors.values()), [])) \
                    or body.get("message") or f"HTTP {status}"
                failed.append(f"{name}: {detail}")
                self.stdout.write(self.style.ERROR(f"[{i}/{len(rows)}] {name}: FAILED - {detail}"))
                continue
            counts[data.get("logo", "none")] = counts.get(data.get("logo", "none"), 0) + 1
            logo = {"set": "logo uploaded", "kept": "logo already set, kept", "none": "no logo"}[data.get("logo", "none")]
            self.stdout.write(f"[{i}/{len(rows)}] {name}: {'created' if data.get('created') else 'exists'}, {logo}")

        summary = (f"{len(rows) - len(failed)} of {len(rows)} brand(s) sent: {counts['set']} logo(s) uploaded, "
                   f"{counts['kept']} kept.")
        if failed:
            raise CommandError(summary + " Failed:\n  " + "\n  ".join(failed))
        self.stdout.write(self.style.SUCCESS(summary))

    def _read(self, csv_path, logo_dir):
        """Check the CSV and every logo file before sending anything."""
        try:
            with open(csv_path, newline="", encoding="utf-8-sig") as fh:
                raw = list(csv.DictReader(fh))
        except OSError as exc:
            raise CommandError(str(exc)) from exc
        rows, problems = [], []
        for line, row in enumerate(raw, start=2):
            name, logo = (row.get("name") or "").strip(), (row.get("logo") or "").strip()
            if not name:
                problems.append(f"line {line}: 'name' is required")
            path = ""
            if logo:
                path = os.path.abspath(logo if os.path.isabs(logo) else os.path.join(logo_dir, logo))
                if not os.path.isfile(path):
                    problems.append(f"line {line}: logo not found: {path}")
                elif os.path.splitext(path)[1].lower() not in (".jpg", ".jpeg", ".png", ".webp"):
                    problems.append(f"line {line}: {logo}: use a JPG, PNG or WEBP logo")
            rows.append((name, path))
        if not rows:
            problems.append("the CSV has no rows")
        if problems:
            raise CommandError("Nothing was sent. Fix these first:\n  " + "\n  ".join(problems))
        return rows
