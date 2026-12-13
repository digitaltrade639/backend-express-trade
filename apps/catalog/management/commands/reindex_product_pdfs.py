"""Extract text, key points and HTML from product PDFs, one document at a time.

Gentle on a small server, so it is safe to run while the site is live:
- one PDF at a time, in this process (never inside the web server's workers);
- at low CPU priority (nice 10), with a pause between documents (--pause);
- a PDF shared by several products (one catalogue for many products) is read once and the
  results are copied to the others;
- --limit N stops after N extractions, e.g. for a cron job that works through a big import in
  small batches. Anything not done yet stays 'pending' for the next run.
"""
import os
import time

from django.core.management.base import BaseCommand

from apps.catalog.models import ProductDocument
from apps.catalog.pdf_text import copy_index, index_document

Status = ProductDocument.TextStatus
FINISHED = [Status.DONE, Status.EMPTY]


class Command(BaseCommand):
    help = "Extract searchable text from product PDFs (pending/failed by default), one at a time."

    def add_arguments(self, parser):
        parser.add_argument("--all", action="store_true", help="Re-extract every document, replacing edited key points")
        parser.add_argument("--limit", type=int, default=0,
                            help="Stop after this many PDF extractions (0 = no limit). Copies are not counted.")
        parser.add_argument("--pause", type=float, default=2.0, help="Seconds to wait between extractions")
        parser.add_argument("--no-nice", action="store_true", help="Do not lower this process's CPU priority")

    def handle(self, *args, **options):
        if not options["no_nice"] and hasattr(os, "nice"):
            try:
                os.nice(10)  # the web server keeps priority over this batch job
            except OSError:
                pass
        qs = ProductDocument.objects.order_by("pk")
        if not options["all"]:
            qs = qs.filter(text_status__in=[Status.PENDING, Status.FAILED])
        todo = list(qs.values_list("pk", "file"))
        limit, pause = options["limit"], options["pause"]
        extracted = copied = 0
        done_files = {}  # stored file name -> a document whose extraction is finished

        for position, (pk, file_name) in enumerate(todo, start=1):
            source = done_files.get(file_name)
            if source is None and not options["all"]:
                source = (ProductDocument.objects.filter(file=file_name, text_status__in=FINISHED)
                          .exclude(pk=pk).values_list("pk", flat=True).first())
            if source is not None:
                copy_index(source, pk)
                copied += 1
                self.stdout.write(f"[{position}/{len(todo)}] document {pk}: copied from document {source} (same PDF)")
                continue
            if limit and extracted >= limit:
                self.stdout.write(f"Reached --limit {limit}; the rest stays pending for the next run.")
                break
            if extracted and pause:
                time.sleep(pause)
            started = time.monotonic()
            index_document(pk, force=options["all"])
            extracted += 1
            status = ProductDocument.objects.filter(pk=pk).values_list("text_status", flat=True).first()
            if status in FINISHED:
                done_files[file_name] = pk
            self.stdout.write(f"[{position}/{len(todo)}] document {pk}: {status} "
                              f"in {time.monotonic() - started:.0f}s ({os.path.basename(file_name)})")

        left = ProductDocument.objects.filter(text_status=Status.PENDING).count()
        self.stdout.write(self.style.SUCCESS(
            f"Processed {extracted + copied} document(s): {extracted} extracted, {copied} copied. "
            f"{left} still pending."))
