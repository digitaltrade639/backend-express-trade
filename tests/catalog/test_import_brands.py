"""push_brands (run on a developer's computer) -> /api/v1/import/brands/ on the server."""
import csv
import io

import pytest
from django.core.management import CommandError, call_command
from PIL import Image

from apps.catalog.models import Brand
from tests.catalog.test_import_product_pdfs import TOKEN, server  # noqa: F401  (fixture)

pytestmark = pytest.mark.django_db
URL = "/api/v1/import/brands/"


@pytest.fixture
def logos(tmp_path):
    for name, colour in (("abb.png", "red"), ("havells.png", "blue")):
        Image.new("RGB", (120, 40), colour).save(tmp_path / name)
    (tmp_path / "fake.png").write_text("<svg onload=alert(1)>")
    rows = [("name", "logo"), ("ABB", "abb.png"), ("Havells", "havells.png"), ("Tisva", "")]
    with open(tmp_path / "brands.csv", "w", newline="") as fh:
        csv.writer(fh).writerows(rows)
    return tmp_path


def push(logos, *extra, token=TOKEN):
    out = io.StringIO()
    call_command("push_brands", str(logos / "brands.csv"), "--logo-dir", str(logos),
                 "--server", "https://portal.example.com", "--token", token, *extra, stdout=out)
    return out.getvalue()


def test_push_creates_brands_with_logos_and_keeps_admin_logos(logos, server, client):  # noqa: F811
    Brand.objects.create(name="havells", logo="brands/official-havells.svg")  # set in the admin
    out = push(logos)
    assert "3 of 3 brand(s) sent: 1 logo(s) uploaded, 1 kept." in out
    assert Brand.objects.get(name="ABB").logo.name.startswith("brands/abb")
    assert Brand.objects.get(name="havells").logo.name == "brands/official-havells.svg"
    assert Brand.objects.filter(name__iexact="havells").count() == 1 and not Brand.objects.get(name="Tisva").logo
    assert {b["name"] for b in client.get("/api/v1/brands/").json()["data"]} == {"ABB", "havells", "Tisva"}

    assert "0 logo(s) uploaded, 2 kept" in push(logos)  # re-running changes nothing
    push(logos, "--replace-logos")
    assert Brand.objects.get(name="havells").logo.name.startswith("brands/havells")


def test_the_brand_endpoint_needs_the_token_and_a_real_image(client, settings, logos):
    settings.IMPORT_TOKEN = TOKEN
    assert client.post(URL, {"name": "ABB"}).status_code == 404
    assert client.post(URL, {"name": "ABB"}, HTTP_AUTHORIZATION="Bearer " + "x" * 40).status_code == 404
    with open(logos / "fake.png", "rb") as fh:
        res = client.post(URL, {"name": "ABB", "logo": fh}, HTTP_AUTHORIZATION=f"Bearer {TOKEN}")
    assert res.status_code == 400 and "does not match" in str(res.json()["errors"])
    assert not Brand.objects.exists()


def test_push_brands_checks_the_csv_before_sending(logos, server):  # noqa: F811
    with open(logos / "brands.csv", "a", newline="") as fh:
        csv.writer(fh).writerows([("Ghost", "missing.png"), ("", "abb.png")])
    with pytest.raises(CommandError, match="Nothing was sent") as exc:
        push(logos)
    assert "logo not found" in str(exc.value) and "'name' is required" in str(exc.value)
    assert server == [] and not Brand.objects.exists()
