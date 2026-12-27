"""Bulk-import products from a CSV so the initial catalogue can be loaded from client data.

Columns: name, category, subcategory (optional), brand (optional), is_ambiance (optional: true/false, or the older
`vertical` column: main/ambiance), short_description,
description, key_features (separated by |), published (true/false),
specs (Group:Key=Value separated by |, group optional).
Images and PDFs are attached afterwards in the admin.
"""
import csv

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.catalog.models import (
    NAME_MAX,
    PRODUCT_NAME_MAX,
    SHORT_DESCRIPTION_MAX,
    Brand,
    Category,
    Product,
    ProductSpec,
)

TRUE = {"1", "true", "yes", "y"}


def _is_ambiance(row):
    """`is_ambiance` (true/false) wins; otherwise the older `vertical` column (ambiance/main)."""
    flag = (row.get("is_ambiance") or "").strip().lower()
    if flag:
        return flag in TRUE
    return (row.get("vertical") or "").strip().lower() == "ambiance"


class Command(BaseCommand):
    help = "Import products from a CSV file (create-or-update by name)."

    def add_arguments(self, parser):
        parser.add_argument("csv_path")
        parser.add_argument("--dry-run", action="store_true")

    @transaction.atomic
    def handle(self, csv_path, dry_run=False, **options):
        try:
            handle = open(csv_path, newline="", encoding="utf-8-sig")
        except OSError as exc:
            raise CommandError(str(exc)) from exc
        count = 0
        with handle:
            for line, row in enumerate(csv.DictReader(handle), start=2):
                name = (row.get("name") or "").strip()
                cat_name = (row.get("category") or "").strip()
                if not name or not cat_name:
                    raise CommandError(f"Line {line}: 'name' and 'category' are required")
                if len(name) > PRODUCT_NAME_MAX:
                    raise CommandError(f"Line {line}: 'name' is longer than {PRODUCT_NAME_MAX} characters")
                for key in ("category", "subcategory", "brand"):
                    if len((row.get(key) or "").strip()) > NAME_MAX:
                        raise CommandError(f"Line {line}: '{key}' is longer than {NAME_MAX} characters")
                if len((row.get("short_description") or "").strip()) > SHORT_DESCRIPTION_MAX:
                    raise CommandError(
                        f"Line {line}: 'short_description' is longer than {SHORT_DESCRIPTION_MAX} characters")
                category, _ = Category.objects.get_or_create(name=cat_name, parent=None)
                sub = (row.get("subcategory") or "").strip()
                sub_category = None
                if sub:
                    sub_category, _ = Category.objects.get_or_create(name=sub, parent=category)
                brand_name = (row.get("brand") or "").strip()
                brand = Brand.objects.get_or_create(name=brand_name)[0] if brand_name else None
                product, _ = Product.objects.update_or_create(
                    name=name,
                    defaults={
                        "category": category,
                        "sub_category": sub_category,
                        "brand": brand,
                        "is_ambiance": _is_ambiance(row),
                        "short_description": (row.get("short_description") or "").strip(),
                        "description": (row.get("description") or "").strip(),
                        "key_features": [
                            f.strip() for f in (row.get("key_features") or "").split("|") if f.strip()
                        ],
                        "is_active": (row.get("published") or "").strip().lower() in TRUE,
                    },
                )
                product.specs.all().delete()
                for order, item in enumerate(filter(None, (row.get("specs") or "").split("|"))):
                    left, _, value = item.partition("=")
                    group, _, key = left.rpartition(":")
                    ProductSpec.objects.create(
                        product=product, group=group.strip(), key=key.strip(),
                        value=value.strip(), order=order,
                    )
                count += 1
        if dry_run:
            transaction.set_rollback(True)
        self.stdout.write(self.style.SUCCESS(f"{'Would import' if dry_run else 'Imported'} {count} products"))
