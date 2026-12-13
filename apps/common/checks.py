"""System checks for email configuration. `manage.py check --deploy` runs the production ones."""
from django.conf import settings
from django.core.checks import Error, Warning, register

SMTP = "django.core.mail.backends.smtp.EmailBackend"


@register()
def email_security_options(app_configs, **kwargs):
    if settings.EMAIL_USE_SSL and settings.EMAIL_USE_TLS:
        return [Error(
            "EMAIL_USE_SSL and EMAIL_USE_TLS are both true.",
            hint="Use SSL on port 465 or STARTTLS (TLS) on port 587, never both.",
            id="etpl.E001",
        )]
    return []


@register(deploy=True)
def email_is_ready_for_production(app_configs, **kwargs):
    problems = []
    if settings.EMAIL_BACKEND != SMTP:
        problems.append(Error(
            f"EMAIL_BACKEND is {settings.EMAIL_BACKEND!r}: enquiry, career, meeting and newsletter "
            "emails would not be delivered.",
            hint="Set EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend and the EMAIL_* settings.",
            id="etpl.E002",
        ))
        return problems
    if not settings.EMAIL_HOST_USER or not settings.EMAIL_HOST_PASSWORD:
        problems.append(Error("SMTP login (EMAIL_HOST_USER / EMAIL_HOST_PASSWORD) is not set.", id="etpl.E003"))
    if not (settings.EMAIL_USE_SSL or settings.EMAIL_USE_TLS):
        problems.append(Warning(
            "SMTP is not encrypted (neither EMAIL_USE_SSL nor EMAIL_USE_TLS): credentials and mail "
            "would travel in clear text.", id="etpl.W001"))
    if settings.DEFAULT_FROM_EMAIL.strip("> ").endswith(("@example.com", "@example.org")):
        problems.append(Warning(
            f"DEFAULT_FROM_EMAIL is {settings.DEFAULT_FROM_EMAIL!r}, a placeholder address.",
            hint="Use the real mailbox on the client's domain. Most SMTP providers reject other senders.",
            id="etpl.W002"))
    elif settings.EMAIL_HOST_USER and "@" in settings.EMAIL_HOST_USER and \
            settings.DEFAULT_FROM_EMAIL.split("<")[-1].strip("> ") != settings.EMAIL_HOST_USER:
        problems.append(Warning(
            "DEFAULT_FROM_EMAIL differs from the SMTP login mailbox; many providers (including "
            "Hostinger) reject or rewrite mail sent from another address.", id="etpl.W003"))
    return problems
