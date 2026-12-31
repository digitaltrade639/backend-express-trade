import re
from datetime import timedelta

import pytest
from django.core import mail
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.utils import timezone

from apps.content.models import SiteSetting
from apps.newsletter import services
from apps.newsletter.models import Campaign, CampaignDelivery, Subscriber
from tests.newsletter.helpers import html_part, ready_campaign, run_action, send_all

pytestmark = pytest.mark.django_db


def test_subject_and_message_are_required_and_a_product_alone_is_not_enough(product):
    with pytest.raises(ValidationError) as exc:
        Campaign(product=product).full_clean()
    assert {"subject", "body"} <= set(exc.value.message_dict)
    Campaign(subject="Hello", body="<p>News</p>").full_clean()  # the product is optional
    c = Campaign.objects.create(product=product, subject="Mine", body="Own text")
    assert (c.subject, c.body) == ("Mine", "Own text")  # nothing is filled in automatically


def test_a_product_campaign_has_a_view_product_button(make_subscriber, product, settings):
    make_subscriber("a@example.com")
    send_all(ready_campaign(product=product))
    msg = mail.outbox[0]
    url = f"{settings.FRONTEND_URL}/products/{product.category.slug}/{product.slug}"
    assert url == f"{settings.FRONTEND_URL}/products/lighting/ring-light"
    html = html_part(msg)
    assert f'href="{url}"' in html and ">View product</a>" in html
    assert f"View product: {url}" in msg.body


def test_the_product_card_shows_image_name_and_short_description_above_the_button(
        make_subscriber, product, settings, tmp_path):
    from django.core.files.uploadedfile import SimpleUploadedFile

    from apps.catalog.models import ProductImage
    from tests.helpers import png_bytes

    settings.MEDIA_ROOT, settings.API_BASE_URL = tmp_path, "https://api.example.com"
    ProductImage.objects.create(product=product, image=SimpleUploadedFile("p.png", png_bytes((720, 576))))
    make_subscriber("a@example.com")
    send_all(ready_campaign(product=product, body="<p>Our news</p>"))
    msg = mail.outbox[0]
    html = html_part(msg)
    image = 'src="https://api.example.com/media/products/'
    assert html.index("Our news") < html.index(image) < html.index(">Ring Light</a>") \
        < html.index("Modern pendant") < html.index(">View product</a>")
    assert msg.body.index("Ring Light\nModern pendant\nView product: ") > msg.body.index("Our news")


def test_the_product_card_works_without_an_image_or_short_description(make_subscriber, product):
    product.short_description = ""
    product.save()
    make_subscriber("a@example.com")
    send_all(ready_campaign(product=product))
    html = html_part(mail.outbox[0])
    assert ">Ring Light</a>" in html and ">View product</a>" in html and "<img" in html  # the logo only
    assert html.count("<img") == 1


def test_a_campaign_without_a_product_has_no_button(make_subscriber):
    make_subscriber("a@example.com")
    send_all(ready_campaign())
    assert "View product" not in html_part(mail.outbox[0]) and "View product" not in mail.outbox[0].body


@pytest.mark.parametrize("kwargs,expected", [
    ({"ready_to_send": False}, "not marked ready"),
    ({"status": "sent"}, "already sent"),
])
def test_cannot_start_when(make_subscriber, kwargs, expected):
    make_subscriber("a@example.com")
    c = ready_campaign(**kwargs)
    assert expected in services.check_can_start(c)
    with pytest.raises(ValueError):
        services.start_campaign(c)


def test_cannot_start_without_subscribers_or_with_unpublished_product(make_subscriber, product):
    c = ready_campaign(product=product)
    assert "no confirmed subscribers" in services.check_can_start(c)
    make_subscriber("a@example.com")
    assert services.check_can_start(c) is None
    product.is_active = False
    product.save()
    assert "not published" in services.check_can_start(c)


def test_only_confirmed_active_subscribers_are_mailed(make_subscriber, settings):
    make_subscriber("a@example.com")
    make_subscriber("b@example.com")
    make_subscriber("pending@example.com", "pending")
    make_subscriber("gone@example.com", "unsubscribed")
    s = SiteSetting.load()
    s.address = "12 Market Road,\nMumbai"
    s.save()
    c = ready_campaign()
    send_all(c)
    assert c.status == "sent" and c.finished_at
    assert sorted(m.to[0] for m in mail.outbox) == ["a@example.com", "b@example.com"]
    for m in mail.outbox:
        sub = Subscriber.objects.get(email=m.to[0])
        assert f"{settings.FRONTEND_URL}/newsletter/unsubscribe/{sub.token}" in m.body
        assert m.extra_headers["List-Unsubscribe"] == f"<{settings.API_BASE_URL}/api/v1/newsletter/unsubscribe/{sub.token}/>"
        assert m.extra_headers["List-Unsubscribe-Post"] == "List-Unsubscribe=One-Click"
        assert "12 Market Road, Mumbai" in m.body and m.body.startswith("News body")
    assert c.deliveries.filter(sent_at__isnull=False).count() == 2


def test_unsubscribe_during_sending_is_respected(make_subscriber, flaky):
    make_subscriber("a@example.com")
    b = make_subscriber("b@example.com")
    c = ready_campaign()
    services.start_campaign(c)
    b.unsubscribe()
    services.process_campaign(c.pk)
    assert flaky.SENT == ["a@example.com"]
    assert CampaignDelivery.objects.get(subscriber=b).skipped
    c.refresh_from_db()
    assert c.status == "sent"


def test_per_run_cap_resumes_without_duplicates(make_subscriber, flaky, settings):
    settings.NEWSLETTER_MAX_PER_RUN = 2
    for i in range(5):
        make_subscriber(f"u{i}@example.com")
    c = ready_campaign()
    services.start_campaign(c)
    assert services.process_campaign(c.pk) == 2
    c.refresh_from_db()
    assert c.status == "sending"
    call_command("process_newsletter")
    call_command("process_newsletter")
    c.refresh_from_db()
    assert c.status == "sent"
    assert sorted(flaky.SENT) == [f"u{i}@example.com" for i in range(5)]  # each exactly once


def test_failures_are_retried_then_given_up(make_subscriber, flaky, settings):
    settings.DELIVERY_MAX_ATTEMPTS = 2
    make_subscriber("ok@example.com")
    make_subscriber("bad@example.com")
    flaky.FAIL = {"bad@example.com"}
    c = ready_campaign()
    services.start_campaign(c)
    services.process_campaign(c.pk)
    c.refresh_from_db()
    bad = CampaignDelivery.objects.get(subscriber__email="bad@example.com")
    assert c.status == "sending" and bad.attempts == 1 and "mailbox full" in bad.error
    services.process_campaign(c.pk)  # 2nd failure hits the cap -> campaign can finish
    c.refresh_from_db()
    bad.refresh_from_db()
    assert c.status == "sent" and bad.attempts == 2 and bad.sent_at is None
    assert flaky.SENT == ["ok@example.com"]  # the good address was not re-sent


def test_recovers_after_provider_comes_back(make_subscriber, flaky):
    make_subscriber("bad@example.com")
    flaky.FAIL = {"bad@example.com"}
    c = ready_campaign()
    services.start_campaign(c)
    services.process_campaign(c.pk)
    flaky.FAIL = set()
    services.process_campaign(c.pk)
    c.refresh_from_db()
    assert c.status == "sent" and flaky.SENT == ["bad@example.com"]


def test_delivery_claimed_by_another_worker_is_not_duplicated(make_subscriber, flaky):
    make_subscriber("a@example.com")
    c = ready_campaign()
    services.start_campaign(c)
    d = c.deliveries.get()
    d.claimed_at = timezone.now()  # a live worker owns it
    d.save()
    assert services.process_campaign(c.pk) == 0 and flaky.SENT == []
    d.claimed_at = timezone.now() - timedelta(minutes=30)  # that worker died
    d.save()
    assert services.process_campaign(c.pk) == 1 and flaky.SENT == ["a@example.com"]


def test_cancelled_campaign_is_not_sent(make_subscriber, flaky):
    make_subscriber("a@example.com")
    c = ready_campaign()
    services.start_campaign(c)
    Campaign.objects.filter(pk=c.pk).update(status="cancelled")
    assert services.process_campaign(c.pk) == 0 and flaky.SENT == []


def test_subject_newlines_cannot_inject_headers(make_subscriber):
    make_subscriber("a@example.com")
    c = ready_campaign(subject="Hi\r\nBcc: victim@example.com")
    send_all(c)
    assert "\n" not in mail.outbox[0].subject and not mail.outbox[0].bcc


def test_deleting_product_keeps_campaign(product):
    c = Campaign.objects.create(product=product, subject="Hello", body="News")
    product.delete()
    c.refresh_from_db()
    assert c.product is None and c.subject and c.product_url == ""


def test_admin_send_action(admin_client, django_capture_on_commit_callbacks, make_subscriber):
    make_subscriber("a@example.com")
    ready, not_ready = ready_campaign(), ready_campaign(subject="Draft", ready_to_send=False)
    res = run_action(admin_client, django_capture_on_commit_callbacks, "campaign", "send_campaigns",
                     [ready.pk, not_ready.pk])
    assert b"is sending to 1 subscriber" in res.content and b"not marked ready" in res.content
    ready.refresh_from_db(), not_ready.refresh_from_db()
    assert (ready.status, not_ready.status) == ("sent", "draft")
    assert [m.to[0] for m in mail.outbox] == ["a@example.com"]


def test_admin_cannot_send_twice(admin_client, django_capture_on_commit_callbacks, make_subscriber):
    make_subscriber("a@example.com")
    c = ready_campaign()
    run_action(admin_client, django_capture_on_commit_callbacks, "campaign", "send_campaigns", [c.pk])
    run_action(admin_client, django_capture_on_commit_callbacks, "campaign", "send_campaigns", [c.pk])
    assert len(mail.outbox) == 1


def test_admin_has_no_send_a_test_action(admin_client):
    ready_campaign()  # the action menu only shows when there is a campaign
    page = admin_client.get("/admin/newsletter/campaign/").content.decode()
    assert "send_campaigns" in page and "send_test_to_me" not in page and "Send a test email" not in page


def test_admin_cancel_action(admin_client, django_capture_on_commit_callbacks):
    c = ready_campaign()
    run_action(admin_client, django_capture_on_commit_callbacks, "campaign", "cancel_campaigns", [c.pk])
    assert Campaign.objects.get().status == "cancelled"


def test_sent_campaign_fields_are_read_only(admin_client):
    c = ready_campaign(status="sent")
    from django.contrib import admin as dj_admin

    ma = dj_admin.site._registry[Campaign]
    assert {"subject", "body", "product"} <= set(ma.get_readonly_fields(None, c))
    assert not ma.has_delete_permission(None, c)


def test_campaign_email_is_multipart_with_html_and_text(make_subscriber, settings):
    make_subscriber("a@example.com")
    s = SiteSetting.load()
    s.address = "12 Market Road,\nMumbai"
    s.save()
    c = ready_campaign(body='<h2>Big news</h2><p>Hello <strong>there</strong>, see '
                            '<a href="https://example.com/x">our site</a></p><ul><li>One</li><li>Two</li></ul>')
    send_all(c)
    msg = mail.outbox[0]
    html = html_part(msg)
    assert "<h2>Big news</h2>" in html and "<strong>there</strong>" in html and "<li>One</li>" in html
    assert "12 Market Road,<br>Mumbai" in html
    sub = Subscriber.objects.get()
    assert f'href="{settings.FRONTEND_URL}/newsletter/unsubscribe/{sub.token}"' in html
    # plain-text alternative is readable and complete
    assert "Big news" in msg.body and "Hello there, see our site (https://example.com/x)" in msg.body
    assert "- One" in msg.body and "- Two" in msg.body and "<" not in msg.body.split("--")[0]
    assert f"Unsubscribe: {settings.FRONTEND_URL}/newsletter/unsubscribe/{sub.token}" in msg.body
    assert msg.extra_headers["List-Unsubscribe-Post"] == "List-Unsubscribe=One-Click"


def test_relative_links_become_absolute_in_emails(make_subscriber, settings):
    make_subscriber("a@example.com")
    c = ready_campaign(body='<p><a href="/products/ring-light">Product</a> and '
                            '<a href="https://other.example/y">external</a></p>')
    send_all(c)
    html = html_part(mail.outbox[0])
    assert f'href="{settings.FRONTEND_URL}/products/ring-light"' in html
    assert 'href="https://other.example/y"' in html
    assert f"Product ({settings.FRONTEND_URL}/products/ring-light)" in mail.outbox[0].body


def test_dangerous_html_in_campaign_body_is_removed_on_save():
    c = Campaign.objects.create(subject="s", body='<p>ok</p><script>steal()</script>'
                                '<img src=x onerror=alert(1)><a href="javascript:alert(1)">x</a>')
    for bad in ("script", "onerror", "javascript"):
        assert bad not in c.body.lower()
    assert "<p>ok</p>" in c.body


def test_older_plain_text_body_still_renders(make_subscriber):
    make_subscriber("a@example.com")
    Campaign.objects.filter(pk=ready_campaign(body="placeholder").pk).update(body="Line one\n\n5 < 6 & more")
    c = Campaign.objects.get()
    services.start_campaign(c)
    services.process_campaign(c.pk)
    html = html_part(mail.outbox[0])
    assert "<p>Line one</p>" in html and "5 &lt; 6 &amp; more" in html
    assert "Line one" in mail.outbox[0].body


def test_test_email_is_also_html_and_marked(make_subscriber):
    c = ready_campaign(body="<p>Preview me</p>")
    assert services.send_test(c, "me@example.com") is None
    msg = mail.outbox[0]
    assert msg.subject.startswith("[TEST]") and "Preview me" in html_part(msg)


def test_html_to_text_handles_common_structures():
    from apps.common.html import html_to_text

    text = html_to_text('<h2>Title</h2><p>Para &amp; more<br>next line</p><ol><li>A</li><li>B</li></ol>'
                        '<table><tr><td>x</td><td>y</td></tr></table><blockquote><p>Quote</p></blockquote>')
    assert text.startswith("Title") and "Para & more\nnext line" in text
    assert "- A\n- B" in text and "Quote" in text and "<" not in text


def test_unsanitised_body_written_behind_the_models_back_is_cleaned_when_sending(make_subscriber):
    make_subscriber("a@example.com")
    c = ready_campaign()
    Campaign.objects.filter(pk=c.pk).update(body='<p>hi</p><script>steal()</script><img src=x onerror=alert(1)>')
    services.start_campaign(Campaign.objects.get(pk=c.pk))
    services.process_campaign(c.pk)
    html = html_part(mail.outbox[0])
    assert "<p>hi</p>" in html and "script" not in html and "onerror" not in html


def test_daily_cap_pauses_then_resumes_tomorrow_without_burning_retries(make_subscriber, flaky, settings):
    settings.NEWSLETTER_MAX_PER_DAY = 3
    for i in range(5):
        make_subscriber(f"u{i}@example.com")
    c = ready_campaign()
    services.start_campaign(c)

    assert services.process_campaign(c.pk) == 3
    assert services.process_campaign(c.pk) == 0           # same day: quota used up, nothing is sent
    c.refresh_from_db()
    assert c.status == "sending" and len(flaky.SENT) == 3
    assert not CampaignDelivery.objects.filter(attempts__gt=0).exists()  # waiting is not failing

    # "tomorrow": the three sent yesterday no longer count against today's quota
    CampaignDelivery.objects.filter(sent_at__isnull=False).update(sent_at=timezone.now() - timedelta(days=1))
    assert services.process_campaign(c.pk) == 2
    c.refresh_from_db()
    assert c.status == "sent"
    assert sorted(flaky.SENT) == [f"u{i}@example.com" for i in range(5)]  # everyone exactly once


def test_daily_cap_off_by_default(make_subscriber, flaky, settings):
    assert settings.NEWSLETTER_MAX_PER_DAY == 0
    for i in range(4):
        make_subscriber(f"u{i}@example.com")
    c = ready_campaign()
    services.start_campaign(c)
    assert services.process_campaign(c.pk) == 4


def test_admin_tells_staff_how_long_a_capped_campaign_will_take(admin_client, django_capture_on_commit_callbacks,
                                                                make_subscriber, flaky, settings):
    settings.NEWSLETTER_MAX_PER_DAY = 2
    for i in range(5):
        make_subscriber(f"u{i}@example.com")
    c = ready_campaign()
    res = run_action(admin_client, django_capture_on_commit_callbacks, "campaign", "send_campaigns", [c.pk])
    assert b"daily limit is 2" in res.content and b"about 3 days" in res.content
    assert len(flaky.SENT) == 2



class _LoginFails:
    """SMTP login rejected (wrong app password): open() raises before anything is sent."""

    def open(self):
        raise OSError("(535, b'5.7.8 Username and Password not accepted')")

    def close(self): ...

    def send(self, message):
        raise AssertionError("must not send without a connection")


def test_a_rejected_smtp_login_is_recorded_and_retried_later(make_subscriber, admin_client, settings, flaky):
    make_subscriber("a@example.com")
    make_subscriber("b@example.com")
    campaign = ready_campaign()
    settings.NEWSLETTER_BACKEND = "tests.newsletter.test_campaigns._LoginFails"
    services.start_campaign(campaign)
    assert services.process_campaign(campaign.pk) == 0

    failed = CampaignDelivery.objects.filter(campaign=campaign, attempts=1)
    assert failed.count() == 1 and "Username and Password not accepted" in failed.get().error
    assert not CampaignDelivery.objects.filter(claimed_at__isnull=False).exists()  # nothing left locked
    campaign.refresh_from_db()
    assert campaign.status == Campaign.Status.SENDING
    page = admin_client.get("/admin/newsletter/campaign/").content.decode()
    assert "Could not connect: (535" in page  # staff see why in the "Last error" column

    settings.NEWSLETTER_BACKEND = "tests.newsletter.helpers.FlakyBackend"  # password fixed
    services.process_campaign(campaign.pk)
    campaign.refresh_from_db()
    assert campaign.status == Campaign.Status.SENT and sorted(flaky.SENT) == ["a@example.com", "b@example.com"]


def test_campaign_message_id_is_on_the_sender_domain(make_subscriber, settings):
    settings.DEFAULT_FROM_EMAIL = '"Express Tradecom" <news@expresstradecom.in>'
    make_subscriber("a@example.com")
    send_all(ready_campaign())
    msg = mail.outbox[0].message()
    assert msg["Message-ID"].endswith("@expresstradecom.in>")
    assert msg["List-Unsubscribe-Post"] == "List-Unsubscribe=One-Click"


def test_campaigns_are_called_newsletters_in_the_admin(admin_client):
    ready_campaign()
    index = admin_client.get("/admin/").content.decode()
    assert "Newsletters" in index and ">Campaigns<" not in index
    page = admin_client.get("/admin/newsletter/campaign/").content.decode()
    assert "Select newsletter to change" in page
    assert "Send selected newsletters to all confirmed subscribers" in page
    visible = re.sub(r'value="[^"]*"', "", page)  # internal action codes (send_campaigns) are not shown
    assert "campaign" not in re.sub(r"<[^>]+>", "", visible).lower()
    assert "Add newsletter" in admin_client.get("/admin/newsletter/campaign/add/").content.decode()
