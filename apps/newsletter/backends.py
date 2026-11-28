"""Pluggable sending backend (settings.NEWSLETTER_BACKEND). The default sends one email per
subscriber over SMTP so every message carries that person's own unsubscribe link. To use
Mailchimp/Brevo/SES later, add a class with the same open/send/close interface."""
import logging

from django.core.mail import get_connection

logger = logging.getLogger(__name__)


class SMTPBackend:
    def __init__(self):
        self.connection = get_connection()

    def open(self):
        self.connection.open()

    def close(self):
        try:
            self.connection.close()
        except Exception:  # closing must never mask the real result
            logger.debug("Error closing SMTP connection", exc_info=True)

    def send(self, message):
        """Return None on success or an error string."""
        try:
            message.connection = self.connection
            message.send(fail_silently=False)
            return None
        except Exception as exc:
            logger.warning("Newsletter send failed: %s", exc)
            return str(exc)[:500] or exc.__class__.__name__
