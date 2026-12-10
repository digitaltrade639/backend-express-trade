"""The API docs' example responses must match what the API really returns.

Every example in apps/common/api_examples.py (shown in Swagger UI) is compared, by structure, with a
real response from the same endpoint. Add a field to a serializer and forget the example, and this fails."""
import json
from datetime import timedelta

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from rest_framework.throttling import ScopedRateThrottle

from apps.catalog.models import Brand, Category, Product, ProductDocument, ProductImage
from apps.common.api_examples import EXAMPLES
from apps.content.models import Banner, Page, SiteSetting, Testimonial
from apps.enquiries import services
from apps.enquiries.models import MeetingRequest
from apps.newsletter.models import Subscriber
from tests.helpers import PNG

pytestmark = pytest.mark.django_db
LINK = "https://meet.google.com/abc-defg-hij"
BASE = {"name": "Asha Rao", "email": "asha@example.com", "phone": "+91 98765 43210"}


# ---- structure comparison ----------------------------------------------------------------------------

def shape(value):
    """The structure of a JSON value: keys and kinds, ignoring the data itself. None is a wildcard
    (an optional field may be null in one response and filled in another)."""
    if value is None:
        return None
    if isinstance(value, dict):
        return {k: shape(v) for k, v in value.items()}
    if isinstance(value, list):
        return [shape(value[0])] if value else []
    if isinstance(value, bool):
        return "bool"
    if isinstance(value, (int, float)):
        return "number"
    return "string"


FREE_FORM = {"attributes"}  # objects whose keys are chosen by staff (e.g. a variant's wattage, colour)


def same_structure(expected, actual, path="$", subset=False):
    """Problems found comparing a documented example with a real response. With `subset`, the real
    response may contain only some of the documented keys. That is always allowed for `errors` (a 400
    lists just the invalid fields)."""
    subset = subset or path == "$.errors"
    if expected is None or actual is None:
        return []
    if path.rsplit(".", 1)[-1] in FREE_FORM:
        return [] if isinstance(actual, dict) else [f"{path}: expected an object"]
    if isinstance(expected, dict) and isinstance(actual, dict):
        problems = []
        if not subset and set(expected) - set(actual):
            problems.append(f"{path}: documented but missing {sorted(set(expected) - set(actual))}")
        if set(actual) - set(expected):
            problems.append(f"{path}: returned but not documented {sorted(set(actual) - set(expected))}")
        for key in set(expected) & set(actual):
            problems += same_structure(expected[key], actual[key], f"{path}.{key}")
        return problems
    if isinstance(expected, list) and isinstance(actual, list):
        return same_structure(expected[0], actual[0], f"{path}[]") if expected and actual else []
    return [] if expected == actual else [f"{path}: documented as {expected!r} but is {actual!r}"]


def example(method, path, status, name):
    return shape(EXAMPLES[f"{method} {path}"][status][name]["value"])


def check(method, path, status, name, response):
    assert response.status_code == int(status), response.content
    problems = same_structure(example(method, path, status, name), shape(response.json()))
    assert not problems, f"{method} {path} {status} ({name}) no longer matches its documented example:\n" + "\n".join(problems)
    # the envelope itself and its message must match the documentation too
    documented = EXAMPLES[f"{method} {path}"][status][name]["value"]
    body = response.json()
    assert body["status"] == documented["status"], (method, path, status)
    assert body["message"] == documented["message"], f"{method} {path} {status} ({name}): the message changed"


def post_json(client, url, data):
    return client.post(url, json.dumps(data), content_type="application/json")


# ---- sample data ---------------------------------------------------------------------------------------

@pytest.fixture
def world(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    lighting = Category.objects.create(name="Lighting", description="<p>Lighting</p>")
    pendant = Category.objects.create(name="Pendant Lights", parent=lighting)
    Brand.objects.create(name="Usha", description="<p>Home appliances</p>")
    product = Product.objects.create(
        name="Modern Ring LED Pendant Light", category=pendant, is_active=True, is_featured=True,
        short_description="A stylish LED pendant.", description="<p>Overview</p>", key_features=["Elegant ring design"],
        seo_title="Modern Ring", seo_description="Ring pendant")
    ProductImage.objects.create(product=product, image=SimpleUploadedFile("p.png", PNG, content_type="image/png"),
                                is_primary=True)
    product.specs.create(group="Physical", key="Material", value="Aluminium")
    product.variants.create(name="Warm white 36W", sku="MRP-36", attributes={"wattage": "36W"})
    ProductDocument.objects.create(product=product, title="Datasheet", doc_type="datasheet",
                                   file=SimpleUploadedFile("d.pdf", b"%PDF-1.4 x"))
    Product.objects.create(name="Related Light", category=pendant, is_active=True)
    Banner.objects.create(title="Hero", subtitle="Sub", image_desktop=SimpleUploadedFile("b.png", PNG, content_type="image/png"),
                          image_mobile=SimpleUploadedFile("m.png", PNG, content_type="image/png"), button_label="Go", link_url="/products")
    Page.objects.create(slug="about", title="About", subtitle="Sub", body="<p>Hi</p>", seo_title="t", seo_description="d")
    Testimonial.objects.create(author="Asha", company="Rao Interiors", designation="Founder", text="Great")
    s = SiteSetting.load()
    s.whatsapp_number, s.contact_email, s.contact_phone, s.address, s.ga4_measurement_id = \
        "919876543210", "sales@example.com", "+91 98765 43210", "Raipur", "G-TEST"
    s.save()
    return {"product": product, "category": lighting}


# ---- catalogue and content ---------------------------------------------------------------------------------

def test_catalogue_responses_match_their_documentation(client, world):
    slug = world["product"].slug
    check("GET", "/api/v1/categories/", "200", "categories", client.get("/api/v1/categories/"))
    check("GET", "/api/v1/categories/{slug}/", "200", "category", client.get("/api/v1/categories/lighting/"))
    check("GET", "/api/v1/categories/{slug}/", "404", "not_found", client.get("/api/v1/categories/nope/"))
    check("GET", "/api/v1/brands/", "200", "brands", client.get("/api/v1/brands/"))
    check("GET", "/api/v1/brands/{slug}/", "200", "brand", client.get("/api/v1/brands/usha/"))
    check("GET", "/api/v1/brands/{slug}/", "404", "not_found", client.get("/api/v1/brands/nope/"))
    check("GET", "/api/v1/products/", "200", "page_of_products", client.get("/api/v1/products/"))
    check("GET", "/api/v1/products/", "404", "invalid_page", client.get("/api/v1/products/?page=99"))
    check("GET", "/api/v1/products/{slug}/", "200", "product", client.get(f"/api/v1/products/{slug}/"))
    check("GET", "/api/v1/products/{slug}/", "404", "not_found", client.get("/api/v1/products/nope/"))


def test_content_responses_match_their_documentation(client, world):
    check("GET", "/api/v1/banners/", "200", "banners", client.get("/api/v1/banners/"))
    banner_id = client.get("/api/v1/banners/").json()["data"][0]["id"]
    check("GET", "/api/v1/banners/{id}/", "200", "banner", client.get(f"/api/v1/banners/{banner_id}/"))
    check("GET", "/api/v1/pages/", "200", "pages", client.get("/api/v1/pages/"))
    check("GET", "/api/v1/pages/{slug}/", "200", "page", client.get("/api/v1/pages/about/"))
    check("GET", "/api/v1/pages/{slug}/", "404", "not_found", client.get("/api/v1/pages/nope/"))
    check("GET", "/api/v1/testimonials/", "200", "testimonials", client.get("/api/v1/testimonials/"))
    testimonial_id = client.get("/api/v1/testimonials/").json()["data"][0]["id"]
    check("GET", "/api/v1/testimonials/{id}/", "200", "testimonial", client.get(f"/api/v1/testimonials/{testimonial_id}/"))
    check("GET", "/api/v1/site-settings/", "200", "site_settings", client.get("/api/v1/site-settings/"))
    check("GET", "/api/v1/visitor-types/", "200", "visitor_types", client.get("/api/v1/visitor-types/"))


# ---- forms ------------------------------------------------------------------------------------------------------

def test_enquiry_and_meeting_form_responses_match_their_documentation(client, world, site_setting):
    slug = world["product"].slug
    later = (timezone.now() + timedelta(days=2)).isoformat()
    product = "/api/v1/enquiries/product/"
    check("POST", product, "201", "phone_or_email", post_json(client, product, {**BASE, "product": slug, "preferred_contact": "call"}))
    check("POST", product, "201", "google_meet_live", post_json(client, product, {**BASE, "product": slug, "preferred_contact": "google_meet"}))
    check("POST", product, "400", "validation_errors", post_json(client, product, {"product": "nope", "name": "", "email": "x"}))
    check("POST", "/api/v1/enquiries/contact/", "201", "saved", post_json(client, "/api/v1/enquiries/contact/", {**BASE, "message": "Hi"}))
    check("POST", "/api/v1/enquiries/contact/", "400", "validation_errors", post_json(client, "/api/v1/enquiries/contact/", {"name": ""}))
    instant, scheduled = "/api/v1/meetings/instant/", "/api/v1/meetings/scheduled/"
    # another visitor: the product enquiry above already opened a live meeting for BASE
    other = {"name": "Ravi Kumar", "email": "ravi@example.com", "phone": "+91 91234 56789"}
    check("POST", instant, "201", "live_meeting", post_json(client, instant, other))
    check("POST", instant, "400", "validation_errors", post_json(client, instant, {"name": ""}))
    check("POST", scheduled, "201", "saved", post_json(client, scheduled, {**BASE, "preferred_at": later}))
    check("POST", scheduled, "400", "validation_errors", post_json(client, scheduled, BASE))


def test_career_and_newsletter_responses_match_their_documentation(client, site_setting):
    apply_url = "/api/v1/careers/apply/"
    resume = SimpleUploadedFile("cv.pdf", b"%PDF-1.4 cv", content_type="application/pdf")
    check("POST", apply_url, "201", "saved", client.post(apply_url, {**BASE, "message": "Hi", "resume": resume}))
    bad = SimpleUploadedFile("cv.exe", b"MZ")
    check("POST", apply_url, "400", "validation_errors", client.post(apply_url, {**BASE, "resume": bad}))

    subscribe = "/api/v1/newsletter/subscribe/"
    check("POST", subscribe, "202", "accepted", post_json(client, subscribe, {"email": "reader@example.com", "consent": True}))
    check("POST", subscribe, "400", "validation_errors", post_json(client, subscribe, {"email": "bad"}))
    token = Subscriber.objects.get().token
    check("POST", "/api/v1/newsletter/confirm/{token}/", "200", "confirmed", client.post(f"/api/v1/newsletter/confirm/{token}/"))
    check("POST", "/api/v1/newsletter/unsubscribe/{token}/", "200", "unsubscribed", client.post(f"/api/v1/newsletter/unsubscribe/{token}/"))
    check("POST", "/api/v1/newsletter/confirm/{token}/", "404", "not_found", client.post("/api/v1/newsletter/confirm/unknown/"))
    check("POST", "/api/v1/newsletter/unsubscribe/{token}/", "404", "not_found", client.post("/api/v1/newsletter/unsubscribe/unknown/"))


def test_live_meeting_status_responses_match_their_documentation(client):
    meeting = services.create_meeting(meeting_type="instant", name="A", email="a@example.com", phone="9876543210", live=True)
    path, url = "/api/v1/meetings/{token}/status/", f"/api/v1/meetings/{meeting.public_token}/status/"
    check("GET", path, "200", "waiting", client.get(url))
    MeetingRequest.objects.filter(pk=meeting.pk).update(created_at=timezone.now() - timedelta(minutes=10))
    check("GET", path, "200", "delayed", client.get(url))
    services.set_meet_link(meeting.pk, LINK)
    check("GET", path, "200", "ready", client.get(url))
    MeetingRequest.objects.filter(pk=meeting.pk).update(status="completed")
    check("GET", path, "200", "closed", client.get(url))
    check("GET", path, "404", "not_found", client.get("/api/v1/meetings/" + "A" * 43 + "/status/"))


def test_rate_limit_responses_match_their_documentation(client, monkeypatch):
    monkeypatch.setitem(ScopedRateThrottle.THROTTLE_RATES, "forms", "1/hour")
    url = "/api/v1/enquiries/contact/"
    post_json(client, url, {**BASE, "message": "first"})
    throttled = post_json(client, url, {**BASE, "message": "second"})
    check("POST", url, "429", "throttled", throttled)
    assert throttled["Retry-After"].isdigit()  # the header the docs promise


# ---- the generated OpenAPI document ------------------------------------------------------------------------------

def schema():
    from drf_spectacular.generators import SchemaGenerator

    return SchemaGenerator().get_schema(request=None, public=True)


def test_every_documented_example_belongs_to_a_real_operation_and_status():
    doc = schema()["paths"]
    for key, statuses in EXAMPLES.items():
        method, path = key.split(" ", 1)
        assert path in doc and method.lower() in doc[path], f"stale example for {key}"
        for status in statuses:
            assert status in doc[path][method.lower()]["responses"], f"{key} has an example for undocumented {status}"


def test_every_form_documents_its_error_responses_and_every_lookup_its_404():
    for path, ops in schema()["paths"].items():
        for method, op in ops.items():
            if method == "post" and "requestBody" in op:
                assert {"400", "429"} <= set(op["responses"]), f"POST {path} must document 400 and 429"
            if "{" in path:
                assert "404" in op["responses"], f"{method.upper()} {path} must document 404"
    status_op = schema()["paths"]["/api/v1/meetings/{token}/status/"]["get"]
    assert "429" in status_op["responses"] and "Retry-After" in status_op["responses"]["429"]["headers"]


def test_documented_responses_carry_examples():
    paths = schema()["paths"]
    ok = paths["/api/v1/products/{slug}/"]["get"]["responses"]["200"]["content"]["application/json"]
    assert "product" in ok["examples"]
    statuses = paths["/api/v1/meetings/{token}/status/"]["get"]["responses"]["200"]["content"]["application/json"]["examples"]
    assert set(statuses) == {"waiting", "ready", "delayed", "closed"}


def test_every_documented_response_follows_the_common_format():
    """Swagger must say the same thing as the code: success = {status, message, data}, errors =
    {status, message, errors}, on every operation."""
    for path, ops in schema()["paths"].items():
        for method, op in ops.items():
            if method not in ("get", "post"):
                continue
            for status, response in op["responses"].items():
                body = response["content"]["application/json"]["schema"]
                if status.startswith("2"):
                    assert set(body["properties"]) == {"status", "message", "data"}, f"{method.upper()} {path} {status}"
                    assert body["properties"]["status"]["enum"] == ["success"]
                else:
                    assert body["$ref"].endswith(("/ErrorResponse", "/ValidationErrorResponse")), f"{method.upper()} {path} {status}"
            assert "500" in op["responses"], f"{method.upper()} {path} must document the server-error response"


def test_form_endpoints_document_data_as_null_not_their_request_schema():
    paths = schema()["paths"]
    for path in ("/api/v1/enquiries/contact/", "/api/v1/meetings/scheduled/", "/api/v1/careers/apply/",
                 "/api/v1/newsletter/subscribe/"):
        ok = next(r for s, r in paths[path]["post"]["responses"].items() if s.startswith("2"))
        data = ok["content"]["application/json"]["schema"]["properties"]["data"]
        assert data.get("nullable") is True and "$ref" not in data, path


def test_the_career_form_is_documented_as_a_multipart_file_upload():
    doc = schema()
    body = doc["paths"]["/api/v1/careers/apply/"]["post"]["requestBody"]["content"]
    assert list(body) == ["multipart/form-data"]  # a file cannot be sent as JSON or a url-encoded form
    resume = doc["components"]["schemas"]["CareerApplication"]["properties"]["resume"]
    assert resume["type"] == "string" and resume["format"] == "binary"  # Swagger shows a file chooser
    assert "JPG" in resume["description"] and "PDF" in resume["description"]
    assert "website" not in doc["components"]["schemas"]["CareerApplication"]["properties"]
