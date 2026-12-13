"""The branded HTML layout used by every enquiry, career, meeting and newsletter sign-up email."""
import pytest
from django.core import mail

from apps.common.email import Email
from tests.enquiries.test_enquiries import CONTACT_URL, send

pytestmark = pytest.mark.django_db


def _html(message):
    (content, mimetype), = message.alternatives
    assert mimetype == "text/html"
    return content


def test_enquiry_emails_have_a_branded_html_version_and_a_plain_text_one(post, site_setting):
    site_setting.contact_phone, site_setting.address = "+91 98765 43210", "12 Market Road\nMumbai"
    site_setting.save()
    send(post, CONTACT_URL, {"name": "Ravi", "email": "r@example.com", "message": "Need 50 pcs\nby Friday"})
    team, visitor = mail.outbox
    for m in (team, visitor):
        html = _html(m)
        assert '/static/common/email/logo.png"' in html and 'alt="Express Tradecom"' in html  # PNG logo
        assert "copy this link" not in html
        assert "12 Market Road<br>Mumbai" in html and "+91 98765 43210" in html  # footer from Site settings
        assert "<" not in m.body                                # the text version stays plain
    assert "Need 50 pcs<br>by Friday" in _html(team) and "Name: Ravi" in team.body
    assert "Reply to this email to answer Ravi directly." in team.body
    assert "Hello Ravi," in visitor.body and "Regards,\nExpress Tradecom" in visitor.body


def test_visitor_input_is_escaped_in_the_html(post, site_setting):
    send(post, CONTACT_URL, {"name": "<b>Ravi</b>", "email": "r@example.com",
                             "message": '<script>alert(1)</script><img src=x onerror="y">'})
    for m in mail.outbox:
        html = _html(m)
        assert "<script>" not in html and "<img src=x" not in html and "<b>Ravi</b>" not in html
    assert "&lt;script&gt;" in _html(mail.outbox[0])


def test_empty_details_are_left_out_and_buttons_appear_in_both_versions(db):
    e = Email(subject="S", heading="H", details=[("Shown", "yes"), ("Hidden", ""), ("Also hidden", None)],
              button=("Join Google Meet", "https://meet.google.com/abc-defg-hij"))
    assert "Shown: yes" in e.text() and "Hidden" not in e.text()
    assert "Join Google Meet: https://meet.google.com/abc-defg-hij" in e.text()
    html = e.html()
    assert "Hidden" not in html and 'href="https://meet.google.com/abc-defg-hij"' in html
