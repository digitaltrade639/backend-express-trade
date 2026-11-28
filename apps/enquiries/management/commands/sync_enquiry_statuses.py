"""Bring product enquiries in line with the Google Meet request each one created.

New status changes are synced automatically. Run this once to catch up enquiries whose meeting
was completed (or its link shared) before that automatic sync existed:

    python manage.py sync_enquiry_statuses --dry-run     # show what would change
    python manage.py sync_enquiry_statuses

Same rule as the automatic sync: link shared -> contacted, completed -> closed, forward only, so
a status staff set by hand is never moved backwards and notes are never touched. Safe to re-run.
"""
from django.core.management.base import BaseCommand

from apps.enquiries.models import MeetingRequest, ProductEnquiry


class Command(BaseCommand):
    help = "Update product enquiry statuses from their linked meeting requests (forward only)."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="Only report; change nothing.")

    def handle(self, dry_run=False, **options):
        order = MeetingRequest.ENQUIRY_STATUS_ORDER
        changed = 0
        for enquiry in ProductEnquiry.objects.filter(meeting__isnull=False).select_related("meeting"):
            target = MeetingRequest.ENQUIRY_STATUS_FOR_MEETING.get(enquiry.meeting.status)
            if target is None or order.index(enquiry.status) >= order.index(target):
                continue
            self.stdout.write(f"{enquiry.name} ({enquiry.product_name}): {enquiry.status} -> {target} "
                              f"(meeting is {enquiry.meeting.status})")
            if not dry_run:
                enquiry.meeting.sync_enquiry_status()
            changed += 1
        verb = "Would update" if dry_run else "Updated"
        self.stdout.write(self.style.SUCCESS(f"{verb} {changed} enquiry(ies)."))
