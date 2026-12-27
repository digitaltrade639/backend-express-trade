"""Upload endpoints for the bulk import, used by `manage.py push_product_pdfs` and `push_brands` run on a
developer's computer: products with their PDFs, and brands with their logos, go to the live server
without copying files by hand or committing them to git.

Closed unless IMPORT_TOKEN (32+ characters) is set in the server's environment; every request must
send it as `Authorization: Bearer <token>`. Without a valid token the route answers 404, as if it
did not exist. Documents are saved 'pending'; the cron job `reindex_product_pdfs --limit N` reads
them a few at a time, so an import never overloads the server.

POST multipart fields: name, category, subcategory, brand, published, document_title, doc_type, and
either `file` (the PDF) or `stored_file` (a PDF this server already stores, for a shared catalogue).
Sending neither asks whether the document is needed: the answer's `document` is "exists" or
"file_needed", so a PDF already uploaded is never sent again.
"""
import hmac
import os

from django.conf import settings
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from drf_spectacular.utils import extend_schema
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.parsers import MultiPartParser
from rest_framework.permissions import AllowAny
from rest_framework.views import APIView

from apps.common.api import api_response
from apps.common.files import validate_image, validate_pdf

from . import importing
from .models import NAME_MAX, Brand
from .signals import defer_indexing


def _authorised(request):
    token = getattr(settings, "IMPORT_TOKEN", "")
    given = request.headers.get("Authorization", "")
    given = given[7:].strip() if given.startswith("Bearer ") else ""
    return len(token) >= 32 and bool(given) and hmac.compare_digest(given.encode(), token.encode())


@extend_schema(exclude=True)  # an internal tool, not part of the public API documentation
class ProductImportView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]  # the token check below is the protection
    parser_classes = [MultiPartParser]

    def post(self, request):
        if not _authorised(request):
            raise NotFound()
        row, errors = importing.clean_row(request.data)
        upload, stored = request.FILES.get("file"), (request.data.get("stored_file") or "").strip()
        if upload:
            try:
                validate_pdf(upload)
            except DjangoValidationError as exc:
                errors += exc.messages
        if stored:
            try:
                importing.check_stored_name(stored)
            except DjangoValidationError as exc:
                errors += exc.messages
        if (upload or stored) and not row["document_title"]:
            errors.append("document_title is required with a file")
        if errors:
            raise ValidationError({"non_field_errors": errors})

        with transaction.atomic(), defer_indexing():
            product, created = importing.upsert_product(row)
            document, stored_file = "none", ""
            if row["document_title"]:
                existing = importing.existing_document(product, row["document_title"])
                if existing:
                    document, stored_file = "exists", existing.file.name
                elif upload or stored:
                    doc = importing.attach_document(product, row["document_title"], row["doc_type"],
                                                    upload=upload, stored_name=stored or None)
                    document, stored_file = ("uploaded" if upload else "linked"), doc.file.name
                else:
                    document = "file_needed"
        return api_response(
            f"Product {'created' if created else 'updated'}.",
            data={"product": product.slug, "created": created, "document": document, "stored_file": stored_file},
            status=201 if created else 200,
        )


@extend_schema(exclude=True)
class BrandImportView(APIView):
    """Create a brand (matched by name, ignoring case) and set its logo. Used by
    `manage.py push_brands`. A logo already set in the admin is kept unless replace_logo=true."""

    authentication_classes = []
    permission_classes = [AllowAny]  # the token check is the protection
    parser_classes = [MultiPartParser]

    def post(self, request):
        if not _authorised(request):
            raise NotFound()
        name = (request.data.get("name") or "").strip()
        logo = request.FILES.get("logo")
        replace = (request.data.get("replace_logo") or "").strip().lower() in importing.TRUE
        errors = []
        if not name or len(name) > NAME_MAX:
            errors.append(f"'name' is required (up to {NAME_MAX} characters)")
        if logo:
            try:
                validate_image(logo)
            except DjangoValidationError as exc:
                errors += exc.messages
        if errors:
            raise ValidationError({"non_field_errors": errors})

        with transaction.atomic():
            brand = Brand.objects.filter(name__iexact=name).first()
            created = brand is None
            if created:
                brand = Brand.objects.create(name=name)
            if not logo:
                result = "none"
            elif brand.logo and not replace:
                result = "kept"
            else:
                brand.logo.save(os.path.basename(logo.name), logo, save=True)
                result = "set"
        return api_response(f"Brand {'created' if created else 'updated'}.",
                            data={"brand": brand.slug, "created": created, "logo": result},
                            status=201 if created else 200)
