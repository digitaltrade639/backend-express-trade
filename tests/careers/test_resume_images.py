"""A CV can also be uploaded as an image (a scan or a phone photo): JPG, PNG or WEBP.
Images get the same protection as documents, plus a check that they really are images."""
import io

import pytest
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image

from apps.careers.models import CareerApplication

pytestmark = pytest.mark.django_db
URL = "/api/v1/careers/apply/"
MESSAGE = "Resume must be a PDF, DOC, DOCX or image (JPG, PNG, WEBP) file."


def form(resume):
    return {"name": "Meera", "email": "meera@example.com", "phone": "9876543210", "message": "Hello", "resume": resume}


def image_bytes(fmt, size=(200, 140)):
    buf = io.BytesIO()
    Image.new("RGB", size, "white").save(buf, format=fmt)
    return buf.getvalue()


def upload(name, content, content_type="application/octet-stream"):
    return SimpleUploadedFile(name, content, content_type=content_type)


GOOD = [
    ("cv.jpg", "JPEG", "image/jpeg"),
    ("cv.jpeg", "JPEG", "image/jpeg"),
    ("cv.png", "PNG", "image/png"),
    ("cv.webp", "WEBP", "image/webp"),
    ("CV.JPG", "JPEG", "image/jpeg"),  # upper-case extensions are fine
]


@pytest.mark.parametrize("name,fmt,mime", GOOD)
def test_an_image_resume_is_accepted_stored_privately_and_emailed(post, site_setting, settings, name, fmt, mime):
    content = image_bytes(fmt)
    res = post(URL, form(upload(name, content, mime)))
    assert res.status_code == 201 and res.json()["status"] == "success"

    app = CareerApplication.objects.get()
    assert app.resume.name.startswith("resumes/") and app.resume.name.endswith(name.lower()[name.rfind("."):])
    assert app.resume.path.startswith(settings.PRIVATE_MEDIA_ROOT)  # never under the public media folder
    assert "cv" not in app.resume.name.lower()  # the client's file name is not kept
    with app.resume.open("rb") as stored:
        assert stored.read() == content

    team = mail.outbox[0]
    attached_name, attached_bytes, attached_mime = team.attachments[0]
    assert attached_bytes == content and attached_mime == mime and attached_name.endswith(name.lower()[name.rfind("."):])


def test_staff_can_download_an_image_resume_as_an_attachment(post, admin_client, client, site_setting):
    content = image_bytes("PNG")
    post(URL, form(upload("cv.png", content, "image/png")))
    pk = CareerApplication.objects.get().pk
    url = f"/admin/careers/careerapplication/{pk}/resume/"
    assert client.get(url).status_code == 302  # anonymous: sent to the login page
    res = admin_client.get(url)
    assert res.status_code == 200 and b"".join(res.streaming_content) == content
    assert "attachment" in res["Content-Disposition"] and res["X-Content-Type-Options"] == "nosniff"


# ---- what is still refused ---------------------------------------------------------------------------------------

def reject(post, resume, message=None):
    res = post(URL, form(resume))
    assert res.status_code == 400 and res.json()["status"] == "error"
    assert CareerApplication.objects.count() == 0 and mail.outbox == []
    if message:
        assert message in res.json()["errors"]["resume"][0], res.json()
    return res


def test_a_text_file_renamed_to_jpg_is_rejected(post, site_setting):
    reject(post, upload("cv.jpg", b"this is not an image"), "does not match")


def test_content_that_does_not_match_the_extension_is_rejected(post, site_setting):
    reject(post, upload("cv.jpg", image_bytes("PNG")), "does not match")   # PNG bytes, .jpg name
    reject(post, upload("cv.png", image_bytes("JPEG")), "does not match")  # JPEG bytes, .png name
    reject(post, upload("cv.webp", image_bytes("PNG")), "does not match")


def test_a_web_page_or_script_pretending_to_be_an_image_is_rejected(post, site_setting):
    reject(post, upload("cv.png", b"\x89PNG\r\n\x1a\n<script>alert(1)</script>"), "could not be read")
    reject(post, upload("cv.jpg", b"\xff\xd8\xff<?php system($_GET['c']); ?>"), "could not be read")


def test_svg_is_never_accepted_because_it_can_carry_scripts(post, site_setting):
    svg = b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'
    reject(post, upload("cv.svg", svg, "image/svg+xml"), MESSAGE)


@pytest.mark.parametrize("name", ["cv.gif", "cv.bmp", "cv.tiff", "cv.heic", "cv.exe", "cv.jpg.exe", "cv"])
def test_other_file_types_are_refused_with_the_list_of_allowed_ones(post, site_setting, name):
    reject(post, upload(name, image_bytes("PNG")), MESSAGE)


def test_a_truncated_image_with_a_valid_header_is_rejected(post, site_setting):
    good = image_bytes("JPEG", (600, 400))
    reject(post, upload("cv.jpg", good[: len(good) // 3]), "could not be read")
    good_png = image_bytes("PNG", (600, 400))
    reject(post, upload("cv.png", good_png[:40]), "could not be read")


def test_a_tiny_file_that_expands_to_gigabytes_of_pixels_is_rejected(post, site_setting):
    buf = io.BytesIO()
    Image.new("1", (20000, 20000)).save(buf, format="PNG")  # a ~50 KB file claiming 400 megapixels
    assert len(buf.getvalue()) < 200_000
    reject(post, upload("cv.png", buf.getvalue()), "too large")


def test_an_oversized_image_is_rejected_like_any_other_resume(post, site_setting, settings):
    settings.RESUME_MAX_BYTES = 2000
    noisy = io.BytesIO()
    Image.effect_noise((300, 300), 80).convert("RGB").save(noisy, format="JPEG", quality=95)
    assert len(noisy.getvalue()) > 2000
    reject(post, upload("cv.jpg", noisy.getvalue()), "smaller")


def test_an_empty_file_is_rejected(post, site_setting):
    reject(post, upload("cv.png", b""), "empty")


def test_documents_are_still_accepted(post, site_setting):
    assert post(URL, form(upload("a.pdf", b"%PDF-1.4 body"))).status_code == 201
    assert post(URL, form(upload("a.docx", b"PK\x03\x04rest"))).status_code == 201
    assert post(URL, form(upload("a.doc", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1x"))).status_code == 201


# ---- the endpoint is multipart only ---------------------------------------------------------------------------------

def test_json_and_url_encoded_bodies_are_refused_because_a_file_cannot_travel_in_them(client, site_setting):
    import json

    body = {"name": "Meera", "email": "meera@example.com", "phone": "9876543210"}
    for res in (client.post(URL, json.dumps(body), content_type="application/json"),
                client.post(URL, body, content_type="application/x-www-form-urlencoded")):
        assert res.status_code == 415
        assert res.json()["status"] == "error" and "media type" in res.json()["message"].lower()
    assert CareerApplication.objects.count() == 0


def test_the_resume_field_is_required(post, site_setting):
    data = form(None)
    del data["resume"]
    res = post(URL, data)
    assert res.status_code == 400 and "resume" in res.json()["errors"]
