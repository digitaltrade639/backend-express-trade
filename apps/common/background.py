"""Run slow side effects (email, Google Meet, newsletter) off the request thread.

Threads die with the process, so callers must persist the request to the database
first and record the outcome on the row (e.g. ``email_sent_at``, ``last_error``).
A management command can then retry anything left unsent.
"""
import logging
from concurrent.futures import ThreadPoolExecutor

from django.conf import settings
from django.db import connections, transaction

logger = logging.getLogger(__name__)

_executor = None


def _get_executor():
    global _executor
    if _executor is None:
        _executor = ThreadPoolExecutor(
            max_workers=settings.BACKGROUND_MAX_WORKERS, thread_name_prefix="bg"
        )
    return _executor


def _run(func, args, kwargs, in_thread=False):
    try:
        func(*args, **kwargs)
    except Exception:
        logger.exception("Background task %s failed", getattr(func, "__name__", func))
    finally:
        if in_thread:
            connections.close_all()  # pool threads must not keep idle DB connections open


def run_in_background(func, *args, **kwargs):
    """Run ``func`` after the current DB transaction commits (immediately if none)."""

    def submit():
        if settings.BACKGROUND_TASKS_SYNC:
            _run(func, args, kwargs)
        else:
            _get_executor().submit(_run, func, args, kwargs, True)

    transaction.on_commit(submit)
