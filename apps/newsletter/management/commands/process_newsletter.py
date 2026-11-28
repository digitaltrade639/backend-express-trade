"""Send unsent subscription confirmations and continue campaigns that are still sending.

Run from cron every 10 minutes:  */10 * * * *  python manage.py process_newsletter
Each run sends at most NEWSLETTER_MAX_PER_RUN campaign emails to respect SMTP limits.
"""
from django.core.management.base import BaseCommand

from apps.newsletter.services import process_pending


class Command(BaseCommand):
    help = "Process pending newsletter confirmations and campaigns."

    def handle(self, *args, **options):
        process_pending()
        self.stdout.write(self.style.SUCCESS("Newsletter queue processed"))
