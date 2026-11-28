"""Load the client's static testimonials from a JSON file.

File format: [{"author": "...", "company": "...", "designation": "...", "text": "..."}, ...]
Re-running replaces all existing testimonials with the file's contents.
"""
import json

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.content.models import Testimonial


class Command(BaseCommand):
    help = "Replace testimonials with the contents of a JSON file."

    def add_arguments(self, parser):
        parser.add_argument("json_path")

    @transaction.atomic
    def handle(self, json_path, **options):
        try:
            with open(json_path, encoding="utf-8") as fh:
                items = json.load(fh)
        except (OSError, json.JSONDecodeError) as exc:
            raise CommandError(str(exc)) from exc
        if not isinstance(items, list):
            raise CommandError("Expected a JSON list.")
        objs = []
        for i, item in enumerate(items):
            if not item.get("author") or not item.get("text"):
                raise CommandError(f"Item {i}: 'author' and 'text' are required")
            objs.append(Testimonial(
                author=item["author"], company=item.get("company", ""),
                designation=item.get("designation", ""), text=item["text"], order=i,
            ))
        Testimonial.objects.all().delete()
        Testimonial.objects.bulk_create(objs)
        self.stdout.write(self.style.SUCCESS(f"Imported {len(objs)} testimonials"))
