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
