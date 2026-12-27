"""Email helpers. Raise on failure so callers can record the error and retry.

Transactional emails (enquiry, career, meeting, newsletter sign-up) are built as an `Email`: one
description of the content that renders both the branded HTML version (templates/emails/base.html)
and the plain-text version, so the two never drift apart.
"""
import logging
from dataclasses import dataclass, field

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.core.mail.message import make_msgid
from django.template.loader import render_to_string
from django.templatetags.static import static

logger = logging.getLogger(__name__)

GREEN = "#1e8e3e"  # the "Join Meeting" button

SITE = "Express Tradecom"


def logo_url():
    """Absolute URL of the PNG logo served from this API's static files (emails need a full URL)."""
    return f"{settings.API_BASE_URL}{static('common/email/logo.png')}"


def clean_header(value, limit=150):
    """Strip newlines so user input can never inject extra headers into a subject."""
    return " ".join(str(value).split())[:limit]


def message_id():
    """A Message-ID on the sender's own domain (e.g. <...@gmail.com>). Django's default uses this
    machine's host name (<...@srv2267526>), which does not match the From address: one of the
    signals spam filters score."""
    from email.utils import parseaddr

    domain = parseaddr(settings.DEFAULT_FROM_EMAIL)[1].rpartition("@")[2]
    return make_msgid(domain=domain or None)


def send_email(subject, body, to, *, reply_to=None, attachments=(), urgent=False, html=None):
    if not to:
        raise ValueError("No recipient configured")
    msg = EmailMultiAlternatives(
        subject=clean_header(subject),
        body=body,
        from_email=settings.DEFAULT_FROM_EMAIL,
        to=list(to),
        reply_to=[reply_to] if reply_to else None,
        headers={"Message-ID": message_id(), **({"X-Priority": "1", "Importance": "High"} if urgent else {})},
    )
    if html:
        msg.attach_alternative(html, "text/html")
    for name, content, mimetype in attachments:
        msg.attach(name, content, mimetype)
    msg.send(fail_silently=False)


@dataclass
class Email:
    """The content of one transactional email. Every field except subject and heading is optional.

    Order in the email: badge, heading, greeting, intro, alert, details, message, button, outro,
    sign-off, footer note. User input is escaped in the HTML version.
    """

    subject: str
    heading: str
    greeting: str = ""                            # "Hello Asha,"
    intro: list = field(default_factory=list)     # paragraphs
    alert: str = ""                               # highlighted box, e.g. "the visitor is waiting"
    details: list = field(default_factory=list)   # (label, value) rows; empty values are skipped
    message: str | None = None                    # the visitor's own words, shown quoted
    message_label: str = "Message"
    button: tuple | None = None                   # (label, url)
    button_color: str = "#e10613"                 # brand red; GREEN for "Join Meeting"
    outro: list = field(default_factory=list)     # paragraphs after the button
    badge: str = ""                               # small label above the heading, e.g. "New enquiry"
    urgent: bool = False                          # red badge and alert instead of neutral ones
    signoff: bool = True                          # "Regards, Express Tradecom" (off for team alerts)
    footer_note: str = ""                         # e.g. why the reader is receiving this
    preheader: str = ""                           # inbox preview text; defaults to the first line

    def _rows(self):
        return [(label, str(value)) for label, value in self.details if value not in (None, "")]

    def text(self):
        parts = [self.greeting] if self.greeting else []
        parts += list(self.intro)
        if self.alert:
            parts.append(self.alert)
        if rows := self._rows():
            parts.append("\n".join(f"{label}: {value}" for label, value in rows))
        if self.message is not None:
            parts.append(f"{self.message_label}:\n{self.message or '-'}")
        if self.button:
            parts.append(f"{self.button[0]}: {self.button[1]}")
        parts += list(self.outro)
        if self.signoff:
            parts.append(f"Regards,\n{SITE}")
        if self.footer_note:
            parts.append(self.footer_note)
        return "\n\n".join(parts)

    def html(self):
        from apps.content.models import SiteSetting  # content depends on common, not the reverse

        site = SiteSetting.load()
        return render_to_string("emails/base.html", {
            "e": self,
            "rows": self._rows(),
            "preheader": self.preheader or (self.intro[0] if self.intro else self.heading),
            "site_name": SITE,
            "logo_url": logo_url(),
            "website": settings.FRONTEND_URL,
            "website_label": settings.FRONTEND_URL.split("://", 1)[-1],
            "contact_email": site.contact_email,
            "contact_phone": site.contact_phone,
            "address": site.address,
        })
