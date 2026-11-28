import pytest
from django.contrib.auth import get_user_model


@pytest.mark.django_db
def test_custom_user_default_role():
    user = get_user_model().objects.create_user("staff", password="x")
    assert user.role == "editor"


@pytest.mark.django_db
def test_health(client):
    assert client.get("/health/").json() == {"status": "ok"}
