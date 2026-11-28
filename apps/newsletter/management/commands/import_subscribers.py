"""Import an existing subscriber list the client already has consent for.

One email per line (or a CSV with an 'email' column). Because this skips the confirmation
email, you must pass --consent-confirmed to state that these people gave consent.
"""
import csv

from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.core.validators import validate_email
from django.utils import timezone

from apps.newsletter.models import Subscriber


class Command(BaseCommand):
    help = "Import already-consented subscribers from a file."

    def add_arguments(self, parser):
        parser.add_argument("path")
        parser.add_argument("--consent-confirmed", action="store_true",
                            help="Required: confirms the client holds consent for these addresses.")

    def handle(self, path, consent_confirmed, **options):
        if not consent_confirmed:
            raise CommandError("Refusing to import without --consent-confirmed.")
        try:
            with open(path, newline="", encoding="utf-8-sig") as fh:
                rows = list(csv.reader(fh))
        except OSError as exc:
            raise CommandError(str(exc)) from exc
        if rows and rows[0] and rows[0][0].strip().lower() == "email":
            rows = rows[1:]
        added = skipped = invalid = 0
        now = timezone.now()
        for row in rows:
            email = (row[0] if row else "").strip().lower()
            if not email:
                continue
            try:
                validate_email(email)
            except ValidationError:
                invalid += 1
                continue
            sub, created = Subscriber.objects.get_or_create(
                email=email,
                defaults={"consent_at": now, "confirmed_at": now, "consent_source": "imported"},
            )
            added += created
            skipped += not created  # never resurrect someone who unsubscribed or is pending
        self.stdout.write(self.style.SUCCESS(
            f"Imported {added}, skipped {skipped} existing, {invalid} invalid"))
