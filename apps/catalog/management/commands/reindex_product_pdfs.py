from django.core.management.base import BaseCommand

from apps.catalog.models import ProductDocument
from apps.catalog.pdf_text import index_document


class Command(BaseCommand):
    help = "Extract searchable text from product PDFs (pending/failed by default)."

    def add_arguments(self, parser):
        parser.add_argument("--all", action="store_true", help="Re-extract every document, replacing edited key points")

    def handle(self, *args, **options):
        qs = ProductDocument.objects.all()
        if not options["all"]:
            qs = qs.filter(text_status__in=[ProductDocument.TextStatus.PENDING, ProductDocument.TextStatus.FAILED])
        ids = list(qs.values_list("pk", flat=True))
        for pk in ids:
            index_document(pk, force=options["all"])
        self.stdout.write(self.style.SUCCESS(f"Processed {len(ids)} document(s)."))
