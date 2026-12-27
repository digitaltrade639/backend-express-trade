import pytest
from django.contrib.auth import get_user_model
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile

from apps.careers.models import CareerApplication

pytestmark = pytest.mark.django_db
URL = "/api/v1/careers/apply/"


def form(resume, **extra):
    return {"name": "Meera", "email": "meera@example.com", "phone": "9876543210",
            "message": "Hire me", "resume": resume, **extra}


def test_application_saved_privately_and_emailed_with_resume(post, site_setting, pdf, settings):
    site_setting.career_recipient_emails = "hr@example.com"
    site_setting.save()
    res = post(URL, form(pdf))
    assert res.status_code == 201
    app = CareerApplication.objects.get()
    assert app.resume.name.startswith("resumes/") and app.resume.name.endswith(".pdf")
    assert "cv" not in app.resume.name  # client filename is not kept
    assert app.resume.path.startswith(settings.PRIVATE_MEDIA_ROOT)
    assert not app.resume.path.startswith(str(settings.MEDIA_ROOT))
    team, visitor = mail.outbox
    assert team.to == ["hr@example.com"]
    assert team.attachments and team.attachments[0][1] == b"%PDF-1.4 fake pdf body"
    assert visitor.to == ["meera@example.com"]


def test_career_recipients_fall_back_to_enquiry_recipients(post, site_setting, pdf):
    post(URL, form(pdf))
    assert mail.outbox[0].to == ["sales@example.com", "owner@example.com"]


@pytest.mark.parametrize("name,content", [
    ("cv.exe", b"MZ\x90\x00"),
    ("cv.pdf", b"<html>not a pdf</html>"),            # extension/content mismatch
    ("cv.docx", b"%PDF-1.4 pdf pretending to be docx"),
    ("cv.php", b"<?php echo 1;"),
    ("cv", b"%PDF-1.4"),
])
def test_bad_resume_rejected(post, site_setting, name, content):
    res = post(URL, form(SimpleUploadedFile(name, content)))
    assert res.status_code == 400 and "resume" in res.json()["errors"]
    assert CareerApplication.objects.count() == 0


def test_docx_and_doc_signatures_accepted(post, site_setting):
    assert post(URL, form(SimpleUploadedFile("a.docx", b"PK\x03\x04rest"))).status_code == 201
    assert post(URL, form(SimpleUploadedFile("b.doc", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1x"))).status_code == 201


def test_oversized_resume_rejected(post, site_setting, settings):
    settings.RESUME_MAX_BYTES = 100
    big = SimpleUploadedFile("cv.pdf", b"%PDF-" + b"0" * 500)
    res = post(URL, form(big))
    assert res.status_code == 400 and "smaller" in str(res.json()["errors"])


def test_resume_required(post, site_setting):
    data = form(None)
    del data["resume"]
    assert post(URL, data).status_code == 400


def test_honeypot(post, site_setting, pdf):
    res = post(URL, form(pdf, website="spam"))
    assert res.status_code == 201 and CareerApplication.objects.count() == 0


def test_resume_download_is_staff_only(client, admin_client, post, site_setting, pdf):
    post(URL, form(pdf))
    pk = CareerApplication.objects.get().pk
    url = f"/admin/careers/careerapplication/{pk}/resume/"
    anon = client.get(url)
    assert anon.status_code == 302 and "login" in anon["Location"]
    res = admin_client.get(url)
    assert res.status_code == 200
    assert b"".join(res.streaming_content) == b"%PDF-1.4 fake pdf body"
    assert "attachment" in res["Content-Disposition"]


def test_resume_download_requires_view_permission(client, post, site_setting, pdf):
    post(URL, form(pdf))
    pk = CareerApplication.objects.get().pk
    url = f"/admin/careers/careerapplication/{pk}/resume/"
    user = get_user_model().objects.create_user("nobody", password="s3cret-pass-123", role="viewer")
    client.login(username="nobody", password="s3cret-pass-123")
    assert client.get(url).status_code == 200  # a Viewer may read applications, so may download
    user.groups.clear()  # a staff account with no permissions at all
    assert client.get(url).status_code == 404


def test_resume_not_reachable_via_media_url(client, post, site_setting, pdf):
    post(URL, form(pdf))
    name = CareerApplication.objects.get().resume.name
    assert client.get(f"/media/{name}").status_code == 404


def test_career_admin_has_no_resend_notifications_action(admin_client, post, site_setting, pdf):
    post(URL, form(pdf))  # the action menu only shows when there is an application
    page = admin_client.get("/admin/careers/careerapplication/").content.decode()
    assert "mark_contacted" in page and "resend_notifications" not in page
    assert "Resend pending notification emails" not in page
