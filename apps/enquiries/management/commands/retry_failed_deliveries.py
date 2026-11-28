"""Re-send notification emails that never completed (SMTP outage, crash mid-send).

Run from cron every few minutes, e.g.:  */10 * * * *  python manage.py retry_failed_deliveries
"""
from datetime import timedelta

from django.core.management.base import BaseCommand
from django.db.models import Q
from django.utils import timezone

from apps.careers.models import CareerApplication
from apps.enquiries.delivery import deliver, deliver_meet_link, max_attempts
from apps.enquiries.models import ContactEnquiry, MeetingRequest, ProductEnquiry


class Command(BaseCommand):
    help = "Retry enquiry/application emails that were not delivered."

    def add_arguments(self, parser):
        parser.add_argument("--min-age-minutes", type=int, default=2,
                            help="Skip items newer than this (they may still be sending).")

    def handle(self, min_age_minutes, **options):
        cutoff = timezone.now() - timedelta(minutes=min_age_minutes)
        total = 0
        for model in (ProductEnquiry, ContactEnquiry, MeetingRequest, CareerApplication):
            pending = model.objects.filter(
                Q(team_notified_at__isnull=True) | Q(visitor_confirmed_at__isnull=True),
                created_at__lte=cutoff,
                delivery_attempts__lt=max_attempts(),
            )
            for obj in pending:
                deliver(obj)
                total += 1
        stuck_links = MeetingRequest.objects.filter(
            link_sent_at__isnull=True, link_attempts__lt=max_attempts()
        ).exclude(meet_link="")
        for obj in stuck_links:
            deliver_meet_link(obj.pk)
            total += 1
        self.stdout.write(self.style.SUCCESS(f"Retried {total} item(s)"))
