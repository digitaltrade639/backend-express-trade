import pytest

pytestmark = pytest.mark.django_db


def test_visitor_types(client):
    data = client.get("/api/v1/visitor-types/").json()["data"]
    assert [v["value"] for v in data] == [
        "consumer", "consultant", "retailer", "project_partner", "industrial_partner"
    ]
