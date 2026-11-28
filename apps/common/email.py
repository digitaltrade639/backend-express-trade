"""Plain-text email helpers. Raise on failure so callers can record the error and retry."""
import logging

from django.conf import settings
from django.core.mail import EmailMessage

logger = logging.getLogger(__name__)


def clean_header(value, limit=150):
    """Strip newlines so user input can never inject extra headers into a subject."""
    return " ".join(str(value).split())[:limit]


def send_email(subject, body, to, *, reply_to=None, attachments=(), urgent=False):
    if not to:
        raise ValueError("No recipient configured")
    msg = EmailMessage(
        subject=clean_header(subject),
        body=body,
        from_email=settings.DEFAULT_FROM_EMAIL,
        to=list(to),
        reply_to=[reply_to] if reply_to else None,
        headers={"X-Priority": "1", "Importance": "High"} if urgent else None,
    )
    for name, content, mimetype in attachments:
        msg.attach(name, content, mimetype)
    msg.send(fail_silently=False)
