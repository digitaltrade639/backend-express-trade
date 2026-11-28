import smtplib
import ssl

import pytest
from django.core import mail
from django.core.management import CommandError, call_command

from apps.common import checks

SMTP = "django.core.mail.backends.smtp.EmailBackend"


def ids(results):
    return {r.id for r in results}


# ---- system checks ---------------------------------------------------------------------------

def test_ssl_and_tls_together_is_an_error(settings):
    settings.EMAIL_USE_SSL = settings.EMAIL_USE_TLS = True
    assert ids(checks.email_security_options(None)) == {"etpl.E001"}
    settings.EMAIL_USE_TLS = False
    assert checks.email_security_options(None) == []


def test_production_check_flags_a_non_smtp_backend(settings):
    settings.EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
    assert ids(checks.email_is_ready_for_production(None)) == {"etpl.E002"}


def test_production_check_needs_login_encryption_and_real_sender(settings):
    settings.EMAIL_BACKEND = SMTP
    settings.EMAIL_HOST_USER = settings.EMAIL_HOST_PASSWORD = ""
    settings.EMAIL_USE_SSL = settings.EMAIL_USE_TLS = False
    settings.DEFAULT_FROM_EMAIL = "noreply@example.com"
    assert ids(checks.email_is_ready_for_production(None)) == {"etpl.E003", "etpl.W001", "etpl.W002"}


def test_production_check_flags_sender_that_differs_from_login(settings):
    settings.EMAIL_BACKEND = SMTP
    settings.EMAIL_HOST_USER, settings.EMAIL_HOST_PASSWORD = "sales@client.in", "x"
    settings.EMAIL_USE_SSL, settings.EMAIL_USE_TLS = True, False
    settings.DEFAULT_FROM_EMAIL = "noreply@client.in"
    assert ids(checks.email_is_ready_for_production(None)) == {"etpl.W003"}


@pytest.mark.parametrize("from_email", ["sales@client.in", "Express Tradecom <sales@client.in>"])
def test_production_check_passes_with_a_correct_setup(settings, from_email):
    settings.EMAIL_BACKEND = SMTP
    settings.EMAIL_HOST_USER, settings.EMAIL_HOST_PASSWORD = "sales@client.in", "secret"
    settings.EMAIL_USE_SSL, settings.EMAIL_USE_TLS = True, False
    settings.DEFAULT_FROM_EMAIL = from_email
    assert checks.email_is_ready_for_production(None) == []


def test_smtp_calls_have_a_timeout(settings):
    assert settings.EMAIL_TIMEOUT == 20  # a hung mail server must not block a worker thread forever


# ---- send_test_email -------------------------------------------------------------------------

def test_send_test_email_delivers_and_never_prints_the_password(settings, capsys):
    settings.EMAIL_HOST_USER, settings.EMAIL_HOST_PASSWORD = "sales@client.in", "TOP-SECRET-PW"
    call_command("send_test_email", "owner@example.com")
    out = capsys.readouterr().out
    assert "TOP-SECRET-PW" not in out and "sales@client.in" in out and "Sent." in out
    assert [m.to for m in mail.outbox] == [["owner@example.com"]]
    assert "Not using SMTP" in out  # the test settings use the in-memory backend


def test_send_test_email_does_not_warn_when_using_smtp(settings, capsys, monkeypatch):
    settings.EMAIL_BACKEND = SMTP
    sent = []
    monkeypatch.setattr("apps.common.management.commands.send_test_email.send_mail",
                        lambda *a, **k: sent.append(a))  # no network: tests never touch a real SMTP server
    call_command("send_test_email", "owner@example.com")
    assert len(sent) == 1
    out = capsys.readouterr().out
    assert "Not using SMTP" not in out and "Sent." in out


@pytest.mark.parametrize("error,expected", [
    (smtplib.SMTPAuthenticationError(535, b"bad"), "rejected the login"),
    (smtplib.SMTPSenderRefused(553, b"no", "a@b.c"), "same mailbox you log in with"),
    (ssl.SSLError("wrong version"), "EMAIL_USE_SSL=True"),
    (TimeoutError(), "Timed out"),
    (ConnectionRefusedError(), "nothing is listening"),
    (smtplib.SMTPServerDisconnected("closed"), "closed the connection"),
])
def test_send_test_email_explains_common_failures(monkeypatch, error, expected):
    def boom(*a, **k):
        raise error

    monkeypatch.setattr("apps.common.management.commands.send_test_email.send_mail", boom)
    with pytest.raises(CommandError, match=expected):
        call_command("send_test_email", "owner@example.com")


# ---- Google / Gmail app passwords ----------------------------------------------------------------

def _settings_value(name, **env):
    """Read a setting in a fresh process: settings are computed once at import time."""
    import os
    import subprocess
    import sys

    code = f"import django;django.setup();from django.conf import settings;print(repr(settings.{name}))"
    out = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=True,
        env={**os.environ, "DJANGO_SETTINGS_MODULE": "config.settings.base", **env},
    )
    return out.stdout.strip()


def test_gmail_app_password_spaces_are_removed():
    value = _settings_value("EMAIL_HOST_PASSWORD", EMAIL_HOST="smtp.gmail.com",
                            EMAIL_HOST_PASSWORD="abcd efgh ijkl mnop")
    assert value == "'abcdefghijklmnop'"


def test_other_providers_passwords_are_left_alone():
    value = _settings_value("EMAIL_HOST_PASSWORD", EMAIL_HOST="smtp.hostinger.com",
                            EMAIL_HOST_PASSWORD="pass word")
    assert value == "'pass word'"


def test_google_login_failure_explains_app_passwords(monkeypatch, settings):
    settings.EMAIL_HOST = "smtp.gmail.com"

    def boom(*a, **k):
        raise smtplib.SMTPAuthenticationError(535, b"5.7.8 Username and Password not accepted")

    monkeypatch.setattr("apps.common.management.commands.send_test_email.send_mail", boom)
    with pytest.raises(CommandError) as err:
        call_command("send_test_email", "owner@example.com")
    assert "App Password" in str(err.value) and "2-Step Verification" in str(err.value)


def test_non_google_login_failure_has_no_google_advice(monkeypatch, settings):
    settings.EMAIL_HOST = "smtp.hostinger.com"
    monkeypatch.setattr("apps.common.management.commands.send_test_email.send_mail",
                        lambda *a, **k: (_ for _ in ()).throw(smtplib.SMTPAuthenticationError(535, b"no")))
    with pytest.raises(CommandError) as err:
        call_command("send_test_email", "owner@example.com")
    assert "App Password" not in str(err.value)
