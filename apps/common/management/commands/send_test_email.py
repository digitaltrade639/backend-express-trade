"""Check that email really works: python manage.py send_test_email you@example.com

Sends one message with the live settings and explains the usual failures. The password is
never printed."""
import smtplib
import socket
import ssl

from django.conf import settings
from django.core.mail import send_mail
from django.core.management.base import BaseCommand, CommandError


def explain(exc, host=""):
    if isinstance(exc, smtplib.SMTPAuthenticationError):
        hint = "The server rejected the login. Check EMAIL_HOST_USER / EMAIL_HOST_PASSWORD."
        if "gmail" in host or "google" in host:
            hint += (" Google does not accept your normal password: turn on 2-Step Verification, create an "
                     "App Password at https://myaccount.google.com/apppasswords, use the full Gmail/Workspace "
                     "address as EMAIL_HOST_USER, and paste the 16-character app password.")
        return hint
    if isinstance(exc, smtplib.SMTPSenderRefused | smtplib.SMTPRecipientsRefused):
        return ("The server refused the sender or recipient. DEFAULT_FROM_EMAIL usually must be "
                "the same mailbox you log in with.")
    if isinstance(exc, ssl.SSLError):
        return ("TLS/SSL handshake failed. Port 465 needs EMAIL_USE_SSL=True; port 587 needs "
                "EMAIL_USE_TLS=True (not both).")
    if isinstance(exc, TimeoutError | socket.timeout):
        return "Timed out. A firewall may be blocking the port, or the host/port is wrong."
    if isinstance(exc, ConnectionRefusedError):
        return "Connection refused: nothing is listening on that host and port."
    if isinstance(exc, socket.gaierror):
        return "The host name could not be found. Check EMAIL_HOST."
    if isinstance(exc, smtplib.SMTPServerDisconnected):
        return "The server closed the connection. Often a TLS/SSL or port mismatch."
    return None


class Command(BaseCommand):
    help = "Send a test email using the current email settings."

    def add_arguments(self, parser):
        parser.add_argument("recipient")

    def handle(self, recipient, **options):
        is_smtp = settings.EMAIL_BACKEND.endswith("smtp.EmailBackend")
        backend = settings.EMAIL_BACKEND.rsplit(".", 1)[-1]
        security = "SSL" if settings.EMAIL_USE_SSL else "STARTTLS" if settings.EMAIL_USE_TLS else "none"
        self.stdout.write(
            f"Backend : {backend}\n"
            f"Server  : {settings.EMAIL_HOST}:{settings.EMAIL_PORT} (encryption: {security})\n"
            f"Login   : {settings.EMAIL_HOST_USER or '(none)'}\n"
            f"From    : {settings.DEFAULT_FROM_EMAIL}\n"
            f"To      : {recipient}"
        )
        if not is_smtp:
            self.stdout.write(self.style.WARNING(
                "Not using SMTP: the message will not leave this machine (console/in-memory backend)."))
        try:
            send_mail(
                "Express Tradecom: test email",
                "If you can read this, outgoing email is working.\n\nSent by `manage.py send_test_email`.",
                settings.DEFAULT_FROM_EMAIL,
                [recipient],
                fail_silently=False,
            )
        except Exception as exc:
            hint = explain(exc, settings.EMAIL_HOST.lower())
            raise CommandError(f"Sending failed: {exc.__class__.__name__}: {exc}" + (f"\n -> {hint}" if hint else "")) from exc
        self.stdout.write(self.style.SUCCESS("Sent. Check the inbox (and spam folder)."))
