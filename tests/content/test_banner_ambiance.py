"""Banners have an `is_ambiance` checkbox, returned by the API and usable as a filter."""
import pytest

from apps.content.models import Banner

pytestmark = pytest.mark.django_db


def titles(client, query=""):
    return [b["title"] for b in client.get(f"/api/v1/banners/{query}").json()["data"]]


def test_banner_ambiance_flag_is_returned_and_filterable(client):
    Banner.objects.create(title="Plain", image_desktop="banners/a.webp")
    Banner.objects.create(title="Amber", image_desktop="banners/b.webp", is_ambiance=True)

    flags = {b["title"]: b["is_ambiance"] for b in client.get("/api/v1/banners/").json()["data"]}
    assert flags == {"Plain": False, "Amber": True}
    assert titles(client, "?is_ambiance=true") == ["Amber"]
    assert titles(client, "?is_ambiance=false") == ["Plain"]
