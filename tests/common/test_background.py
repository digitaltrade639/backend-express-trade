import pytest

from apps.common.background import run_in_background


@pytest.mark.django_db
def test_runs_task_and_swallows_errors(django_capture_on_commit_callbacks):
    calls = []

    def boom():
        raise RuntimeError("x")

    with django_capture_on_commit_callbacks(execute=True):
        run_in_background(calls.append, 1)
        run_in_background(boom)  # must not raise
    assert calls == [1]


@pytest.mark.django_db(transaction=True)
def test_runs_in_real_worker_thread_with_db_access(settings, client):
    """Production path: the email task runs in a pool thread with its own DB connection."""
    import json
    import threading

    from django.core import mail

    from apps.common import background
    from apps.content.models import SiteSetting
    from apps.enquiries.models import ContactEnquiry

    settings.BACKGROUND_TASKS_SYNC = False
    background._executor = None  # fresh pool for this test
    s = SiteSetting.load()
    s.enquiry_recipient_emails = "sales@example.com"
    s.save()

    thread_names = []
    original = background._run

    def spy(func, args, kwargs, in_thread=False):
        thread_names.append(threading.current_thread().name)
        return original(func, args, kwargs, in_thread)

    background._run = spy
    try:
        res = client.post(
            "/api/v1/enquiries/contact/",
            json.dumps({"name": "A", "email": "a@example.com", "message": "m"}),
            content_type="application/json",
        )
        assert res.status_code == 201
        background._executor.shutdown(wait=True)  # wait for the worker to finish
    finally:
        background._run = original
        background._executor = None

    assert thread_names and thread_names[0].startswith("bg")
    assert ContactEnquiry.objects.get().delivery_complete
    assert len(mail.outbox) == 2
