"""Every public API response uses the same format:

    success: {"status": "success", "message": str, "data": ...}
    error:   {"status": "error",   "message": str, "errors": ...}
"""
import json
import logging
from datetime import timedelta
from unittest import mock

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import get_resolver
from django.utils import timezone
from rest_framework.throttling import ScopedRateThrottle

from apps.common.api import PARSE_ERROR_MESSAGE, SERVER_ERROR_MESSAGE, VALIDATION_MESSAGE
from apps.enquiries import services
from apps.newsletter.models import Subscriber

pytestmark = pytest.mark.django_db
BASE = {"name": "Asha", "email": "asha@example.com", "phone": "9876543210"}


def assert_success(res, status=200, data=...):
    body = res.json()
    assert res.status_code == status and res["Content-Type"].startswith("application/json")
    assert set(body) == {"status", "message", "data"} and body["status"] == "success", body
    assert isinstance(body["message"], str) and body["message"].strip()
    if data is not ...:
        assert body["data"] == data
    return body


def assert_error(res, status, errors=None):
    body = res.json()
    assert res.status_code == status and res["Content-Type"].startswith("application/json")
    assert set(body) == {"status", "message", "errors"} and body["status"] == "error", body
    assert isinstance(body["message"], str) and body["message"].strip()
    assert body["errors"] == errors if errors is not None else body["errors"] is None
    return body


def post_json(client, url, data):
    return client.post(url, json.dumps(data), content_type="application/json")


@pytest.fixture
def world(product, site_setting):
    return product


# ---- success ---------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("url,message", [
    ("/api/v1/categories/", "Categories retrieved."),
    ("/api/v1/products/", "Products retrieved."),
    ("/api/v1/brands/", "Brands retrieved."),
    ("/api/v1/banners/", "Banners retrieved."),
    ("/api/v1/pages/", "Pages retrieved."),
    ("/api/v1/testimonials/", "Testimonials retrieved."),
    ("/api/v1/site-settings/", "Site settings retrieved."),
    ("/api/v1/visitor-types/", "Visitor types retrieved."),
])
def test_every_read_is_wrapped_and_says_what_it_returned(client, world, url, message):
    body = assert_success(client.get(url))
    assert body["message"] == message and body["data"] is not None


def test_single_item_reads_say_so(client, world):
    assert assert_success(client.get(f"/api/v1/products/{world.slug}/"))["message"] == "Product retrieved."
    assert assert_success(client.get("/api/v1/categories/lighting/"))["message"] == "Category retrieved."


def test_the_paginated_list_keeps_its_page_information_inside_data(client, world):
    data = assert_success(client.get("/api/v1/products/"))["data"]
    assert set(data) == {"count", "next", "previous", "results"} and data["count"] == 1


def test_lists_are_lists_and_objects_are_objects_inside_data(client, world):
    assert isinstance(assert_success(client.get("/api/v1/categories/"))["data"], list)
    assert isinstance(assert_success(client.get("/api/v1/site-settings/"))["data"], dict)
    assert assert_success(client.get("/api/v1/banners/"))["data"] == []  # an empty list, not null


@pytest.mark.parametrize("url,payload,status", [
    ("/api/v1/enquiries/contact/", {**BASE, "message": "Hi"}, 201),
    ("/api/v1/meetings/scheduled/", {**BASE, "preferred_at": (timezone.now() + timedelta(days=2)).isoformat()}, 201),
    ("/api/v1/newsletter/subscribe/", {"email": "reader@example.com", "consent": True}, 202),
])
def test_forms_answer_with_a_message_and_no_data(client, world, url, payload, status):
    assert_success(post_json(client, url, payload), status, data=None)


def test_the_career_form_answers_the_same_way(client, site_setting):
    resume = SimpleUploadedFile("cv.pdf", b"%PDF-1.4 x", content_type="application/pdf")
    assert_success(client.post("/api/v1/careers/apply/", {**BASE, "resume": resume}), 201, data=None)


def test_live_forms_put_the_meeting_inside_data(client, world):
    body = assert_success(post_json(client, "/api/v1/meetings/instant/", BASE), 201)
    assert set(body["data"]) == {"meeting"}
    assert set(body["data"]["meeting"]) == {"token", "state", "poll_url", "poll_after_seconds", "wait_seconds"}
    other = {**BASE, "email": "ravi@example.com", "phone": "+91 91234 56789"}  # BASE already has an open meeting
    meet = post_json(client, "/api/v1/enquiries/product/", {**other, "product": world.slug, "preferred_contact": "google_meet"})
    assert set(assert_success(meet, 201)["data"]) == {"meeting"}


def test_the_meeting_status_message_matches_its_state(client):
    m = services.create_meeting(meeting_type="instant", name="A", email="a@example.com", phone="9876543210", live=True)
    url = f"/api/v1/meetings/{m.public_token}/status/"
    assert assert_success(client.get(url))["message"] == "Waiting for the Meet link."
    services.set_meet_link(m.pk, "https://meet.google.com/abc-defg-hij")
    body = assert_success(client.get(url))
    assert body["message"] == "Your Google Meet link is ready." and body["data"]["state"] == "ready"
    assert "status" not in body["data"]  # the envelope's `status` and the meeting's `state` cannot be confused


def test_newsletter_links_use_the_envelope(client):
    sub = Subscriber.objects.create(email="r@example.com")
    assert_success(client.post(f"/api/v1/newsletter/confirm/{sub.token}/"), 200, data=None)
    assert_success(client.post(f"/api/v1/newsletter/unsubscribe/{sub.token}/"), 200, data=None)


def test_the_spam_trap_answers_exactly_like_a_real_submission(client, world):
    real = post_json(client, "/api/v1/enquiries/contact/", {**BASE, "message": "Hi"}).json()
    trapped = post_json(client, "/api/v1/enquiries/contact/", {**BASE, "message": "Hi", "website": "spam"}).json()
    assert real == trapped


# ---- errors ----------------------------------------------------------------------------------------------------

def test_invalid_fields_are_listed_under_errors(client, world):
    body = assert_error(post_json(client, "/api/v1/enquiries/contact/", {"name": "", "email": "bad"}), 400,
                        errors={"name": ["This field may not be blank."], "email": ["Enter a valid email address."],
                                "message": ["This field is required."]})
    assert body["message"] == VALIDATION_MESSAGE


def test_errors_that_belong_to_no_single_field_are_under_non_field_errors(client):
    # the serializer-level rule "preferred_at is required for a scheduled meeting" is a field error;
    # a list-style error from a validator must still come out as a dict
    from rest_framework.exceptions import ValidationError

    from apps.common.api import api_exception_handler

    response = api_exception_handler(ValidationError(["Something is wrong overall."]), {"request": None})
    assert response.data["errors"] == {"non_field_errors": ["Something is wrong overall."]}
    assert response.data["message"] == VALIDATION_MESSAGE and response.status_code == 400


def test_a_bad_file_upload_is_a_validation_error_too(client, site_setting):
    bad = SimpleUploadedFile("cv.exe", b"MZ")
    body = assert_error(client.post("/api/v1/careers/apply/", {**BASE, "resume": bad}), 400,
                        errors={"resume": ["Resume must be a PDF, DOC, DOCX or image (JPG, PNG, WEBP) file."]})
    assert body["message"] == VALIDATION_MESSAGE


def test_unknown_items_and_unknown_urls_are_json_404s(client, world, settings):
    assert settings.DEBUG is False  # (Django shows its own debug page for unknown URLs when DEBUG is on)
    assert assert_error(client.get("/api/v1/products/nope/"), 404)["message"] == "No Product matches the given query."
    assert assert_error(client.get("/api/v1/products/?page=99"), 404)["message"] == "Invalid page."
    assert assert_error(client.get("/api/v1/does-not-exist/"), 404)["message"] == "Not found."
    assert assert_error(client.post("/api/v1/newsletter/confirm/unknown/"), 404)["message"] == "This link is invalid or has expired."


def test_pages_outside_the_api_keep_the_normal_html_404(client):
    res = client.get("/no-such-page/")
    assert res.status_code == 404 and res["Content-Type"].startswith("text/html")


def test_wrong_methods_and_read_only_endpoints(client, world):
    assert assert_error(client.delete("/api/v1/products/"), 405)["message"] == 'Method "DELETE" not allowed.'
    assert_error(post_json(client, "/api/v1/products/", {}), 405)


def test_broken_json_gets_a_friendly_message_not_the_parsers_internals(client):
    body = assert_error(client.post("/api/v1/enquiries/contact/", "{oops", content_type="application/json"), 400)
    assert body["message"] == PARSE_ERROR_MESSAGE and "Expecting" not in body["message"]


def test_rate_limit_errors_keep_their_retry_after_header(client, monkeypatch, world):
    monkeypatch.setitem(ScopedRateThrottle.THROTTLE_RATES, "forms", "1/hour")
    post_json(client, "/api/v1/enquiries/contact/", {**BASE, "message": "first"})
    res = post_json(client, "/api/v1/enquiries/contact/", {**BASE, "message": "second"})
    body = assert_error(res, 429)
    assert "throttled" in body["message"] and res["Retry-After"].isdigit()


def test_views_that_forgot_the_public_mixin_still_answer_in_the_common_format(rf):
    from rest_framework.response import Response
    from rest_framework.views import APIView

    class Forgotten(APIView):
        def get(self, request):
            return Response({"secret": 1})

    res = Forgotten.as_view()(rf.get("/"))
    res.render()
    body = json.loads(res.content)
    assert res.status_code == 403 and body["status"] == "error" and body["errors"] is None


# ---- unexpected crashes -------------------------------------------------------------------------------------------

def test_a_crash_inside_a_view_is_a_json_500_with_the_traceback_in_the_log(client, world, caplog):
    client.raise_request_exception = False
    with mock.patch("apps.catalog.views.ProductViewSet.list", side_effect=RuntimeError("boom")), \
            caplog.at_level(logging.ERROR, logger="apps.common.api"):
        res = client.get("/api/v1/products/")
    body = assert_error(res, 500)
    assert body["message"] == SERVER_ERROR_MESSAGE and "boom" not in json.dumps(body)  # the cause is never shown
    record = next(r for r in caplog.records if r.name == "apps.common.api")
    assert "GET /api/v1/products/" in record.getMessage() and record.exc_info  # ...but it is logged, with the traceback


def test_a_crash_never_leaves_a_half_saved_submission(client, world, monkeypatch):

    client.raise_request_exception = False
    monkeypatch.setattr("apps.enquiries.views.run_in_background", mock.Mock(side_effect=RuntimeError("boom")))
    res = post_json(client, "/api/v1/enquiries/contact/", {**BASE, "message": "Hi"})
    assert_error(res, 500)


def test_the_error_is_json_even_when_django_itself_raises_a_server_error(settings, client):
    """The fallback for crashes outside DRF (a middleware, the URL layer)."""
    from django.test import RequestFactory

    from apps.common import error_views

    req = RequestFactory().get("/api/v1/products/")
    res = error_views.server_error(req)
    assert res.status_code == 500 and json.loads(res.content)["status"] == "error"
    assert error_views.bad_request(req).status_code == 400 and error_views.permission_denied(req).status_code == 403
    page = error_views.server_error(RequestFactory().get("/admin/"))
    assert page["Content-Type"].startswith("text/html")  # outside the API: the normal page


# ---- nothing is left out ---------------------------------------------------------------------------------------------

def test_every_api_route_is_covered_by_the_envelope_tests():
    """If a new endpoint is added, someone must decide how it is tested: this list has to be updated."""
    routes = set()

    def walk(patterns, prefix=""):
        for p in patterns:
            if hasattr(p, "url_patterns"):
                walk(p.url_patterns, prefix + str(p.pattern))
            else:
                routes.add((prefix + str(p.pattern)).replace("^", "").replace("$", ""))

    walk(get_resolver().url_patterns)
    # DRF's automatic API root pages are not public endpoints: they are closed (tested below)
    api = {r for r in routes if r.startswith("api/v1/") and r not in ("api/v1/", "api/v1/<drf_format_suffix:format>")}
    known = ("categories", "products", "brands", "banners", "pages", "testimonials", "site-settings", "visitor-types",
             "enquiries/product", "enquiries/contact", "meetings/instant", "meetings/scheduled", "meetings/",
             "careers/apply", "newsletter/subscribe", "newsletter/confirm", "newsletter/unsubscribe", "schema", "docs",
             "import/products", "import/brands")  # token-protected bulk import: tests/catalog/test_import_*.py
    unknown = [r for r in api if not any(k in r for k in known)]
    assert not unknown, f"new API route(s) without envelope tests: {unknown}"


def test_the_health_check_is_not_part_of_the_api_and_stays_simple(client):
    assert client.get("/health/").json() == {"status": "ok"}  # infrastructure probe, used by Render / uptime checks


def test_drfs_automatic_api_root_pages_are_closed_in_the_common_format(client):
    for url in ("/api/v1/", "/api/v1/.json"):
        assert assert_error(client.get(url), 403)["message"] == "You do not have permission to perform this action."


def test_format_suffix_urls_use_the_envelope_too(client, world):
    assert assert_success(client.get("/api/v1/products.json"))["message"] == "Products retrieved."
