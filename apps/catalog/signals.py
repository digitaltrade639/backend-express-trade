import threading
from contextlib import contextmanager

from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from apps.common.background import run_in_background

from .models import ProductDocument
from .pdf_text import clear_html_images, index_document

_state = threading.local()


@contextmanager
def defer_indexing():
    """Save documents without starting their (slow) PDF extraction. They stay 'pending' until
    `manage.py reindex_product_pdfs` reads them one at a time. Used by bulk imports, so 100+
    uploads do not start 100+ extractions at once."""
    previous = getattr(_state, "deferred", False)
    _state.deferred = True
    try:
        yield
    finally:
        _state.deferred = previous


@receiver(post_save, sender=ProductDocument)
def index_document_on_save(sender, instance, created, update_fields=None, **kwargs):
    if getattr(_state, "deferred", False):
        return
    # Extract on create, or whenever the file is replaced (it is then marked pending again).
    if created or instance.text_status == ProductDocument.TextStatus.PENDING:
        run_in_background(index_document, instance.pk)


@receiver(post_delete, sender=ProductDocument)
def remove_document_images(sender, instance, **kwargs):
    clear_html_images(instance.pk)
