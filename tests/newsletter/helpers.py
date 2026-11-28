"""Helpers shared by the newsletter tests."""
import json

import pytest

from apps.newsletter import services
from apps.newsletter.models import Campaign

pytestmark = pytest.mark.django_db
SUBSCRIBE = "/api/v1/newsletter/subscribe/"


def subscribe(post, email="asha@example.com", **extra):
    return post(SUBSCRIBE, json.dumps({"email": email, "consent": True, **extra}))


def ready_campaign(**kw):
    kw.setdefault("subject", "Hello")
    kw.setdefault("body", "News body")
    kw.setdefault("ready_to_send", True)
    return Campaign.objects.create(**kw)


def send_all(campaign):
    services.start_campaign(campaign)
    services.process_campaign(campaign.pk)
    campaign.refresh_from_db()


class FlakyBackend:
    """Test double: fails for addresses in FAIL; records what it sent."""

    FAIL = set()
    SENT = []

    def open(self): ...
    def close(self): ...

    def send(self, message):
        if message.to[0] in self.FAIL:
            return "mailbox full"
        self.SENT.append(message.to[0])
        return None


def run_action(admin_client, capture, model, action, pks):
    with capture(execute=True):
        return admin_client.post(f"/admin/newsletter/{model}/", {"action": action, "_selected_action": pks},
                                 follow=True)


def html_part(message):
    (content, mimetype), = message.alternatives
    assert mimetype == "text/html"
    return content

