"""{% vstatic %}: our scripts and styles carry a content fingerprint, so browsers never run a
cached old copy after an update (an old desk.js left the meeting desk section on "Loading...")."""
import os
import re

import pytest
from django.template import Context, Template

from apps.common.templatetags.static_version import vstatic

pytestmark = pytest.mark.django_db


def test_url_carries_a_fingerprint_of_the_file():
    assert re.fullmatch(r"/static/enquiries/desk\.js\?v=[0-9a-f]{10}", vstatic("enquiries/desk.js"))


def test_fingerprint_changes_when_the_file_changes(tmp_path, settings):
    settings.STATICFILES_DIRS = [str(tmp_path)]
    target = tmp_path / "probe.js"
    target.write_text("one")
    first = vstatic("probe.js")
    target.write_text("two!")  # new content and size
    os.utime(target, ns=(os.stat(target).st_atime_ns, os.stat(target).st_mtime_ns + 1_000_000))
    second = vstatic("probe.js")
    assert first != second and first.startswith("/static/probe.js?v=")


def test_unknown_file_gets_the_plain_url():
    assert vstatic("nope/missing.js") == "/static/nope/missing.js"


def test_tag_works_in_templates():
    out = Template("{% load static_version %}{% vstatic 'common/admin/theme.css' %}").render(Context())
    assert out.startswith("/static/common/admin/theme.css?v=")


def test_admin_pages_load_our_files_versioned(admin_client):
    from django.urls import reverse

    from apps.enquiries.models import MeetingRequest

    m = MeetingRequest.objects.create(meeting_type="instant", name="K", email="k@example.com", phone="9876543210")
    pages = {
        reverse("admin:index"): ["common/admin/theme.css?v=", "common/admin/notifications.js?v=",
                                 "common/admin/dashboard.js?v=", "common/admin/notify_worker.js?v="],
        reverse("admin:enquiries_meetingrequest_change", args=[m.pk]): ["enquiries/desk.js?v=", "enquiries/desk.css?v="],
        reverse("admin:enquiries_meetingrequest_desk"): ["enquiries/desk.js?v=", "enquiries/desk.css?v="],
    }
    for url, expected in pages.items():
        html = admin_client.get(url).content.decode()
        for part in expected:
            assert part in html, (url, part)
